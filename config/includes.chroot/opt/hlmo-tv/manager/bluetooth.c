/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "manager.h"
#define BLUEZ "org.bluez"
#define ADAPTER BLUEZ ".Adapter1"
#define DEVICE BLUEZ ".Device1"
#define AGENT BLUEZ ".Agent1"
#define AGENT_PATH "/hlmo/agent"
#define MANAGER BLUEZ ".AgentManager1"
#define PROPS "org.freedesktop.DBus.Properties"
#define OM "org.freedesktop.DBus.ObjectManager"
typedef enum {BT_NONE,BT_SCAN,BT_PAIR,BT_CONNECT,BT_DISCONNECT,BT_REMOVE,BT_RADIO} Kind;
typedef struct {Kind kind;char mac[18];bool on;} Task;
static const char *names[]={"","scan","pair","connect","disconnect","remove","radio"};
static GMutex lock;
static GCond done;
static Task current,queued;
static bool cancelled,shutting_down;
static char *operation_error;
static J *prompt,*answer;
static int64_t prompt_id;
#define SCAN_SECONDS 20
#define REDISCOVER_SECONDS 12
#define CACHE_SECONDS 90
#define CACHE_LIMIT 128
typedef struct {J *item;double seen;} Seen;
static GHashTable *seen_devices;
static char *seen_adapter;
static void seen_free(gpointer ptr){Seen *s=ptr;json_object_put(s->item);g_free(s);}
static void reset_seen(void){g_clear_pointer(&seen_devices,g_hash_table_unref);g_clear_pointer(&seen_adapter,g_free);}


static bool is_cancelled(void){g_mutex_lock(&lock);bool v=cancelled||shutting_down;g_mutex_unlock(&lock);return v;}
static void clear_prompt_locked(void){g_clear_pointer(&prompt,json_object_put);g_clear_pointer(&answer,json_object_put);}
static void clear_prompt(void){g_mutex_lock(&lock);clear_prompt_locked();g_mutex_unlock(&lock);}
static void offer(const char *kind,const char *message){
    g_mutex_lock(&lock);if(prompt&&EQ(str(prompt,"kind"),kind)&&EQ(str(prompt,"message"),message)){g_mutex_unlock(&lock);return;}clear_prompt_locked();prompt=OBJ();ADD(prompt,"id",INT(++prompt_id));ADD(prompt,"kind",STR(kind));ADD(prompt,"message",STR(message));g_mutex_unlock(&lock);
}
J *pairing_status(void){
    g_mutex_lock(&lock);J *o=OBJ();ADD(o,"busy",BOOL(current.kind!=BT_NONE));ADD(o,"operation",STR(names[queued.kind?queued.kind:current.kind]));
    ADD(o,"prompt",copy(prompt));ADD(o,"error",STR(operation_error));g_mutex_unlock(&lock);return o;
}
static GDBusConnection *private_bus(void){
    g_autoptr(GError) e=NULL;g_autofree char *address=g_dbus_address_get_for_bus_sync(G_BUS_TYPE_SYSTEM,NULL,&e);
    if(!address)return fail("Bluetooth system bus unavailable"),NULL;
    GDBusConnection *b=g_dbus_connection_new_for_address_sync(address,G_DBUS_CONNECTION_FLAGS_AUTHENTICATION_CLIENT|G_DBUS_CONNECTION_FLAGS_MESSAGE_BUS_CONNECTION,NULL,NULL,&e);
    if(!b)fail("Bluetooth system bus unavailable");
    return b;
}
static GVariant *objects(GDBusConnection *bus){
    g_autoptr(GVariant) r=bus_call(bus,BLUEZ,"/",OM,"GetManagedObjects",NULL,G_VARIANT_TYPE("(a{oa{sa{sv}}})"),4000,NULL);
    return r?g_variant_get_child_value(r,0):NULL;
}
static char *controller(GVariant *data){
    if(!data)return NULL;
    GVariantIter it;const char *path;GVariant *interfaces;char *best=NULL;g_variant_iter_init(&it,data);
    while(g_variant_iter_next(&it,"{&o@a{sa{sv}}}",&path,&interfaces)){
        g_autoptr(GVariant) owner=interfaces,adapter=g_variant_lookup_value(interfaces,ADAPTER,G_VARIANT_TYPE_VARDICT);
        if(adapter&&(!best||strcmp(path,best)<0)){g_free(best);best=g_strdup(path);}
    }return best;
}
static GVariant *at_interface(GVariant *data,const char *path,const char *iface){
    if(!data||!path)return NULL;
    g_autoptr(GVariant) interfaces=g_variant_lookup_value(data,path,G_VARIANT_TYPE("a{sa{sv}}"));return interfaces?g_variant_lookup_value(interfaces,iface,G_VARIANT_TYPE_VARDICT):NULL;
}
static char *device_path(GVariant *data,const char *adapter,const char *mac){
    if(!data||!adapter||!mac)return NULL;
    GVariantIter it;const char *path;GVariant *interfaces;g_variant_iter_init(&it,data);
    while(g_variant_iter_next(&it,"{&o@a{sa{sv}}}",&path,&interfaces)){
        g_autoptr(GVariant) owner=interfaces,p=g_variant_lookup_value(interfaces,DEVICE,G_VARIANT_TYPE_VARDICT);
        const char *address=vstr(p,"Address");
        if(address&&EQ(vstr(p,"Adapter"),adapter)&&g_ascii_strcasecmp(address,mac)==0)return g_strdup(path);
    }return NULL;
}
static int compare_devices(const void *a,const void *b){
    J *x=*(J*const*)a,*y=*(J*const*)b;
    int n=(int)boolean(y,"connected")-(int)boolean(x,"connected");if(n)return n;
    n=(int)boolean(y,"paired")-(int)boolean(x,"paired");if(n)return n;
    n=g_ascii_strcasecmp(str(x,"name"),str(y,"name"));return n?n:g_strcmp0(str(x,"mac"),str(y,"mac"));
}
/* Keep short-lived discovery results across BlueZ object removal, but never
 * synthesize a bond or connection.  A stale address is rediscovered before Pair. */
