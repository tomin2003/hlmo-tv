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
#define PAGE 5
#define WHITE 0xf3f8ff
#define MUTED 0xb9cce6
#define BLUE 0x85e2ff
#define DARK 0x0b1930

typedef struct { char label[192], detail[192], value[128], code[8]; } Row;
static Row regions[MAX_ROWS], disks[MAX_ROWS];
static int nr, nd, region, disk, stage, details, tick;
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
    for (int i=0;i<32;i++) {
        cairo_set_source_rgba(cr,.4,.83,1,.06);
        cairo_set_line_width(cr,1.3);
        cairo_move_to(cr, -100,350+i*6);
        cairo_curve_to(cr,350,760+i*6,820,60+i*6,1280,235+i*6);
        cairo_stroke(cr);
    }
    label(64,67,26,WHITE,"H L M O   T V",1,380);
    label(64,107,17,BLUE,"SYSTEM SETUP",1,380);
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
    label(100,452,18,WHITE,details?"Hide details   ↑":"Show details   ↓",1,500);
    if (details) for (int i=n>5?n-5:0,j=0;i<n;i++,j++)
        label(100,493+j*26,15,MUTED,history[i%5],0,910);
}
static void draw(void) {
    cairo_save(cr);
    cairo_translate(cr,dx,dy); cairo_scale(cr,scale,scale);
    background();
    if (stage==2) progress();
    else {
        Row *rows=stage?disks:regions;
        int current=stage?disk:region, count=stage?nd:nr;
        int top=current/PAGE*PAGE;
        label(64,208,38,WHITE,stage?"Choose a drive":"Your region",1,368);
        label(64,257,20,MUTED,stage?"Use the entire selected drive.":"Choose a country and city",0,371);
        label(64,287,20,MUTED,stage?"Review before erasing.":"for your local clock.",0,371);
        if (stage) {
            label(64,350,20,0xffccb3,"All data on this drive",1,360);
            label(64,380,20,0xffccb3,"will be erased.",1,360);
        } else {
            label(64,356,17,BLUE,"Type a letter to jump ahead.",0,370);
        }
        char page[64];
        snprintf(page,sizeof page,"%d of %d",current+1,count);
        label(457,105,19,MUTED,page,0,420);
        for (int i=top;i<top+PAGE && i<count;i++) {
            int y=125+(i-top)*86, active=i==current;
            box(450,y,590,77,14,active?0xc1eaff:0x1c3451);
            label(473,y+32,22,active?DARK:WHITE,rows[i].label,1,530);
            label(473,y+59,17,active?0x224767:MUTED,rows[i].detail,0,530);
        }
        label(64,625,17,MUTED,stage?"Esc   Back":"Esc   Advanced installer",0,375);
        label(453,625,17,MUTED,"↑ ↓   Select     PgUp / PgDn   Browse",0,350);
        box(811,587,229,59,15,BLUE);
        label(834,624,19,DARK,stage?"Review drive":"Continue",1,200);
    }
    cairo_restore(cr);
}
static int key(unsigned long k) {
    if(stage==2) {
        if(k==0xff0d || k==32 || k==0xff52 || k==0xff54) details=!details;
        return 0;
    }
    int *sel=stage?&disk:&region, n=stage?nd:nr;
    if(k==0xff1b) {
        if(!stage) return -1;
        stage=0;
    } else if(k==0xff0d || k==0xff8d) {
        if(stage) return 1;
        stage=1;
    } else if(k==0xff52 || k==0xff51) (*sel)--;
    else if(k==0xff54 || k==0xff53) (*sel)++;
    else if(k==0xff55) *sel-=PAGE;
    else if(k==0xff56) *sel+=PAGE;
    else if(k==0xff50) *sel=0;
    else if(k==0xff57) *sel=n-1;
    else if(!stage && k<128 && isalpha((int)k)) {
        for(int i=1;i<=n;i++) {
            int j=(region+i)%n;
            if(tolower((unsigned char)regions[j].label[0])==tolower((int)k)){region=j;break;}
        }
    }
    if(*sel<0) *sel=0;
    if(*sel>=n) *sel=n-1;
    return 0;
}
static int click(int x,int y) {
    if(stage==2){if(y>=410 && y<=477)details=!details;return 0;}
    if(x>=450 && x<=1040 && y>=125 && y<555) {
        int *sel=stage?&disk:&region;
        int index=*sel/PAGE*PAGE+(y-125)/86;
        if(index<(stage?nd:nr)) *sel=index;
    } else if(y>=587 && y<646 && x>=811 && x<=1040) return key(0xff0d);
    else if(y>=587 && y<646 && x>=60 && x<=400) return key(0xff1b);
    return 0;
}
int main(int argc,char **argv) {
    if(argc<2) return 2;
    int preview=!strcmp(argv[1],"preview") && argc==6;
    if(!strcmp(argv[1],"progress")) stage=2;
    else if(!preview && strcmp(argv[1],"choose")) return 2;
    if(stage!=2) {
        nr=read_rows(preview?argv[2]:"/hlmo/regions",regions,0);
        nd=read_rows(preview?argv[3]:DIR "disks",disks,1);
        if(!nr || !nd) return 2;
    }
    #ifdef HLMO_PREVIEW
    if(preview) {
        cairo_surface_t *surface=cairo_image_surface_create(0,1100,680);
        cr=cairo_create(surface);
        int result=0;
        for(char *p=argv[4];*p && !result;p++)
            result=key(*p=='+'?0xff0d:*p=='-'?0xff1b:*p=='>'?0xff54:*p=='<'?0xff52:(unsigned char)*p);
        if(result<0)return 1;
        draw();
        if(cairo_surface_write_to_png(surface,argv[5]))return 2;
        if(result>0)printf("%s %s %s\n",disks[disk].value,regions[region].value,regions[region].code);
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
    printf("%s %s %s\n",disks[disk].value,regions[region].value,regions[region].code);
    return 0;
}
