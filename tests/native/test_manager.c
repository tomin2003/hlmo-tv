/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "manager.h"
#include <assert.h>
#include <fcntl.h>
#include <glib-unix.h>
#include <sys/stat.h>
#define BZ "org.bluez"
#define AD BZ ".Adapter1"
#define DV BZ ".Device1"
#define PR "org.freedesktop.DBus.Properties"
#define OM "org.freedesktop.DBus.ObjectManager"
#define AM BZ ".AgentManager1"
#define AG BZ ".Agent1"
#define AP "/org/bluez/hci0"
#define DP AP "/dev_00_11_22_33_44_55"
static GMainLoop *fake_loop;
static bool powered=true,discovering,paired,connected,trusted,default_agent;
static char *agent_owner,*agent_path,*scan_owner;
static unsigned pairs;
static GDBusMethodInvocation *pair_inv;
static const char xml[]="<node>"
 "<interface name='org.freedesktop.DBus.ObjectManager'><method name='GetManagedObjects'><arg type='a{oa{sa{sv}}}' direction='out'/></method></interface>"
 "<interface name='org.bluez.AgentManager1'><method name='RegisterAgent'><arg type='o' direction='in'/><arg type='s' direction='in'/></method><method name='RequestDefaultAgent'><arg type='o' direction='in'/></method><method name='UnregisterAgent'><arg type='o' direction='in'/></method></interface>"
 "<interface name='org.bluez.Adapter1'><method name='StartDiscovery'/><method name='StopDiscovery'/><method name='RemoveDevice'><arg type='o' direction='in'/></method></interface>"
 "<interface name='org.bluez.Device1'><method name='Pair'/><method name='CancelPairing'/><method name='Connect'/><method name='Disconnect'/></interface>"
 "<interface name='org.freedesktop.DBus.Properties'><method name='GetAll'><arg type='s' direction='in'/><arg type='a{sv}' direction='out'/></method><method name='Get'><arg type='s' direction='in'/><arg type='s' direction='in'/><arg type='v' direction='out'/></method><method name='Set'><arg type='s' direction='in'/><arg type='s' direction='in'/><arg type='v' direction='in'/></method></interface>"
 "</node>";
