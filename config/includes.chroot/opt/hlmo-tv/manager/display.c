/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "manager.h"
static GMutex display_lock;
static char *preview_output,*preview_mode;
static double deadline;

static gint compare_string(gconstpointer a,gconstpointer b){return g_strcmp0(*(char *const*)a,*(char *const*)b);}
J *display_list(void){
    J *out=ARR();g_autoptr(GDir) dir=g_dir_open("/sys/class/drm",0,NULL);const char *name;
    g_autoptr(GPtrArray) names=g_ptr_array_new_with_free_func(g_free);
    while(dir&&(name=g_dir_read_name(dir)))if(g_str_has_prefix(name,"card")&&strchr(name,'-'))g_ptr_array_add(names,g_strdup(name));
    g_ptr_array_sort(names,compare_string);
    for(guint i=0;i<names->len;i++){
        name=g_ptr_array_index(names,i);
        g_autofree char *p=g_build_filename("/sys/class/drm",name,"status",NULL),*s=read_text(p);
        if(!s)continue;
        bool connected=EQ(g_strstrip(s),"connected");
        J *o=OBJ();ADD(o,"id",STR(name));ADD(o,"name",STR(strchr(name,'-')+1));ADD(o,"connected",BOOL(connected));
        J *modes=ARR();
        if(connected){g_autofree char *path=g_build_filename("/sys/class/drm",name,"modes",NULL),*data=read_text(path);g_autoptr(J) l=lines(data);g_autoptr(GHashTable) seen=g_hash_table_new(g_str_hash,g_str_equal);
            EACH(l,j){const char *v=sval(AT(l,j));if(v&&g_regex_match_simple("^[0-9]+x[0-9]+$",v,0,0)&&g_hash_table_add(seen,(gpointer)v))APP(modes,STR(v));}}
        ADD(o,"modes",modes);APP(out,o);
    }return out;
}
char *preferred_hdmi(void){
    g_autoptr(J) a=display_list();EACH(a,i){J *o=AT(a,i);const char *name=str(o,"name");if(boolean(o,"connected")&&name&&g_str_has_prefix(name,"HDMI"))return g_strdup(str(o,"id"));}return NULL;
}
static bool contains(J *a,const char *s){EACH(a,i)if(EQ(sval(AT(a,i)),s))return true;return false;}
static J *rates(const char *output){
    J *a=ARR();if(!output||EQ(output,"auto"))return a;
    g_autoptr(J) displays=display_list();const char *name=NULL;
    EACH(displays,i)if(EQ(str(AT(displays,i),"id"),output)&&boolean(AT(displays,i),"connected"))name=str(AT(displays,i),"name");
    if(!name)return a;
    g_autofree char *card=g_strndup(output,strcspn(output,"-")),*dev=g_build_filename("/dev/dri",card,NULL),*s=RUN(3,"modetest","-D",dev,"-c");
    if(!s)return a;
    g_autoptr(GRegex) connector=g_regex_new("^\\s*[0-9]+\\s+[0-9]+\\s+(?:connected|disconnected|unknown)\\s+(\\S+)",0,0,NULL);
    g_autoptr(GRegex) mode=g_regex_new("^\\s*#[0-9]+\\s+([0-9]+x[0-9]+)\\s+([0-9]+(?:\\.[0-9]+)?)",0,0,NULL);
    bool active=false;g_auto(GStrv) l=g_strsplit(s,"\n",-1);
    for(char **p=l;*p;p++){
        GMatchInfo *m=NULL;
        if(g_regex_match(connector,*p,0,&m)){g_autofree char *n=g_match_info_fetch(m,1);active=EQ(n,name);g_match_info_free(m);continue;}
        if(m)g_match_info_free(m);
        m=NULL;
        if(active&&g_regex_match(mode,*p,0,&m)){g_autofree char *res=g_match_info_fetch(m,1),*r=g_match_info_fetch(m,2);g_autofree char *value=g_strdup_printf("%s@%d",res,(int)(g_ascii_strtod(r,NULL)+.5));if(!contains(a,value))APP(a,STR(value));}
        if(m)g_match_info_free(m);
    }return a;
}
bool validate_display(const char *output,const char *mode){
    if(!output||!mode)return fail("Invalid display settings"),false;
    if(EQ(output,"auto")&&EQ(mode,"auto"))return true;
    g_autoptr(J) a=display_list();bool found=false,valid=true;
    EACH(a,i){J *o=AT(a,i);if(boolean(o,"connected")&&(EQ(output,"auto")||EQ(output,str(o,"id")))){found=true;if(!EQ(mode,"auto")&&!contains(get(o,"modes"),mode))valid=false;}}
    if(!found)return fail("Selected display is not connected"),false;
    if(!valid&&!EQ(output,"auto")){g_autoptr(J) r=rates(output);valid=contains(r,mode);}
    if(!valid)fail("Mode not available on selected display");
    return valid;
}
static void clear_preview(void){g_clear_pointer(&preview_output,g_free);g_clear_pointer(&preview_mode,g_free);deadline=0;}
bool preview_clear(void){g_mutex_lock(&display_lock);bool had=preview_output!=NULL;clear_preview();g_mutex_unlock(&display_lock);return had;}
bool preview_expired(void){g_mutex_lock(&display_lock);bool expired=deadline>0&&now_sec()>=deadline;if(expired)clear_preview();g_mutex_unlock(&display_lock);return expired;}
bool preview_target(char **out,char **mode){g_mutex_lock(&display_lock);bool found=preview_output!=NULL;*out=g_strdup(preview_output);*mode=g_strdup(preview_mode);g_mutex_unlock(&display_lock);return found;}
void preview_started(bool ok){g_mutex_lock(&display_lock);if(ok&&preview_output)deadline=now_sec()+20;else clear_preview();g_mutex_unlock(&display_lock);}
J *display_action(const char *action,J *data){
    g_mutex_lock(&display_lock);bool ok=true;
    if(EQ(action,"preview")){
        const char *out=required(data,"output"),*mode=required(data,"mode");
        if(preview_output){fail("A display change is already pending");ok=false;}
        else if(out&&mode&&validate_display(out,mode)){preview_output=g_strdup(out);preview_mode=g_strdup(mode);deadline=0;if(hlmo_transitions_put(transitions,"Display")){clear_preview();ok=false;}}
        else ok=false;
    }else if(EQ(action,"confirm")){
        if(!preview_output||!deadline||now_sec()>=deadline){fail("Display confirmation expired");ok=false;}
        else{g_autoptr(J) changes=OBJ();ADD(changes,"display",STR(preview_output));ADD(changes,"mode",STR(preview_mode));ok=config_merge(changes);if(ok)clear_preview();}
    }else if(EQ(action,"revert")){if(preview_output){clear_preview();ok=!hlmo_transitions_put(transitions,"Display");}}
    else if(action){fail("Unknown display operation");ok=false;}
    g_autoptr(J) c=ok?config_read():NULL;J *o=NULL;
    if(c){o=OBJ();ADD(o,"selected",copy(get(c,"display")));ADD(o,"mode",copy(get(c,"mode")));
        J *v=NULL;if(preview_output){v=OBJ();ADD(v,"output",STR(preview_output));ADD(v,"mode",STR(preview_mode));ADD(v,"deadline",deadline?json_object_new_double(deadline):NULL);}
        ADD(o,"preview",v);ADD(o,"remaining",INT(deadline>0?MAX(0,(int)(deadline-now_sec())):0));}
    g_mutex_unlock(&display_lock);
    if(o){ADD(o,"outputs",display_list());ADD(o,"rates",rates(str(c,"display")));}return o;
}
