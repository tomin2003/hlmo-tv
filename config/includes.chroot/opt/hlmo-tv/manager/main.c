/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "manager.h"
static void stop_signal(int sig){(void)sig;stopping=1;}
int main(int argc,char **argv){
    signal(SIGINT,stop_signal);signal(SIGTERM,stop_signal);signal(SIGPIPE,SIG_IGN);
    if(argc==2&&EQ(argv[1],"--quiet-console"))return quiet_console();
    if(argc==2&&EQ(argv[1],"--storage-prepare"))return storage_prepare();
    if(argc==2&&EQ(argv[1],"--media-probe"))return media_probe_main();
    if(argc==3&&EQ(argv[1],"--update"))return update_run(argv[2]);
    transitions=hlmo_transitions_new();if(!transitions)return 1;
    int result=0;
    if(argc==5&&EQ(argv[1],"--api-test")){
        /* Explicit test mode, no hardware or mutating settings operations. */
        api_test_mode=true;hlmo_base=argv[2];hlmo_state=argv[3];unsigned port=(unsigned)strtoul(argv[4],NULL,10);
        result=http_start(port);
        if(!result){g_print("ready\n");fflush(stdout);while(!stopping)g_usleep(50000);http_stop();}
    }else if(argc==1)result=lifecycle_run();
    else{g_printerr("Usage: hlmo-tv [--storage-prepare|--update manual|--update automatic|--quiet-console|--media-probe]\n");result=2;}
    hlmo_transitions_free(transitions);clear_error();return result;
}