static void pair_reply(GObject *source,GAsyncResult *r,gpointer ptr){
    GDBusMethodInvocation *inv=ptr;g_autoptr(GError) e=NULL;g_autoptr(GVariant) value=g_dbus_connection_call_finish(G_DBUS_CONNECTION(source),r,&e);
    if(pair_inv==inv){if(value){paired=true;g_dbus_method_invocation_return_value(pair_inv,NULL);}else g_dbus_method_invocation_return_dbus_error(pair_inv,BZ ".Error.AuthenticationCanceled","Rejected");pair_inv=NULL;}
    g_object_unref(inv);
}
static GVariant *managed(void){
    GVariantBuilder data,interfaces,p;g_variant_builder_init(&data,G_VARIANT_TYPE("a{oa{sa{sv}}}"));
    g_variant_builder_init(&interfaces,G_VARIANT_TYPE("a{sa{sv}}"));g_variant_builder_init(&p,G_VARIANT_TYPE_VARDICT);g_variant_builder_add(&p,"{sv}","Powered",g_variant_new_boolean(powered));g_variant_builder_add(&p,"{sv}","Discovering",g_variant_new_boolean(discovering));
    g_variant_builder_add(&interfaces,"{s@a{sv}}",AD,g_variant_builder_end(&p));g_variant_builder_add(&data,"{o@a{sa{sv}}}",AP,g_variant_builder_end(&interfaces));
    g_variant_builder_init(&interfaces,G_VARIANT_TYPE("a{sa{sv}}"));g_variant_builder_init(&p,G_VARIANT_TYPE_VARDICT);
    g_variant_builder_add(&p,"{sv}","Adapter",g_variant_new_object_path(AP));g_variant_builder_add(&p,"{sv}","Address",g_variant_new_string("00:11:22:33:44:55"));g_variant_builder_add(&p,"{sv}","Alias",g_variant_new_string("Test accessory"));g_variant_builder_add(&p,"{sv}","Paired",g_variant_new_boolean(paired));g_variant_builder_add(&p,"{sv}","Connected",g_variant_new_boolean(connected));
    g_variant_builder_add(&interfaces,"{s@a{sv}}",DV,g_variant_builder_end(&p));g_variant_builder_add(&data,"{o@a{sa{sv}}}",DP,g_variant_builder_end(&interfaces));
    return g_variant_new("(@a{oa{sa{sv}}})",g_variant_builder_end(&data));
}
static void fake_method(GDBusConnection *bus,const char *sender,const char *path,const char *iface,const char *method,GVariant *args,GDBusMethodInvocation *inv,gpointer unused){
    (void)unused;(void)iface;
    if(EQ(method,"GetManagedObjects")){g_dbus_method_invocation_return_value(inv,managed());return;}
    if(EQ(method,"RegisterAgent")){const char *p,*cap;g_variant_get(args,"(&o&s)",&p,&cap);g_free(agent_owner);g_free(agent_path);agent_owner=g_strdup(sender);agent_path=g_strdup(p);}
    else if(EQ(method,"RequestDefaultAgent")){assert(EQ(agent_owner,sender));default_agent=true;}
    else if(EQ(method,"UnregisterAgent")){default_agent=false;g_clear_pointer(&agent_owner,g_free);g_clear_pointer(&agent_path,g_free);}
    else if(EQ(method,"StartDiscovery")){assert(powered&&!discovering);discovering=true;g_free(scan_owner);scan_owner=g_strdup(sender);}
    else if(EQ(method,"StopDiscovery")){assert(EQ(scan_owner,sender));discovering=false;g_clear_pointer(&scan_owner,g_free);}
    else if(EQ(method,"Pair")){
        assert(powered&&!discovering&&default_agent&&EQ(agent_owner,sender)&&!pair_inv);pair_inv=inv;
        if(++pairs==2){
            /* BlueZ cancels the agent, but deliberately never completes Pair.
             * The appliance must actively cancel the outstanding transaction. */
            g_dbus_connection_call(bus,agent_owner,agent_path,AG,"Cancel",NULL,NULL,G_DBUS_CALL_FLAGS_NONE,3000,NULL,NULL,NULL);
            return;
        }
        g_dbus_connection_call(bus,agent_owner,agent_path,AG,pairs==1?"RequestConfirmation":"RequestPinCode",pairs==1?g_variant_new("(ou)",DP,123456u):g_variant_new("(o)",DP),NULL,G_DBUS_CALL_FLAGS_NONE,10000,NULL,pair_reply,g_object_ref(inv));return;
    }else if(EQ(method,"CancelPairing")){
        if(pairs==2){
            /* Simulate a controller/daemon that ignores both outstanding calls. */
            g_clear_object(&pair_inv);g_object_unref(inv);return;
        }
        if(pair_inv){g_dbus_method_invocation_return_dbus_error(pair_inv,BZ ".Error.AuthenticationCanceled","Cancelled");pair_inv=NULL;}
    }else if(EQ(method,"Connect")){assert(!"Pair must not force Connect");}
    else if(EQ(method,"Disconnect"))connected=false;
    else if(EQ(method,"Set")){
        const char *i,*key;GVariant *v;g_variant_get(args,"(&s&sv)",&i,&key,&v);
        if(EQ(path,AP)&&EQ(key,"Powered")){assert(!discovering&&!pair_inv);powered=g_variant_get_boolean(v);if(!powered)connected=false;}
        else if(EQ(key,"Trusted"))trusted=g_variant_get_boolean(v);else assert(false);
        g_variant_unref(v);
    }else if(EQ(method,"GetAll")){
        GVariantBuilder props;g_variant_builder_init(&props,G_VARIANT_TYPE_VARDICT);
        const char *uuids[]={"00001812-0000-1000-8000-00805f9b34fb",NULL};
        g_variant_builder_add(&props,"{sv}","Paired",g_variant_new_boolean(paired));
        g_variant_builder_add(&props,"{sv}","Bonded",g_variant_new_boolean(pairs!=4&&paired));
        g_variant_builder_add(&props,"{sv}","Connected",g_variant_new_boolean(pairs>=3));
        g_variant_builder_add(&props,"{sv}","ServicesResolved",g_variant_new_boolean(pairs>=3));
        g_variant_builder_add(&props,"{sv}","Address",g_variant_new_string("00:11:22:33:44:55"));
        g_variant_builder_add(&props,"{sv}","UUIDs",g_variant_new_strv(uuids,-1));
        g_dbus_method_invocation_return_value(inv,g_variant_new("(@a{sv})",g_variant_builder_end(&props)));return;
    }else if(EQ(method,"Get")){
        const char *i,*key;g_variant_get(args,"(&s&s)",&i,&key);bool value=EQ(key,"Paired")?paired:EQ(key,"Connected")?connected:EQ(key,"Trusted")?trusted:powered;
        g_dbus_method_invocation_return_value(inv,g_variant_new("(v)",g_variant_new_boolean(value)));return;
    }
    g_dbus_method_invocation_return_value(inv,NULL);
}
static const GDBusInterfaceVTable vt={.method_call=fake_method};
static gboolean end_loop(gpointer ptr){(void)ptr;g_main_loop_quit(fake_loop);return G_SOURCE_REMOVE;}
static int fake_server(void){
    g_autoptr(GError) e=NULL;g_autoptr(GDBusConnection) b=g_bus_get_sync(G_BUS_TYPE_SESSION,NULL,&e);assert(b);
    g_autoptr(GVariant) name=g_dbus_connection_call_sync(b,"org.freedesktop.DBus","/org/freedesktop/DBus","org.freedesktop.DBus","RequestName",g_variant_new("(su)",BZ,0u),G_VARIANT_TYPE("(u)"),0,5000,NULL,&e);assert(name);
    g_autoptr(GDBusNodeInfo) node=g_dbus_node_info_new_for_xml(xml,&e);assert(node);
    const char *paths[]={"/","/org/bluez",AP,DP,AP,DP};unsigned interfaces[]={0,1,2,3,4,4};guint ids[6];
    for(size_t i=0;i<6;i++){ids[i]=g_dbus_connection_register_object(b,paths[i],node->interfaces[interfaces[i]],&vt,NULL,NULL,&e);assert(ids[i]);}
    fake_loop=g_main_loop_new(NULL,FALSE);g_print("ready\n");fflush(stdout);
    /* Parent asks the mock to finish by closing its stdin. Poll via timeout;
     * this avoids leaving the service (and its exported objects) running. */
    guint timer=g_timeout_add_seconds(60,end_loop,NULL);
    guint sig=g_unix_signal_add(SIGTERM,end_loop,NULL);
    g_main_loop_run(fake_loop);
    if(g_main_context_find_source_by_id(NULL,timer))g_source_remove(timer);
    if(g_main_context_find_source_by_id(NULL,sig))g_source_remove(sig);
    for(size_t i=0;i<6;i++)g_dbus_connection_unregister_object(b,ids[i]);
    g_main_loop_unref(fake_loop);g_free(agent_owner);g_free(agent_path);g_free(scan_owner);return 0;
}
static bool wait_state(const char *field,bool value,bool pairing){
    double deadline=now_sec()+12;
    while(now_sec()<deadline){g_autoptr(J) o=pairing?pairing_status():bluetooth_status();if(boolean(o,field)==value)return true;g_usleep(50000);}return false;
}
static J *wait_prompt(void){
    double deadline=now_sec()+12;while(now_sec()<deadline){g_autoptr(J) o=pairing_status();J *p=get(o,"prompt");if(p)return copy(p);g_usleep(50000);}return NULL;
}
static void fixture(const char *dir,const char *name,const char *script);
static void test_bluetooth(const char *exe,const char *tmp){
    const char *address=g_getenv("DBUS_SESSION_BUS_ADDRESS");assert(address);g_setenv("DBUS_SYSTEM_BUS_ADDRESS",address,TRUE);
    g_setenv("HLMO_BT_FIXTURE",tmp,TRUE);
    fixture(tmp,"bluetoothctl",
        "#!/bin/sh\n"
        "cd \"$HLMO_BT_FIXTURE\" || exit 1\n"
        "printf '%s\\n' \"$*\" >> bt-log\n"
        "case \"$*\" in\n"
        "show) [ ! -e bt-fail ] || exit 1; echo 'Controller 12:34:56:78:90:AB'; if [ -e bt-off ]; then echo 'Powered: no'; else echo 'Powered: yes'; fi; if [ -e bt-discovering ]; then echo 'Discovering: yes'; else echo 'Discovering: no'; fi;;\n"
        "'--timeout 10 scan on') touch bt-seen;;\n"
        "devices) [ ! -e bt-list-fail ] || exit 1; if [ -e bt-seen ]; then echo 'Device 00:11:22:33:44:55 日本'; echo 'Device 11:22:33:44:55:66 Removed'; fi;;\n"
        "'devices Connected') if [ -e bt-connected ]; then echo 'Device 00:11:22:33:44:55 日本'; fi;;\n"
        "'info 00:11:22:33:44:55') if [ -e bt-bonded ]; then echo 'Paired: yes'; else echo 'Paired: no'; fi; if [ -e bt-connected ]; then echo 'Connected: yes'; else echo 'Connected: no'; fi;;\n"
        "'info 11:22:33:44:55:66') exit 1;;\n"
        "'power off') touch bt-off;; 'power on') rm -f bt-off;;\n"
        "'connect 00:11:22:33:44:55') touch bt-connected;;\n"
        "'disconnect 00:11:22:33:44:55') rm -f bt-connected;;\n"
        "'remove 00:11:22:33:44:55') rm -f bt-seen bt-connected bt-bonded;;\n"
        "*) exit 1;; esac\n");
    g_autoptr(GError) e=NULL;
    g_autoptr(GSubprocess) child=g_subprocess_new(G_SUBPROCESS_FLAGS_STDOUT_PIPE,&e,exe,"--fake-bluez",NULL);assert(child);
    g_autoptr(GDataInputStream) output=g_data_input_stream_new(g_subprocess_get_stdout_pipe(child));
    g_autofree char *line=g_data_input_stream_read_line(output,NULL,NULL,&e);assert(EQ(line,"ready"));
    g_autofree char *seen=g_build_filename(tmp,"bt-seen",NULL),*bonded=g_build_filename(tmp,"bt-bonded",NULL),*discovery=g_build_filename(tmp,"bt-discovering",NULL),*log=g_build_filename(tmp,"bt-log",NULL),*list_fail=g_build_filename(tmp,"bt-list-fail",NULL);
    assert(wait_state("powered",true,false));
    g_autoptr(J) d=OBJ(),r=bluetooth_action("scan",d);assert(r&&LEN(get(r,"devices"))==1&&EQ(str(AT(get(r,"devices"),0),"name"),"日本"));g_clear_pointer(&r,json_object_put);
    assert(g_file_set_contents(discovery,"",0,NULL));r=bluetooth_action("scan",d);assert(r);g_clear_pointer(&r,json_object_put);assert(unlink(discovery)==0);
    ADD(d,"on",BOOL(true));r=bluetooth_action("radio",d);assert(r);g_clear_pointer(&r,json_object_put);
    g_autofree char *commands=NULL;assert(g_file_get_contents(log,&commands,NULL,NULL));
    assert(!strstr(commands,"power on"));const char *scan=strstr(commands,"--timeout 10 scan on");assert(scan&&!strstr(scan+1,"--timeout 10 scan on"));
    assert(g_file_set_contents(list_fail,"",0,NULL));r=bluetooth_status();assert(*str(r,"error")&&LEN(get(r,"devices"))==0);g_clear_pointer(&r,json_object_put);assert(unlink(list_fail)==0);
    assert(unlink(seen)==0);r=bluetooth_status();assert(LEN(get(r,"devices"))==0);g_clear_pointer(&r,json_object_put);
    r=bluetooth_action("scan",d);assert(r);g_clear_pointer(&r,json_object_put);
    g_autofree char *before_pair=NULL,*after_pair=NULL;assert(g_file_get_contents(log,&before_pair,NULL,NULL));
    ADD(d,"mac",STR("00:11:22:33:44:55"));r=bluetooth_action("pair",d);assert(r&&boolean(r,"busy"));g_clear_pointer(&r,json_object_put);
    assert(g_file_get_contents(log,&after_pair,NULL,NULL)&&EQ(before_pair,after_pair));
    g_autoptr(J) first=wait_prompt();assert(first&&EQ(str(first,"kind"),"confirm"));
    ADD(d,"on",BOOL(false));assert(!bluetooth_action("radio",d));assert(!bluetooth_action("scan",d));
    ADD(d,"id",copy(get(first,"id")));ADD(d,"accept",BOOL(true));r=bluetooth_action("reply",d);assert(r);g_clear_pointer(&r,json_object_put);
    assert(wait_state("busy",false,true));r=pairing_status();assert(!*str(r,"error")&&strstr(str(r,"message"),"disconnected"));g_clear_pointer(&r,json_object_put);
    g_autoptr(GDBusConnection) bus=system_bus();g_autoptr(GVariant) trust=property(bus,BZ,DP,DV,"Trusted");assert(trust&&g_variant_get_boolean(trust));
    assert(g_file_set_contents(bonded,"",0,NULL));r=bluetooth_status();assert(boolean(AT(get(r,"devices"),0),"paired")&&!boolean(r,"connected"));g_clear_pointer(&r,json_object_put);
    r=bluetooth_action("pair",d);assert(r);g_clear_pointer(&r,json_object_put);
    assert(wait_state("busy",false,true));r=pairing_status();assert(*str(r,"error"));g_clear_pointer(&r,json_object_put);
    r=bluetooth_action("pair",d);assert(r);g_clear_pointer(&r,json_object_put);
    g_autoptr(J) second=wait_prompt();assert(second&&EQ(str(second,"kind"),"pin")&&integer(first,"id")!=integer(second,"id"));
    r=bluetooth_action("reply",d);assert(r);g_clear_pointer(&r,json_object_put);g_usleep(200000);
    r=pairing_status();assert(get(r,"prompt"));g_clear_pointer(&r,json_object_put);
    ADD(d,"id",copy(get(second,"id")));ADD(d,"value",STR("1234"));r=bluetooth_action("reply",d);assert(r);g_clear_pointer(&r,json_object_put);
    assert(wait_state("busy",false,true));r=pairing_status();assert(!*str(r,"error")&&strstr(str(r,"message"),"not registered"));g_clear_pointer(&r,json_object_put);
    /* BlueZ can report Paired without a persistent bond. Do not call it successful. */
    r=bluetooth_action("pair",d);assert(r);g_clear_pointer(&r,json_object_put);
    g_autoptr(J) third=wait_prompt();assert(third);
    ADD(d,"id",copy(get(third,"id")));r=bluetooth_action("reply",d);assert(r);g_clear_pointer(&r,json_object_put);
    assert(wait_state("busy",false,true));r=pairing_status();assert(strstr(str(r,"error"),"without a saved bond"));g_clear_pointer(&r,json_object_put);
    /* Kernel event readiness is matched by real Bluetooth bus and address. */
    g_autofree char *root=g_build_filename(tmp,"sys-input",NULL),*path=g_build_filename(root,"event42","device","id",NULL);
    assert(!g_mkdir_with_parents(path,0700));
    g_autofree char *uniq=g_build_filename(root,"event42","device","uniq",NULL),*type=g_build_filename(path,"bustype",NULL);
    assert(g_file_set_contents(uniq,"00:11:22:33:44:55\n",-1,NULL));
    assert(g_file_set_contents(type,"0003\n",-1,NULL));assert(!bluetooth_hid_ready(root,"00:11:22:33:44:55"));
    assert(g_file_set_contents(type,"0005\n",-1,NULL));assert(bluetooth_hid_ready(root,"00:11:22:33:44:55"));assert(!bluetooth_hid_ready(root,"00:11:22:33:44:56"));
    r=bluetooth_action("connect",d);assert(r&&boolean(r,"connected"));g_clear_pointer(&r,json_object_put);
    r=bluetooth_indicators();assert(boolean(r,"connected"));g_clear_pointer(&r,json_object_put);
    r=bluetooth_action("disconnect",d);assert(r&&!boolean(r,"connected"));g_clear_pointer(&r,json_object_put);
    r=bluetooth_action("remove",d);assert(r&&LEN(get(r,"devices"))==0);g_clear_pointer(&r,json_object_put);
    r=bluetooth_action("radio",d);assert(r&&!boolean(r,"powered"));g_clear_pointer(&r,json_object_put);
    bluetooth_shutdown();g_subprocess_send_signal(child,SIGTERM);assert(g_subprocess_wait_check(child,NULL,NULL));
    puts("PASS native main-compatible Bluetooth scan, live list, default agent, pair/trust without forced connect, cancellation recovery, stale reply guard, separate bond/link/HID state and explicit reconnect");
}
static void fixture(const char *dir,const char *name,const char *script){
    g_autofree char *path=g_build_filename(dir,name,NULL);assert(g_file_set_contents(path,script,-1,NULL));assert(!chmod(path,0700));
}
static void test_config(const char *tmp){
    hlmo_base=hlmo_state=tmp;
    g_autoptr(J) c=config_read();assert(c&&integer(c,"schema")==1&&!get(c,"osd_clock"));
    assert(config_save("jellyfin",STR("http://server:8096/web/")));assert(config_save("zone",STR("Asia/Tokyo")));
    g_autofree char *file=state_path("device.json");struct stat st;assert(!stat(file,&st)&&(st.st_mode&0777)==0600);
    g_clear_pointer(&c,json_object_put);c=config_read();assert(EQ(str(c,"zone"),"Asia/Tokyo")&&!get(c,"osd_clock"));
    assert(write_data(file,"{",0600,true));g_clear_pointer(&c,json_object_put);c=config_read();assert(!c);assert(unlink(file)==0);
    assert(write_data(file,"{\"jellyfin\":\"http://test/\",\"osd_clock\":true}",0600,true));assert(config_save("fixed",BOOL(true)));c=config_read();assert(integer(c,"schema")==1&&EQ(str(c,"jellyfin"),"http://test/")&&!get(c,"osd_clock"));
    assert(!parse("{\"bad\":1}junk"));assert(!parse("[1,]"));
    puts("PASS native persistent settings, migration, permissions and strict JSON");
}
static void test_network(const char *tmp){
    fixture(tmp,"nmcli","#!/bin/sh\ncase \"$*\" in\n*'radio wifi'*) echo enabled;;\n*'DEVICE,TYPE,STATE,CONNECTION'*) printf 'wlan0:wifi:connected:home\\neth0:ethernet:disconnected:\\n';;\n*'IN-USE,SSID,BSSID,SIGNAL,SECURITY'*) printf '*:日本:01\\\\:02\\\\:03\\\\:04\\\\:05\\\\:06:44:WPA2\\n:日本:11\\\\:12\\\\:13\\\\:14\\\\:15\\\\:16:99:WPA2\\n';;\n*'IN-USE,SIGNAL'*) printf ':90\\n*:44\\n';;\n*'NAME,UUID,TYPE'*) printf 'home:uuid:wifi\\n';;\n*) exit 1;;\nesac\n");
    g_autoptr(J) o=network_action(NULL,NULL),i=network_indicators();assert(o&&boolean(o,"wifi")&&LEN(get(o,"networks"))==1);assert(EQ(str(AT(get(o,"networks"),0),"ssid"),"日本"));assert(EQ(str(AT(get(o,"networks"),0),"signal"),"44"));assert(boolean(i,"wifi")&&integer(i,"wifi_signal")==44&&!boolean(i,"ethernet"));
    puts("PASS native Unicode NetworkManager snapshot, active AP ranking and connectivity indicators");
}
static void test_audio(const char *tmp){
    fixture(tmp,"pactl","#!/bin/sh\ncase \"$*\" in\n*'list cards'*) echo '[]';;\n*'list sinks'*) echo '[{\"name\":\"test\",\"description\":\"Test\",\"index\":1}]';;\n*'get-sink-volume'*) echo 'Volume: front-left: 32768 / 50% / -18 dB';;\n*'get-sink-mute'*) echo 'Mute: no';;\n*'list sink-inputs'*) echo '[]';;\n*) exit 0;;\nesac\n");
    assert(config_save("fixed",BOOL(false)));g_autoptr(J) d=OBJ(),r=audio_action("up",d);assert(r&&integer(r,"level")==55&&boolean(r,"available"));
    g_autoptr(J) v=volume_read();assert(integer(v,"level")==55&&str(v,"event")&&*str(v,"event"));
    fixture(tmp,"pactl","#!/bin/sh\nexit 1\n");g_clear_pointer(&r,json_object_put);r=audio_action(NULL,NULL);assert(r&&!boolean(r,"available"));audio_shutdown();
    puts("PASS native mixer state, volume event publication and audio failure isolation");
}
/* No root or hardware is required for these failure paths. */
static void test_guardrails(void){
    g_autoptr(J) d=OBJ(),r=NULL;
    ADD(d,"ms",INT(749));assert(!remote_action("hold",d));
    ADD(d,"ms",INT(2200));r=remote_action("hold",d);assert(r&&integer(r,"hold")==2200);g_clear_pointer(&r,json_object_put);
    assert(!remote_action("save",d));
    ADD(d,"device",STR("missing"));ADD(d,"action",STR("invalid"));assert(!remote_action("learn",d));
    r=remote_action("clear",d);assert(r);g_clear_pointer(&r,json_object_put);
    ADD(d,"on",BOOL(true));ADD(d,"password",STR("too-short\n"));
    assert(!ssh_action("password",d));assert(strstr(last_error(),"one line"));
    g_autofree char *secret=command(3,(const char*const[]){"sh","-c","cat >&2; exit 1",NULL},"private-fixture");
    assert(!secret&&!strstr(last_error(),"private-fixture"));
    double before=now_sec();g_autofree char *timeout=RUN(1,"sleep","10");
    assert(!timeout&&now_sec()-before<5&&strstr(last_error(),"timed out"));
    media_publish("http://server:8096/web/index.html");g_autofree char *path=feedback_path("media.json");
    r=load_json(path);assert(r&&EQ(str(r,"jellyfin"),"http://server:8096")&&LEN(get(r,"profiles"))==0);
    puts("PASS native remote settings, rejected SSH input, secret redaction, bounded command waits and fail-closed media policy");
}
int main(int argc,char **argv){
    if(argc==2&&EQ(argv[1],"--fake-bluez"))return fake_server();
    assert(argc==2);
    g_autofree char *temp=g_dir_make_tmp("hlmo-manager-XXXXXX",NULL);assert(temp);
    g_autofree char *p=g_strdup_printf("%s:%s",temp,g_getenv("PATH"));g_setenv("PATH",p,TRUE);
    test_config(temp);test_network(temp);test_audio(temp);test_guardrails();test_bluetooth(argv[1],temp);
    /* Remove only the fixture directory created by this process. */
    assert(CMD(5,"rm","-rf","--",temp));clear_error();return 0;
}