static J *device_snapshot(GVariant *data,const char *path,bool powered,bool *connected){
    J *live=ARR();double now=now_sec();
    if(data&&path&&powered){
        GVariantIter it;const char *p;GVariant *interfaces;g_variant_iter_init(&it,data);
        while(g_variant_iter_next(&it,"{&o@a{sa{sv}}}",&p,&interfaces)){
            g_autoptr(GVariant) owner=interfaces,d=g_variant_lookup_value(interfaces,DEVICE,G_VARIANT_TYPE_VARDICT);
            const char *mac=vstr(d,"Address");if(!mac||!EQ(vstr(d,"Adapter"),path))continue;
            const char *name=vstr(d,"Alias");if(!name||!*name)name=vstr(d,"Name");if(!name||!*name)name=mac;
            J *item=OBJ();ADD(item,"mac",STR(mac));ADD(item,"name",STR(name));ADD(item,"paired",BOOL(vbool(d,"Paired")));ADD(item,"connected",BOOL(vbool(d,"Connected")));ADD(item,"stale",BOOL(false));
            *connected|=vbool(d,"Connected");APP(live,item);
        }
    }
    g_mutex_lock(&lock);
    if(data&&(!powered||!EQ(path,seen_adapter)))reset_seen();
    if(data&&powered){
        if(!seen_devices){seen_devices=g_hash_table_new_full(g_str_hash,g_str_equal,g_free,seen_free);seen_adapter=g_strdup(path);}
        GHashTableIter iter;gpointer key,value;g_hash_table_iter_init(&iter,seen_devices);
        while(g_hash_table_iter_next(&iter,&key,&value))if(now-((Seen*)value)->seen>CACHE_SECONDS)g_hash_table_iter_remove(&iter);
        EACH(live,i){
            J *item=AT(live,i);const char *mac=str(item,"mac");
            if(boolean(item,"paired")||boolean(item,"connected")){g_hash_table_remove(seen_devices,mac);continue;}
            if(g_hash_table_size(seen_devices)>=CACHE_LIMIT&&!g_hash_table_contains(seen_devices,mac))continue;
            Seen *entry=g_new0(Seen,1);entry->item=copy(item);entry->seen=now;
            g_hash_table_replace(seen_devices,g_strdup(mac),entry);
        }
        g_hash_table_iter_init(&iter,seen_devices);
        while(g_hash_table_iter_next(&iter,&key,&value)){
            bool found=false;EACH(live,i)if(EQ(str(AT(live,i),"mac"),key)){found=true;break;}
            if(!found){J *item=copy(((Seen*)value)->item);ADD(item,"stale",BOOL(true));APP(live,item);}
        }
    }
    g_mutex_unlock(&lock);json_object_array_sort(live,compare_devices);return live;
}
J *bluetooth_status(void){
    J *o=OBJ();bool connected=false;
    g_autoptr(GDBusConnection) bus=system_bus();g_autoptr(GVariant) data=bus?objects(bus):NULL;
    g_autofree char *path=controller(data);g_autoptr(GVariant) adapter=at_interface(data,path,ADAPTER);
    bool powered=vbool(adapter,"Powered");
    ADD(o,"available",BOOL(adapter!=NULL));ADD(o,"powered",BOOL(powered));ADD(o,"discovering",BOOL(vbool(adapter,"Discovering")));
    ADD(o,"devices",device_snapshot(data,path,powered,&connected));ADD(o,"connected",BOOL(connected));
    ADD(o,"error",STR(data?"":"Bluetooth status unavailable. Try refreshing."));
    g_autoptr(J) state=pairing_status();ADD(o,"busy",copy(get(state,"busy")));ADD(o,"operation",copy(get(state,"operation")));ADD(o,"operation_error",copy(get(state,"error")));return o;
}

