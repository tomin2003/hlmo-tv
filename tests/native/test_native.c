/* SPDX-License-Identifier: GPL-3.0-or-later */
#define _POSIX_C_SOURCE 200809L
#include "hlmo.h"
#include <assert.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static int pulses[32], homes;
static size_t events;
static void emit(int code, int value)
{
    assert(events < sizeof(pulses)/sizeof(*pulses));
    pulses[events++] = code*10 + value;
}
static void home(void) { ++homes; }
static void clear_events(void) { events=0; homes=0; }

static void key_state(void)
{
    int repeat[]={2};
    for (int test=0; test<1000; ++test) {
        hlmo_keys *k=hlmo_keys_new(1,repeat,1);
        assert(k);
        clear_events();
        hlmo_keys_event(k,8,2,1,0,1.5,emit,home);
        hlmo_keys_event(k,8,2,1,0,1.5,emit,home);
        hlmo_keys_event(k,8,2,2,0,1.5,emit,home);
        hlmo_keys_tick(k,.2,1.5,emit,home);
        hlmo_keys_tick(k,.5,1.5,emit,home);
        hlmo_keys_tick(k,.51,1.5,emit,home);
        assert(events==4 && pulses[0]==21 && pulses[1]==20 && pulses[2]==21 && pulses[3]==20);
        assert(hlmo_keys_tick(k,8,1.5,emit,home)==1);
        assert(hlmo_keys_tick(k,9,1.5,emit,home)==0 && events==4);
        assert(hlmo_keys_reconcile(k,NULL,0)==1);
        assert(hlmo_keys_active(k,NULL,0)==0);
        hlmo_keys_release(k);
        hlmo_keys_free(k);
    }
    hlmo_keys *k=hlmo_keys_new(1,repeat,1);
    assert(k);
    clear_events();
    hlmo_keys_event(k,8,2,1,0,1.5,emit,home);
    hlmo_keys_event(k,9,2,1,0,1.5,emit,home);
    hlmo_keys_tick(k,.5,1.5,emit,home);
    assert(events==4);
    int active[]={9}, raw[1];
    assert(hlmo_keys_reconcile(k,active,1)==1);
    assert(hlmo_keys_active(k,raw,1)==1 && raw[0]==9);
    hlmo_keys_release(k);

    clear_events();
    hlmo_keys_event(k,8,1,1,0,1.5,emit,home);
    hlmo_keys_reconcile(k,NULL,0);
    hlmo_keys_tick(k,2,1.5,emit,home);
    assert(!events && !homes);
    hlmo_keys_event(k,8,1,1,0,1.5,emit,home);
    hlmo_keys_event(k,8,1,0,.1,1.5,emit,home);
    hlmo_keys_event(k,8,1,1,1,1.5,emit,home);
    hlmo_keys_tick(k,2.5,1.5,emit,home);
    hlmo_keys_tick(k,3,1.5,emit,home);
    hlmo_keys_event(k,8,1,0,3,1.5,emit,home);
    assert(events==2 && pulses[0]==11 && pulses[1]==10 && homes==1);
    hlmo_keys_event(k,8,1,1,5,1.5,emit,home);
    hlmo_keys_event(k,8,1,0,7,1.5,emit,home);
    assert(homes==2);
    hlmo_keys_event(k,-1,2,1,0,1.5,emit,home);
    hlmo_keys_event(k,HLMO_KEY_COUNT,2,1,0,1.5,emit,home);
    assert(!hlmo_keys_active(k,NULL,0));
    for (int i=0; i<HLMO_KEY_COUNT; ++i)
        hlmo_keys_event(k,i,1,1,0,1.5,NULL,NULL);
    assert(hlmo_keys_active(k,NULL,0)==HLMO_KEY_COUNT);
    assert(hlmo_keys_reconcile(k,NULL,0)==HLMO_KEY_COUNT);
    hlmo_keys_free(k);
    assert(!hlmo_keys_new(-1,repeat,1));
    int invalid[]={HLMO_KEY_COUNT};
    assert(!hlmo_keys_new(1,invalid,1));
    assert(!hlmo_keys_new(1,NULL,1));
    puts("PASS native input ownership, repetition, reconciliation and Back");
}

