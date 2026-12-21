/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "manager.h"
#include <dirent.h>
#include <fcntl.h>
#include <pwd.h>
#include <sys/statvfs.h>
#include <sys/file.h>
#include <limits.h>

static GMutex storage_lock,updates_lock;
static const char *modes[]={"Read-only","Installed","Persistent live","Stateless live"};
#define SCHEDULE "/etc/systemd/system/hlmo-update.timer.d/schedule.conf"
#define TIMER "hlmo-update.timer"
#define SERVICE "hlmo-update.service"
#define MANUAL "hlmo-manual-update.service"

static J *mount_info(const char *path){
    g_autoptr(J) o=command_json(4,(const char*const[]){"findmnt","-J","-T",path,"-o","TARGET,SOURCE,FSTYPE,OPTIONS,UUID",NULL});
    J *a=get(o,"filesystems");return a&&LEN(a)?copy(AT(a,0)):fail("Cannot determine root filesystem");
}
static bool token_in(const char *text,const char *token,const char *separator){
    if(!text)return false;
    g_auto(GStrv) s=g_strsplit(text,separator,-1);
    for(char **p=s;*p;++p)if(EQ(*p,token))return true;
    return false;
}
static hlmo_partition marshal(J *p){
    bool mounted=false;J *a=get(p,"mountpoints");EACH(a,i){if(sval(AT(a,i))&&*sval(AT(a,i)))mounted=true;}
    return (hlmo_partition){str(p,"type"),str(p,"fstype"),str(p,"label"),str(p,"uuid"),boolean(p,"ro")||integer(p,"ro")!=0,mounted,get(p,"children")&&LEN(get(p,"children"))!=0};
}
static J *candidates(J *disks){
    J *out=ARR();
    EACH(disks,i){
        J *disk=AT(disks,i),*parts=get(disk,"children");if(!parts||!json_object_is_type(parts,json_type_array))continue;
        size_t n=LEN(parts);g_autofree hlmo_partition *p=g_new0(hlmo_partition,n);
        for(size_t j=0;j<n;j++)p[j]=marshal(AT(parts,j));
        hlmo_partition d=marshal(disk);
        if(!hlmo_disk_eligible(&d,p,n))continue;
        for(size_t j=0;j<n;j++)if(hlmo_partition_eligible(&p[j])){
            const char *device=str(AT(parts,j),"path");if(!device)continue;
            J *o=OBJ();ADD(o,"device",STR(device));ADD(o,"uuid",STR(p[j].uuid));APP(out,o);
        }
    }return out;
}
J *storage_status(bool include_candidates){
    g_autofree char *cmdline=read_text("/proc/cmdline");
    if(cmdline)g_strstrip(cmdline);
    g_autoptr(J) root=mount_info("/");if(!root)return NULL;
    g_autoptr(J) upper=NULL;
    const char *options=str(root,"options");
    g_auto(GStrv) os=g_strsplit(options?options:"",",",-1);
    for(char **p=os;*p;++p)if(g_str_has_prefix(*p,"upperdir=")){
        const char *raw=*p+9;g_autofree char *alternate=g_build_filename("/run",raw,NULL);
        if(g_file_test(raw,G_FILE_TEST_IS_DIR))upper=mount_info(raw);
        else if(g_file_test(alternate,G_FILE_TEST_IS_DIR))upper=mount_info(alternate);
        break;
    }
    bool live=token_in(cmdline,"boot=live"," ");
    if(!live){g_autoptr(J) medium=mount_info("/run/live/medium");live=EQ(str(medium,"target"),"/run/live/medium");clear_error();}
    int mode=hlmo_classify(live,str(root,"fstype"),options,str(upper,"source"),str(upper,"fstype"),str(upper,"options"));
    if(mode<0||mode>3)return fail("Unknown root mode");
    bool persistent=mode==HLMO_INSTALLED||mode==HLMO_PERSISTENT_LIVE;
    struct statvfs v;if(statvfs(g_file_test(hlmo_state,G_FILE_TEST_IS_DIR)?hlmo_state:"/",&v))return fail("Cannot query storage capacity");
    J *o=OBJ();ADD(o,"mode",STR(modes[mode]));ADD(o,"persistent",BOOL(persistent));
    J *backing=upper?upper:root;
    ADD(o,"identity",copy(get(backing,"uuid")));ADD(o,"device",STR(str(backing,"source")));
    ADD(o,"total",INT((uint64_t)v.f_blocks*v.f_frsize));ADD(o,"available",INT((uint64_t)v.f_bavail*v.f_frsize));
    ADD(o,"used",INT((uint64_t)(v.f_blocks-v.f_bfree)*v.f_frsize));
    ADD(o,"warning",STR(token_in(cmdline,"persistence"," ")&&!persistent?"Persistence requested but no writable disk-backed root overlay was verified.":""));
    if(include_candidates){
        J *c=NULL;
        if(mode==HLMO_STATELESS_LIVE){
            g_autoptr(J) block=command_json(5,(const char*const[]){"lsblk","--tree","--json","--paths","-o","PATH,TYPE,FSTYPE,LABEL,UUID,MOUNTPOINTS,RO",NULL});
            if(!block){json_object_put(o);return NULL;}c=candidates(get(block,"blockdevices"));
        }
        ADD(o,"candidates",c?c:ARR());g_autofree char *path=state_path("reset-request");ADD(o,"reset_pending",BOOL(g_file_test(path,G_FILE_TEST_EXISTS)));
    }
    return o;
}
/* Recursive operations are descriptor-relative and never follow a symlink.
 * A mount boundary is not traversed, nor is a multiply-linked regular file chowned. */
