// SPDX-License-Identifier: GPL-3.0-or-later
// HLMO graphical installer. The only output is a selection for partman.
// Drawing and input share the same logical coordinates at every resolution.
#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>
#include <time.h>
#include <poll.h>
#include <unistd.h>
#include "ui-abi.h"

#define DIR "/tmp/hlmo-install/"
#define MAX_ROWS 1024
#include "palette.h"
#define PAGE 8
#define WHITE 0xf3f8ff
#define BLUE ACCENT
#define DARK BG
extern unsigned char artwork[];
typedef struct { char label[192], detail[192], value[128], code[8]; } Row;
static Row regions[MAX_ROWS], disks[MAX_ROWS], countries[MAX_ROWS];
enum { COUNTRY, DRIVE, PROGRESS, ZONE, NETWORK };
static int nr, nd, nc, region, disk, country, zone, stage, details, tick, early;
static int first[MAX_ROWS+1], online, manual;
static Row network[]={
    {.label="Automatic (DHCP)"},
    {.label="Manual IP configuration"}
};

static void group_regions(void) {
    for(int i=0;i<nr;i++) {
        if(i && !strcmp(regions[i].code,regions[i-1].code)) continue;
        first[nc]=i;
        countries[nc++]=regions[i];
    }
    first[nc]=nr;
}
static int count(void) {
    if(stage==NETWORK) return 2;
    if(stage==DRIVE) return nd;
    if(stage==ZONE) return first[country+1]-first[country];
    return nc;
}
static int *selection(void) {
    if(stage==NETWORK) return &manual;
    return stage==DRIVE?&disk:stage==ZONE?&zone:&country;
}
static Row *rows(void) {
    if(stage==NETWORK) return network;
    return stage==DRIVE?disks:stage==ZONE?regions+first[country]:countries;
}
static double scale=1, dx, dy;
static cairo_t *cr;
static Display *display;
static Window window;