static void *producer(void *data)
{
    hlmo_transitions *q=data;
    for(int i=0;i<1000;++i) assert(!hlmo_transitions_put(q,"Home"));
    assert(!hlmo_transitions_put(q,"Display"));
    return NULL;
}
static void transitions(void)
{
    hlmo_transitions *q=hlmo_transitions_new();
    assert(q);
    char out[HLMO_TRANSITION_NAME];
    assert(hlmo_transitions_get(q,out,sizeof(out),0)==ETIMEDOUT);
    assert(!hlmo_transitions_put(q,"Home"));
    assert(!hlmo_transitions_get(q,out,sizeof(out),0));
    assert(!strcmp(out,"Home"));
    assert(!hlmo_transitions_put(q,"Home"));
    assert(hlmo_transitions_get(q,out,sizeof(out),0)==ETIMEDOUT);
    hlmo_transitions_finish(q,"Home");
    assert(!hlmo_transitions_put(q,"Home"));
    assert(!hlmo_transitions_get(q,out,sizeof(out),0));
    hlmo_transitions_finish(q,"Home");

    pthread_t workers[4];
    for(size_t i=0;i<4;++i) assert(!pthread_create(&workers[i],NULL,producer,q));
    for(size_t i=0;i<4;++i) assert(!pthread_join(workers[i],NULL));
    assert(!hlmo_transitions_get(q,out,sizeof(out),100));
    assert(!strcmp(out,"Home"));
    assert(!hlmo_transitions_get(q,out,sizeof(out),100));
    assert(!strcmp(out,"Display"));
    assert(hlmo_transitions_get(q,out,sizeof(out),1)==ETIMEDOUT);
    hlmo_transitions_finish(q,"Home");
    hlmo_transitions_finish(q,"Display");

    /* A real timed wait wakes on a producer. */
    assert(!pthread_create(&workers[0],NULL,producer,q));
    assert(!hlmo_transitions_get(q,out,sizeof(out),1000));
    assert(!strcmp(out,"Home"));
    assert(!pthread_join(workers[0],NULL));
    assert(!hlmo_transitions_get(q,out,sizeof(out),0));
    assert(!strcmp(out,"Display"));
    hlmo_transitions_finish(q,"Home");
    hlmo_transitions_finish(q,"Display");

    for(int i=0;i<HLMO_TRANSITION_LIMIT;++i) {
        snprintf(out,sizeof(out),"transition-%d",i);
        assert(!hlmo_transitions_put(q,out));
    }
    assert(hlmo_transitions_put(q,"overflow")==ENOSPC);
    for(int i=0;i<HLMO_TRANSITION_LIMIT;++i) {
        char expected[HLMO_TRANSITION_NAME];
        snprintf(expected,sizeof(expected),"transition-%d",i);
        assert(!hlmo_transitions_get(q,out,sizeof(out),0));
        assert(!strcmp(out,expected));
        hlmo_transitions_finish(q,out);
    }
    assert(hlmo_transitions_get(q,out,sizeof(out),0)==ETIMEDOUT);
    assert(hlmo_transitions_put(q,"")==EINVAL);
    hlmo_transitions_free(q);
    puts("PASS native concurrent coalescing transition queue");
}