typedef struct {
    GDBusConnection *bus;GMainLoop *loop;char *path,*owner;GDBusMethodInvocation *request;
    char *kind,*failure;double deadline,prompt_deadline,cancelled_at;
    bool connecting,finished,reply_pending,cancel_pending,agent_cancelled;
    GCancellable *io;
} Pair;
static void reject(Pair *p,const char *why){
    if(p->request){g_dbus_method_invocation_return_dbus_error(p->request,BLUEZ ".Error.Rejected",why);g_clear_object(&p->request);}
    g_clear_pointer(&p->kind,g_free);clear_prompt();
}
static void ask(Pair *p,GDBusMethodInvocation *inv,const char *kind,const char *message,const char *type){
    reject(p,"Superseded pairing prompt");
    if(is_cancelled()){g_dbus_method_invocation_return_dbus_error(inv,BLUEZ ".Error.Rejected","Pairing cancelled");return;}
    offer(kind,message);p->request=g_object_ref(inv);p->kind=g_strdup(type);p->prompt_deadline=now_sec()+40;
}
static void agent_method(GDBusConnection *connection,const gchar *sender,const gchar *object_path,const gchar *interface_name,const gchar *method,GVariant *args,GDBusMethodInvocation *inv,gpointer user_data){
    (void)connection;(void)object_path;(void)interface_name;Pair *p=user_data;
    if(!EQ(sender,p->owner)){g_dbus_method_invocation_return_dbus_error(inv,BLUEZ ".Error.Rejected","Unauthorized agent caller");return;}
    const char *device=NULL,*pin=NULL;guint32 pass=0;guint16 entered=0;
    if(EQ(method,"Cancel")||EQ(method,"Release")){p->agent_cancelled=true;reject(p,"Pairing cancelled");g_dbus_method_invocation_return_value(inv,NULL);return;}
    g_variant_get_child(args,0,"&o",&device);
    if(!EQ(device,p->path)){g_dbus_method_invocation_return_dbus_error(inv,BLUEZ ".Error.Rejected","Wrong device");return;}
    if(EQ(method,"RequestPinCode"))ask(p,inv,"pin","Enter device PIN","pin");
    else if(EQ(method,"RequestPasskey"))ask(p,inv,"pin","Enter numeric passkey","pass");
    else if(EQ(method,"RequestConfirmation")){g_variant_get(args,"(&ou)",&device,&pass);g_autofree char *s=g_strdup_printf("Confirm code %06u on both devices",pass);ask(p,inv,"confirm",s,"confirm");}
    else if(EQ(method,"RequestAuthorization"))ask(p,inv,"confirm","Allow pairing?","confirm");
    else if(EQ(method,"AuthorizeService"))ask(p,inv,"confirm","Allow Bluetooth service?","confirm");
    else if(EQ(method,"DisplayPinCode")){g_variant_get(args,"(&o&s)",&device,&pin);g_autofree char *s=g_strdup_printf("Type %s on the Bluetooth device",pin);offer("display",s);g_dbus_method_invocation_return_value(inv,NULL);}
    else if(EQ(method,"DisplayPasskey")){g_variant_get(args,"(&ouq)",&device,&pass,&entered);g_autofree char *s=g_strdup_printf("Type %06u on the Bluetooth device, then Enter",pass);offer("display",s);g_dbus_method_invocation_return_value(inv,NULL);}
    else g_dbus_method_invocation_return_dbus_error(inv,"org.freedesktop.DBus.Error.UnknownMethod","Unknown agent method");
}
static const char agent_xml[]="<node><interface name='org.bluez.Agent1'>"
 "<method name='Release'/><method name='Cancel'/>"
 "<method name='RequestPinCode'><arg type='o' direction='in'/><arg type='s' direction='out'/></method>"
 "<method name='DisplayPinCode'><arg type='o' direction='in'/><arg type='s' direction='in'/></method>"
 "<method name='RequestPasskey'><arg type='o' direction='in'/><arg type='u' direction='out'/></method>"
 "<method name='DisplayPasskey'><arg type='o' direction='in'/><arg type='u' direction='in'/><arg type='q' direction='in'/></method>"
 "<method name='RequestConfirmation'><arg type='o' direction='in'/><arg type='u' direction='in'/></method>"
 "<method name='RequestAuthorization'><arg type='o' direction='in'/></method>"
 "<method name='AuthorizeService'><arg type='o' direction='in'/><arg type='s' direction='in'/></method>"
 "</interface></node>";
