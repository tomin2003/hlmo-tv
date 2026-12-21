/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "manager.h"
#include <pwd.h>
#include <fcntl.h>
#include <termios.h>
#define PASSWORD_POLICY "/etc/ssh/sshd_config.d/00-00-hlmo-password.conf"

static GMutex ssh_lock,time_lock;
static J *ssh_status(void){
    J *o=OBJ();ADD(o,"enabled",BOOL(CMD(5,"systemctl","is-active","--quiet","ssh.service")));
    g_autofree char *a=RUN(5,"hostname","-I"),*fp=RUN(5,"ssh-keygen","-lf","/etc/ssh/ssh_host_ed25519_key.pub");
    J *addresses=ARR();g_auto(GStrv) parts=g_strsplit_set(a?a:""," \t\n",-1);
    for(char **p=parts;*p;++p)if(**p)APP(addresses,STR(*p));
    ADD(o,"addresses",addresses);ADD(o,"username",STR("hlmotv"));ADD(o,"port",INT(22));
    ADD(o,"password_login",BOOL(g_file_test(PASSWORD_POLICY,G_FILE_TEST_IS_REGULAR)));
    ADD(o,"key_installed",BOOL(g_file_test("/etc/ssh/authorized_keys/hlmotv",G_FILE_TEST_IS_REGULAR)));
    ADD(o,"fingerprint",STR(fp));return o;
}
J *ssh_action(const char *action,J *data){
    if(!action)return ssh_status();
    if(!json_object_is_type(get(data,"on"),json_type_boolean))return fail("Invalid SSH setting");
    bool enabled=boolean(data,"on"),ok=false;g_mutex_lock(&ssh_lock);
    if(EQ(action,"toggle")){
        if(!enabled)CMD(8,"systemctl","stop","ssh.socket");
        ok=CMD(8,"systemctl",enabled?"start":"stop","ssh.service")&&config_save("ssh",BOOL(enabled));
    }else if(EQ(action,"password")){
        const char *pw=str(data,"password");
        if(enabled&&(!pw||strlen(pw)<8||strlen(pw)>128||strpbrk(pw,"\r\n")||strlen(pw)!=(size_t)json_object_get_string_len(get(data,"password"))))fail("Enter a password of 8 to 128 characters on one line.");
        else if(enabled&&!getpwnam("hlmotv"))fail("The hlmotv account is missing. Check live user provisioning.");
        else{
            g_autofree char *old=read_text(PASSWORD_POLICY);
            if(CMD(8,"ssh-keygen","-A")&&!g_mkdir_with_parents("/run/sshd",0755)){
                ok=enabled?write_data(PASSWORD_POLICY,"PasswordAuthentication yes\nAllowUsers hlmotv\n",0600,true):!unlink(PASSWORD_POLICY)||errno==ENOENT;
                if(ok)ok=CMD(8,"/usr/sbin/sshd","-t");
                if(ok&&enabled){
                    g_autofree char *input=g_strdup_printf("hlmotv:%s\n",pw);
                    ok=command_ok(8,(const char*const[]){"/usr/sbin/chpasswd",NULL},input);
                    explicit_bzero(input,strlen(input));
                }
                if(ok&&CMD(5,"systemctl","is-active","--quiet","ssh.service"))ok=CMD(8,"systemctl","reload","ssh.service");
                if(!ok){if(old)write_data(PASSWORD_POLICY,old,0600,true);else unlink(PASSWORD_POLICY);fail("Could not update SSH password login policy");}
            }
        }
    }else fail("Unknown SSH operation");
    g_mutex_unlock(&ssh_lock);return ok?ssh_status():NULL;
}
static char *clock_format(void){
    g_autofree char *path=state_path("time-format"),*s=read_text(path);
    return g_strdup(s&&EQ(g_strstrip(s),"12")?"12":"24");
}
static char *zone(void){
    g_autoptr(J) c=config_read();const char *z=str(c,"zone");
    if(z&&*z)return g_strdup(z);
    char *value=RUN(4,"timedatectl","show","-p","Timezone","--value");
    if(value&&*value)return value;
    g_free(value);return g_strdup("Etc/UTC");
}
char *clock_text(void){
    g_autofree char *z=zone(),*fmt=clock_format();g_autoptr(GTimeZone) tz=g_time_zone_new_identifier(z);
    if(!tz)tz=g_time_zone_new_utc();
    g_autoptr(GDateTime) now=g_date_time_new_now(tz);return g_date_time_format(now,EQ(fmt,"24")?"%H:%M":"%I:%M %p");
}
void publish_clock(void){
    g_autoptr(J) c=config_read();g_autofree char *z=zone(),*fmt=clock_format(),*path=feedback_path("clock.json");
    g_autoptr(J) o=OBJ();ADD(o,"enabled",BOOL(boolean(c,"osd_clock")));ADD(o,"zone",STR(z));ADD(o,"format",STR(fmt));
    if(!write_json(path,o,0644,false))g_warning("Clock feedback: %s",last_error());
}
static J *date_status(void){
    g_autoptr(J) c=config_read();if(!c)return NULL;
    g_autofree char *z=zone(),*fmt=clock_format(),*ntp=RUN(4,"timedatectl","show","-p","NTP","--value"),*zones=RUN(6,"timedatectl","list-timezones");
    if(!ntp||!zones)return fail("Date and time service unavailable");
    J *o=OBJ();ADD(o,"zone",STR(z));ADD(o,"format",STR(fmt));ADD(o,"osd_clock",BOOL(boolean(c,"osd_clock")));ADD(o,"ntp",BOOL(EQ(ntp,"yes")));ADD(o,"zones",lines(zones));return o;
}
J *time_action(const char *action,J *data){
    if(!action)return date_status();
    bool ok=false;g_mutex_lock(&time_lock);
    if(EQ(action,"zone")){
        const char *z=required(data,"zone");g_autofree char *s=RUN(6,"timedatectl","list-timezones");
        bool valid=false;g_autoptr(J) a=lines(s);EACH(a,i)if(EQ(z,sval(AT(a,i))))valid=true;
        if(valid){
            ok=CMD(8,"timedatectl","set-timezone",z);
            if(!ok){
                g_autofree char *target=g_build_filename("/usr/share/zoneinfo",z,NULL);
                unlink("/etc/localtime.hlmo-new");
                ok=!symlink(target,"/etc/localtime.hlmo-new")&&!rename("/etc/localtime.hlmo-new","/etc/localtime");
                if(!ok)unlink("/etc/localtime.hlmo-new");
            }
            if(ok)ok=config_save("zone",STR(z));
        }else fail("Unknown timezone");
    }else if(EQ(action,"ntp")&&json_object_is_type(get(data,"on"),json_type_boolean))ok=CMD(8,"timedatectl","set-ntp",boolean(data,"on")?"true":"false");
    else if(EQ(action,"format")){
        const char *f=required(data,"format");g_autofree char *path=state_path("time-format");
        if(EQ(f,"12")||EQ(f,"24"))ok=write_data(path,f,0600,true);else fail("Invalid clock format");
    }else if(EQ(action,"osd")&&json_object_is_type(get(data,"on"),json_type_boolean))ok=config_save("osd_clock",BOOL(boolean(data,"on")));
    else fail("Invalid time operation");
    if(ok)publish_clock();
    g_mutex_unlock(&time_lock);return ok?date_status():NULL;
}
char *check_url(const char *url){
    if(!url||!g_str_has_prefix(url,"http"))return fail("Enter a valid server address"),NULL;
    g_autofree char *code=RUN(8,"curl","--silent","--show-error","--location","--max-redirs","5","--max-time","5","--proto","=http,https","--proto-redir","=http,https","--user-agent",user_agent,"--output","/dev/null","--write-out","%{http_code}","--",url);
    if(!code)return fail("Server could not be reached. Check the address and network."),NULL;
    long c=strtol(code,NULL,10);
    if(c==401||c==403||c==405)return g_strdup("Server reachable (authentication may be required)");
    if(c>=200&&c<400)return g_strdup("Server reachable");
    return fail("Server returned HTTP %ld",c),NULL;
}
J *apps_config(void){g_autofree char *path=base_path("apps.json");return load_json(path);}
J *apps_action(const char *action,J *data){
    g_autoptr(J) c=config_read();if(!c)return NULL;
    const char *url=str(c,"jellyfin");J *o=NULL;
    if(EQ(action,"save")){
        const char *raw=required(data,"url");char normalized[HLMO_URL_SIZE];
        if(!raw||hlmo_jellyfin_url(raw,normalized,sizeof normalized))return fail("Use an HTTP or HTTPS server address without credentials");
        g_autofree char *nfkc=g_utf8_normalize(raw,-1,G_NORMALIZE_NFKC);
        /* Reject Unicode authority delimiters which normalize into a URL separator. */
        const char *authority=strstr(raw,"://");authority=authority?authority+3:raw;
        g_autofree char *host=g_strndup(authority,strcspn(authority,"/"));
        g_autofree char *normalized_host=g_utf8_normalize(host,-1,G_NORMALIZE_NFKC);
        if(!nfkc||!normalized_host||(!EQ(host,normalized_host)&&strpbrk(normalized_host,"/?#@:")))return fail("Use an HTTP or HTTPS server address without credentials");
        if(!config_save("jellyfin",STR(normalized)))return NULL;
        o=OBJ();ADD(o,"jellyfin",STR(normalized));return o;
    }
    if(action&&!EQ(action,"test"))return fail("Unknown application operation");
    o=OBJ();ADD(o,"jellyfin",STR(url));
    if(action){g_autofree char *s=check_url(url);if(!s){json_object_put(o);return NULL;}ADD(o,"result",STR(s));}
    return o;
}
J *system_status(void){
    g_autoptr(J) s=storage_status(false);if(!s)return NULL;
    J *o=OBJ();g_autofree char *version_path=base_path("VERSION"),*ver=read_text(version_path);
    ADD(o,"version",STR(ver?g_strstrip(ver):""));ADD(o,"media",media_status());ADD(o,"ssh",ssh_status());
    ADD(o,"persistence",STR(str(s,"mode")));
    g_autofree char *kernel=RUN(4,"uname","-sr"),*uptime=RUN(4,"uptime","-p"),
        *log=RUN(5,"journalctl","-b","-u","hlmo-tv.service","-u","NetworkManager.service","-u","bluetooth.service","-u","hlmo-audio.service","-p","warning","-n","16","-o","short-monotonic","--no-pager");
    ADD(o,"kernel",STR(kernel));ADD(o,"uptime",STR(uptime));ADD(o,"logs",lines(EQ(log,"-- No entries --")?NULL:log));
    J *interfaces=ARR();g_autoptr(GDir) dir=g_dir_open("/sys/class/net",0,NULL);const char *name;
    while(dir&&(name=g_dir_read_name(dir)))if(!EQ(name,"lo")){
        g_autofree char *p=g_build_filename("/sys/class/net",name,"address",NULL),*mac=read_text(p);if(!mac)continue;
        J *i=OBJ();ADD(i,"name",STR(name));ADD(i,"mac",STR(g_strstrip(mac)));APP(interfaces,i);
    }ADD(o,"interfaces",interfaces);return o;
}
int quiet_console(void){
    int fd=open("/dev/tty1",O_RDWR|O_CLOEXEC|O_NOCTTY);if(fd<0)return 1;
    struct termios a;bool ok=tcgetattr(fd,&a)==0;
    if(ok){a.c_lflag&=~(ECHO|ECHONL);ok=tcsetattr(fd,TCSAFLUSH,&a)==0;const char *clear="\033[3J\033[2J\033[H\033[?25l";if(ok)ok=write(fd,clear,strlen(clear))==(ssize_t)strlen(clear);}
    close(fd);return ok?0:1;
}