static void network(void)
{
    char raw[]="*:テスト用ネットワーク:AA\\:BB\\:CC\\:DD\\:EE\\:FF:80:WPA2";
    assert(hlmo_split_fields(raw)==5);
    const char *fields[]={"*","テスト用ネットワーク","AA:BB:CC:DD:EE:FF","80","WPA2"};
    const char *cursor=raw;
    for(size_t i=0;i<5;++i) {
        assert(!strcmp(cursor,fields[i]));
        cursor+=strlen(cursor)+1;
    }
    char escaped[]="Cafe\\:West:WPA2";
    assert(hlmo_split_fields(escaped)==2);
    assert(!strcmp(escaped,"Cafe:West"));
    assert(!strcmp(escaped+strlen(escaped)+1,"WPA2"));
    char empty[]=":a::b\\\\:";
    assert(hlmo_split_fields(empty)==5);
    char trailing[]="hello\\";
    assert(hlmo_split_fields(trailing)==1 && !strcmp(trailing,"hello"));
    hlmo_network nets[]={
        {"Cafe","cafe",1,40},{"Cafe","cafe",0,80},{"Other","other",0,90},
        {"B","b",0,20},{"B","b",0,81},{"a","a",0,81}
    };
    size_t chosen[6];
    for(int i=0;i<1000;++i) {
        assert(hlmo_unique_networks(nets,6,chosen)==4);
        assert(chosen[0]==0 && chosen[1]==2 && chosen[2]==5 && chosen[3]==4);
    }
    nets[3].ssid=NULL;
    assert(hlmo_unique_networks(nets,6,chosen)==SIZE_MAX);
    assert(hlmo_unique_networks(NULL,0,NULL)==0);
    puts("PASS native Unicode nmcli decoding and AP ranking");
}

static void storage(void)
{
    assert(hlmo_classify(1,"overlay","rw,relatime","tmpfs","tmpfs","rw")==HLMO_STATELESS_LIVE);
    assert(hlmo_classify(1,"overlay","rw,relatime","/dev/vdb1","ext4","rw")==HLMO_PERSISTENT_LIVE);
    assert(hlmo_classify(1,"overlay","rw","/dev/vdb1","iso9660","rw")==HLMO_STATELESS_LIVE);
    assert(hlmo_classify(1,"overlay","rw","/dev/vdb1","ext4","ro")==HLMO_STATELESS_LIVE);
    assert(hlmo_classify(0,"overlay","rw",NULL,NULL,NULL)==HLMO_INSTALLED);
    assert(hlmo_classify(0,"overlay","ro",NULL,NULL,NULL)==HLMO_READ_ONLY);
    assert(hlmo_classify(0,"overlay","errors=remount-rw",NULL,NULL,NULL)==HLMO_READ_ONLY);
    hlmo_partition disk={.type="disk"};
    hlmo_partition parts[2]={{.type="part",.fstype="ext4",.label="persistence",.uuid="abc"},
                             {.type="part",.fstype="ext4"}};
    assert(hlmo_disk_eligible(&disk,parts,2));
    assert(hlmo_partition_eligible(&parts[0]));
    assert(!hlmo_partition_eligible(&parts[1]));
    parts[1].mounted=1;
    assert(!hlmo_disk_eligible(&disk,parts,2));
    parts[1].mounted=0;parts[1].nested=1;
    assert(!hlmo_disk_eligible(&disk,parts,2));
    parts[1].nested=0;parts[1].fstype="swap";
    assert(!hlmo_disk_eligible(&disk,parts,2));
    parts[1].fstype="iso9660";
    assert(!hlmo_disk_eligible(&disk,parts,2));
    parts[0].read_only=1;
    assert(!hlmo_partition_eligible(&parts[0]));
    disk.read_only=1;
    assert(!hlmo_disk_eligible(&disk,parts,1));
    puts("PASS native filesystem mode and persistence candidate guards");
}

