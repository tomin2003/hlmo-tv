/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "manager.h"
#include <stdarg.h>
#include <fcntl.h>
#include <time.h>

const char *hlmo_base="/opt/hlmo-tv";
const char *hlmo_state="/var/lib/hlmo-tv";
const char *user_agent="Mozilla/5.0 (SMART-TV; Linux; Tizen 6.0) AppleWebKit/537.36 (KHTML, like Gecko) SamsungBrowser/3.0 Chrome/76.0.3809.146 TV Safari/537.36";
hlmo_transitions *transitions;
_Atomic sig_atomic_t stopping;
bool api_test_mode;
static GPrivate errors=G_PRIVATE_INIT(g_free);
static GMutex config_lock;

J *get(J *o,const char *k){J *v=NULL;if(o&&json_object_is_type(o,json_type_object))json_object_object_get_ex(o,k,&v);return v;}
const char *sval(J *v){return v&&json_object_is_type(v,json_type_string)?json_object_get_string(v):NULL;}
const char *str(J *o,const char *k){return sval(get(o,k));}
bool boolean(J *o,const char*k){J *v=get(o,k);return v&&json_object_is_type(v,json_type_boolean)&&json_object_get_boolean(v);}
int64_t integer(J *o,const char*k){J *v=get(o,k);return v&&json_object_is_type(v,json_type_int)?json_object_get_int64(v):0;}
const char *required(J *o,const char *k){
    J *v=get(o,k);const char *s=sval(v);
    if(!s||!*s||strlen(s)>256||(size_t)json_object_get_string_len(v)!=strlen(s)||!g_utf8_validate(s,-1,NULL)){fail("Invalid %s",k);return NULL;}
    return s;
}
J *copy(J *o){J *v=NULL;if(o&&json_object_deep_copy(o,&v,NULL))return NULL;return v;}
J *parse(const char *s){
    if(!s)return NULL;
    struct json_tokener *t=json_tokener_new_ex(48);
    if(!t)return NULL;
    json_tokener_set_flags(t,JSON_TOKENER_STRICT|JSON_TOKENER_VALIDATE_UTF8);
    J *o=json_tokener_parse_ex(t,s,(int)MIN(strlen(s)+1,G_MAXINT));
    if(json_tokener_get_error(t)!=json_tokener_success){json_object_put(o);o=NULL;}
    json_tokener_free(t);return o;
}
J *load_json(const char *path){g_autofree char *data=read_text(path);return parse(data);}
J *lines(const char *s){J *a=ARR();if(!s)return a;g_auto(GStrv) ls=g_strsplit(s,"\n",-1);for(char **p=ls;*p;++p)if(**p)APP(a,STR(*p));return a;}
J *error_json(const char *s){J *o=OBJ();ADD(o,"error",STR(s));return o;}
J *fail(const char *fmt,...){va_list ap;va_start(ap,fmt);g_private_replace(&errors,g_strdup_vprintf(fmt,ap));va_end(ap);return NULL;}
void clear_error(void){g_private_replace(&errors,NULL);}
const char *last_error(void){const char *s=g_private_get(&errors);return s?s:"Operation failed";}
char *read_text(const char *path){char *s=NULL;if(!g_file_get_contents(path,&s,NULL,NULL))return NULL;return s;}
bool write_data(const char *path,const char *data,unsigned mode,bool durable){
    g_autofree char *parent=g_path_get_dirname(path);
    if(g_mkdir_with_parents(parent,0700)<0){fail("Unable to create state directory: %s",g_strerror(errno));return false;}
    int rc=hlmo_atomic_write(path,data,strlen(data),mode,durable);
    if(rc){fail("Unable to publish state: %s",g_strerror(rc));return false;}return true;
}
bool write_json(const char *path,J *value,unsigned mode,bool durable){return value&&write_data(path,json_object_to_json_string_ext(value,JSON_C_TO_STRING_PLAIN),mode,durable);}
char *state_path(const char *name){return g_build_filename(hlmo_state,name,NULL);}
char *base_path(const char *name){return g_build_filename(hlmo_base,name,NULL);}
char *feedback_path(const char *name){return g_build_filename(hlmo_base,"extensions","feedback",name,NULL);}
double now_sec(void){return g_get_monotonic_time()/1000000.0;}