static bool walk_tree(int fd,dev_t device,bool remove,uid_t uid,gid_t gid){
    DIR *dir=fdopendir(dup(fd));if(!dir)return false;struct dirent *entry;bool ok=true;
    while((entry=readdir(dir))){
        if(EQ(entry->d_name,".")||EQ(entry->d_name,".."))continue;
        struct stat st;if(fstatat(fd,entry->d_name,&st,AT_SYMLINK_NOFOLLOW)){if(errno==ENOENT)continue;ok=false;break;}
        if(st.st_dev!=device){ok=false;break;}
        if(S_ISDIR(st.st_mode)){
            int next=openat(fd,entry->d_name,O_RDONLY|O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC);
            if(next<0){ok=false;break;}
            struct stat actual;bool good=!fstat(next,&actual)&&actual.st_dev==device&&walk_tree(next,device,remove,uid,gid);
            if(good&&!remove)good=fchown(next,uid,gid)==0;
            close(next);
            if(good&&remove)good=unlinkat(fd,entry->d_name,AT_REMOVEDIR)==0;
            if(!good){ok=false;break;}
        }else if(remove){
            if(unlinkat(fd,entry->d_name,0)&&errno!=ENOENT){ok=false;break;}
        }else{
            int child=openat(fd,entry->d_name,O_PATH|O_NOFOLLOW|O_CLOEXEC);
            if(child<0){ok=false;break;}
            struct stat actual;bool good=!fstat(child,&actual);
            if(good&&(!S_ISREG(actual.st_mode)||actual.st_nlink==1))
                good=fchownat(child,"",uid,gid,AT_EMPTY_PATH|AT_SYMLINK_NOFOLLOW)==0;
            close(child);if(!good){ok=false;break;}
        }
    }
    closedir(dir);return ok;
}
static bool remove_path(const char *path,bool contents_only){
    struct stat st;if(lstat(path,&st))return errno==ENOENT;
    if(!S_ISDIR(st.st_mode))return !contents_only&&unlink(path)==0;
    int fd=open(path,O_RDONLY|O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC);if(fd<0)return false;
    bool ok=walk_tree(fd,st.st_dev,true,0,0);close(fd);
    return ok&&(contents_only||rmdir(path)==0);
}
static bool apply_reset(void){
    g_autofree char *marker=state_path("reset-request");
    if(!g_file_test(marker,G_FILE_TEST_EXISTS))return true;
    g_autoptr(J) req=load_json(marker),state=storage_status(false);
    if(!req||!json_object_is_type(req,json_type_array)||LEN(req)!=2||!state||!boolean(state,"persistent"))return fail("Invalid reset request"),false;
    const char *kind=sval(AT(req,0)),*identity=sval(AT(req,1));
    if(!identity||!*identity||!EQ(identity,str(state,"identity"))||(!EQ(kind,"browser")&&!EQ(kind,"settings")&&!EQ(kind,"factory")))return fail("Reset device or mode changed"),false;
    if(EQ(kind,"browser")||EQ(kind,"factory"))for(const char **p=(const char*[]){"data","cache","config",NULL};*p;++p){g_autofree char *s=state_path(*p);if(!remove_path(s,false))return fail("Could not clear browser state"),false;}
    if(EQ(kind,"settings")||EQ(kind,"factory"))for(const char **p=(const char*[]){"device.json","time-format",NULL};*p;++p){g_autofree char *s=state_path(*p);if(!remove_path(s,false))return false;}
    if(EQ(kind,"factory")){
        for(const char **p=(const char*[]){"/var/lib/bluetooth","/var/lib/pulse","/etc/NetworkManager/system-connections",NULL};*p;++p)
            if(!remove_path(*p,true))return fail("Could not clear appliance state"),false;
        for(const char **p=(const char*[]){"/etc/ssh/sshd_config.d/00-00-hlmo-password.conf","/etc/ssh/authorized_keys/hlmotv",NULL};*p;++p)
            if(!remove_path(*p,false))return false;
        g_autoptr(GDir) keys=g_dir_open("/etc/ssh",0,NULL);
        const char *name;while(keys&&(name=g_dir_read_name(keys)))if(g_str_has_prefix(name,"ssh_host_")&&strstr(name,"_key")){
            g_autofree char *path=g_build_filename("/etc/ssh",name,NULL);if(!remove_path(path,false))return false;
        }
        if((unlink("/etc/localtime")&&errno!=ENOENT)||symlink("/usr/share/zoneinfo/Etc/UTC","/etc/localtime"))return false;
    }
    return unlink(marker)==0;
}
static bool prepare_browser(void){
    struct passwd *user=getpwnam("hlmo-browser");if(!user)return fail("Missing hlmo-browser account"),false;
    uid_t uid=user->pw_uid;gid_t gid=user->pw_gid;
    if(g_mkdir_with_parents(hlmo_state,0711)||chmod(hlmo_state,0711))return fail("Could not prepare state directory"),false;
    g_autofree char *marker=state_path(".browser-owner-v2"),*stamp=g_strdup_printf("%u:%u",(unsigned)uid,(unsigned)gid),*old=read_text(marker);
    bool migrate=!EQ(old,stamp);
    for(const char **p=(const char*[]){"data","cache","config",NULL};*p;++p){
        g_autofree char *path=state_path(*p);
        if(mkdir(path,0700)&&errno!=EEXIST)return false;
        int fd=open(path,O_RDONLY|O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC);
        if(fd<0)return fail("Invalid browser profile directory"),false;
        struct stat st;bool ok=!fstat(fd,&st);
        if(ok&&(migrate||st.st_uid!=uid||st.st_gid!=gid))ok=walk_tree(fd,st.st_dev,false,uid,gid)&&!fchown(fd,uid,gid);
        if(ok)ok=!fchmod(fd,0700);
        close(fd);if(!ok)return fail("Browser profile ownership migration failed"),false;
    }
    return !migrate||write_data(marker,stamp,0600,true);
}
static bool install_policy(const char *mode){int rc=hlmo_update_policy(mode,"/run/hlmo-package-updates-enabled","/etc/apt/apt.conf.d/99hlmo-operating-mode","/etc/apt/preferences.d/99hlmo-live-boot");if(rc)fail("Could not install update policy: %s",g_strerror(rc));return rc==0;}
int storage_prepare(void){
    if(!apply_reset()||!prepare_browser()){g_printerr("%s\n",last_error());return 1;}
    g_autoptr(J) state=storage_status(false);
    if(!state||!install_policy(str(state,"mode"))){g_printerr("%s\n",last_error());return 1;}
    g_print("%s\n",json_object_to_json_string(state));return 0;
}
J *storage_action(const char *action,J *data){
    if(!action)return storage_status(true);
    if(!boolean(data,"confirmed"))return fail("Confirm this storage operation");
    const char *id=required(data,"identity");if(!id)return NULL;
    g_mutex_lock(&storage_lock);
    g_autoptr(J) state=storage_status(true);bool ok=false;
    if(state&&EQ(action,"reset")){
        const char *kind=required(data,"kind");
        if(kind&&boolean(state,"persistent")&&EQ(id,str(state,"identity"))&&(EQ(kind,"browser")||EQ(kind,"settings")||EQ(kind,"factory"))){
            g_autofree char *path=state_path("reset-request");
            g_autoptr(J) req=ARR();APP(req,STR(kind));APP(req,STR(id));
            int fd=open(path,O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW|O_CLOEXEC,0600);
            if(fd>=0){const char *payload=json_object_to_json_string(req);size_t n=strlen(payload);ok=write(fd,payload,n)==(ssize_t)n&&!fsync(fd);if(close(fd))ok=false;if(!ok)unlink(path);}else fail("Reset already pending or unavailable");
        }else fail("Storage identity or operating mode changed");
    }else if(state&&EQ(action,"initialize")){
        J *a=get(state,"candidates");const char *dev=NULL;unsigned matches=0;
        EACH(a,i)if(EQ(str(AT(a,i),"uuid"),id)){dev=str(AT(a,i),"device");matches++;}
        if(matches!=1||!dev||strchr(id,'/'))fail("Storage device is unavailable or ambiguous");
        else{
            g_autofree char *path=g_build_filename("/dev/disk/by-uuid",id,NULL);
            g_autofree char *resolved=realpath(path,NULL);struct stat st;
            if(!EQ(resolved,dev)||stat(dev,&st)||!S_ISBLK(st.st_mode))fail("Storage device changed");
            else{
                char tmp[]="/run/hlmo-volume-XXXXXX";
                if(mkdtemp(tmp)){
                    if(CMD(10,"mount","-t","ext4","-o","nosuid,nodev,noexec",dev,tmp)){
                        g_autoptr(GDir) dir=g_dir_open(tmp,0,NULL);bool empty=dir!=NULL;const char *name;
                        while(dir&&(name=g_dir_read_name(dir)))if(!EQ(name,"lost+found"))empty=false;
                        if(empty){
                            g_autofree char *file=g_build_filename(tmp,"persistence.conf",NULL);int fd=open(file,O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW|O_CLOEXEC,0600);
                            if(fd>=0){ok=write(fd,"/ union\n",8)==8&&!fsync(fd);if(close(fd))ok=false;if(!ok)unlink(file);}
                        }else fail("Partition must be empty");
                        if(!CMD(15,"umount",tmp))ok=false;
                    }rmdir(tmp);
                }else fail("Cannot create temporary mount");
            }
        }
    }else if(state)fail("Unknown storage operation");
    g_mutex_unlock(&storage_lock);
    if(!ok)return NULL;
    J *r=storage_status(true);if(r&&EQ(action,"initialize"))ADD(r,"initialized",STR(id));return r;
}