static void addresses_and_schedule(void)
{
    static const char *const urls[][2]={
        {"192.168.1.10","http://192.168.1.10:8096/web/"},
        {"media.example.com","http://media.example.com/web/"},
        {"https://media.example.com","https://media.example.com/web/"},
        {"media.example.com:8443","http://media.example.com:8443/web/"},
        {"https://media.example.com/jellyfin","https://media.example.com/jellyfin/web/"},
        {"http://192.168.1.10","http://192.168.1.10/web/"},
        {"192.168.1.10:9000","http://192.168.1.10:9000/web/"},
        {"https://[2001:db8::1]:8096/prefix/web///","https://[2001:db8::1]:8096/prefix/web/"},
        {"HTTP://example.org","http://example.org/web/"}
    };
    char out[HLMO_URL_SIZE];
    for(size_t i=0;i<sizeof(urls)/sizeof(*urls);++i) {
        assert(!hlmo_jellyfin_url(urls[i][0],out,sizeof(out)));
        assert(!strcmp(out,urls[i][1]));
    }
    assert(hlmo_jellyfin_url("example.org",out,2)==ENOSPC);
    const char *bad[]={"","http://","ftp://server","http://user:pw@server","http://server?secret",
        "http://server#frag","host:65536","host:not-a-port","host:","host /web",
        "http://[bogus]","http://[::1]junk","http://\\server","http://server\r\n"};
    for(size_t i=0;i<sizeof(bad)/sizeof(*bad);++i)
        assert(hlmo_jellyfin_url(bad[i],out,sizeof(out))==EINVAL);
    const char *bad_times[]={"25:00","00:99","04:00\nOnCalendar=*","1:00","24:00","-1:00","04:0x"};
    for(size_t i=0;i<sizeof(bad_times)/sizeof(*bad_times);++i)
        assert(!hlmo_schedule_valid(bad_times[i],NULL));
    assert(hlmo_schedule_valid("23:47",NULL));
    assert(hlmo_schedule_valid("00:00","2024-02-29"));
    assert(hlmo_schedule_valid("23:59","2000-02-29"));
    assert(!hlmo_schedule_valid("04:00","1900-02-29"));
    assert(!hlmo_schedule_valid("04:00","2025-02-29"));
    assert(!hlmo_schedule_valid("04:00","2024-04-31"));
    assert(!hlmo_schedule_valid("04:00","2024-13-01"));
    assert(!hlmo_schedule_valid("04:00","0000-01-01"));
    assert(!hlmo_schedule_valid("04:00","2024-01-01\n"));
    puts("PASS native URL normalization and schedule validation");
}

static void playback(void)
{
    const char *p="h264-baseline,h264-high,hevc-main";
    assert(hlmo_media_decision(p,"group","h264"));
    assert(hlmo_media_decision(p,"group","hevc"));
    assert(!hlmo_media_decision(p,"group","vp9"));
    assert(hlmo_media_decision(p,"token","avc1.640028"));
    assert(!hlmo_media_decision(p,"token","avc1.4d401f"));
    assert(!hlmo_media_decision(p,"token","avc1.6e0028"));
    assert(hlmo_media_decision(p,"token","hvc1.1.4.L123"));
    assert(!hlmo_media_decision(p,"token","hev1.2.4.L123"));
    assert(!hlmo_media_decision(p,"blocked","video/mp4; codecs=\"avc1.640028, mp4a.40.2\""));
    assert(hlmo_media_decision(p,"blocked"," VIDEO/mp4; CODECS = 'avc1.4d401f, mp4a.40.2'"));
    assert(!hlmo_media_decision(p,"blocked","audio/ogg; codecs=\"vorbis\""));
    assert(!hlmo_media_decision(p,"blocked","video/mp4"));
    assert(hlmo_media_decision(p,"blocked","video/mp4; x=y; codecs=vp9"));
    p="vp9-2,av1-8";
    assert(hlmo_media_decision(p,"token","vp09.02.40.10"));
    assert(!hlmo_media_decision(p,"token","vp09.02.40.12"));
    assert(!hlmo_media_decision(p,"token","av01.0.08M.10"));
    assert(!hlmo_media_decision(p,"token","av01.1.08M.08"));
    assert(!hlmo_media_decision(p,"token","dvhe.05.01"));
    assert(hlmo_media_decision(p,"token","av01.0.08M.08"));
    assert(!hlmo_media_decision("","group","av1"));
    char huge[9000];memset(huge,'x',sizeof(huge));huge[sizeof(huge)-1]='\0';
    assert(!hlmo_media_decision(p,"token",huge));
    /* Repeated adversarial inputs: exercise truncated MIME strings at every
       boundary without invoking browser/network APIs. */
    const char *input="video/mp4; codecs=\"vp09.02.40.10, mp4a.40.2\"";
    for(size_t len=0;len<=strlen(input);++len) {
        char *copy=malloc(len+1);assert(copy);
        memcpy(copy,input,len);copy[len]='\0';
        (void)hlmo_media_decision(p,"blocked",copy);
        free(copy);
    }
    puts("PASS native codec profiles and MIME policy");
}

