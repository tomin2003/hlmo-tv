/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "manager.h"
#include <linux/input.h>
#include <linux/uinput.h>
#include <libevdev/libevdev.h>
#include <fcntl.h>
#include <poll.h>
#include <sys/ioctl.h>
#include <limits.h>
#define VIRTUAL "HLMO TV Remote"
#define PHYS "hlmo-tv/uinput"
#define BITS ((HLMO_KEY_COUNT+7)/8)
#define HLMO_MAX_INPUT 64

typedef struct {
    int fd;char *path,*name,*id,*group;bool auto_remote,grabbed,dropped,dead;
    hlmo_keys *keys;bool blocked[HLMO_KEY_COUNT],consumed[HLMO_KEY_COUNT],accepted[HLMO_KEY_COUNT];
    double native_back;
} Input;
typedef struct {const char *name;int code;} Action;
static const Action actions[]={{"up",KEY_UP},{"down",KEY_DOWN},{"left",KEY_LEFT},{"right",KEY_RIGHT},{"ok",KEY_ENTER},{"back",KEY_ESC},{"home",KEY_HOMEPAGE},{"volume_up",KEY_VOLUMEUP},{"volume_down",KEY_VOLUMEDOWN},{"mute",KEY_MUTE},{"keyboard",KEY_F8},{"power",KEY_F11}};
static const int repeatable[]={KEY_LEFT,KEY_RIGHT,KEY_UP,KEY_DOWN,KEY_VOLUMEUP,KEY_VOLUMEDOWN};
static GMutex remote_lock;
static GCond armed;
static J *available,*pending;
static GAsyncQueue *volumes;
static int uinput=-1;
static Input *emitting;
static GHashTable *pulses;
static double next_prune,transition_time[3];
typedef struct {char *path;double time;} Pulse;
static void pulse_free(gpointer ptr){Pulse *p=ptr;g_free(p->path);g_free(p);}
static bool bit(const unsigned char *bits,int i){return (bits[i/8]>>(i%8))&1;}
static int action_code(const char *action){for(size_t i=0;i<G_N_ELEMENTS(actions);i++)if(EQ(action,actions[i].name))return actions[i].code;return -1;}
static const char *action_name(int code){for(size_t i=0;i<G_N_ELEMENTS(actions);i++)if(actions[i].code==code)return actions[i].name;return NULL;}
static char *key_name(int code){const char *s=libevdev_event_code_get_name(EV_KEY,(unsigned)code);return s?g_strdup(s):g_strdup_printf("Linux key %d",code);}
static bool matches(Input *d,const char *id){return id&&(EQ(id,d->id)||EQ(id,d->group));}
static bool array_has(J *a,const char *s){EACH(a,i)if(EQ(sval(AT(a,i)),s))return true;return false;}
static bool selected_mapping(J *mapping,const char *id,J *aliases){const char *s=str(mapping,"device");return s&&(EQ(s,id)||array_has(aliases,s));}
static void expire(void){if(pending&&json_object_get_double(get(pending,"until"))<now_sec()){g_clear_pointer(&pending,json_object_put);g_cond_broadcast(&armed);}}
void remote_abort(void){g_mutex_lock(&remote_lock);g_clear_pointer(&pending,json_object_put);g_cond_broadcast(&armed);g_mutex_unlock(&remote_lock);}
static J *remote_status(void){
    g_autoptr(J) c=config_read();if(!c)return NULL;
    g_mutex_lock(&remote_lock);expire();J *devices=available?copy(available):ARR(),*learning=copy(pending);g_mutex_unlock(&remote_lock);
    J *mapping=copy(get(c,"remote"));if(!mapping)mapping=OBJ();
    EACH(devices,i)if(array_has(get(AT(devices,i),"aliases"),str(mapping,"device"))){ADD(mapping,"device",copy(get(AT(devices,i),"id")));break;}
    J *mapped=OBJ(),*keys=get(mapping,"keys");
    if(keys&&json_object_is_type(keys,json_type_object)){json_object_object_foreach(keys,k,v){const char *a=action_name(json_object_get_int(v));if(a){g_autofree char *s=key_name((int)strtol(k,NULL,10));ADD(mapped,a,STR(s));}}}
    J *names=ARR();for(size_t i=0;i<G_N_ELEMENTS(actions);i++)APP(names,STR(actions[i].name));
    J *o=OBJ();ADD(o,"hold",copy(get(c,"back_hold_ms")));ADD(o,"devices",devices);ADD(o,"mapping",mapping);ADD(o,"mapped",mapped);ADD(o,"learning",learning);ADD(o,"actions",names);return o;
}
J *remote_action(const char *action,J *data){
    if(!action)return remote_status();
    if(EQ(action,"hold")){int64_t ms=integer(data,"ms");return ms>=750&&ms<=4000&&config_save("back_hold_ms",INT(ms))?remote_status():fail("Invalid Back hold duration");}
    bool ok=false;g_mutex_lock(&remote_lock);expire();
    if(EQ(action,"cancel")){g_clear_pointer(&pending,json_object_put);g_cond_broadcast(&armed);ok=true;}
    else if(EQ(action,"clear")){g_clear_pointer(&pending,json_object_put);g_cond_broadcast(&armed);ok=config_save("remote",OBJ());}
    else if(EQ(action,"learn")){
        const char *dev=required(data,"device"),*a=required(data,"action");J *selected=NULL;
        EACH(available,i)if(EQ(str(AT(available,i),"id"),dev))selected=AT(available,i);
        if(selected&&action_code(a)>=0){
            g_clear_pointer(&pending,json_object_put);pending=OBJ();ADD(pending,"device",STR(dev));ADD(pending,"action",STR(a));ADD(pending,"aliases",copy(get(selected,"aliases")));ADD(pending,"until",json_object_new_double(now_sec()+15));ADD(pending,"ready",BOOL(false));
            gint64 until=g_get_monotonic_time()+3000000;
            while(pending&&!boolean(pending,"ready")&&g_cond_wait_until(&armed,&remote_lock,until)){}
            ok=pending&&boolean(pending,"ready");if(!ok){g_clear_pointer(&pending,json_object_put);fail("Unable to grab selected input device");}
        }else fail("Input device or action not available");
    }else if(EQ(action,"save")){
        if(!pending||!boolean(pending,"released"))fail("Release the captured button first or restart learning");
        else if(get(pending,"conflict")&&!boolean(data,"replace"))fail("Button already assigned");
        else{
            g_autoptr(J) c=config_read();J *old=get(c,"remote"),*keys=get(old,"keys");J *new_keys=OBJ();
            int target=action_code(str(pending,"action"));const char *raw=str(pending,"raw"),*dev=str(pending,"device");
            if(raw&&dev&&target>=0){
                if(selected_mapping(old,dev,get(pending,"aliases"))&&keys&&json_object_is_type(keys,json_type_object)){json_object_object_foreach(keys,k,v){if(json_object_get_int(v)!=target&&!EQ(k,raw))ADD(new_keys,k,copy(v));}}
                ADD(new_keys,raw,INT(target));J *mapping=OBJ();ADD(mapping,"device",STR(dev));ADD(mapping,"keys",new_keys);ok=config_save("remote",mapping);if(ok)g_clear_pointer(&pending,json_object_put);
            }else json_object_put(new_keys);
        }
    }else if(EQ(action,"reset")){
        int target=action_code(str(data,"action"));g_autoptr(J) c=config_read();J *mapping=copy(get(c,"remote")),*keys=get(mapping,"keys");
        if(target>=0&&mapping){J *new_keys=OBJ();if(keys&&json_object_is_type(keys,json_type_object)){json_object_object_foreach(keys,k,v){if(json_object_get_int(v)!=target)ADD(new_keys,k,copy(v));}}ADD(mapping,"keys",new_keys);ok=config_save("remote",mapping);}else json_object_put(mapping);
    }else fail("Unknown remote operation");
    g_mutex_unlock(&remote_lock);return ok?remote_status():NULL;
}
static bool held(Input *d,int *out,size_t *count){
    unsigned char bits[BITS]={0};if(ioctl(d->fd,EVIOCGKEY(sizeof bits),bits)<0)return false;*count=0;
    for(int i=0;i<HLMO_KEY_COUNT;i++)if(bit(bits,i))out[(*count)++]=i;
    return true;
}
static bool any(const bool *b){for(int i=0;i<HLMO_KEY_COUNT;i++)if(b[i])return true;return false;}
static void quarantine(Input *d){if(d->keys){int raw[HLMO_KEY_COUNT];size_t n=hlmo_keys_active(d->keys,raw,G_N_ELEMENTS(raw));for(size_t i=0;i<n;i++)d->blocked[raw[i]]=true;hlmo_keys_release(d->keys);}}
static bool learning(Input *d){
    g_mutex_lock(&remote_lock);expire();bool yes=pending&&matches(d,str(pending,"device"))&&!boolean(pending,"released");g_mutex_unlock(&remote_lock);return yes;
}
static bool capture(Input *d,struct input_event *e,J *mapping){
    int raw=e->code;if(raw>=HLMO_KEY_COUNT)return false;
    bool caught=false;g_mutex_lock(&remote_lock);expire();
    if(d->consumed[raw]){
        if(!e->value){d->consumed[raw]=false;if(pending&&matches(d,str(pending,"device")))ADD(pending,"quiet_until",json_object_new_double(now_sec()+.2));}
        caught=true;
    }else if(pending&&matches(d,str(pending,"device"))){
        const char *r=str(pending,"raw");
        if(!boolean(pending,"ready")||(r&&!boolean(pending,"released"))){
            if(e->value==1)d->consumed[raw]=true;
            ADD(pending,"quiet_until",json_object_new_double(now_sec()+.2));caught=true;
        }else if(!r&&e->value==1){
            char key[16];g_snprintf(key,sizeof key,"%d",raw);d->consumed[raw]=true;
            ADD(pending,"raw",STR(key));g_autofree char *label=key_name(raw);ADD(pending,"button",STR(label));ADD(pending,"until",json_object_new_double(now_sec()+30));ADD(pending,"quiet_until",json_object_new_double(now_sec()+.2));
            int old=-1;if(selected_mapping(mapping,str(pending,"device"),get(pending,"aliases"))){J *v=get(get(mapping,"keys"),key);if(v)old=json_object_get_int(v);}
            const char *conflict=action_name(old);ADD(pending,"conflict",conflict&&!EQ(conflict,str(pending,"action"))?STR(conflict):NULL);
            ADD(pending,"global_capture",BOOL(old==KEY_HOMEPAGE||old==KEY_F11||raw==KEY_HOME||raw==KEY_HOMEPAGE||raw==KEY_F12||raw==KEY_POWER||raw==KEY_SLEEP||raw==KEY_F11));caught=true;
        }else if(r&&boolean(pending,"global_capture")&&atoi(r)==raw){if(e->value==1)d->consumed[raw]=true;caught=true;}
        else caught=!r;
    }
    g_mutex_unlock(&remote_lock);return caught;
}
static bool make_virtual(void){
    if(uinput>=0)return true;
    int fd=open("/dev/uinput",O_WRONLY|O_NONBLOCK|O_CLOEXEC);
    if(fd<0)fd=open("/dev/input/uinput",O_WRONLY|O_NONBLOCK|O_CLOEXEC);
    if(fd<0)return false;
    if(ioctl(fd,UI_SET_EVBIT,EV_KEY)<0||ioctl(fd,UI_SET_PHYS,PHYS)<0)goto bad;
    for(int i=1;i<443;i++)if((i<256||i>=352)&&ioctl(fd,UI_SET_KEYBIT,i)<0)goto bad;
    struct uinput_setup setup={.id={.bustype=BUS_VIRTUAL,.vendor=1,.product=1,.version=1}};g_strlcpy(setup.name,VIRTUAL,sizeof setup.name);
    if(ioctl(fd,UI_DEV_SETUP,&setup)<0||ioctl(fd,UI_DEV_CREATE)<0)goto bad;
    uinput=fd;return true;
bad:close(fd);return false;
}
static void transition(const char *name){
    int i=EQ(name,"Home")?0:EQ(name,"Power")?1:2;double now=now_sec();
    if(now-transition_time[i]>=.6){transition_time[i]=now;remote_abort();hlmo_transitions_put(transitions,name);}
}
static bool global_action(int code,int value){
    const char *volume=code==KEY_VOLUMEUP?"up":code==KEY_VOLUMEDOWN?"down":code==KEY_MUTE?"mute":NULL;
    if(volume){if((value==1||(value==2&&code!=KEY_MUTE))&&g_async_queue_length(volumes)<16)g_async_queue_push(volumes,(gpointer)volume);return true;}
    if(code==KEY_F12||code==KEY_HOMEPAGE||code==KEY_POWER||code==KEY_SLEEP||code==KEY_F11){if(value==1)transition(code==KEY_F12||code==KEY_HOMEPAGE?"Home":"Power");return true;}return false;
}
static void emit(int code,int value){
    Input *d=emitting;if(!d||code<0||code>=HLMO_KEY_COUNT)return;
    if(value==1){g_autofree char *key=g_strdup_printf("%s|%d",d->group,code);Pulse *old=g_hash_table_lookup(pulses,key);double now=now_sec();
        if(old&&!EQ(old->path,d->path)&&now-old->time<.14)return;
        Pulse *p=g_new0(Pulse,1);p->path=g_strdup(d->path);p->time=now;g_hash_table_replace(pulses,g_steal_pointer(&key),p);d->accepted[code]=true;
    }else{if(!d->accepted[code])return;d->accepted[code]=false;}
    if(!global_action(code,value)&&uinput>=0&&((code>0&&code<256)||(code>=352&&code<443))){
        struct input_event events[2]={{.type=EV_KEY,.code=(uint16_t)code,.value=value},{.type=EV_SYN,.code=SYN_REPORT}};if(write(uinput,events,sizeof events)<0&&errno!=EAGAIN)g_warning("Virtual remote write failed");
    }
}
static void home(void){transition("EscapeHome");}
static void destroy(gpointer ptr){Input *d=ptr;if(d->grabbed)ioctl(d->fd,EVIOCGRAB,0);if(d->fd>=0)close(d->fd);hlmo_keys_free(d->keys);g_free(d->name);g_free(d->path);g_free(d->id);g_free(d->group);g_free(d);}
static Input *open_input(const char *path){
    int fd=open(path,O_RDONLY|O_NONBLOCK|O_CLOEXEC);if(fd<0)return NULL;
    unsigned char keys[BITS]={0};char name[256]={0},phys[256]={0},uniq[256]={0};struct input_id id={0};
    if(ioctl(fd,EVIOCGBIT(EV_KEY,sizeof keys),keys)<=0||ioctl(fd,EVIOCGNAME(sizeof name),name)<0||ioctl(fd,EVIOCGID,&id)<0){close(fd);return NULL;}
    ioctl(fd,EVIOCGPHYS(sizeof phys),phys);ioctl(fd,EVIOCGUNIQ(sizeof uniq),uniq);name[255]=phys[255]=uniq[255]=0;
    if(EQ(name,VIRTUAL)||EQ(phys,PHYS)){close(fd);return NULL;}
    bool anykey=false;for(int i=0;i<HLMO_KEY_COUNT;i++)if(bit(keys,i)){anykey=true;break;}if(!anykey){close(fd);return NULL;}
    Input *d=g_new0(Input,1);d->fd=fd;d->path=g_strdup(path);d->name=g_utf8_make_valid(name,-1);
    g_autofree char *p=g_utf8_make_valid(phys,-1),*u=g_utf8_make_valid(uniq,-1),*lower=g_ascii_strdown(d->name,-1);
    d->id=g_strdup_printf("%s|%s|%s|%u|%u",d->name,p,u,id.vendor,id.product);d->group=g_strdup(d->id);
    if(id.bustype==BUS_BLUETOOTH&&*uniq){g_autofree char *l=g_ascii_strdown(u,-1);g_free(d->group);d->group=g_strdup_printf("bluetooth:%s",l);}
    d->auto_remote=id.bustype==BUS_BLUETOOTH&&!bit(keys,KEY_A)&&(bit(keys,KEY_UP)||bit(keys,KEY_DOWN)||bit(keys,KEY_LEFT)||bit(keys,KEY_RIGHT)||bit(keys,KEY_OK)||bit(keys,KEY_HOMEPAGE)||bit(keys,KEY_BACK)||strstr(lower,"remote"));return d;
}
static void scan(GPtrArray *devs){
    for(guint i=0;i<devs->len;){Input *d=g_ptr_array_index(devs,i);if(d->dead||access(d->path,F_OK))g_ptr_array_remove_index(devs,i);else i++;}
    g_autoptr(GDir) dir=g_dir_open("/dev/input",0,NULL);const char *name;
    while(dir&&(name=g_dir_read_name(dir))&&devs->len<HLMO_MAX_INPUT)if(g_str_has_prefix(name,"event")){
        g_autofree char *path=g_build_filename("/dev/input",name,NULL);bool found=false;for(guint i=0;i<devs->len;i++)if(EQ(((Input*)g_ptr_array_index(devs,i))->path,path))found=true;
        if(!found){Input *d=open_input(path);if(d)g_ptr_array_add(devs,d);}
    }
    J *a=ARR();
    for(guint i=0;i<devs->len;i++){
        Input *d=g_ptr_array_index(devs,i);J *o=NULL;EACH(a,j)if(EQ(str(AT(a,j),"id"),d->group))o=AT(a,j);
        if(!o){o=OBJ();ADD(o,"id",STR(d->group));ADD(o,"name",STR(d->name));ADD(o,"aliases",ARR());APP(a,o);}APP(get(o,"aliases"),STR(d->id));
    }
    g_mutex_lock(&remote_lock);g_clear_pointer(&available,json_object_put);available=a;g_mutex_unlock(&remote_lock);
}
static int alias(int code){
    switch(code){case KEY_BACK:return KEY_ESC;case KEY_OK:case KEY_SELECT:return KEY_ENTER;case KEY_HOME:case KEY_F12:return KEY_HOMEPAGE;case KEY_POWER:case KEY_SLEEP:return KEY_F11;default:return code;}
}
static gpointer volume_worker(gpointer unused){(void)unused;while(!stopping){const char *s=g_async_queue_timeout_pop(volumes,250000);if(s)audio_volume_key(s);}return NULL;}
void *input_worker(void *unused){
    (void)unused;g_autoptr(GPtrArray) devs=g_ptr_array_new_with_free_func(destroy);volumes=g_async_queue_new();GThread *volume=g_thread_new("volume-keys",volume_worker,NULL);pulses=g_hash_table_new_full(g_str_hash,g_str_equal,g_free,pulse_free);
    double next_scan=0,next_config=0,hold=1.5;g_autoptr(J) config=config_read();
    while(!stopping){
        double now=now_sec();
        if(now>=next_scan){scan(devs);next_scan=now+.25;}
        if(now>=next_config){
            g_autoptr(J) fresh=config_read();
            if(fresh){if(!config||!json_object_equal(get(config,"remote"),get(fresh,"remote")))for(guint i=0;i<devs->len;i++)quarantine(g_ptr_array_index(devs,i));
                g_clear_pointer(&config,json_object_put);config=g_steal_pointer(&fresh);hold=integer(config,"back_hold_ms")/1000.;}
            next_config=now+.1;
        }
        if(now>=next_prune){g_hash_table_remove_all(pulses);next_prune=now+1;}
        J *mapping=get(config,"remote");
        struct pollfd fds[HLMO_MAX_INPUT];guint n=devs->len;
        for(guint i=0;i<n;i++){
            Input *d=g_ptr_array_index(devs,i);fds[i]=(struct pollfd){.fd=d->fd,.events=POLLIN};
            bool auto_group=false;for(guint j=0;j<n;j++){Input *other=g_ptr_array_index(devs,j);if(other->auto_remote&&EQ(other->group,d->group))auto_group=true;}
            g_mutex_lock(&remote_lock);expire();bool wanted=matches(d,str(mapping,"device"))||auto_group||any(d->consumed)||(pending&&matches(d,str(pending,"device")));g_mutex_unlock(&remote_lock);
            int raw[HLMO_KEY_COUNT];size_t count;
            if(!held(d,raw,&count)){d->dead=true;continue;}
            if(wanted&&!d->grabbed&&!count&&make_virtual()&&ioctl(d->fd,EVIOCGRAB,1)==0){
                d->keys=hlmo_keys_new(KEY_ESC,repeatable,G_N_ELEMENTS(repeatable));if(!d->keys){ioctl(d->fd,EVIOCGRAB,0);continue;}
                d->grabbed=true;d->native_back=0;
                struct input_event drain[64];while(read(d->fd,drain,sizeof drain)>0){}
                if(held(d,raw,&count))for(size_t k=0;k<count;k++)d->blocked[raw[k]]=true;
            }else if(!wanted&&d->grabbed&&!hlmo_keys_active(d->keys,NULL,0)&&!any(d->blocked)){
                ioctl(d->fd,EVIOCGRAB,0);hlmo_keys_free(d->keys);d->keys=NULL;d->grabbed=false;
            }
        }
        int ready=poll(fds,n,20);if(ready<0&&errno!=EINTR)g_usleep(20000);
        for(guint i=0;i<n;i++){
            Input *d=g_ptr_array_index(devs,i);if(d->dead)continue;if(fds[i].revents&(POLLERR|POLLHUP|POLLNVAL)){d->dead=true;continue;}
            if(!(fds[i].revents&POLLIN))continue;
            struct input_event events[64];ssize_t size;
            while((size=read(d->fd,events,sizeof events))>0){
                for(size_t j=0;j<(size_t)size/sizeof *events;j++){
                    struct input_event *e=&events[j];now=now_sec();
                    if(e->type==EV_SYN&&e->code==SYN_DROPPED){quarantine(d);d->dropped=true;d->native_back=0;continue;}
                    if(d->dropped){if(e->type==EV_SYN&&e->code==SYN_REPORT){d->dropped=false;if(d->grabbed){int raw[HLMO_KEY_COUNT];size_t count;if(held(d,raw,&count))for(size_t k=0;k<count;k++)d->blocked[raw[k]]=true;}}continue;}
                    if(e->type!=EV_KEY||e->code>=HLMO_KEY_COUNT)continue;
                    if(!d->grabbed){if(learning(d))continue;if(e->code==KEY_ESC||e->code==KEY_BACK){if(e->value==1&&!d->native_back)d->native_back=now;else if(!e->value)d->native_back=0;}global_action(e->code,e->value);continue;}
                    if(learning(d))quarantine(d);
                    if(d->blocked[e->code]){if(!e->value)d->blocked[e->code]=false;continue;}
                    if(capture(d,e,mapping))continue;
                    char key[16];g_snprintf(key,sizeof key,"%u",e->code);J *mapped=matches(d,str(mapping,"device"))?get(get(mapping,"keys"),key):NULL;
                    int code=mapped?json_object_get_int(mapped):alias(e->code);emitting=d;hlmo_keys_event(d->keys,e->code,code,e->value,now,hold,emit,home);emitting=NULL;
                }
            }if(size<0&&errno!=EAGAIN&&errno!=EINTR)d->dead=true;
        }
        now=now_sec();
        for(guint i=0;i<n;i++){
            Input *d=g_ptr_array_index(devs,i);if(d->dead)continue;int raw[HLMO_KEY_COUNT];size_t count;if(!held(d,raw,&count)){d->dead=true;continue;}
            bool physical[HLMO_KEY_COUNT]={0};for(size_t k=0;k<count;k++)physical[raw[k]]=true;
            if(d->grabbed){
                for(int k=0;k<HLMO_KEY_COUNT;k++)if(!physical[k]){d->blocked[k]=false;d->consumed[k]=false;}
                hlmo_keys_reconcile(d->keys,raw,count);
                if(learning(d))hlmo_keys_release(d->keys);
                else{emitting=d;hlmo_keys_tick(d->keys,now,hold,emit,home);emitting=NULL;}
            }else if(d->native_back>0&&now-d->native_back>=hold){if(physical[KEY_ESC]||physical[KEY_BACK])home();d->native_back=-1;}
        }
        /* Every sibling interface must be grabbed, quiet, and released before
         * learning is armed or a capture becomes committable. */
        g_mutex_lock(&remote_lock);expire();
        if(pending&&now>=json_object_get_double(get(pending,"quiet_until"))){
            bool found=false,quiet=true;
            for(guint i=0;i<n;i++){Input *d=g_ptr_array_index(devs,i);if(!matches(d,str(pending,"device")))continue;found=true;int raw[HLMO_KEY_COUNT];size_t count;if(d->dead||!d->grabbed||d->dropped||any(d->consumed)||!held(d,raw,&count)||count)quiet=false;}
            if(found&&quiet){if(str(pending,"raw"))ADD(pending,"released",BOOL(true));else{ADD(pending,"ready",BOOL(true));g_cond_broadcast(&armed);}}
        }g_mutex_unlock(&remote_lock);
    }
    g_ptr_array_set_size(devs,0);if(uinput>=0){ioctl(uinput,UI_DEV_DESTROY);close(uinput);uinput=-1;}g_thread_join(volume);g_async_queue_unref(volumes);volumes=NULL;g_hash_table_unref(pulses);pulses=NULL;return NULL;
}
void input_shutdown(void){g_mutex_lock(&remote_lock);g_clear_pointer(&pending,json_object_put);g_clear_pointer(&available,json_object_put);g_cond_broadcast(&armed);g_mutex_unlock(&remote_lock);}
