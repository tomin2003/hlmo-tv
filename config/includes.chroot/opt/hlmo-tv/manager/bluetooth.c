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
/* Match the proven main-branch workflow: bluetoothctl owns discovery;
 * only pairing uses a private D-Bus agent and a background worker. */
static GMutex lock, operations;
static GCond done;
static bool pairing_busy,cancelled,shutting_down;
static char *operation_error,*operation_message;
static J *prompt,*answer;
static int64_t prompt_id;
static bool is_cancelled(void){g_mutex_lock(&lock);bool v=cancelled||shutting_down;g_mutex_unlock(&lock);return v;}
static void clear_prompt_locked(void){g_clear_pointer(&prompt,json_object_put);g_clear_pointer(&answer,json_object_put);}
static void clear_prompt(void){g_mutex_lock(&lock);clear_prompt_locked();g_mutex_unlock(&lock);}
static void offer(const char *kind,const char *message){
    g_mutex_lock(&lock);if(prompt&&EQ(str(prompt,"kind"),kind)&&EQ(str(prompt,"message"),message)){g_mutex_unlock(&lock);return;}clear_prompt_locked();prompt=OBJ();ADD(prompt,"id",INT(++prompt_id));ADD(prompt,"kind",STR(kind));ADD(prompt,"message",STR(message));g_mutex_unlock(&lock);
}
J *pairing_status(void){
    g_mutex_lock(&lock);J *o=OBJ();ADD(o,"busy",BOOL(pairing_busy));ADD(o,"operation",STR(pairing_busy?"pair":""));
    ADD(o,"prompt",copy(prompt));ADD(o,"error",STR(operation_error));ADD(o,"message",STR(operation_message));g_mutex_unlock(&lock);return o;
}
static GDBusConnection *private_bus(void){
    g_autoptr(GError) e=NULL;g_autofree char *address=g_dbus_address_get_for_bus_sync(G_BUS_TYPE_SYSTEM,NULL,&e);
    if(!address)return fail("Bluetooth system bus unavailable"),NULL;
    GDBusConnection *b=g_dbus_connection_new_for_address_sync(address,G_DBUS_CONNECTION_FLAGS_AUTHENTICATION_CLIENT|G_DBUS_CONNECTION_FLAGS_MESSAGE_BUS_CONNECTION,NULL,NULL,&e);
    if(!b)fail("Bluetooth system bus unavailable");
    return b;
}
static bool valid_mac(const char *mac){
    if(!mac||strlen(mac)!=17)return false;
    for(size_t i=0;i<17;i++)if(i%3==2?mac[i]!=':':!g_ascii_isxdigit(mac[i]))return false;
    return true;
}
static bool flag(const char *output,const char *name,bool *value){
    if(!output)return false;
    g_auto(GStrv) lines=g_strsplit(output,"\n",-1);
    g_autofree char *prefix=g_strdup_printf("%s:",name);
    for(char **line=lines;*line;line++){
        char *s=g_strstrip(*line);
        if(g_str_has_prefix(s,prefix)){
            s=g_strstrip(s+strlen(prefix));
            if(EQ(s,"yes")||EQ(s,"no")){*value=EQ(s,"yes");return true;}
        }
    }
    return false;
}
static char *device_path(GDBusConnection *bus,const char *owner,const char *mac){
    g_autoptr(GVariant) r=bus_call(bus,owner,"/",OM,"GetManagedObjects",NULL,G_VARIANT_TYPE("(a{oa{sa{sv}}})"),4000,NULL);
    if(!r)return NULL;
    g_autoptr(GVariant) data=g_variant_get_child_value(r,0);
    GVariantIter it;const char *path;GVariant *interfaces;g_variant_iter_init(&it,data);
    while(g_variant_iter_next(&it,"{&o@a{sa{sv}}}",&path,&interfaces)){
        g_autoptr(GVariant) entry=interfaces,p=g_variant_lookup_value(interfaces,DEVICE,G_VARIANT_TYPE_VARDICT);
        const char *address=vstr(p,"Address");
        if(address&&g_ascii_strcasecmp(address,mac)==0)return g_strdup(path);
    }
    fail("Accessory not found. Put it in pairing mode and scan again.");return NULL;
}
/* A link alone is not an input device. Match the kernel's Bluetooth event
 * interface by its unique address, never by its human-readable name. */
