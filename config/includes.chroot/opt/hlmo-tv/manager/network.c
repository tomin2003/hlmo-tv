/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "manager.h"
static GMutex network_lock;
#define NM "org.freedesktop.NetworkManager"
#define NM_PATH "/org/freedesktop/NetworkManager"
#define NM_SETTINGS NM_PATH "/Settings"
#define SETTINGS NM ".Settings"
#define CONN SETTINGS ".Connection"
#define ACTIVE NM ".Connection.Active"
#define DEV NM ".Device"
#define WIRELESS DEV ".Wireless"
#define AP NM ".AccessPoint"

static J *rows(const char *fields,const char *const *tail,const char *const *keys,size_t n){
    const char *args[16]={"nmcli","-t","-e","yes","-f",fields};size_t argc=6;
    for(size_t i=0;tail[i]&&argc<15;i++)args[argc++]=tail[i];
    args[argc]=NULL;
    g_autofree char *data=command(8,args,NULL);if(!data)return NULL;
    J *a=ARR();g_auto(GStrv) ls=g_strsplit(data,"\n",-1);
    for(char **p=ls;*p;++p){if(!**p)continue;size_t len=hlmo_split_fields(*p);if(len!=n)continue;J *o=OBJ();char *s=*p;
        for(size_t i=0;i<n;i++){g_autofree char *valid=g_utf8_make_valid(s,-1);ADD(o,keys[i],STR(valid));s+=strlen(s)+1;}
        APP(a,o);
    }return a;
}
static J *aps(void){return rows("IN-USE,SSID,BSSID,SIGNAL,SECURITY",(const char*const[]){"device","wifi","list","--rescan","no",NULL},(const char*const[]){"active","ssid","bssid","signal","security"},5);}
static J *devices(void){return rows("DEVICE,TYPE,STATE,CONNECTION",(const char*const[]){"device","status",NULL},(const char*const[]){"device","type","state","connection"},4);}
static J *unique_networks(J *raw){
    J *out=ARR();if(!raw)return out;size_t n=LEN(raw);
    g_autofree hlmo_network *data=g_new0(hlmo_network,n);
    g_autofree size_t *indices=g_new0(size_t,n);g_autoptr(GPtrArray) folds=g_ptr_array_new_with_free_func(g_free);
    for(size_t i=0;i<n;i++){J *o=AT(raw,i);const char *name=str(o,"ssid"),*signal=str(o,"signal");char *fold=g_utf8_casefold(name?name:"",-1);g_ptr_array_add(folds,fold);data[i]=(hlmo_network){name,fold,EQ(str(o,"active"),"*"),signal?CLAMP(g_ascii_strtoll(signal,NULL,10),0,100):0};}
    size_t count=hlmo_unique_networks(data,n,indices);
    if(count<=n)for(size_t i=0;i<count;i++){J *o=AT(raw,indices[i]);if(str(o,"ssid")&&*str(o,"ssid"))APP(out,copy(o));}
    return out;
}
static J *network_status(void){
    g_autoptr(J) ds=devices();g_autofree char *radio=RUN(3,"nmcli","radio","wifi");if(!ds||!radio)return NULL;
    bool enabled=EQ(radio,"enabled"),have=false;EACH(ds,i)if(EQ(str(AT(ds,i),"type"),"wifi"))have=true;
    g_autoptr(J) raw=enabled&&have?aps():ARR();
    g_autoptr(J) all=rows("NAME,UUID,TYPE",(const char*const[]){"connection","show",NULL},(const char*const[]){"name","uuid","type"},3);
    if(!raw||!all)return NULL;
    J *saved=ARR();
    EACH(all,i){J *o=AT(all,i);if(EQ(str(o,"type"),"wifi")||EQ(str(o,"type"),"802-11-wireless"))APP(saved,copy(o));}
    J *o=OBJ();ADD(o,"devices",g_steal_pointer(&ds));ADD(o,"wifi",BOOL(enabled));ADD(o,"networks",unique_networks(raw));ADD(o,"saved",saved);return o;
}
J *network_indicators(void){
    g_autoptr(J) ds=devices();bool available=false,wifi=false,ethernet=false;int signal=-1;
    EACH(ds,i){J *o=AT(ds,i);const char *type=str(o,"type"),*state=str(o,"state");
        bool connected=EQ(state,"connected")||EQ(state,"connected (externally)");
        if(EQ(type,"wifi")){available=true;wifi|=connected;}if(EQ(type,"ethernet"))ethernet|=connected;
    }
    g_autofree char *radio=available?RUN(3,"nmcli","radio","wifi"):NULL;
    if(wifi){
        g_autoptr(J) a=rows("IN-USE,SIGNAL",(const char*const[]){"device","wifi","list","--rescan","no",NULL},(const char*const[]){"active","signal"},2);
        EACH(a,i){J *o=AT(a,i);const char *s=str(o,"signal");if(EQ(str(o,"active"),"*")&&s&&*s&&strspn(s,"0123456789")==strlen(s))signal=MAX(signal,(int)CLAMP(g_ascii_strtoll(s,NULL,10),0,100));}
    }
    J *o=OBJ();ADD(o,"wifi",BOOL(wifi));ADD(o,"wifi_available",BOOL(available));ADD(o,"wifi_enabled",BOOL(EQ(radio,"enabled")));ADD(o,"wifi_signal",signal<0?NULL:INT(signal));ADD(o,"ethernet",BOOL(ethernet));return o;
}
static GVariant *nmcall(GDBusConnection *bus,const char *path,const char *iface,const char *method,GVariant *args,const char *type){
    return bus_call(bus,NM,path,iface,method,args,type?G_VARIANT_TYPE(type):NULL,10000,NULL);
}
static GVariant *setting(GVariant *profile,const char *name){return g_variant_lookup_value(profile,name,G_VARIANT_TYPE("a{sv}"));}
static GVariant *replace_section(GVariant *profile,const char *name,GVariant *section){
    GVariantBuilder b;g_variant_builder_init(&b,G_VARIANT_TYPE("a{sa{sv}}"));
    GVariantIter it;const char *key;GVariant *value;g_variant_iter_init(&it,profile);
    while(g_variant_iter_next(&it,"{&s@a{sv}}",&key,&value)){if(!EQ(key,name))g_variant_builder_add(&b,"{s@a{sv}}",key,value);else g_variant_unref(value);}
    g_variant_builder_add(&b,"{s@a{sv}}",name,section);return g_variant_ref_sink(g_variant_builder_end(&b));
}
static GVariant *profile_new(const char *ssid,GVariant *bytes,const char *auth,const char *password,bool hidden){
    GVariantBuilder p,conn,wifi,sec;g_variant_builder_init(&p,G_VARIANT_TYPE("a{sa{sv}}"));g_variant_builder_init(&conn,G_VARIANT_TYPE_VARDICT);g_variant_builder_init(&wifi,G_VARIANT_TYPE_VARDICT);
    g_autofree char *uuid=g_uuid_string_random();g_variant_builder_add(&conn,"{sv}","id",g_variant_new_string(ssid));g_variant_builder_add(&conn,"{sv}","type",g_variant_new_string("802-11-wireless"));
    g_variant_builder_add(&conn,"{sv}","uuid",g_variant_new_string(uuid));g_variant_builder_add(&conn,"{sv}","autoconnect",g_variant_new_boolean(TRUE));
    g_variant_builder_add(&p,"{s@a{sv}}","connection",g_variant_builder_end(&conn));
    g_variant_builder_add(&wifi,"{sv}","ssid",bytes);g_variant_builder_add(&wifi,"{sv}","mode",g_variant_new_string("infrastructure"));g_variant_builder_add(&wifi,"{sv}","hidden",g_variant_new_boolean(hidden));
    g_variant_builder_add(&p,"{s@a{sv}}","802-11-wireless",g_variant_builder_end(&wifi));
    if(*auth){g_variant_builder_init(&sec,G_VARIANT_TYPE_VARDICT);g_variant_builder_add(&sec,"{sv}","key-mgmt",g_variant_new_string(auth));g_variant_builder_add(&sec,"{sv}","psk",g_variant_new_string(password));g_variant_builder_add(&p,"{s@a{sv}}","802-11-wireless-security",g_variant_builder_end(&sec));}
    return g_variant_ref_sink(g_variant_builder_end(&p));
}
static bool wifi_connect(const char *ssid,const char *password,const char *security,const char *iface,const char *bssid,bool hidden){
    const char *auth=strstr(security,"WPA3")&&!strstr(security,"WPA2")?"sae":strstr(security,"WPA")?"wpa-psk":"";
    if((!*auth&&strspn(security,"- ")!=strlen(security))||strstr(security,"802.1X"))return fail("Unsupported network authentication"),false;
    g_autoptr(GDBusConnection) bus=system_bus();if(!bus)return false;
    g_autoptr(GVariant) result=nmcall(bus,NM_PATH,NM,"GetDeviceByIpIface",g_variant_new("(s)",iface),"(o)");if(!result)return false;
    const char *dev;g_variant_get(result,"(&o)",&dev);g_autofree char *access=g_strdup("/");
    g_autoptr(GVariant) bytes=g_variant_ref_sink(g_variant_new_fixed_array(G_VARIANT_TYPE_BYTE,ssid,strlen(ssid),1));
    if(bssid){
        g_autoptr(GVariant) list=nmcall(bus,dev,WIRELESS,"GetAccessPoints",NULL,"(ao)");if(!list)return false;
        g_autoptr(GVariant) a=g_variant_get_child_value(list,0);GVariantIter it;const char *path;g_variant_iter_init(&it,a);
        bool match=false;while(g_variant_iter_next(&it,"&o",&path)){
            g_autoptr(GVariant) hw=property(bus,NM,path,AP,"HwAddress");
            if(hw&&!g_ascii_strcasecmp(g_variant_get_string(hw,NULL),bssid)){
                g_autoptr(GVariant) actual=property(bus,NM,path,AP,"Ssid");if(!actual||!g_variant_is_of_type(actual,G_VARIANT_TYPE("ay")))return fail("Network disappeared. Scan again."),false;
                g_clear_pointer(&bytes,g_variant_unref);bytes=g_steal_pointer(&actual);g_free(access);access=g_strdup(path);match=true;break;
            }
        }if(!match)return fail("Network disappeared. Scan again."),false;
    }
    g_autoptr(GVariant) compatible=property(bus,NM,dev,DEV,"AvailableConnections"), list=nmcall(bus,NM_SETTINGS,SETTINGS,"ListConnections",NULL,"(ao)");
    if(!compatible||!list)return false;
    g_autoptr(GVariant) all=g_variant_get_child_value(list,0), selected=NULL;
    g_autofree char *selected_path=NULL;GVariantIter it;const char *path;g_variant_iter_init(&it,all);
    while(g_variant_iter_next(&it,"&o",&path)){
        GVariantIter ci;const char *cp;bool available=false;g_variant_iter_init(&ci,compatible);while(g_variant_iter_next(&ci,"&o",&cp))if(EQ(cp,path))available=true;
        if(!available)continue;
        g_autoptr(GVariant) entry=nmcall(bus,path,CONN,"GetSettings",NULL,"(a{sa{sv}})");if(!entry)continue;
        g_autoptr(GVariant) profile=g_variant_get_child_value(entry,0),w=setting(profile,"802-11-wireless"),sec=setting(profile,"802-11-wireless-security");if(!w)continue;
        g_autoptr(GVariant) ssid_val=g_variant_lookup_value(w,"ssid",G_VARIANT_TYPE("ay"));
        const char *key=vstr(sec,"key-mgmt");
        if(ssid_val&&g_variant_equal(bytes,ssid_val)&&EQ(key?key:"",auth)){
            if(selected)return fail("Several saved profiles match. Select one by UUID."),false;
            selected=g_steal_pointer(&profile);selected_path=g_strdup(path);
        }
    }
    g_autoptr(GVariant) prior=NULL,active=NULL;g_autofree char *created=NULL,*active_path=NULL;
    if(selected){
        if(*password&&*auth){
            g_autoptr(GVariant) sec=setting(selected,"802-11-wireless-security");
            g_autoptr(GVariant) secrets=nmcall(bus,selected_path,CONN,"GetSecrets",g_variant_new("(s)","802-11-wireless-security"),"(a{sa{sv}})");
            if(!secrets)return false;
            g_autoptr(GVariant) secretmap=g_variant_get_child_value(secrets,0),old=setting(secretmap,"802-11-wireless-security");
            GVariantDict dict;g_variant_dict_init(&dict,sec);
            if(old){GVariantIter si;const char *k;GVariant *v;g_variant_iter_init(&si,old);while(g_variant_iter_next(&si,"{&sv}",&k,&v)){g_variant_dict_insert_value(&dict,k,v);g_variant_unref(v);}}
            prior=replace_section(selected,"802-11-wireless-security",g_variant_dict_end(&dict));
            g_variant_dict_init(&dict,sec);g_variant_dict_insert(&dict,"psk","s",password);
            g_autoptr(GVariant) new_profile=replace_section(selected,"802-11-wireless-security",g_variant_dict_end(&dict));
            g_autoptr(GVariant) updated=nmcall(bus,selected_path,CONN,"Update",g_variant_new("(@a{sa{sv}})",g_variant_ref(new_profile)),"()");
            if(!updated)return false;
        }
        active=nmcall(bus,NM_PATH,NM,"ActivateConnection",g_variant_new("(ooo)",selected_path,dev,access),"(o)");
        if(active){const char *a;g_variant_get(active,"(&o)",&a);active_path=g_strdup(a);}
    }else{
        g_autoptr(GVariant) p=profile_new(ssid,bytes,auth,password,hidden);
        active=nmcall(bus,NM_PATH,NM,"AddAndActivateConnection",g_variant_new("(@a{sa{sv}}oo)",g_variant_ref(p),dev,access),"(oo)");
        if(active){const char *c,*a;g_variant_get(active,"(&o&o)",&c,&a);created=g_strdup(c);active_path=g_strdup(a);}
    }
    for(int i=0;active_path&&i<70&&!stopping;i++){
        g_autoptr(GVariant) state=property(bus,NM,active_path,ACTIVE,"State");if(!state)break;guint32 s=g_variant_get_uint32(state);if(s==2)return true;if(s>=3)break;g_usleep(500000);
    }
    if(prior){g_autoptr(GVariant) r=nmcall(bus,selected_path,CONN,"Update",g_variant_new("(@a{sa{sv}})",g_variant_ref(prior)),"()");}
    else if(created){g_autoptr(GVariant) r=nmcall(bus,created,CONN,"Delete",NULL,"()");}
    return fail("Wi-Fi activation failed. Check signal, security and password."),false;
}
static J *match(J *a,const char *key,const char *value){EACH(a,i)if(EQ(str(AT(a,i),key),value))return AT(a,i);return NULL;}
J *network_action(const char *action,J *data){
    if(!action)return network_status();
    bool ok=false;g_mutex_lock(&network_lock);
    if(EQ(action,"radio")&&json_object_is_type(get(data,"on"),json_type_boolean))ok=CMD(8,"nmcli","radio","wifi",boolean(data,"on")?"on":"off");
    else if(EQ(action,"scan")){ok=CMD(8,"nmcli","device","wifi","rescan");if(ok)g_usleep(2000000);}
    else if(EQ(action,"connect")||EQ(action,"hidden")){
        g_autoptr(J) status=network_status();const char *iface=NULL;J *ds=get(status,"devices");EACH(ds,i)if(EQ(str(AT(ds,i),"type"),"wifi")){iface=str(AT(ds,i),"device");break;}
        const char *pw=str(data,"password");if(!get(data,"password"))pw="";
        if(!iface)fail("No wireless interface");
        else if(!pw||strlen(pw)>128||strlen(pw)!=(size_t)(get(data,"password")?json_object_get_string_len(get(data,"password")):0))fail("Invalid Wi-Fi password");
        else if(EQ(action,"connect")){
            const char *bssid=required(data,"bssid");J *a=bssid?match(get(status,"networks"),"bssid",bssid):NULL;
            if(a)ok=wifi_connect(str(a,"ssid"),pw,str(a,"security"),iface,bssid,false);else fail("Access point changed. Scan again.");
        }else{
            const char *ssid=required(data,"ssid"),*sec=required(data,"security");
            if(ssid&&strlen(ssid)<=32&&(EQ(sec,"--")||EQ(sec,"WPA2")||EQ(sec,"WPA3")))ok=wifi_connect(ssid,pw,sec,iface,NULL,true);else fail("Invalid hidden network");
        }
    }else if(EQ(action,"forget")||EQ(action,"activate")){
        const char *uuid=required(data,"uuid");g_autoptr(J) status=network_status();
        if(uuid&&match(get(status,"saved"),"uuid",uuid))ok=CMD(40,"nmcli","connection",EQ(action,"forget")?"delete":"up","uuid",uuid);else fail("Saved network no longer available");
    }else if(EQ(action,"disconnect")){
        const char *dev=required(data,"device");g_autoptr(J) ds=devices();J *d=dev?match(ds,"device",dev):NULL;
        if(d&&EQ(str(d,"type"),"wifi"))ok=CMD(8,"nmcli","device","disconnect",dev);else fail("Invalid wireless interface");
    }else fail("Unknown network operation");
    g_mutex_unlock(&network_lock);return ok?network_status():NULL;
}
