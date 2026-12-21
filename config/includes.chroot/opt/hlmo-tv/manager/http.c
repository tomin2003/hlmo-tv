/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "manager.h"
#include <microhttpd.h>
#include <arpa/inet.h>
#include <sys/random.h>
#include <fcntl.h>
#define BODY_LIMIT 32768
#define LOCAL_ORIGIN "http://127.0.0.1:8080"
#define LOCAL_HOST "127.0.0.1:8080"
static struct MHD_Daemon *http_daemon;
static char token[65];
static char host[64],origin[80];
typedef struct {GByteArray *body;bool oversize;} Request;
const char *http_token(void){return token;}
static bool random_token(void){
    unsigned char raw[32];size_t used=0;while(used<sizeof raw){ssize_t n=getrandom(raw+used,sizeof raw-used,0);if(n<0){if(errno==EINTR)continue;return false;}used+=(size_t)n;}
    for(size_t i=0;i<sizeof raw;i++)g_snprintf(token+i*2,3,"%02x",raw[i]);
    explicit_bzero(raw,sizeof raw);return true;
}
static bool authorized(const char *candidate){
    if(!candidate||strlen(candidate)!=strlen(token))return false;
    unsigned char diff=0;for(size_t i=0;i<strlen(token);i++)diff|=(unsigned char)(token[i]^candidate[i]);return !diff;
}
static enum MHD_Result send_response(struct MHD_Connection *c,unsigned status,struct MHD_Response *r,const char *type,bool api){
    if(!r)return MHD_NO;
    MHD_add_response_header(r,MHD_HTTP_HEADER_CONTENT_TYPE,type);
    MHD_add_response_header(r,"Content-Security-Policy","frame-ancestors 'none'; object-src 'none'; base-uri 'none'");
    MHD_add_response_header(r,"X-Content-Type-Options","nosniff");
    if(api)MHD_add_response_header(r,"Cache-Control","no-store");
    enum MHD_Result result=MHD_queue_response(c,status,r);MHD_destroy_response(r);return result;
}
static enum MHD_Result respond(struct MHD_Connection *c,unsigned status,J *o){
    const char *json=o?json_object_to_json_string_ext(o,JSON_C_TO_STRING_PLAIN):"null";
    struct MHD_Response *r=MHD_create_response_from_buffer(strlen(json),(void*)json,MHD_RESPMEM_MUST_COPY);
    json_object_put(o);return send_response(c,status,r,"application/json; charset=utf-8",true);
}
static J *settings_route(const char *category,const char *action,J *data){
    if(EQ(category,"storage"))return storage_action(action,data);
    if(EQ(category,"updates"))return updates_action(action,data);
    if(EQ(category,"network"))return network_action(action,data);
    if(EQ(category,"bluetooth"))return bluetooth_action(action,data);
    if(EQ(category,"time"))return time_action(action,data);
    if(EQ(category,"audio"))return audio_action(action,data);
    if(EQ(category,"apps"))return apps_action(action,data);
    if(EQ(category,"display"))return display_action(action,data);
    if(EQ(category,"ssh"))return ssh_action(action,data);
    if(EQ(category,"remote"))return remote_action(action,data);
    if(EQ(category,"system")){
        if(!action)return system_status();
        if(EQ(action,"password")||EQ(action,"ssh")){g_autoptr(J) o=ssh_action(EQ(action,"ssh")?"toggle":"password",data);return o?system_status():NULL;}
        return fail("Unknown system operation");
    }
    if(!action&&EQ(category,"volume"))return volume_read();
    if(!action&&EQ(category,"pairing"))return pairing_status();
    if(!action&&EQ(category,"indicators")){
        J *o=network_indicators();g_autoptr(J) radio=bluetooth_indicators();ADD(o,"bluetooth",copy(get(radio,"powered")));ADD(o,"bt_available",copy(get(radio,"available")));ADD(o,"bt_connected",copy(get(radio,"connected")));
        ADD(o,"bt_busy",BOOL(boolean(radio,"busy")||boolean(radio,"discovering")));g_autofree char *clock=clock_text();ADD(o,"clock",STR(clock));return o;
    }
    if(action&&EQ(category,"power")&&(EQ(action,"poweroff")||EQ(action,"reboot")||EQ(action,"suspend"))&&boolean(data,"confirmed")){
        if(!CMD(5,"systemctl","--no-block",action))return NULL;
        J *o=OBJ();ADD(o,"ok",BOOL(true));return o;
    }
    return fail("Unknown settings operation");
}
static const char *mime(const char *path){
    if(g_str_has_suffix(path,".html"))return "text/html; charset=utf-8";
    if(g_str_has_suffix(path,".js"))return "text/javascript; charset=utf-8";
    if(g_str_has_suffix(path,".css"))return "text/css; charset=utf-8";
    if(g_str_has_suffix(path,".svg"))return "image/svg+xml";
    if(g_str_has_suffix(path,".wav"))return "audio/wav";
    if(g_str_has_suffix(path,".png"))return "image/png";
    return NULL;
}
static enum MHD_Result static_file(struct MHD_Connection *c,const char *url){
    const char *rel=EQ(url,"/")?"index.html":g_str_has_prefix(url,"/static/")?url+8:NULL;
    if(!rel||!*rel||rel[0]=='/'||strchr(rel,'\\')||!mime(rel))return respond(c,404,error_json("Not found"));
    g_auto(GStrv) parts=g_strsplit(rel,"/",-1);
    for(char **p=parts;*p;++p)if(!**p||EQ(*p,".")||EQ(*p,"..")||(*p)[0]=='.')return respond(c,404,error_json("Not found"));
    g_autofree char *root=base_path("static");int fd=open(root,O_RDONLY|O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC);
    if(fd<0)return respond(c,404,error_json("Not found"));
    for(char **p=parts;*p;p++){
        int next=openat(fd,*p,O_RDONLY|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK|(p[1]?O_DIRECTORY:0));close(fd);fd=next;if(fd<0)break;
    }
    struct stat st;if(fd<0||fstat(fd,&st)||!S_ISREG(st.st_mode)){if(fd>=0)close(fd);return respond(c,404,error_json("Not found"));}
    struct MHD_Response *r=MHD_create_response_from_fd64((uint64_t)st.st_size,fd);if(!r)close(fd);return send_response(c,200,r,mime(rel),false);
}
static enum MHD_Result handler(void *cls,struct MHD_Connection *c,const char *url,const char *method,const char *version,const char *upload,size_t *upload_size,void **con_cls){
    (void)cls;(void)version;
    if(!*con_cls){Request *r=g_new0(Request,1);r->body=g_byte_array_new();*con_cls=r;return MHD_YES;}
    Request *r=*con_cls;
    if(*upload_size){
        if(*upload_size>BODY_LIMIT||r->body->len>BODY_LIMIT-*upload_size)r->oversize=true;
        if(!r->oversize)g_byte_array_append(r->body,(const guint8*)upload,(guint)*upload_size);
        *upload_size=0;return MHD_YES;
    }
    clear_error();bool post=EQ(method,"POST"),get_method=EQ(method,"GET");
    const char *h=MHD_lookup_connection_value(c,MHD_HEADER_KIND,"Host"),*o=MHD_lookup_connection_value(c,MHD_HEADER_KIND,"Origin");
    if(!EQ(h,host)||(o&&!EQ(o,origin)))return respond(c,403,error_json("Forbidden"));
    if(r->oversize)return respond(c,413,error_json("Request body too large"));
    if(!post&&!get_method)return respond(c,405,error_json("Method not allowed"));
    if(EQ(url,"/api/apps")&&get_method){
        g_autoptr(J) a=apps_config();if(!a)return respond(c,500,error_json("Application configuration unavailable"));
        J *names=ARR();json_object_object_foreach(a,key,value){(void)value;APP(names,STR(key));}
        J *out=OBJ();ADD(out,"apps",names);ADD(out,"token",STR(token));return respond(c,200,out);
    }
    if(!g_str_has_prefix(url,"/api/"))return get_method?static_file(c,url):respond(c,405,error_json("Method not allowed"));
    if(!authorized(MHD_lookup_connection_value(c,MHD_HEADER_KIND,"X-HLMO-Token")))return respond(c,403,error_json("Forbidden"));
    g_autoptr(J) data=NULL;
    if(post){
        if(r->body->len&&memchr(r->body->data,0,r->body->len))return respond(c,400,error_json("Invalid JSON"));
        g_byte_array_append(r->body,(const guint8*)"\0",1);
        data=parse((const char*)r->body->data);if(!data||!json_object_is_type(data,json_type_object))return respond(c,400,error_json("Invalid JSON object"));
    }
    J *result=NULL;unsigned status=200;
    if(EQ(url,"/api/launch")&&post){
        const char *name=required(data,"app");if(name&&launch_app(name)){result=OBJ();ADD(result,"ok",BOOL(true));}
    }else if(EQ(url,"/api/recovery")&&get_method)result=recovery_status();
    else if(g_str_has_prefix(url,"/api/settings/")){
        g_auto(GStrv) segments=g_strsplit(url+14,"/",-1);
        if(segments[0]&&*segments[0]&&((get_method&&!segments[1])||(post&&segments[1]&&*segments[1]&&!segments[2]))){
            const char *category=segments[0],*action=post?segments[1]:NULL;
            if(api_test_mode&&post&&!(EQ(category,"bluetooth")&&EQ(action,"reply")))result=fail("Mutations disabled in API test mode");
            else result=settings_route(category,action,data);
        }else status=404;
    }else status=404;
    if(!result){if(status==200)status=400;result=error_json(status==404?"Not found":last_error());}
    return respond(c,status,result);
}
static void completed(void *cls,struct MHD_Connection *c,void **ptr,enum MHD_RequestTerminationCode toe){
    (void)cls;(void)c;(void)toe;Request *r=*ptr;if(r){if(r->body->data)explicit_bzero(r->body->data,r->body->len);g_byte_array_unref(r->body);g_free(r);}*ptr=NULL;
}
int http_start(unsigned port){
    if(port<1||port>65535||!random_token())return 1;
    g_snprintf(host,sizeof host,"127.0.0.1:%u",port);g_snprintf(origin,sizeof origin,"http://%s",host);
    struct sockaddr_in addr={.sin_family=AF_INET,.sin_port=htons((uint16_t)port),.sin_addr={.s_addr=htonl(INADDR_LOOPBACK)}};
    http_daemon=MHD_start_daemon(MHD_USE_INTERNAL_POLLING_THREAD|MHD_USE_ERROR_LOG,(uint16_t)port,NULL,NULL,handler,NULL,
        MHD_OPTION_SOCK_ADDR,(struct sockaddr*)&addr,MHD_OPTION_THREAD_POOL_SIZE,(unsigned int)8,
        MHD_OPTION_CONNECTION_LIMIT,(unsigned int)32,MHD_OPTION_CONNECTION_TIMEOUT,(unsigned int)120,
        MHD_OPTION_NOTIFY_COMPLETED,completed,NULL,MHD_OPTION_END);
    return http_daemon?0:1;
}
void http_stop(void){if(http_daemon){MHD_stop_daemon(http_daemon);http_daemon=NULL;}explicit_bzero(token,sizeof token);}
