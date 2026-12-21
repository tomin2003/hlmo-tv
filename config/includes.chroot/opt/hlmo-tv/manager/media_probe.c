/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "manager.h"
#include <gst/gst.h>
static GMutex media_lock;
static J *report;
static bool disabled(const char *factory){
    const char *rank=g_getenv("GST_PLUGIN_FEATURE_RANK");if(!rank)return false;
    g_auto(GStrv) pairs=g_strsplit(rank,",",-1);
    for(char **p=pairs;*p;++p){g_auto(GStrv) kv=g_strsplit(*p,":",2);if(EQ(kv[0],factory)&&kv[1]&&(EQ(kv[1],"0")||!g_ascii_strcasecmp(kv[1],"none")))return true;}return false;
}
static bool frame(const char *sample,const char *parser,const char *factory){
    /* Assemble only trusted, registry-provided factory names. */
    g_autofree char *description=*parser?g_strdup_printf("filesrc name=source ! matroskademux ! %s ! %s ! fakesink name=sink sync=false enable-last-sample=true",parser,factory):g_strdup_printf("filesrc name=source ! matroskademux ! %s ! fakesink name=sink sync=false enable-last-sample=true",factory);
    GError *error=NULL;GstElement *pipeline=gst_parse_launch(description,&error);bool ok=false;
    if(pipeline&&!error){
        GstElement *source=gst_bin_get_by_name(GST_BIN(pipeline),"source"),*sink=gst_bin_get_by_name(GST_BIN(pipeline),"sink");
        if(source&&sink){g_object_set(source,"location",sample,NULL);if(gst_element_set_state(pipeline,GST_STATE_PLAYING)!=GST_STATE_CHANGE_FAILURE){
            GstBus *bus=gst_element_get_bus(pipeline);GstMessage *message=bus?gst_bus_timed_pop_filtered(bus,2*GST_SECOND,GST_MESSAGE_ERROR|GST_MESSAGE_EOS):NULL;
            if(message&&GST_MESSAGE_TYPE(message)==GST_MESSAGE_EOS){GstSample *last=NULL;g_object_get(sink,"last-sample",&last,NULL);ok=last!=NULL;if(last)gst_sample_unref(last);}
            if(message)gst_message_unref(message);
            if(bus)gst_object_unref(bus);
        }}
        if(source)gst_object_unref(source);
        if(sink)gst_object_unref(sink);
    }
    if(pipeline){gst_element_set_state(pipeline,GST_STATE_NULL);gst_object_unref(pipeline);}g_clear_error(&error);return ok;
}
static gint rank_order(gconstpointer a,gconstpointer b){
    guint x=gst_plugin_feature_get_rank(GST_PLUGIN_FEATURE(a)),y=gst_plugin_feature_get_rank(GST_PLUGIN_FEATURE(b));
    if(x!=y)return x>y?-1:1;
    return g_strcmp0(gst_plugin_feature_get_name(GST_PLUGIN_FEATURE(a)),gst_plugin_feature_get_name(GST_PLUGIN_FEATURE(b)));
}
int media_probe_main(void){
    gst_init(NULL,NULL);
    struct {const char *family,*mime,*parser;} formats[]={{"h264","video/x-h264","h264parse"},{"hevc","video/x-h265","h265parse"},{"vp8","video/x-vp8",""},{"vp9","video/x-vp9","vp9parse"},{"av1","video/x-av1","av1parse"},{"mpeg2","video/mpeg,mpegversion=(int)2","mpegvideoparse"}};
    GList *features=gst_registry_get_feature_list(gst_registry_get(),GST_TYPE_ELEMENT_FACTORY);features=g_list_sort(features,rank_order);
    g_autofree char *samples=base_path("media-samples");
    for(size_t i=0;i<G_N_ELEMENTS(formats);i++){
        GstCaps *caps=gst_caps_from_string(formats[i].mime);
        g_autoptr(GDir) dir=g_dir_open(samples,0,NULL);const char *name;
        while(dir&&(name=g_dir_read_name(dir)))if(g_str_has_prefix(name,formats[i].family)&&g_str_has_suffix(name,".mkv")){
            g_autofree char *sample=g_build_filename(samples,name,NULL),*stem=g_strndup(name,strlen(name)-4);
            for(GList *p=features;p;p=p->next){
                GstElementFactory *f=GST_ELEMENT_FACTORY(p->data);const char *klass=gst_element_factory_get_metadata(f,GST_ELEMENT_METADATA_KLASS),*plugin=gst_plugin_feature_get_plugin_name(GST_PLUGIN_FEATURE(f)),*factory=gst_plugin_feature_get_name(GST_PLUGIN_FEATURE(f));
                if(!klass||!strstr(klass,"Decoder")||(!strstr(klass,"Hardware")&&!EQ(plugin,"va")&&!EQ(plugin,"vaapi")&&!EQ(plugin,"nvcodec")&&!EQ(plugin,"v4l2codecs")&&!EQ(plugin,"vulkan"))||disabled(factory)||(EQ(plugin,"vaapi")&&EQ(g_getenv("WEBKIT_GST_ENABLE_LEGACY_VAAPI"),"0"))||!gst_element_factory_can_sink_any_caps(f,caps)||!g_regex_match_simple("^[a-zA-Z0-9_]+$",factory,0,0))continue;
                if(frame(sample,formats[i].parser,factory)){g_autoptr(J) a=ARR();APP(a,STR(stem));APP(a,STR(factory));g_print("%s\n",json_object_to_json_string_ext(a,JSON_C_TO_STRING_PLAIN));fflush(stdout);break;}
            }
        }gst_caps_unref(caps);
    }
    gst_plugin_feature_list_free(features);gst_deinit();return 0;
}
static J *gpu_devices(void){
    J *a=ARR();g_autoptr(GDir) dir=g_dir_open("/sys/class/drm",0,NULL);const char *name;
    while(dir&&(name=g_dir_read_name(dir)))if(g_str_has_prefix(name,"renderD")){
        g_autofree char *driver=g_build_filename("/sys/class/drm",name,"device","driver",NULL),*vendor=g_build_filename("/sys/class/drm",name,"device","vendor",NULL),*resolved=realpath(driver,NULL),*v=read_text(vendor);
        if(!resolved||!v)continue;
        g_strstrip(v);g_autofree char *base=g_path_get_basename(resolved),*label=g_strdup_printf("%s · %s · %s",EQ(v,"0x8086")?"Intel":EQ(v,"0x1002")?"AMD":EQ(v,"0x10de")?"NVIDIA":v,base,name);APP(a,STR(label));
    }return a;
}
void media_configure(void){
    g_setenv("GST_VA_ALL_DRIVERS","1",FALSE);g_setenv("GST_VAAPI_ALL_DRIVERS","1",FALSE);
    g_autofree char *exe=base_path("native/build/hlmo-tv"),*out=RUN(30,"timeout","--kill-after=2s","25s","runuser","-u","hlmo-browser","--","env","HOME=/var/lib/hlmo-tv/data","XDG_DATA_HOME=/var/lib/hlmo-tv/data","XDG_CACHE_HOME=/var/lib/hlmo-tv/cache","XDG_CONFIG_HOME=/var/lib/hlmo-tv/config","XDG_RUNTIME_DIR=/run/hlmo-browser",exe,"--media-probe");
    g_autoptr(J) l=lines(out);J *profiles=OBJ();
    GString *ranks=g_string_new("hlsdemux2:0,hlsdemux:300");g_autoptr(GHashTable) seen=g_hash_table_new_full(g_str_hash,g_str_equal,g_free,NULL);
    EACH(l,i){
        g_autoptr(J) item=parse(sval(AT(l,i)));if(!item||!json_object_is_type(item,json_type_array)||LEN(item)!=2)continue;
        const char *stem=sval(AT(item,0)),*factory=sval(AT(item,1));if(!stem||!factory||!g_regex_match_simple("^[a-zA-Z0-9_-]+$",stem,0,0)||!g_regex_match_simple("^[a-zA-Z0-9_]+$",factory,0,0))continue;
        g_autofree char *filename=g_strdup_printf("media-samples/%s.mkv",stem),*file=base_path(filename);if(!g_file_test(file,G_FILE_TEST_IS_REGULAR))continue;
        ADD(profiles,stem,STR(factory));if(g_hash_table_add(seen,g_strdup(factory)))g_string_append_printf(ranks,",%s:320",factory);
        if(g_str_has_prefix(factory,"vaapi"))g_setenv("WEBKIT_GST_ENABLE_LEGACY_VAAPI","1",FALSE);
    }
    const char *admin=g_getenv("GST_PLUGIN_FEATURE_RANK");if(admin&&*admin)g_string_append_printf(ranks,",%s",admin);g_setenv("GST_PLUGIN_FEATURE_RANK",ranks->str,TRUE);g_string_free(ranks,TRUE);
    g_mutex_lock(&media_lock);g_clear_pointer(&report,json_object_put);report=OBJ();ADD(report,"devices",gpu_devices());ADD(report,"profiles",profiles);ADD(report,"complete",BOOL(out!=NULL));g_print("Hardware playback: %s\n",json_object_to_json_string(report));g_mutex_unlock(&media_lock);
}
J *media_status(void){g_mutex_lock(&media_lock);J *o=copy(report);g_mutex_unlock(&media_lock);if(!o){o=OBJ();ADD(o,"devices",ARR());ADD(o,"profiles",OBJ());ADD(o,"complete",BOOL(false));}return o;}
void media_publish(const char *url){
    g_autoptr(J) state=media_status(),out=OBJ();J *profiles=get(state,"profiles"),*a=ARR();
    if(profiles&&json_object_is_type(profiles,json_type_object)){json_object_object_foreach(profiles,key,value){(void)value;APP(a,STR(key));}}
    ADD(out,"profiles",a);
    g_autoptr(GUri) u=url&&*url?g_uri_parse(url,G_URI_FLAGS_NONE,NULL):NULL;
    g_autofree char *origin=NULL;if(u&&g_uri_get_host(u)&&g_uri_get_scheme(u)){
        const char *host=g_uri_get_host(u);g_autofree char *h=strchr(host,':')?g_strdup_printf("[%s]",host):g_strdup(host);
        int port=g_uri_get_port(u);origin=port<0?g_strdup_printf("%s://%s",g_uri_get_scheme(u),h):g_strdup_printf("%s://%s:%d",g_uri_get_scheme(u),h,port);
    }
    ADD(out,"jellyfin",STR(origin));g_autofree char *path=feedback_path("media.json");if(!write_json(path,out,0644,false))g_warning("Media feedback: %s",last_error());
}
void media_shutdown(void){g_mutex_lock(&media_lock);g_clear_pointer(&report,json_object_put);g_mutex_unlock(&media_lock);}