bool bluetooth_hid_ready(const char *root,const char *mac){
    if(!valid_mac(mac))return false;
    g_autoptr(GDir) dir=g_dir_open(root,0,NULL);
    const char *entry;
    while(dir&&(entry=g_dir_read_name(dir))){
        if(!g_str_has_prefix(entry,"event")||!entry[5]||strspn(entry+5,"0123456789")!=strlen(entry+5))continue;
        g_autofree char *uniq=g_build_filename(root,entry,"device","uniq",NULL),*bus=g_build_filename(root,entry,"device","id","bustype",NULL);
        g_autofree char *address=NULL,*type=NULL;
        if(g_file_get_contents(uniq,&address,NULL,NULL)&&g_file_get_contents(bus,&type,NULL,NULL)&&
            EQ(g_strstrip(type),"0005")&&g_ascii_strcasecmp(g_strstrip(address),mac)==0)return true;
    }
    return false;
}
static bool hid_uuid(const char *uuid){
    return uuid&&(g_ascii_strcasecmp(uuid,"00001812-0000-1000-8000-00805f9b34fb")==0||
                  g_ascii_strcasecmp(uuid,"00001124-0000-1000-8000-00805f9b34fb")==0);
}
static bool hid_properties(GVariant *props){
    g_autoptr(GVariant) ids=g_variant_lookup_value(props,"UUIDs",G_VARIANT_TYPE_STRING_ARRAY);
    if(!ids)return false;
    GVariantIter it;const char *id;g_variant_iter_init(&it,ids);
    while(g_variant_iter_next(&it,"&s",&id))if(hid_uuid(id))return true;
    return false;
}
static J *snapshot(bool full){
    J *o=OBJ(),*devices=ARR();bool powered=false,discovering=false,connected=false;
    const char *error="";
    g_autofree char *show=RUN(10,"bluetoothctl","show");
    bool available=show&&strstr(show,"Controller ");
    if(!show)error="Bluetooth status unavailable. Try refreshing.";
    if(available){flag(show,"Powered",&powered);flag(show,"Discovering",&discovering);}
    if(powered){
        g_autofree char *list=full?RUN(10,"bluetoothctl","devices"):RUN(4,"bluetoothctl","devices","Connected");
        if(!list)error="Could not list Bluetooth devices. Try refreshing.";
        else{
            g_auto(GStrv) lines=g_strsplit(list,"\n",-1);
            double deadline=now_sec()+20;
            for(char **line=lines;*line;line++){
                if(!g_str_has_prefix(*line,"Device ")||strlen(*line)<25||(*line)[24]!=' ')continue;
                char mac[18];memcpy(mac,*line+7,17);mac[17]=0;if(!valid_mac(mac))continue;
                if(!full){connected=true;break;}
                if(now_sec()>=deadline){error="Bluetooth device list incomplete. Try refreshing.";break;}
                g_autofree char *info=RUN(4,"bluetoothctl","info",mac);
                bool paired=false,linked=false,bonded=false,resolved=false;
                if(!info||!flag(info,"Paired",&paired)||!flag(info,"Connected",&linked))continue;
                bool known_bond=flag(info,"Bonded",&bonded);flag(info,"ServicesResolved",&resolved);
                bool hid=strstr(info,"00001812-0000-1000-8000-00805f9b34fb")||strstr(info,"00001124-0000-1000-8000-00805f9b34fb");
                J *d=OBJ();ADD(d,"bonded",known_bond?BOOL(bonded):NULL);ADD(d,"hid",BOOL(hid));ADD(d,"services_resolved",BOOL(resolved));ADD(d,"input_ready",BOOL(hid&&linked&&bluetooth_hid_ready("/sys/class/input",mac)));ADD(d,"mac",STR(mac));ADD(d,"name",STR(*line+25));ADD(d,"paired",BOOL(paired));ADD(d,"connected",BOOL(linked));APP(devices,d);connected|=linked;
            }
        }
    }
    ADD(o,"available",BOOL(available));ADD(o,"powered",BOOL(powered));ADD(o,"discovering",BOOL(discovering));
    ADD(o,"connected",BOOL(connected));ADD(o,"devices",devices);ADD(o,"error",STR(error));
    g_autoptr(J) state=pairing_status();ADD(o,"busy",copy(get(state,"busy")));ADD(o,"operation",copy(get(state,"operation")));ADD(o,"operation_error",copy(get(state,"error")));return o;
}
J *bluetooth_status(void){return snapshot(true);}
J *bluetooth_indicators(void){return snapshot(false);}