static bool writable(J *state){return state&&!EQ(str(state,"mode"),"Read-only");}
static bool update_running(void){
    for(const char **p=(const char*[]){SERVICE,MANUAL,NULL};*p;++p){g_autofree char *s=RUN(4,"systemctl","show","-p","ActiveState","--value",*p);if(EQ(s,"active")||EQ(s,"activating")||EQ(s,"deactivating")||EQ(s,"reloading"))return true;}return false;
}
static void schedule_values(char **time,char **date){
    *time=g_strdup("04:00");*date=NULL;g_autofree char *data=read_text(SCHEDULE);
    if(!data)return;
    g_autoptr(GRegex) regex=g_regex_new("^OnCalendar=(\\*-\\*-\\*|[0-9]{4}-[0-9]{2}-[0-9]{2}) ([0-9]{2}:[0-9]{2}):00$",G_REGEX_MULTILINE,0,NULL);
    GMatchInfo *m=NULL;if(g_regex_match(regex,data,0,&m)){
        g_autofree char *d=g_match_info_fetch(m,1),*t=g_match_info_fetch(m,2);
        if(hlmo_schedule_valid(t,EQ(d,"*-*-*")?NULL:d)){g_free(*time);*time=g_strdup(t);if(!EQ(d,"*-*-*"))*date=g_strdup(d);}
    }if(m)g_match_info_free(m);
}
static J *updates_status(void){
    g_autoptr(J) state=storage_status(false);if(!state)return NULL;
    bool enabled=writable(state),running=enabled&&update_running();
    g_autofree char *path=state_path("update-result.json"),*t=NULL,*d=NULL;g_autoptr(J) prior=load_json(path);
    schedule_values(&t,&d);
    J *o=OBJ();ADD(o,"policy",STR("Debian package updates"));ADD(o,"installed",BOOL(EQ(str(state,"mode"),"Installed")));
    ADD(o,"temporary",BOOL(EQ(str(state,"mode"),"Stateless live")));ADD(o,"protected",BOOL(!EQ(str(state,"mode"),"Installed")));
    ADD(o,"enabled",BOOL(enabled));ADD(o,"running",BOOL(running));ADD(o,"automatic",BOOL(enabled&&CMD(4,"systemctl","is-active","--quiet",TIMER)));
    ADD(o,"time",enabled?STR(t):NULL);ADD(o,"date",enabled&&d?STR(d):NULL);ADD(o,"last",enabled?copy(get(prior,"last_success")):NULL);ADD(o,"error",enabled&&!running?copy(get(prior,"error")):NULL);
    ADD(o,"reboot",BOOL(g_file_test("/run/reboot-required",G_FILE_TEST_EXISTS)));
    int count=-1;if(enabled&&!running){g_autofree char *s=RUN(10,"apt","list","--upgradable");if(s){count=0;g_auto(GStrv) l=g_strsplit(s,"\n",-1);for(char **p=l;*p;++p)if(strstr(*p,"[upgradable from:"))count++;}}
    ADD(o,"available",count>=0?INT(count):NULL);return o;
}
J *updates_action(const char *action,J *data){
    if(!action)return updates_status();
    g_autoptr(J) state=storage_status(false);if(!writable(state))return fail("Package updates require a writable root filesystem.");
    g_mutex_lock(&updates_lock);bool ok=false;
    if(EQ(action,"start")&&boolean(data,"confirmed"))ok=update_running()||CMD(10,"systemctl","start","--no-block",MANUAL);
    else if(EQ(action,"automatic")&&json_object_is_type(get(data,"on"),json_type_boolean))ok=CMD(10,"systemctl",boolean(data,"on")?"enable":"disable","--now",TIMER);
    else if(EQ(action,"schedule")){
        const char *t=required(data,"time"),*d=str(data,"date");
        if(t&&(!get(data,"date")||d)&&hlmo_schedule_valid(t,d)){
            g_autofree char *prior=read_text(SCHEDULE),*value=g_strdup_printf("[Timer]\nOnCalendar=\nOnCalendar=%s %s:00\n",d?d:"*-*-*",t);
            if(write_data(SCHEDULE,value,0644,true)){
                ok=CMD(10,"systemctl","daemon-reload")&&CMD(10,"systemctl","try-restart",TIMER);
                if(!ok){if(prior)write_data(SCHEDULE,prior,0644,true);else unlink(SCHEDULE);CMD(10,"systemctl","daemon-reload");CMD(10,"systemctl","try-restart",TIMER);fail("Could not change update schedule");}
            }
        }else fail("Choose a valid calendar date and HH:MM time");
    }else fail("Invalid update operation");
    g_mutex_unlock(&updates_lock);return ok?updates_status():NULL;
}
int update_run(const char *kind){
    if(!EQ(kind,"automatic")&&!EQ(kind,"manual"))return 2;
    int fd=open("/run/hlmo-package-update.lock",O_CREAT|O_RDWR|O_CLOEXEC|O_NOFOLLOW,0600);if(fd<0)return 1;
    if(flock(fd,LOCK_EX|LOCK_NB)){int e=errno;close(fd);return e==EWOULDBLOCK?0:1;}
    g_autoptr(J) state=storage_status(false);
    if(!writable(state)||!install_policy(str(state,"mode"))){close(fd);return 1;}
    g_setenv("DEBIAN_FRONTEND","noninteractive",TRUE);g_setenv("NEEDRESTART_MODE","l",TRUE);
    bool ok=CMD(0,"/usr/bin/apt-get","-o","DPkg::Lock::Timeout=120","-o","Acquire::Retries=2","-o","APT::Update::Error-Mode=any","update");
    if(ok)ok=EQ(kind,"automatic")?CMD(0,"/usr/bin/unattended-upgrade"):CMD(0,"/usr/bin/apt-get","-o","DPkg::Lock::Timeout=120","-o","Acquire::Retries=2","-o","Dpkg::Options::=--force-confdef","-o","Dpkg::Options::=--force-confold","-y","--no-remove","--with-new-pkgs","upgrade");
    g_autofree char *path=state_path("update-result.json");g_autoptr(J) result=load_json(path);if(!result||!json_object_is_type(result,json_type_object)){g_clear_pointer(&result,json_object_put);result=OBJ();}
    if(ok){g_autoptr(GDateTime) now=g_date_time_new_now_local();g_autofree char *date=g_date_time_format(now,"%Y-%m-%dT%H:%M%:z");ADD(result,"last_success",STR(date));ADD(result,"error",NULL);}
    else{g_printerr("%s\n",last_error());ADD(result,"error",STR("Package update failed; see the system journal."));}
    bool written=write_json(path,result,0600,true);close(fd);return ok&&written?0:1;
}