typedef struct {GMainLoop *loop;GSubprocess *child;GCancellable *cancel;char *out,*err;GError *error;bool timed;} Command;
static gboolean timeout_cmd(gpointer ptr){
    Command *c=ptr;c->timed=true;g_subprocess_force_exit(c->child);g_cancellable_cancel(c->cancel);return G_SOURCE_REMOVE;
}
static void command_done(GObject *source,GAsyncResult *r,gpointer ptr){
    Command *c=ptr;g_subprocess_communicate_utf8_finish(G_SUBPROCESS(source),r,&c->out,&c->err,&c->error);g_main_loop_quit(c->loop);
}
char *command(int seconds,const char *const *argv,const char *input){
    g_autoptr(GError) e=NULL;
    GSubprocessFlags flags=G_SUBPROCESS_FLAGS_STDOUT_PIPE|G_SUBPROCESS_FLAGS_STDERR_PIPE;
    if(input)flags|=G_SUBPROCESS_FLAGS_STDIN_PIPE;
    g_autoptr(GSubprocessLauncher) launcher=g_subprocess_launcher_new(flags);
    g_subprocess_launcher_setenv(launcher,"LC_ALL","C.UTF-8",TRUE);
    g_subprocess_launcher_setenv(launcher,"LANGUAGE","C",TRUE);
    g_autoptr(GSubprocess) child=g_subprocess_launcher_spawnv(launcher,argv,&e);
    if(!child)return fail("Could not run %s",argv[0]),NULL;
    g_autoptr(GMainContext) ctx=g_main_context_new();
    g_main_context_push_thread_default(ctx);
    g_autoptr(GMainLoop) loop=g_main_loop_new(ctx,FALSE);
    g_autoptr(GCancellable) cancel=g_cancellable_new();
    Command c={.loop=loop,.child=child,.cancel=cancel};
    GSource *timer=NULL;
    if(seconds>0){timer=g_timeout_source_new_seconds((guint)seconds);g_source_set_callback(timer,timeout_cmd,&c,NULL);g_source_attach(timer,ctx);}
    g_subprocess_communicate_utf8_async(child,input,cancel,command_done,&c);g_main_loop_run(loop);
    if(timer){g_source_destroy(timer);g_source_unref(timer);}
    if(c.timed)g_subprocess_wait(child,NULL,NULL);
    g_main_context_pop_thread_default(ctx);
    g_autofree char *err=c.err;
    if(c.error||!g_subprocess_get_successful(child)){
        if(c.timed)fail("Operation timed out (%s)",argv[0]);
        else if(input)fail("Operation failed (%s)",argv[0]); /* secrets never appear in errors */
        else if(err&&*g_strstrip(err))fail("%s: %.400s",argv[0],err);
        else fail("Operation failed (%s)",argv[0]);
        g_clear_error(&c.error);g_free(c.out);return NULL;
    }
    return c.out?g_strstrip(c.out):g_strdup("");
}
bool command_ok(int seconds,const char *const *argv,const char *input){g_autofree char *s=command(seconds,argv,input);return s!=NULL;}
J *command_json(int seconds,const char *const *argv){g_autofree char *s=command(seconds,argv,NULL);J *r=parse(s);if(!r&&s)fail("Invalid JSON from %s",argv[0]);return r;}