static void rgb(int color) {
    cairo_set_source_rgb(cr, ((color>>16)&255)/255., ((color>>8)&255)/255., (color&255)/255.);
}
static void box(double x,double y,double w,double h,double r,int color) {
    rgb(color);
    cairo_new_path(cr);
    cairo_arc(cr,x+w-r,y+r,r,-1.571,0);
    cairo_arc(cr,x+w-r,y+h-r,r,0,1.571);
    cairo_arc(cr,x+r,y+h-r,r,1.571,3.142);
    cairo_arc(cr,x+r,y+r,r,3.142,4.713);
    cairo_close_path(cr);
    cairo_fill(cr);
}
static void label(double x,double y,double size,int color,const char *s,int bold,double width) {
    cairo_save(cr);
    cairo_rectangle(cr,x,y-size-4,width,size*1.6);
    cairo_clip(cr);
    cairo_select_font_face(cr,"sans-serif",0,bold);
    cairo_set_font_size(cr,size);
    rgb(color);
    cairo_move_to(cr,x,y);
    cairo_show_text(cr,s);
    cairo_restore(cr);
}
static int read_rows(const char *file, Row *rows, int drives) {
    FILE *f=fopen(file,"r");
    if (!f) return 0;
    int count=0;
    char buf[512];
    while (count<MAX_ROWS && fgets(buf,sizeof buf,f)) {
        char *save=NULL, *a=strtok_r(buf,"\t\n",&save), *b=strtok_r(NULL,"\t\n",&save),
             *c=strtok_r(NULL,"\t\n",&save), *d=strtok_r(NULL,"\t\n",&save);
        if (!a || !b || !c) continue;
        Row *row=&rows[count++];
        snprintf(row->label,sizeof row->label,"%s",drives?(d?d:"Drive"):a);
        snprintf(row->value,sizeof row->value,"%s",drives?a:b);
        if (drives) snprintf(row->detail,sizeof row->detail,"%.1f GB   •   %.90s",strtod(b,NULL)*512/1e9,a);
        else {
            snprintf(row->code,sizeof row->code,"%s",c);
            snprintf(row->detail,sizeof row->detail,"%s",b);
            for (char *p=row->detail; *p; ++p) if (*p=='_') *p=' ';
        }
    }
    fclose(f);
    return count;
}
static void background(void) {
    rgb(DARK); cairo_paint(cr);
    cairo_pattern_t *g=cairo_pattern_create_linear(0,0,1100,700);
    cairo_pattern_add_color_stop_rgb(g,0,.035,.09,.19);
    cairo_pattern_add_color_stop_rgb(g,.65,.085,.18,.33);
    cairo_pattern_add_color_stop_rgb(g,1,.20,.15,.36);
    cairo_set_source(cr,g); cairo_paint(cr); cairo_pattern_destroy(g);
    for(int i=0;i<2;i++) {
        int w=i?48:1100,h=i?48:680;
        unsigned char *data=artwork+(i?1100*680*4:0);
        if(i && stage==NETWORK) data+=48*48*4;
        cairo_surface_t *img=cairo_image_surface_create_for_data(data,0,w,h,w*4);
        cairo_set_source_surface(cr,img,i?61:0,i?40:0);
        cairo_paint(cr);
        cairo_surface_destroy(img);
    }
    label(122,73,23,WHITE,"H L M O   T V",0,300);
    label(902,71,16,BLUE,"System setup",0,170);
}
static void progress(void) {
    char phase[220]="Preparing HLMO TV", history[5][160]={{0}}, line[512];
    int n=0;
    FILE *f=fopen("/target/tmp/hlmo-install-phases","r");
    if (!f) f=fopen(DIR "progress","r");
    if (f) {
        while (fgets(line,sizeof line,f)) {
            line[strcspn(line,"\r\n")]=0;
            snprintf(phase,sizeof phase,"%.210s",line);
            snprintf(history[n++%5],160,"%.155s",line);
        }
        fclose(f);
    }
    f=fopen("/target/tmp/hlmo-install.log","r");
    if (f) {
        if (fseek(f,0,SEEK_END)==0 && ftell(f)>4096) fseek(f,-4096,SEEK_END);
        else rewind(f);
        while (fgets(line,sizeof line,f)) {
            line[strcspn(line,"\r\n")]=0;
            // Keep terminal escapes and malformed UTF-8 out of Cairo.
            for (char *p=line;*p;p++) if ((unsigned char)*p<32 || (unsigned char)*p>126) *p=' ';
            if (*line) snprintf(history[n++%5],160,"%.155s",line);
        }
        fclose(f);
    }
    label(100,220,43,WHITE,"Installing HLMO TV",1,910);
    label(100,284,25,BLUE,phase,0,900);
    box(100,329,900,8,4,0x354968);
    int position=tick%148;
    box(100+(position>74?148-position:position)*10,329,160,8,4,BLUE);
    label(100,391,19,MUTED,"Keep the computer powered on until installation finishes.",0,900);
    label(100,452,18,WHITE,details?"Enter   Hide details":"Enter   Show details",1,500);
    if (details) for (int i=n>5?n-5:0,j=0;i<n;i++,j++)
        label(100,493+j*26,15,MUTED,history[i%5],0,910);
}
static void draw(void) {
    cairo_save(cr);
    cairo_translate(cr,dx,dy); cairo_scale(cr,scale,scale);
    background();
    if (stage==2) progress();
    else {
        int current=*selection(), n=count(), top=current/PAGE*PAGE;
        Row *items=rows();
        int drive=stage==DRIVE;
        label(65,171,31,WHITE,stage==NETWORK?"Network":drive?"Installation drive":stage==ZONE?"Time zone":"Region",0,330);
        label(65,213,17,MUTED,stage==NETWORK?"Ethernet or Wi-Fi":drive?"Choose a whole drive.":stage==ZONE?
              countries[country].label:"Choose your country.",0,315);
        if(stage==NETWORK) {
            label(65,260,16,MUTED,"Most home networks use DHCP.",0,325);
            label(65,306,16,MUTED,"If Wi-Fi is needed, choose your",0,325);
            label(65,331,16,MUTED,"network on the next screens.",0,325);
        } else if(drive) {
            label(65,263,16,0xffccb3,"Confirming the next step erases",0,323);
            label(65,287,16,0xffccb3,"all data on that drive.",0,320);
            label(65,356,15,BLUE,regions[region].detail,0,320);
        } else {
            label(65,254,15,BLUE,"Type a letter to jump ahead.",0,320);
            if(stage==COUNTRY) {
                int zones=first[country+1]-first[country];
                label(65,338,16,WHITE,zones==1?items[current].detail:"Choose a time zone next",0,325);
            }
        }
        char page[64];
        snprintf(page,sizeof page,"%d / %d",current+1,n);
        label(932,121,14,MUTED,page,0,120);
        for(int i=top;i<top+PAGE && i<n;i++) {
            int y=134+(i-top)*55, active=i==current;
            if(active) box(392,y-2,648,52,10,FOCUS);
            box(394,y,644,48,8,active?0x275885:SURFACE);
            label(414,y+31,18,WHITE,stage==ZONE?items[i].detail:items[i].label,0,drive?329:570);
            if(drive) label(752,y+30,14,MUTED,items[i].detail,0,264);
            else if(stage==COUNTRY && first[i+1]-first[i]>1) {
                rgb(BLUE); cairo_set_line_width(cr,2);
                cairo_move_to(cr,1008,y+18);
                cairo_curve_to(cr,1010,y+20,1012,y+22,1014,y+24);
                cairo_curve_to(cr,1012,y+26,1010,y+28,1008,y+30);
                cairo_stroke(cr);
            }
        }
        label(65,619,15,MUTED,stage?"Esc   Back":"Esc   Advanced installer",0,320);
        label(395,619,15,MUTED,"Arrows   Select      PgUp / PgDn   Browse",0,350);
        box(814,590,224,45,8,0x285e84);
        label(830,619,16,FOCUS,drive?"Enter   Review drive":"Enter   Continue",0,205);
    }
    cairo_restore(cr);
}
static int key(unsigned long k) {
    if(stage==2) {
        if(k==0xff0d || k==32 || k==0xff52 || k==0xff54) details=!details;
        return 0;
    }
    int *sel=selection(), n=count();
    if(k==0xff1b) {
        if(stage==COUNTRY) return -1;
        stage=(stage==DRIVE || stage==NETWORK) && first[country+1]-first[country]>1?ZONE:COUNTRY;
    } else if(k==0xff0d || k==0xff8d) {
        if(stage==DRIVE || stage==NETWORK) return 1;
        if(stage==COUNTRY) {
            zone=0;
            if(first[country+1]-first[country]>1) {stage=ZONE;return 0;}
        }
        region=first[country]+zone;
        if(online) {stage=NETWORK;return 0;}
        if(early) return 1;
        stage=DRIVE;
    } else if(k==0xff52 || k==0xff51) (*sel)--;
    else if(k==0xff54 || k==0xff53) (*sel)++;
    else if(k==0xff55) *sel-=PAGE;
    else if(k==0xff56) *sel+=PAGE;
    else if(k==0xff50) *sel=0;
    else if(k==0xff57) *sel=n-1;
    else if(stage!=DRIVE && k<128 && isalpha((int)k)) {
        for(int i=1;i<=n;i++) {
            int j=(*sel+i)%n;
            if(tolower((unsigned char)(stage==ZONE?rows()[j].detail:rows()[j].label)[0])==tolower((int)k)){*sel=j;break;}
        }
    }
    if(*sel<0) *sel=0;
    if(*sel>=n) *sel=n-1;
    return 0;
}
static int click(int x,int y) {
    if(stage==2){if(y>=410 && y<=477)details=!details;return 0;}
    if(x>=394 && x<=1038 && y>=134 && y<574) {
        int *sel=selection();
        int index=*sel/PAGE*PAGE+(y-134)/55;
        if(index<count()) *sel=index;
    } else if(y>=587 && y<646 && x>=811 && x<=1040) return key(0xff0d);
    else if(y>=587 && y<646 && x>=60 && x<=400) return key(0xff1b);
    return 0;
}
int main(int argc,char **argv) {
    if(argc<2) return 2;
    int preview=!strcmp(argv[1],"preview") && argc==6;
    online=!strcmp(argv[1],"online");
    early=online || !strcmp(argv[1],"region");
    if(!strcmp(argv[1],"progress")) stage=2;
    else if(!early && !preview && strcmp(argv[1],"choose")) return 2;
    if(stage!=2) {
        nr=read_rows(preview?argv[2]:"/hlmo/regions",regions,0);
        group_regions();
        if(!early) nd=read_rows(preview?argv[3]:DIR "disks",disks,1);
        if(!nr || (!early && !nd)) return 2;
        FILE *saved=early || preview?NULL:fopen(DIR "location","r");
        if(saved) {
            char name[128],code[8];
            if(fscanf(saved,"%127s %7s",name,code)==2) {
                for(int i=0;i<nr;i++) {
                    if(strcmp(name,regions[i].value) || strcmp(code,regions[i].code)) continue;
                    while(first[country+1]<=i) country++;
                    region=i;zone=i-first[country];stage=DRIVE;break;
                }
            }
            fclose(saved);
        }
    }
    #ifdef HLMO_PREVIEW
    if(preview) {
        cairo_surface_t *surface=cairo_image_surface_create(0,1100,680);
        cr=cairo_create(surface);
        int result=0;
        online=argv[4][0]=='@';
        for(char *p=argv[4]+online;*p && !result;p++)
            result=key(*p=='+'?0xff0d:*p=='-'?0xff1b:*p=='>'?0xff54:*p=='<'?0xff52:(unsigned char)*p);
        if(result<0)return 1;
        draw();
        if(cairo_surface_write_to_png(surface,argv[5]))return 2;
        if(result>0 && online) printf("%s %s %d\n",regions[region].value,regions[region].code,manual);
        else if(result>0)printf("%s %s %s\n",disks[disk].value,regions[region].value,regions[region].code);
        return 0;
    }
    #else
    if(preview) return 2;
    #endif
    display=XOpenDisplay(NULL);
    if(!display)return 2;
    int screen=XDefaultScreen(display),w=XDisplayWidth(display,screen),h=XDisplayHeight(display,screen);
    scale=w/1100. < h/680. ? w/1100. : h/680.;
    dx=(w-1100*scale)/2; dy=(h-680*scale)/2;
    window=XCreateSimpleWindow(display,XRootWindow(display,screen),0,0,w,h,0,0,0);
    XSelectInput(display,window,1|4|32768);
    XMapRaised(display,window);
    XSync(display,0);
    XSetInputFocus(display,window,1,0);
    cairo_surface_t *surface=cairo_xlib_surface_create(display,window,XDefaultVisual(display,screen),w,h);
    cr=cairo_create(surface);
    int result=0;
    while(!result) {
        draw();cairo_surface_flush(surface);XFlush(display);
        struct pollfd fd={.fd=XConnectionNumber(display),.events=POLLIN};
        if(!XPending(display) && poll(&fd,1,stage==2?70:-1)<=0){tick++;continue;}
        while(!result && XPending(display)) {
            XEvent ev;
            XNextEvent(display,&ev);
            if(ev.type==2) result=key(XLookupKeysym(&ev.xkey,0));
            if(ev.type==4) {
                if(ev.xbutton.button==4 || ev.xbutton.button==5) result=key(ev.xbutton.button==4?0xff52:0xff54);
                else if(ev.xbutton.button==1) result=click((ev.xbutton.x-dx)/scale,(ev.xbutton.y-dy)/scale);
            }
        }
    }
    XCloseDisplay(display);
    if(result<0)return 1;
    if(early) printf("%s %s %d\n",regions[region].value,regions[region].code,manual);
    else printf("%s %s %s\n",disks[disk].value,regions[region].value,regions[region].code);
    return 0;
}
