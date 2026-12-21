/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "manager.h"
static GMutex audio_lock;
static bool have_previous,startup_pending=true;
static hlmo_volume previous;
static char event_id[32];
static J *last_headsets;
static char *startup_error,*route_error,*restore_error;
static void record_error(char **previous_error,const char *label,bool ok){
    if(ok){g_clear_pointer(previous_error,g_free);return;}
    const char *error=last_error();
    if(!EQ(*previous_error,error)){g_warning("%s: %s; keeping launcher running",label,error);g_free(*previous_error);*previous_error=g_strdup(error);}
}

static J *pulse_list(const char *kind){
    J *a=command_json(8,(const char*const[]){"pactl","--format=json","list",kind,NULL});
    if(!a||!json_object_is_type(a,json_type_array)){json_object_put(a);return fail("PulseAudio returned invalid %s data",kind);}
    EACH(a,i)if(!json_object_is_type(AT(a,i),json_type_object)||((EQ(kind,"sinks")||EQ(kind,"cards"))&&!str(AT(a,i),"name"))){json_object_put(a);return fail("PulseAudio returned invalid %s data",kind);}
    return a;
}
static bool is_headset(const char *name){return name&&(g_str_has_prefix(name,"bluez_sink.")||g_str_has_prefix(name,"bluez_output."));}
static bool contains(J *a,const char *s){EACH(a,i)if(EQ(sval(AT(a,i)),s))return true;return false;}
static J *find(J *a,const char *key,const char *s){EACH(a,i)if(EQ(str(AT(a,i),key),s))return AT(a,i);return NULL;}
static void add_output(J *a,const char *id,const char *label){J *o=OBJ();ADD(o,"id",STR(id));ADD(o,"label",STR(label));APP(a,o);}
static bool profile_ok(const char *name,J *p){
    const char *available=str(p,"available");J *a=get(p,"available");
    return (integer(p,"n_sinks")||integer(p,"sinks")||g_str_has_prefix(name,"output:"))&&!EQ(available,"no")&&!(a&&json_object_is_type(a,json_type_boolean)&&!boolean(p,"available"));
}
static J *ports(J *card){
    J *p=get(card,"ports");
    if(p&&json_object_is_type(p,json_type_array))return copy(p);
    J *a=ARR();
    if(p&&json_object_is_type(p,json_type_object)){json_object_object_foreach(p,key,value){J *o=copy(value);if(o&&json_object_is_type(o,json_type_object)){ADD(o,"name",STR(key));APP(a,o);}else json_object_put(o);}}return a;
}
static J *outputs(void){
    g_autoptr(J) cards=pulse_list("cards"),sinks=pulse_list("sinks");if(!cards||!sinks)return NULL;
    J *out=ARR();add_output(out,"auto","Automatic · headphones, HDMI, then speakers");
    EACH(cards,i){
        J *c=AT(cards,i),*profiles=get(c,"profiles");const char *name=str(c,"name"),*desc=str(get(c,"properties"),"device.description");if(!name||!profiles||!json_object_is_type(profiles,json_type_object))continue;
        if(!desc)desc=name;
        const char *analog=NULL;
        json_object_object_foreach(profiles,key,value){if(profile_ok(key,value)){
            g_autofree char *id=g_strdup_printf("%s/%s",name,key),*label=g_strdup_printf("%s · %s",desc,str(value,"description")?str(value,"description"):key);add_output(out,id,label);
        }if(g_str_has_prefix(key,"output:analog-stereo")&&(key[20]=='\0'||key[20]=='+'))analog=key;}
        g_autoptr(J) p=ports(c);
        EACH(p,j){
            J *port=AT(p,j);const char *n=str(port,"name"),*d=str(port,"description");if(!n)continue;
            g_autofree char *lower=g_ascii_strdown(d?d:n,-1);if(!strstr(lower,"speaker")&&!strstr(n,"speaker"))continue;
            J *supported=get(port,"profiles");const char *profile=NULL;
            EACH(supported,k){const char *v=sval(AT(supported,k));if(v&&get(profiles,v)&&(EQ(v,analog)||g_str_has_prefix(v,"HiFi"))){profile=v;break;}}
            if(!profile)profile=analog;
            if(profile){g_autofree char *id=g_strdup_printf("%s/%s/%s",name,profile,n),*label=g_strdup_printf("Laptop speakers · %s",d?d:"Stereo");add_output(out,id,label);break;}
        }
    }
    EACH(sinks,i){J *s=AT(sinks,i);const char *name=str(s,"name");if(name)add_output(out,name,str(s,"description")?str(s,"description"):name);}
    return out;
}
static char *select_auto(J *sinks,J *cards){
    EACH(sinks,i)if(is_headset(str(AT(sinks,i),"name")))return g_strdup(str(AT(sinks,i),"name"));
    g_autofree char *hdmi=preferred_hdmi();
    if(hdmi){
        EACH(cards,i){J *c=AT(cards,i);g_autoptr(J) p=ports(c);EACH(p,j){J *port=AT(p,j);const char *n=str(port,"name");if(n&&strstr(n,"hdmi")&&(EQ(str(port,"availability"),"available")||EQ(str(port,"availability"),"yes"))){J *a=get(port,"profiles");EACH(a,k){const char *v=sval(AT(a,k));if(v&&g_str_has_prefix(v,"output:")&&!strchr(v,'+')&&str(c,"name"))return g_strdup_printf("%s/%s",str(c,"name"),v);}}}}
        EACH(cards,i){J *c=AT(cards,i),*p=get(c,"profiles");if(!p||!json_object_is_type(p,json_type_object))continue;json_object_object_foreach(p,k,v){if(g_str_has_prefix(k,"output:hdmi")&&!strchr(k,'+')&&profile_ok(k,v)&&str(c,"name"))return g_strdup_printf("%s/%s",str(c,"name"),k);}}
        EACH(sinks,i){const char *s=str(AT(sinks,i),"name");if(s&&strstr(s,"hdmi"))return g_strdup(s);}
    }
    g_autoptr(J) a=outputs();EACH(a,i){const char *l=str(AT(a,i),"label");if(l&&g_str_has_prefix(l,"Laptop speakers ·"))return g_strdup(str(AT(a,i),"id"));}
    return g_strdup("");
}
static bool configure(const char *choice){
    g_autoptr(J) c=config_read(),sinks=pulse_list("sinks"),cards=pulse_list("cards");if(!c||!sinks||!cards)return false;
    const char *pref=choice?choice:str(c,"audio");g_autofree char *selected=EQ(pref,"auto")?select_auto(sinks,cards):g_strdup(pref);
    if(!selected||!*selected)return true;
    g_auto(GStrv) fields=g_strsplit(selected,"/",3);const char *port=NULL;
    if(fields[1]){
        J *card=find(cards,"name",fields[0]);if(!card)return true;port=fields[2];
        if(!EQ(str(card,"active_profile"),fields[1])&&!CMD(8,"pactl","set-card-profile",fields[0],fields[1]))return false;
        g_clear_pointer(&sinks,json_object_put);sinks=pulse_list("sinks");if(!sinks)return false;
        const char *sink=NULL;
        EACH(sinks,i){J *s=AT(sinks,i);J *idx=get(s,"card");if(idx&&EQ(json_object_get_string(idx),json_object_get_string(get(card,"index")))){sink=str(s,"name");break;}
            const char *n=str(s,"name");if(n&&(g_str_has_prefix(fields[0],"alsa_card.")||g_str_has_prefix(fields[0],"bluez_card."))){bool bt=g_str_has_prefix(fields[0],"bluez_card.");g_autofree char *prefix=g_strdup_printf("%s%s.",bt?"bluez_sink.":"alsa_output.",fields[0]+(bt?11:10));if(g_str_has_prefix(n,prefix)){sink=n;break;}}
        }
        if(!sink)return fail("The selected audio profile did not expose a playback device"),false;
        g_free(selected);selected=g_strdup(sink);
    }else if(!find(sinks,"name",selected))return true;
    if(port&&!CMD(8,"pactl","set-sink-port",selected,port))return false;
    if(!CMD(8,"pactl","set-default-sink",selected))return false;
    g_autoptr(J) streams=pulse_list("sink-inputs");EACH(streams,i){g_autofree char *id=g_strdup_printf("%"G_GINT64_FORMAT,integer(AT(streams,i),"index"));CMD(8,"pactl","move-sink-input",id,selected);}
    return true;
}
static J *volume_json(hlmo_volume v){
    J *o=OBJ();ADD(o,"available",BOOL(v.available));ADD(o,"level",v.available?INT(v.level):NULL);ADD(o,"muted",BOOL(v.muted>0));ADD(o,"fixed",BOOL(v.fixed>0));ADD(o,"event",STR(event_id));return o;
}
static void publish_volume(hlmo_volume v,bool action){
    bool changed=hlmo_volume_changed(have_previous?&previous:NULL,&v,action);
    if(changed)g_snprintf(event_id,sizeof event_id,"%"G_GINT64_FORMAT,g_get_monotonic_time());
    g_autofree char *p=feedback_path("volume.json");
    if(have_previous&&!changed&&!memcmp(&previous,&v,sizeof v)&&g_file_test(p,G_FILE_TEST_EXISTS))return;
    g_autoptr(J) o=volume_json(v);if(write_json(p,o,0644,false)){previous=v;have_previous=true;}
}
J *volume_read(void){g_autofree char *path=feedback_path("volume.json");J *o=load_json(path);if(o)return o;g_mutex_lock(&audio_lock);o=volume_json((hlmo_volume){0,-1,0,0});g_mutex_unlock(&audio_lock);return o;}
static J *mixer(const char *action){
    g_autoptr(J) c=config_read();if(!c)return NULL;
    hlmo_volume v={.available=0,.level=-1,.muted=0,.fixed=boolean(c,"fixed")};
    g_autofree char *volume=RUN(8,"pactl","get-sink-volume","@DEFAULT_SINK@"),*mute=RUN(8,"pactl","get-sink-mute","@DEFAULT_SINK@");
    char *end=volume?strchr(volume,'%'):NULL;
    if(end&&mute){
        char *start=end;while(start>volume&&g_ascii_isdigit(start[-1]))start--;
        if(start<end){
            long raw_level=strtol(start,NULL,10);v.available=1;v.level=(int)CLAMP(raw_level,0,100);v.muted=strstr(mute,"yes")!=NULL;bool ok=true;
            if(v.fixed){if(raw_level!=100)ok=CMD(8,"pactl","set-sink-volume","@DEFAULT_SINK@","100%");if(ok&&v.muted)ok=CMD(8,"pactl","set-sink-mute","@DEFAULT_SINK@","0");v.level=100;v.muted=0;}
            else if(EQ(action,"mute")){v.muted=!v.muted;ok=CMD(8,"pactl","set-sink-mute","@DEFAULT_SINK@",v.muted?"1":"0");}
            else if(EQ(action,"up")||EQ(action,"down")){v.level=CLAMP(v.level+(EQ(action,"up")?5:-5),0,100);g_autofree char *s=g_strdup_printf("%d%%",v.level);ok=CMD(8,"pactl","set-sink-volume","@DEFAULT_SINK@",s);}
            if(!ok)v.available=0;
        }
    }
    if(!v.available&&action)return fail("No adjustable playback mixer available");
    publish_volume(v,action!=NULL);
    if(v.available&&action&&!v.fixed){g_autoptr(J) change=OBJ();ADD(change,"volume",INT(v.level));ADD(change,"muted",BOOL(v.muted));config_merge(change);}
    J *o=volume_json(v);ADD(o,"control",STR("Playback output"));return o;
}
J *audio_action(const char *action,J *data){
    g_mutex_lock(&audio_lock);bool ok=true;
    const char *mix=NULL;
    if(EQ(action,"fixed")){ok=json_object_is_type(get(data,"on"),json_type_boolean)&&config_save("fixed",BOOL(boolean(data,"on")));}
    else if(EQ(action,"output")){
        const char *out=required(data,"output");g_autoptr(J) a=outputs();
        if(out&&find(a,"id",out)){ok=configure(out)&&config_save("audio",STR(out));if(ok){g_autofree char *path=base_path("static/sounds/output.wav");CMD(5,"paplay",path);}}
        else{fail("Audio output unavailable");ok=false;}
    }else if(EQ(action,"up")||EQ(action,"down")||EQ(action,"mute"))mix=action;
    else if(action){ok=false;fail("Invalid audio action");}
    J *o=ok?mixer(mix):NULL;
    if(o){g_autoptr(J) c=config_read();ADD(o,"selected",STR(str(c,"audio")));J *a=outputs();ADD(o,"outputs",a?a:ARR());}
    g_mutex_unlock(&audio_lock);return o;
}
void audio_restore_route(void){g_mutex_lock(&audio_lock);record_error(&restore_error,"Audio routing",configure(NULL));g_mutex_unlock(&audio_lock);}
static void startup_locked(void){bool ok=configure(NULL);g_autoptr(J) c=config_read();
    if(ok&&c&&get(c,"volume")&&!boolean(c,"fixed")){
        g_autofree char *s=g_strdup_printf("%d%%",(int)CLAMP(integer(c,"volume"),0,100));
        ok=CMD(8,"pactl","set-sink-volume","@DEFAULT_SINK@",s)&&CMD(8,"pactl","set-sink-mute","@DEFAULT_SINK@",boolean(c,"muted")?"1":"0");
    }
    startup_pending=!ok;record_error(&startup_error,"Audio startup",ok);
}
void audio_startup(void){g_mutex_lock(&audio_lock);startup_locked();g_mutex_unlock(&audio_lock);}
void audio_poll(void){
    g_mutex_lock(&audio_lock);
    if(startup_pending)startup_locked();
    if(!startup_pending){
        g_autoptr(J) s=pulse_list("sinks");
        bool ok=s!=NULL;
        if(s){
            if(!last_headsets)last_headsets=ARR();
            g_autoptr(J) current=ARR();const char *new_headset=NULL;
            EACH(s,i){const char *name=str(AT(s,i),"name");if(is_headset(name)){APP(current,STR(name));if(!contains(last_headsets,name))new_headset=name;}}
            if(new_headset||!json_object_equal(current,last_headsets)){
                ok=configure(new_headset);
                if(ok){g_clear_pointer(&last_headsets,json_object_put);last_headsets=g_steal_pointer(&current);}
            }
        }
        record_error(&route_error,"Bluetooth audio routing",ok);
    }
    g_autoptr(J) v=mixer(NULL);g_mutex_unlock(&audio_lock);
}
void audio_shutdown(void){g_mutex_lock(&audio_lock);g_clear_pointer(&last_headsets,json_object_put);g_clear_pointer(&startup_error,g_free);g_clear_pointer(&route_error,g_free);g_clear_pointer(&restore_error,g_free);g_mutex_unlock(&audio_lock);}
void audio_volume_key(const char *action){g_mutex_lock(&audio_lock);g_autoptr(J) v=mixer(action);g_mutex_unlock(&audio_lock);}