static const GDBusInterfaceVTable agent_vtable={.method_call=agent_method};
static void maybe_finish(Pair *p){if(p->finished&&!p->reply_pending&&!p->cancel_pending)g_main_loop_quit(p->loop);}
static void finish(Pair *p,const char *failure){p->finished=true;g_free(p->failure);p->failure=g_strdup(failure);maybe_finish(p);}
static void cancel_done(GObject *source,GAsyncResult *r,gpointer ptr){
    Pair *p=ptr;g_autoptr(GError) e=NULL;g_autoptr(GVariant) v=g_dbus_connection_call_finish(G_DBUS_CONNECTION(source),r,&e);
    p->cancel_pending=false;g_cancellable_cancel(p->io);finish(p,"Bluetooth operation cancelled or timed out");
}
static void cancel_pair(Pair *p){
    if(p->cancelled_at)return;
    p->cancelled_at=now_sec();reject(p,"Pairing cancelled");
    p->cancel_pending=true;g_dbus_connection_call(p->bus,BLUEZ,p->path,DEVICE,p->connecting?"Disconnect":"CancelPairing",NULL,NULL,G_DBUS_CALL_FLAGS_NONE,4000,NULL,cancel_done,p);
}
static void pair_done(GObject *source,GAsyncResult *r,gpointer ptr){
    Pair *p=ptr;g_autoptr(GError) e=NULL;g_autoptr(GVariant) v=g_dbus_connection_call_finish(G_DBUS_CONNECTION(source),r,&e);p->reply_pending=false;
    if(p->cancelled_at){finish(p,"Bluetooth operation cancelled or timed out");return;}
    if(is_cancelled()||p->agent_cancelled){cancel_pair(p);return;}
    if(!v){finish(p,e?e->message:"Bluetooth operation failed");return;}
    if(p->connecting){finish(p,NULL);return;}
    reject(p,"Pairing complete");
    g_autoptr(GVariant) paired=property(p->bus,BLUEZ,p->path,DEVICE,"Paired");
    if(!paired||!g_variant_is_of_type(paired,G_VARIANT_TYPE_BOOLEAN)||!g_variant_get_boolean(paired)){finish(p,"Pairing did not complete");return;}
    g_autoptr(GVariant) trust=bus_call(p->bus,BLUEZ,p->path,PROPS,"Set",g_variant_new("(ssv)",DEVICE,"Trusted",g_variant_new_boolean(TRUE)),NULL,4000,NULL);
    if(!trust){finish(p,last_error());return;}
    g_autoptr(GVariant) connected=property(p->bus,BLUEZ,p->path,DEVICE,"Connected");
    if(connected&&g_variant_is_of_type(connected,G_VARIANT_TYPE_BOOLEAN)&&g_variant_get_boolean(connected)){finish(p,NULL);return;}
    p->connecting=true;p->deadline=now_sec()+25;p->reply_pending=true;
    g_dbus_connection_call(p->bus,BLUEZ,p->path,DEVICE,"Connect",NULL,NULL,G_DBUS_CALL_FLAGS_NONE,20000,p->io,pair_done,p);
}
static gboolean tick(gpointer ptr){
    Pair *p=ptr;double now=now_sec();
    if(is_cancelled()||p->agent_cancelled||now>=p->deadline){cancel_pair(p);return G_SOURCE_CONTINUE;}
    if(p->request){
        g_mutex_lock(&lock);J *response=answer;answer=NULL;g_mutex_unlock(&lock);
        g_autoptr(J) a=response;
        if(now>=p->prompt_deadline)cancel_pair(p);
        else if(a){
            const char *value=str(a,"value");GVariant *reply=NULL;bool accept=boolean(a,"accept");
            if(accept&&EQ(p->kind,"pin")){accept=value&&*value&&strlen(value)<=16;if(accept)reply=g_variant_new("(s)",value);}
            else if(accept&&EQ(p->kind,"pass")){accept=value&&*value&&strlen(value)<=6&&strspn(value,"0123456789")==strlen(value);if(accept)reply=g_variant_new("(u)",(guint32)strtoul(value,NULL,10));}
            if(accept){g_dbus_method_invocation_return_value(p->request,reply);g_clear_object(&p->request);g_clear_pointer(&p->kind,g_free);clear_prompt();}
            else cancel_pair(p);
        }
    }
    return G_SOURCE_CONTINUE;
}
static bool pair_device(GDBusConnection *bus,const char *device,GMainContext *ctx,bool bonded){
    g_autoptr(GVariant) owner=bus_call(bus,"org.freedesktop.DBus","/org/freedesktop/DBus","org.freedesktop.DBus","GetNameOwner",g_variant_new("(s)",BLUEZ),G_VARIANT_TYPE("(s)"),4000,NULL);if(!owner)return false;
    const char *name;g_variant_get(owner,"(&s)",&name);
    g_autoptr(GDBusNodeInfo) node=g_dbus_node_info_new_for_xml(agent_xml,NULL);if(!node)return false;
    g_autoptr(GMainLoop) loop=g_main_loop_new(ctx,FALSE);g_autoptr(GCancellable) io=g_cancellable_new();
    Pair p={.bus=bus,.loop=loop,.path=(char*)device,.owner=(char*)name,.deadline=now_sec()+55,.io=io};
    guint reg=g_dbus_connection_register_object(bus,AGENT_PATH,node->interfaces[0],&agent_vtable,&p,NULL,NULL);
    if(!reg)return fail("Unable to export Bluetooth agent"),false;
    g_autoptr(GVariant) registered=bus_call(bus,BLUEZ,"/org/bluez",MANAGER,"RegisterAgent",g_variant_new("(os)",AGENT_PATH,"KeyboardDisplay"),NULL,5000,NULL);
    bool ok=false;
    if(registered&&!is_cancelled()){
        GSource *timer=g_timeout_source_new(100);g_source_set_callback(timer,tick,&p,NULL);g_source_attach(timer,ctx);
        if(bonded){
            g_autoptr(GVariant) trust=bus_call(bus,BLUEZ,device,PROPS,"Set",g_variant_new("(ssv)",DEVICE,"Trusted",g_variant_new_boolean(TRUE)),NULL,4000,NULL);
            if(!trust){g_source_destroy(timer);g_source_unref(timer);goto cleanup;}
            p.connecting=true;p.deadline=now_sec()+25;
        }
        p.reply_pending=true;g_dbus_connection_call(bus,BLUEZ,device,DEVICE,bonded?"Connect":"Pair",NULL,NULL,G_DBUS_CALL_FLAGS_NONE,bonded?20000:60000,io,pair_done,&p);
        g_main_loop_run(loop);
        g_source_destroy(timer);g_source_unref(timer);reject(&p,"Pairing ended");
        ok=!p.failure;
        if(p.failure){if(!p.connecting&&!p.cancelled_at){g_autoptr(GVariant) cancel=bus_call(bus,BLUEZ,device,DEVICE,"CancelPairing",NULL,NULL,3000,NULL);}fail("%s",p.failure);}
    }
cleanup:;
    g_autofree char *failure=ok?NULL:g_strdup(last_error());
    if(registered){g_autoptr(GVariant) unreg=bus_call(bus,BLUEZ,"/org/bluez",MANAGER,"UnregisterAgent",g_variant_new("(o)",AGENT_PATH),NULL,3000,NULL);}
    g_dbus_connection_unregister_object(bus,reg);if(failure)fail("%s",failure);g_free(p.failure);g_free(p.kind);return ok;
}
typedef struct {GDBusConnection *bus;GMainContext *ctx;char *discovery;} Session;
static void stop_scan(Session *s){
    if(!s->discovery)return;
    g_autoptr(GVariant) r=bus_call(s->bus,BLUEZ,s->discovery,ADAPTER,"StopDiscovery",NULL,NULL,3000,NULL);
    g_clear_pointer(&s->discovery,g_free);
}
static bool start_scan(Session *s,const char *path){
    if(EQ(s->discovery,path))return true;
    stop_scan(s);
    g_autoptr(GVariant) r=bus_call(s->bus,BLUEZ,path,ADAPTER,"StartDiscovery",NULL,NULL,5000,NULL);
    if(!r)return false;
    s->discovery=g_strdup(path);return true;
}
static GVariant *observe(Session *s,const char *path){
    GVariant *data=objects(s->bus);g_autoptr(GVariant) adapter=at_interface(data,path,ADAPTER);
    bool connected=false;g_autoptr(J) unused=device_snapshot(data,path,vbool(adapter,"Powered"),&connected);
    return data;
}
static bool perform(Session *s,Task t){
    g_autoptr(GVariant) data=s->bus?objects(s->bus):NULL;
    g_autofree char *path=controller(data);g_autoptr(GVariant) adapter=at_interface(data,path,ADAPTER);
    if(!adapter)return fail("No Bluetooth controller available"),false;
    if(is_cancelled())return true;
    if(t.kind==BT_RADIO){
        stop_scan(s);
        if(vbool(adapter,"Powered")==t.on)return true;
        g_autoptr(GVariant) r=bus_call(s->bus,BLUEZ,path,PROPS,"Set",g_variant_new("(ssv)",ADAPTER,"Powered",g_variant_new_boolean(t.on)),NULL,10000,NULL);
        if(r&&!t.on){g_mutex_lock(&lock);reset_seen();g_mutex_unlock(&lock);}
        return r!=NULL;
    }
    if(!vbool(adapter,"Powered"))return fail("Turn Bluetooth on first"),false;
    if(t.kind==BT_SCAN){
        if(!start_scan(s,path))return false;
        double until=now_sec()+SCAN_SECONDS;
        while(!is_cancelled()&&now_sec()<until){
            g_autoptr(GVariant) sample=observe(s,path);
            if(!sample)return false;
            for(int i=0;i<5&&!is_cancelled();i++)g_usleep(100000);
        }
        return true;
    }
    g_autofree char *device=device_path(data,path,t.mac);
    if(!device&&(t.kind==BT_PAIR||t.kind==BT_CONNECT)){
        if(!start_scan(s,path))return false;
        double until=now_sec()+REDISCOVER_SECONDS;
        while(!is_cancelled()&&now_sec()<until&&!device){
            g_clear_pointer(&data,g_variant_unref);data=observe(s,path);
            if(!data)return false;
            device=device_path(data,path,t.mac);
            if(!device)g_usleep(250000);
        }
    }
    if(is_cancelled())return true;
    if(!device)return fail("Accessory not found. Put it in pairing mode and scan again."),false;
    g_autoptr(GVariant) props=at_interface(data,device,DEVICE);
    if(t.kind==BT_PAIR||t.kind==BT_CONNECT){
        if(vbool(props,"Paired")&&vbool(props,"Connected"))return true;
        return pair_device(s->bus,device,s->ctx,vbool(props,"Paired"));
    }
    stop_scan(s);
    g_autoptr(GVariant) r=bus_call(s->bus,BLUEZ,t.kind==BT_REMOVE?path:device,t.kind==BT_REMOVE?ADAPTER:DEVICE,t.kind==BT_REMOVE?"RemoveDevice":"Disconnect",t.kind==BT_REMOVE?g_variant_new("(o)",device):NULL,NULL,8000,NULL);
    if(r&&t.kind==BT_REMOVE){g_mutex_lock(&lock);if(seen_devices)g_hash_table_remove(seen_devices,t.mac);g_mutex_unlock(&lock);}
    return r!=NULL;
}
static gpointer worker(gpointer unused){
    (void)unused;
    g_autoptr(GMainContext) ctx=g_main_context_new();g_main_context_push_thread_default(ctx);
    g_autoptr(GDBusConnection) bus=private_bus();Session session={.bus=bus,.ctx=ctx};
    for(;;){
        g_mutex_lock(&lock);Task t=current;g_mutex_unlock(&lock);clear_error();bool ok=perform(&session,t);
        g_autofree char *error=ok?NULL:g_strdup(last_error());
        g_mutex_lock(&lock);bool keep=t.kind==BT_SCAN&&ok&&!shutting_down&&(queued.kind==BT_PAIR||queued.kind==BT_CONNECT);
        g_mutex_unlock(&lock);
        if(!keep)stop_scan(&session);
        g_mutex_lock(&lock);clear_prompt_locked();g_clear_pointer(&operation_error,g_free);
        if(!ok&&!cancelled&&!shutting_down){operation_error=g_strdup(error);g_warning("Bluetooth %s: %s",names[t.kind],operation_error);}
        if(queued.kind&&!shutting_down){current=queued;queued=(Task){0};cancelled=false;g_mutex_unlock(&lock);}
        else{
            g_mutex_unlock(&lock);
            stop_scan(&session);
            if(bus)g_dbus_connection_close_sync(bus,NULL,NULL);
            g_clear_object(&bus);session.bus=NULL;
            g_mutex_lock(&lock);
            if(queued.kind&&!shutting_down){
                current=queued;queued=(Task){0};cancelled=false;g_mutex_unlock(&lock);
                bus=private_bus();session.bus=bus;continue;
            }
            g_main_context_pop_thread_default(ctx);
            current=(Task){0};cancelled=false;g_cond_broadcast(&done);g_mutex_unlock(&lock);return NULL;
        }
    }
}
static bool submit(Task t){
    g_mutex_lock(&lock);bool ok=true;
    if(shutting_down)ok=false;
    else if(current.kind){
        if(t.kind==BT_SCAN&&current.kind==BT_SCAN&&!queued.kind){}
        else if((t.kind==BT_RADIO&&!t.on)||(t.kind==BT_SCAN&&(current.kind==BT_PAIR||current.kind==BT_CONNECT))||(current.kind==BT_SCAN&&(t.kind==BT_PAIR||t.kind==BT_CONNECT||t.kind==BT_RADIO))){queued=t;cancelled=true;}
        else ok=false;
    }else{current=t;cancelled=false;g_clear_pointer(&operation_error,g_free);g_thread_unref(g_thread_new("bluetooth",worker,NULL));}
    g_mutex_unlock(&lock);if(!ok)fail("Bluetooth is busy. Cancel the current operation first.");return ok;
}
J *bluetooth_action(const char *action,J *data){
    if(!action)return bluetooth_status();
    if(EQ(action,"reply")){
        g_mutex_lock(&lock);if(prompt&&!EQ(str(prompt,"kind"),"display")&&integer(data,"id")==integer(prompt,"id")){g_clear_pointer(&answer,json_object_put);answer=copy(data);}g_mutex_unlock(&lock);
        J *o=OBJ();ADD(o,"ok",BOOL(true));return o;
    }
    if(EQ(action,"cancel")){g_mutex_lock(&lock);queued=(Task){0};cancelled=true;g_mutex_unlock(&lock);return bluetooth_status();}
    Task t={0};for(unsigned i=1;i<G_N_ELEMENTS(names);i++)if(EQ(action,names[i]))t.kind=i;
    if(!t.kind)return fail("Unknown Bluetooth operation");
    if(t.kind==BT_RADIO){if(!json_object_is_type(get(data,"on"),json_type_boolean))return fail("Invalid Bluetooth power");t.on=boolean(data,"on");}
    else if(t.kind!=BT_SCAN){const char *mac=required(data,"mac");if(!mac||!g_regex_match_simple("^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$",mac,0,0))return fail("Invalid Bluetooth address");g_strlcpy(t.mac,mac,sizeof t.mac);}
    return submit(t)?bluetooth_status():NULL;
}
void bluetooth_shutdown(void){g_mutex_lock(&lock);shutting_down=true;cancelled=true;queued=(Task){0};while(current.kind)g_cond_wait(&done,&lock);clear_prompt_locked();g_clear_pointer(&operation_error,g_free);reset_seen();g_mutex_unlock(&lock);}