J *config_defaults(void){
    J *o=OBJ();ADD(o,"schema",INT(1));ADD(o,"jellyfin",STR(""));ADD(o,"fixed",BOOL(false));
    ADD(o,"audio",STR("auto"));ADD(o,"display",STR("auto"));ADD(o,"mode",STR("auto"));
    ADD(o,"osd_clock",BOOL(false));ADD(o,"ssh",BOOL(false));ADD(o,"remote",OBJ());ADD(o,"back_hold_ms",INT(1500));return o;
}
static J *config_unlocked(void){
    g_autofree char *path=state_path("device.json");
    g_autoptr(J) defaults=config_defaults();
    if(!g_file_test(path,G_FILE_TEST_EXISTS))return g_steal_pointer(&defaults);
    g_autoptr(J) o=load_json(path);
    if(!o||!json_object_is_type(o,json_type_object))return fail("Invalid settings JSON. Restore device.json from backup.");
    if((get(o,"schema")&&integer(o,"schema")!=1)||(get(o,"remote")&&!json_object_is_type(get(o,"remote"),json_type_object))||
        (get(o,"osd_clock")&&!json_object_is_type(get(o,"osd_clock"),json_type_boolean))||
        (get(o,"back_hold_ms")&&(integer(o,"back_hold_ms")<750||integer(o,"back_hold_ms")>4000)))return fail("Invalid or unsupported settings");
    json_object_object_foreach(o,key,value){ADD(defaults,key,copy(value));}
    const char *fields[]={"jellyfin","audio","display","mode"};
    for(size_t i=0;i<G_N_ELEMENTS(fields);i++)if(!str(defaults,fields[i]))return fail("Invalid setting: %s",fields[i]);
    ADD(defaults,"schema",INT(1));return g_steal_pointer(&defaults);
}
J *config_read(void){g_mutex_lock(&config_lock);J *o=config_unlocked();g_mutex_unlock(&config_lock);return o;}
bool config_merge(J *changes){
    g_mutex_lock(&config_lock);g_autoptr(J) o=config_unlocked();bool ok=false;
    if(o&&changes){json_object_object_foreach(changes,key,value){ADD(o,key,copy(value));}
        g_autofree char *path=state_path("device.json");ok=write_json(path,o,0600,true);}
    g_mutex_unlock(&config_lock);return ok;
}
bool config_save(const char *key,J *value){g_autoptr(J) o=OBJ();ADD(o,key,value);return config_merge(o);}
GDBusConnection *system_bus(void){
    g_autoptr(GError) e=NULL;
    GDBusConnection *b=g_bus_get_sync(G_BUS_TYPE_SYSTEM,NULL,&e);
    if(!b)fail("System bus unavailable");
    else g_dbus_connection_set_exit_on_close(b,FALSE);
    return b;
}
GVariant *bus_call(GDBusConnection *bus,const char *name,const char *path,const char *iface,const char *method,GVariant *args,const GVariantType *type,int ms,GCancellable *cancel){
    g_autoptr(GError) e=NULL;
    GVariant *r=g_dbus_connection_call_sync(bus,name,path,iface,method,args,type,G_DBUS_CALL_FLAGS_NONE,ms,cancel,&e);
    if(!r)fail("%s: %s",method,e?e->message:"D-Bus operation failed");
    return r;
}
GVariant *property(GDBusConnection *bus,const char *name,const char *path,const char *iface,const char *key){
    g_autoptr(GVariant) r=bus_call(bus,name,path,"org.freedesktop.DBus.Properties","Get",g_variant_new("(ss)",iface,key),G_VARIANT_TYPE("(v)"),4000,NULL);
    if(!r)return NULL;
    GVariant *v=NULL;g_variant_get(r,"(v)",&v);return v;
}
const char *vstr(GVariant *props,const char *key){const char *s=NULL;if(props&&!g_variant_lookup(props,key,"&s",&s))g_variant_lookup(props,key,"&o",&s);return s;}
bool vbool(GVariant *props,const char *key){gboolean b=FALSE;if(props)g_variant_lookup(props,key,"b",&b);return b;}