typedef struct {
    GDBusConnection *bus;GMainLoop *loop;char *path,*owner;GDBusMethodInvocation *request;
    char *kind,*failure,*message;double deadline,prompt_deadline,cancelled_at;
    bool finished,reply_pending,cancel_pending,agent_cancelled;
    GCancellable *io;
} Pair;
static void reject(Pair *p,const char *why){
    if(p->request){g_dbus_method_invocation_return_dbus_error(p->request,BLUEZ ".Error.Rejected",why);g_clear_object(&p->request);}
    g_clear_pointer(&p->kind,g_free);clear_prompt();
}
static void ask(Pair *p,GDBusMethodInvocation *inv,const char *kind,const char *message,const char *type){
    reject(p,"Superseded pairing prompt");
    if(is_cancelled()){g_dbus_method_invocation_return_dbus_error(inv,BLUEZ ".Error.Rejected","Pairing cancelled");return;}
    offer(kind,message);p->request=g_object_ref(inv);p->kind=g_strdup(type);p->prompt_deadline=now_sec()+60;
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
    p->cancel_pending=false;g_cancellable_cancel(p->io);if(p->finished)maybe_finish(p);else finish(p,"Bluetooth operation cancelled or timed out");
}
static void cancel_pair(Pair *p){
    if(p->cancelled_at)return;
    p->cancelled_at=now_sec();reject(p,"Pairing cancelled");
    p->cancel_pending=true;g_dbus_connection_call(p->bus,p->owner,p->path,DEVICE,"CancelPairing",NULL,NULL,G_DBUS_CALL_FLAGS_NONE,4000,NULL,cancel_done,p);
}
static void pair_done(GObject *source,GAsyncResult *r,gpointer ptr){
    Pair *p=ptr;g_autoptr(GError) e=NULL;g_autoptr(GVariant) v=g_dbus_connection_call_finish(G_DBUS_CONNECTION(source),r,&e);p->reply_pending=false;
    if(p->finished){maybe_finish(p);return;}
    if(p->cancelled_at){finish(p,"Bluetooth operation cancelled or timed out");return;}
    if(is_cancelled()||p->agent_cancelled){cancel_pair(p);return;}
    if(!v){if(g_error_matches(e,G_IO_ERROR,G_IO_ERROR_TIMED_OUT))cancel_pair(p);else finish(p,e?e->message:"Bluetooth operation failed");return;}
    reject(p,"Pairing complete");
    g_autoptr(GVariant) reply=bus_call(p->bus,p->owner,p->path,PROPS,"GetAll",g_variant_new("(s)",DEVICE),G_VARIANT_TYPE("(a{sv})"),4000,NULL);
    if(!reply){finish(p,last_error());return;}
    g_autoptr(GVariant) props=g_variant_get_child_value(reply,0);
    if(!vbool(props,"Paired")){finish(p,"BlueZ did not confirm pairing");return;}
    gboolean bonded=FALSE;
    if(g_variant_lookup(props,"Bonded","b",&bonded)&&!bonded){finish(p,"Pairing completed without a saved bond. Forget the device and pair it again.");return;}
    g_autoptr(GVariant) trust=bus_call(p->bus,p->owner,p->path,PROPS,"Set",g_variant_new("(ssv)",DEVICE,"Trusted",g_variant_new_boolean(TRUE)),NULL,4000,NULL);
    if(!trust){finish(p,last_error());return;}
    if(hid_properties(props)){
        const char *mac=vstr(props,"Address");
        if(!vbool(props,"Connected"))p->message=g_strdup("Remote bonded, but disconnected. Wake it and select Connect.");
        else if(!vbool(props,"ServicesResolved"))p->message=g_strdup("Remote bonded, but HID services are not resolved. Reconnect or forget and pair again.");
        else if(!bluetooth_hid_ready("/sys/class/input",mac))p->message=g_strdup("Remote bonded, but Linux has not registered its input device yet. Wake it and refresh Bluetooth.");
        else p->message=g_strdup("Remote bonded and input device detected.");
    }else p->message=g_strdup(vbool(props,"Connected")?"Pairing complete; connected.":"Pairing complete; not connected. Select Connect when ready.");
    finish(p,NULL);
}
static gboolean tick(gpointer ptr){
    Pair *p=ptr;double now=now_sec();
    if(p->finished)return G_SOURCE_CONTINUE;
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
static void owner_changed(GDBusConnection *bus,const char *sender,const char *path,const char *iface,const char *signal,GVariant *args,gpointer ptr){
    (void)bus;(void)sender;(void)path;(void)iface;(void)signal;
    Pair *p=ptr;const char *name,*old,*next;g_variant_get(args,"(&s&s&s)",&name,&old,&next);
    if(EQ(name,BLUEZ)&&EQ(old,p->owner)&&!EQ(old,next)){
        reject(p,"Bluetooth restarted");g_cancellable_cancel(p->io);finish(p,"Bluetooth restarted. Select Pair again.");
    }
}
static bool pair_device(GDBusConnection *bus,const char *mac,GMainContext *ctx,char **message){
    g_autoptr(GVariant) owner=bus_call(bus,"org.freedesktop.DBus","/org/freedesktop/DBus","org.freedesktop.DBus","GetNameOwner",g_variant_new("(s)",BLUEZ),G_VARIANT_TYPE("(s)"),4000,NULL);if(!owner)return false;
    const char *name;g_variant_get(owner,"(&s)",&name);
    g_autoptr(GDBusNodeInfo) node=g_dbus_node_info_new_for_xml(agent_xml,NULL);if(!node)return false;
    g_autoptr(GMainLoop) loop=g_main_loop_new(ctx,FALSE);g_autoptr(GCancellable) io=g_cancellable_new();
    Pair p={.bus=bus,.loop=loop,.owner=(char*)name,.io=io};
    guint reg=g_dbus_connection_register_object(bus,AGENT_PATH,node->interfaces[0],&agent_vtable,&p,NULL,NULL);
    if(!reg)return fail("Unable to export Bluetooth agent"),false;
    guint watch=g_dbus_connection_signal_subscribe(bus,"org.freedesktop.DBus","org.freedesktop.DBus","NameOwnerChanged","/org/freedesktop/DBus",BLUEZ,G_DBUS_SIGNAL_FLAGS_NONE,owner_changed,&p,NULL);
    g_autoptr(GVariant) registered=bus_call(bus,name,"/org/bluez",MANAGER,"RegisterAgent",g_variant_new("(os)",AGENT_PATH,"KeyboardDisplay"),NULL,5000,NULL);
    g_autoptr(GVariant) selected=registered?bus_call(bus,name,"/org/bluez",MANAGER,"RequestDefaultAgent",g_variant_new("(o)",AGENT_PATH),NULL,5000,NULL):NULL;
    g_autofree char *device=selected?device_path(bus,name,mac):NULL;
    bool ok=false;
    if(device&&!is_cancelled()){
        p.path=device;p.deadline=now_sec()+95;
        GSource *timer=g_timeout_source_new(100);g_source_set_callback(timer,tick,&p,NULL);g_source_attach(timer,ctx);
        p.reply_pending=true;g_dbus_connection_call(bus,name,device,DEVICE,"Pair",NULL,NULL,G_DBUS_CALL_FLAGS_NONE,90000,io,pair_done,&p);
        g_main_loop_run(loop);
        g_source_destroy(timer);g_source_unref(timer);reject(&p,"Pairing ended");
        ok=!p.failure;
        if(p.failure)fail("%s",p.failure);
    }
    g_autofree char *failure=ok?NULL:g_strdup(last_error());
    g_dbus_connection_signal_unsubscribe(bus,watch);
    if(registered){g_autoptr(GVariant) unreg=bus_call(bus,name,"/org/bluez",MANAGER,"UnregisterAgent",g_variant_new("(o)",AGENT_PATH),NULL,3000,NULL);}
    g_dbus_connection_unregister_object(bus,reg);if(failure)fail("%s",failure);g_free(p.failure);g_free(p.kind);*message=p.message;return ok;
}
static gpointer worker(gpointer data){
    g_autofree char *mac=data;
    g_autoptr(GMainContext) ctx=g_main_context_new();g_main_context_push_thread_default(ctx);
    clear_error();g_autoptr(GDBusConnection) bus=private_bus();
    g_autofree char *message=NULL;bool ok=bus&&pair_device(bus,mac,ctx,&message);
    g_autofree char *error=ok?NULL:g_strdup(last_error());
    if(bus)g_dbus_connection_close_sync(bus,NULL,NULL);
    g_clear_object(&bus);g_main_context_pop_thread_default(ctx);
    g_mutex_lock(&lock);clear_prompt_locked();g_clear_pointer(&operation_error,g_free);
    g_clear_pointer(&operation_message,g_free);if(ok)operation_message=g_steal_pointer(&message);
    if(!ok&&!shutting_down){operation_error=g_strdup(cancelled?"Pairing cancelled":error);if(!cancelled)g_warning("Bluetooth pair: %s",error);}
    pairing_busy=false;cancelled=false;g_cond_broadcast(&done);g_mutex_unlock(&lock);return NULL;
}
static J *mutate(const char *action,J *data){
    g_mutex_lock(&lock);bool busy=pairing_busy||shutting_down;g_mutex_unlock(&lock);
    if(busy)return fail("Pairing in progress. Wait for it to finish or cancel pairing.");
    if(EQ(action,"radio")||EQ(action,"scan")){
        g_autofree char *show=RUN(10,"bluetoothctl","show");bool powered=false,discovering=false;
        if(!show)return NULL;
        if(!strstr(show,"Controller "))return fail("No Bluetooth controller available");
        if(!flag(show,"Powered",&powered))return fail("Bluetooth controller did not report Powered");
        if(EQ(action,"radio")){
            if(!json_object_is_type(get(data,"on"),json_type_boolean))return fail("Invalid Bluetooth power");
            bool on=boolean(data,"on");if(on!=powered&&!CMD(10,"bluetoothctl","power",on?"on":"off"))return NULL;
        }else{
            if(!powered)return fail("Turn Bluetooth on before scanning");
            if(!flag(show,"Discovering",&discovering))return fail("Bluetooth controller did not report Discovering");
            if(!discovering&&!CMD(15,"bluetoothctl","--timeout","10","scan","on"))return NULL;
        }
    }else{
        const char *mac=required(data,"mac");if(!valid_mac(mac))return fail("Invalid Bluetooth address");
        if(EQ(action,"pair")){
            /* Start Pair immediately on the selected address, while its advertising
             * window is still active. The busy screen needs no device snapshot. */
            J *result=OBJ();ADD(result,"devices",ARR());
            g_mutex_lock(&lock);
            if(shutting_down){g_mutex_unlock(&lock);json_object_put(result);return fail("Bluetooth is shutting down");}
            pairing_busy=true;cancelled=false;g_clear_pointer(&operation_error,g_free);g_clear_pointer(&operation_message,g_free);
            ADD(result,"busy",BOOL(true));ADD(result,"operation",STR("pair"));ADD(result,"operation_error",STR(""));
            g_thread_unref(g_thread_new("bluetooth-pair",worker,g_strdup(mac)));g_mutex_unlock(&lock);return result;
        }
        if(!EQ(action,"connect")&&!EQ(action,"disconnect")&&!EQ(action,"remove"))return fail("Unknown Bluetooth operation");
        if(!CMD(30,"bluetoothctl",action,mac))return NULL;
    }
    g_mutex_lock(&lock);g_clear_pointer(&operation_error,g_free);g_mutex_unlock(&lock);
    return bluetooth_status();
}
J *bluetooth_action(const char *action,J *data){
    if(!action)return bluetooth_status();
    if(EQ(action,"reply")){
        g_mutex_lock(&lock);if(prompt&&!EQ(str(prompt,"kind"),"display")&&integer(data,"id")==integer(prompt,"id")){g_clear_pointer(&answer,json_object_put);answer=copy(data);}g_mutex_unlock(&lock);
        J *o=OBJ();ADD(o,"ok",BOOL(true));return o;
    }
    if(EQ(action,"cancel")){
        g_mutex_lock(&lock);if(pairing_busy)cancelled=true;g_mutex_unlock(&lock);
        J *o=OBJ();ADD(o,"ok",BOOL(true));return o;
    }
    if(!g_mutex_trylock(&operations))return fail("Bluetooth is busy. Wait for the current operation.");
    J *result=mutate(action,data);g_mutex_unlock(&operations);return result;
}
void bluetooth_shutdown(void){g_mutex_lock(&operations);g_mutex_lock(&lock);shutting_down=true;cancelled=true;while(pairing_busy)g_cond_wait(&done,&lock);clear_prompt_locked();g_clear_pointer(&operation_error,g_free);g_clear_pointer(&operation_message,g_free);g_mutex_unlock(&lock);g_mutex_unlock(&operations);}
