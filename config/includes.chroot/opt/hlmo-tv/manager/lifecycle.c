/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "manager.h"
#include <pwd.h>
#include <grp.h>
#include <fcntl.h>
#include <sys/wait.h>

static GMutex recovery_lock;
static J *recovery;
static GPid browser,compositor;
static int browser_log=-1;
static uid_t browser_uid;
static gid_t browser_gid,*groups;
static int group_count;
static char **browser_env;
static char *active;
static GString *logbuf;
static GThread *audio_thread;

static const char HOME_URL[]="http://127.0.0.1:8080/";
static void set_recovery(const char *app,const char *title,const char *detail,const char *category){
    g_mutex_lock(&recovery_lock);g_clear_pointer(&recovery,json_object_put);recovery=OBJ();
    if(app){ADD(recovery,"app",STR(app));ADD(recovery,"title",STR(title));ADD(recovery,"detail",STR(detail));ADD(recovery,"category",STR(category));}
    g_mutex_unlock(&recovery_lock);
}
J *recovery_status(void){g_mutex_lock(&recovery_lock);J *o=recovery?copy(recovery):OBJ();g_mutex_unlock(&recovery_lock);return o;}
bool launch_app(const char *name){
    g_autoptr(J) apps=apps_config();if(!name||!get(apps,name))return fail("Unknown application"),false;
    int code=hlmo_transitions_put(transitions,name);if(code)return fail("Application queue is full"),false;return true;
}
static void child_setup(gpointer unused){
    (void)unused;
    if(setsid()<0||setgroups(group_count,groups)<0||setgid(browser_gid)<0||setuid(browser_uid)<0)_exit(126);
}
static bool browser_env_init(void){
    struct passwd *pw=getpwnam("hlmo-browser");if(!pw)return fail("hlmo-browser account missing"),false;
    browser_uid=pw->pw_uid;browser_gid=pw->pw_gid;group_count=1;gid_t dummy;getgrouplist("hlmo-browser",browser_gid,&dummy,&group_count);
    if(group_count<=0||group_count>1024)return false;
    groups=g_new(gid_t,group_count);if(getgrouplist("hlmo-browser",browser_gid,groups,&group_count)<0)return false;
    browser_env=g_get_environ();
    const char *pairs[][2]={{"HOME","/var/lib/hlmo-tv/data"},{"XDG_DATA_HOME","/var/lib/hlmo-tv/data"},{"XDG_CACHE_HOME","/var/lib/hlmo-tv/cache"},{"XDG_CONFIG_HOME","/var/lib/hlmo-tv/config"},{"XDG_RUNTIME_DIR","/run/hlmo-browser"},{"DBUS_SESSION_BUS_ADDRESS","unix:path=/run/hlmo-browser/bus"}};
    for(size_t i=0;i<G_N_ELEMENTS(pairs);i++)browser_env=g_environ_setenv(browser_env,pairs[i][0],pairs[i][1],TRUE);
    return true;
}
static bool spawn(const char *const *argv,GPid *child,int *stderr_fd){
    g_autoptr(GError) e=NULL;
    GSpawnFlags flags=G_SPAWN_SEARCH_PATH_FROM_ENVP|G_SPAWN_DO_NOT_REAP_CHILD;
    if(!stderr_fd)flags|=G_SPAWN_STDERR_TO_DEV_NULL;
    bool ok=g_spawn_async_with_pipes(NULL,(char**)argv,browser_env,flags,child_setup,NULL,child,NULL,NULL,stderr_fd,&e);
    if(ok&&stderr_fd){int f=fcntl(*stderr_fd,F_GETFL);if(f>=0)fcntl(*stderr_fd,F_SETFL,f|O_NONBLOCK);}
    if(!ok)g_warning("Unable to start browser component: %s",argv[0]);
    return ok;
}
static bool exited(GPid *p){
    if(!*p)return true;
    int status;pid_t r=waitpid(*p,&status,WNOHANG);
    if(r==*p||(r<0&&errno==ECHILD)){g_spawn_close_pid(*p);*p=0;return true;}return false;
}
static void terminate(GPid *p){
    if(!*p)return;
    kill(-*p,SIGTERM);kill(*p,SIGTERM);double until=now_sec()+3;
    while(!exited(p)&&now_sec()<until)g_usleep(50000);
    if(*p){kill(-*p,SIGKILL);kill(*p,SIGKILL);while(waitpid(*p,NULL,0)<0&&errno==EINTR){}g_spawn_close_pid(*p);*p=0;}
}
static void close_browser(void){
    terminate(&browser);terminate(&compositor);
    if(browser_log>=0){close(browser_log);browser_log=-1;}if(logbuf)g_string_truncate(logbuf,0);
}
static char *home_query(const char *query){return g_strdup_printf("%s%s",HOME_URL,query?query:"");}
static bool start(const char *url,const char *out,const char *mode){
    close_browser();g_autoptr(J) c=config_read();if(!c)return false;
    g_autofree char *hdmi=NULL;const char *output=out?out:str(c,"display");if(!out&&EQ(output,"auto")){hdmi=preferred_hdmi();if(hdmi)output=hdmi;}
    if(!mode)mode=str(c,"mode");
    if(!output||!mode)return false;
    browser_env=g_environ_unsetenv(browser_env,"COG_PLATFORM_DRM_VIDEO_MODE");
    browser_env=g_environ_unsetenv(browser_env,"WAYLAND_DISPLAY");
    browser_env=g_environ_unsetenv(browser_env,"ALSA_CONFIG_PATH");
    const char *alsa=g_getenv("ALSA_CONFIG_PATH");if(alsa)browser_env=g_environ_setenv(browser_env,"ALSA_CONFIG_PATH",alsa,TRUE);
    const char *platform="--platform=drm";bool wl=false;
    if(!EQ(output,"auto")){
        if(!validate_display(output,mode))return false;
        browser_env=g_environ_setenv(browser_env,"WAYLAND_DISPLAY","hlmo-wayland",TRUE);browser_env=g_environ_setenv(browser_env,"COG_PLATFORM_WL_VIEW_FULLSCREEN","1",TRUE);browser_env=g_environ_setenv(browser_env,"LIBSEAT_BACKEND","seatd",TRUE);
        if(!CMD(5,"systemctl","start","seatd.service"))return false;
        g_autoptr(J) displays=display_list();g_autofree char *card=g_strndup(output,strcspn(output,"-"));
        GString *ini=g_string_new("[core]\nidle-time=0\n[keyboard]\nrepeat-delay=500\nrepeat-rate=6\n");
        EACH(displays,i){J *d=AT(displays,i);const char *id=str(d,"id");if(!id)continue;g_autofree char *cname=g_strndup(id,strcspn(id,"-"));if(!EQ(card,cname))continue;
            g_string_append_printf(ini,"\n[output]\nname=%s\nmode=%s\n",str(d,"name"),EQ(id,output)?EQ(mode,"auto")?"preferred":mode:"off");
        }
        bool ok=write_data("/run/hlmo-weston.ini",ini->str,0644,false);g_string_free(ini,TRUE);if(!ok)return false;
        unlink("/run/hlmo-browser/hlmo-wayland");g_autofree char *device=g_strdup_printf("--drm-device=%s",card);
        if(!spawn((const char*const[]){"weston","--backend=drm","--shell=kiosk-shell.so","--socket=hlmo-wayland","--config=/run/hlmo-weston.ini",device,"--continue-without-input",NULL},&compositor,NULL))return false;
        for(int i=0;i<40;i++){if(exited(&compositor)||stopping)return false;if(g_file_test("/run/hlmo-browser/hlmo-wayland",G_FILE_TEST_EXISTS)){wl=true;break;}g_usleep(150000);}
        if(!wl)return false;
        platform="--platform=wl";
    }else if(!EQ(mode,"auto")){
        if(!validate_display(output,mode))return false;
        browser_env=g_environ_setenv(browser_env,"COG_PLATFORM_DRM_VIDEO_MODE",mode,TRUE);
    }
    const char *args[16]={"cog",platform};size_t count=2;if(!wl)args[count++]="--platform-params=renderer=gles";
    g_autofree char *agent=g_strdup_printf("--user-agent=%s",user_agent);
    args[count++]="--web-extensions-dir=/opt/hlmo-tv/extensions";args[count++]="--cookie-jar=sqlite:/var/lib/hlmo-tv/data/cookies.sqlite";args[count++]=agent;args[count++]="--bg-color=#111820ff";args[count++]="--webprocess-failure=exit";args[count++]=url;args[count]=NULL;
    g_print("Starting Cog %s output %s mode %s\n",platform,output,mode);
    if(!spawn(args,&browser,&browser_log))return false;
    for(int i=0;i<20&&!stopping;i++){if(exited(&browser))return false;g_usleep(100000);}return browser!=0;
}
static bool safe_start(const char *url,const char *out,const char *mode){
    bool ok=start(url,out,mode);if(!ok)close_browser();return ok;
}
static bool cogctl(const char *url){
    return CMD(5,"runuser","-u","hlmo-browser","--","env","HOME=/var/lib/hlmo-tv/data","XDG_RUNTIME_DIR=/run/hlmo-browser","DBUS_SESSION_BUS_ADDRESS=unix:path=/run/hlmo-browser/bus","cogctl","open",url);
}
static void set_active(const char *name){g_free(active);active=g_strdup(name);}
static bool show_error(const char *name,const char *title,const char *detail,const char *category){
    set_recovery(name,title,detail,category);set_active("Home");
    g_warning("Application recovery: %s: %s",name,title);g_autofree char *url=home_query("?recovery=1");
    return cogctl(url)||safe_start(url,NULL,NULL)||safe_start(url,"auto","auto");
}
static bool navigate(const char *name){
    if(EQ(name,"Power")){set_active("Home");g_autofree char *url=home_query("?power=1");return cogctl(url)||safe_start(url,NULL,NULL)||safe_start(url,"auto","auto");}
    if(EQ(name,"Home")){set_active("Home");set_recovery(NULL,NULL,NULL,NULL);return cogctl(HOME_URL)||safe_start(HOME_URL,NULL,NULL)||safe_start(HOME_URL,"auto","auto");}
    g_autoptr(J) c=config_read(),apps=apps_config();if(!c||!apps)return false;
    const char *url=EQ(name,"Jellyfin")?str(c,"jellyfin"):str(get(apps,name),"url");
    if(EQ(name,"Jellyfin")&&(!url||!*url))return show_error(name,"Set up Jellyfin","Enter your server address in Applications.","apps");
    g_autofree char *s=check_url(url);
    if(!s){g_autofree char *err=g_strdup(last_error());g_autoptr(J) state=network_indicators();bool offline=!boolean(state,"wifi")&&!boolean(state,"ethernet");g_autofree char *title=offline?g_strdup("No network connection"):g_strdup_printf("Cannot connect to %s",name);return show_error(name,title,err,offline?"network":EQ(name,"Jellyfin")?"apps":"network");}
    if(EQ(name,"Jellyfin"))media_publish(url);
    set_active(name);g_print("Navigating to %s\n",name);
    return cogctl(url)||show_error(name,"Could not open application","Browser navigation failed.","network");
}
static bool browser_messages(void){
    if(browser_log<0)return true;
    char chunk[4096];ssize_t n;
    while((n=read(browser_log,chunk,sizeof chunk))>0){
        g_string_append_len(logbuf,chunk,n);
        char *end;
        while((end=memchr(logbuf->str,'\n',logbuf->len))){
            *end=0;size_t len=(size_t)(end-logbuf->str);
            bool error=strstr(logbuf->str,"> Page load error:")||strstr(logbuf->str,"> TLS Error:")||strstr(logbuf->str,"> Crash!:")||strstr(logbuf->str,"> Out of memory!:");
            bool graphics=strstr(logbuf->str,"eglInitialize")||strstr(logbuf->str,"gbm_create")||strstr(logbuf->str,"drmModeSetCrtc")||strstr(logbuf->str,"failed to initialize");
            g_string_erase(logbuf,0,len+1);
            if(graphics)g_warning("Graphics initialization warning: check DRM connector, device access and driver.");
            if(error&&!EQ(active,"Home")){g_autofree char *name=g_strdup(active);return show_error(name,"Connection interrupted","Browser reported a navigation failure.","network");}
        }
        if(logbuf->len>16384)g_string_truncate(logbuf,0);
    }return true;
}
static gpointer audio_monitor(gpointer unused){(void)unused;audio_startup();while(!stopping){audio_poll();for(int i=0;i<20&&!stopping;i++)g_usleep(100000);}return NULL;}
int lifecycle_run(void){
    if(!browser_env_init()){g_warning("Browser account unavailable");g_free(groups);return 1;}
    /* Media probing may mutate plugin rank environment. Run before starting
     * request/input threads, then copy the amended environment into Cog. */
    g_strfreev(browser_env);browser_env=NULL;g_free(groups);groups=NULL;media_configure();
    if(!browser_env_init())return 1;
    g_autoptr(J) cfg=config_read();if(!cfg){g_warning("%s",last_error());g_strfreev(browser_env);g_free(groups);return 1;}
    publish_clock();media_publish(str(cfg,"jellyfin"));
    g_autoptr(J) ssh_data=OBJ();ADD(ssh_data,"on",BOOL(boolean(cfg,"ssh")));g_autoptr(J) ssh=ssh_action("toggle",ssh_data);if(!ssh)g_warning("SSH startup failed: %s",last_error());
    if(http_start(8080)!=0){g_warning("Cannot start local API server");g_strfreev(browser_env);g_free(groups);media_shutdown();return 1;}
    GThread *input=g_thread_new("input",input_worker,NULL);audio_thread=g_thread_new("audio-monitor",audio_monitor,NULL);
    logbuf=g_string_new(NULL);set_active("Home");
    bool ok=safe_start(HOME_URL,NULL,NULL);
    if(!ok){g_autofree char *url=home_query("?settings=display");ok=safe_start(url,"auto","auto");if(ok){g_autoptr(J) changes=OBJ();ADD(changes,"display",STR("auto"));ADD(changes,"mode",STR("auto"));config_merge(changes);}}
    g_autofree char *last_hdmi=preferred_hdmi();double next_probe=0;
    while(ok&&!stopping){
        if(now_sec()>=next_probe){next_probe=now_sec()+2;g_autofree char *hdmi=preferred_hdmi();
            if(!EQ(hdmi,last_hdmi)){g_autofree char *o=NULL,*m=NULL;if(!preview_target(&o,&m)){
                g_free(last_hdmi);last_hdmi=g_strdup(hdmi);
                g_autoptr(J) c=config_read();if(EQ(str(c,"audio"),"auto"))audio_restore_route();
                if(EQ(str(c,"display"),"auto")){ok=safe_start(HOME_URL,NULL,NULL)||safe_start(HOME_URL,"auto","auto");set_active("Home");}
            }}
        }
        if(!ok)break;
        if(preview_expired()){g_autofree char *url=home_query("?settings=display");ok=safe_start(url,NULL,NULL)||safe_start(url,"auto","auto");set_active("Home");continue;}
        if(exited(&browser)||(compositor&&exited(&compositor))){
            bool was_preview=preview_clear();g_autofree char *url=home_query(was_preview?"?settings=display":"?recovery=1");
            if(!was_preview)set_recovery(active,"Application stopped","The browser stopped unexpectedly. You can retry or return home.","network");
            ok=safe_start(url,NULL,NULL)||safe_start(url,"auto","auto");set_active("Home");continue;
        }
        if(!browser_messages()){ok=false;break;}
        char name[HLMO_TRANSITION_NAME];if(hlmo_transitions_get(transitions,name,sizeof name,250))continue;
        if(EQ(name,"EscapeHome")){ok=safe_start(HOME_URL,NULL,NULL)||safe_start(HOME_URL,"auto","auto");set_active("Home");}
        else if(EQ(name,"Display")){
            g_autofree char *o=NULL,*m=NULL,*url=home_query("?settings=display");
            if(preview_target(&o,&m)){ok=safe_start(url,o,m);preview_started(ok);}
            else ok=false;
            if(!ok)ok=safe_start(url,NULL,NULL)||safe_start(url,"auto","auto");
            set_active("Home");
        }else if(EQ(name,"Restart")){g_autofree char *url=home_query("?settings=audio");ok=safe_start(url,NULL,NULL)||safe_start(url,"auto","auto");set_active("Home");}
        else ok=navigate(name);
        hlmo_transitions_finish(transitions,name);
    }
    stopping=1;http_stop();remote_abort();bluetooth_shutdown();g_thread_join(input);g_thread_join(audio_thread);input_shutdown();audio_shutdown();close_browser();preview_clear();
    g_string_free(logbuf,TRUE);g_clear_pointer(&active,g_free);g_strfreev(browser_env);g_free(groups);media_shutdown();g_mutex_lock(&recovery_lock);g_clear_pointer(&recovery,json_object_put);g_mutex_unlock(&recovery_lock);
    return ok?0:1;
}