static void read_text(const char *path, char *out, size_t capacity)
{
    FILE *f=fopen(path,"rb");assert(f);
    size_t n=fread(out,1,capacity-1,f);
    assert(!ferror(f));out[n]='\0';
    assert(fclose(f)==0);
}
static void permissions(const char *path, mode_t mode)
{
    struct stat s;
    assert(stat(path,&s)==0 && (s.st_mode&0777)==mode);
}
static void files_and_volume(void)
{
    char temp[]="/tmp/hlmo-native-XXXXXX";
    assert(mkdtemp(temp));
    char path[256],enabled[256],policy[256],pins[256],missing[256],content[4096];
    assert(snprintf(path,sizeof(path),"%s/device.json",temp)>0);
    assert(snprintf(enabled,sizeof(enabled),"%s/enabled",temp)>0);
    assert(snprintf(policy,sizeof(policy),"%s/policy",temp)>0);
    assert(snprintf(pins,sizeof(pins),"%s/pins",temp)>0);
    assert(snprintf(missing,sizeof(missing),"%s/missing/file",temp)>0);
    assert(hlmo_atomic_write(missing,"x",1,0600,1)==ENOENT);
    for(int i=0;i<100;++i) {
        assert(!hlmo_atomic_write(path,"{\"schema\":1}",strlen("{\"schema\":1}"),0600,1));
        permissions(path,0600);
    }
    read_text(path,content,sizeof(content));
    assert(!strcmp(content,"{\"schema\":1}"));
    /* Rename failure must remove the temporary file. */
    assert(hlmo_atomic_write(temp,"x",1,0600,1)!=0);
    assert(!hlmo_update_policy("Persistent live",enabled,policy,pins));
    read_text(pins,content,sizeof(content));
    assert(strstr(content,"linux-*") && strstr(content,"Pin-Priority: -1"));
    assert(!access(enabled,F_OK));
    assert(!hlmo_update_policy("Installed",enabled,policy,pins));
    assert(access(pins,F_OK)<0 && errno==ENOENT);
    assert(access(policy,F_OK)<0 && errno==ENOENT);
    assert(!access(enabled,F_OK));
    assert(!hlmo_update_policy("Stateless live",enabled,policy,pins));
    assert(!access(pins,F_OK));
    assert(!hlmo_update_policy("Read-only",enabled,policy,pins));
    assert(access(enabled,F_OK)<0 && errno==ENOENT);
    assert(!access(pins,F_OK)); /* no attempt to modify read-only APT configuration */
    assert(!hlmo_update_policy("unknown",enabled,policy,pins));
    assert(access(pins,F_OK)<0 && errno==ENOENT);
    assert(access(enabled,F_OK)<0 && errno==ENOENT);
    read_text(policy,content,sizeof(content));
    assert(strstr(content,"#clear Unattended-Upgrade::Allowed-Origins;"));
    assert(!hlmo_update_policy("Installed",enabled,policy,pins));
    assert(hlmo_update_policy("Persistent live",enabled,policy,temp)!=0);
    assert(access(enabled,F_OK)<0 && errno==ENOENT);
    hlmo_volume baseline={1,35,0,0}, change={1,40,0,0};
    assert(!hlmo_volume_changed(NULL,&baseline,0));
    assert(hlmo_volume_changed(&baseline,&change,1));
    assert(hlmo_volume_changed(&baseline,&change,0));
    assert(!hlmo_volume_changed(&change,&change,0));
    change.muted=1;
    assert(hlmo_volume_changed(&baseline,&change,0));
    assert(!unlink(path));assert(!unlink(policy));
    DIR *dir=opendir(temp);assert(dir);
    struct dirent *entry;
    while ((entry=readdir(dir))) assert(!strcmp(entry->d_name,".") || !strcmp(entry->d_name,".."));
    assert(!closedir(dir));assert(!rmdir(temp));
    puts("PASS native atomic publication, modes, policy fail-closed and volume events");
}

int main(void)
{
    assert(hlmo_native_abi()==HLMO_NATIVE_ABI);
    key_state();
    transitions();
    network();
    storage();
    addresses_and_schedule();
    playback();
    files_and_volume();
    puts("All native regression groups passed.");
    return 0;
}
