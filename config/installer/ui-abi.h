// SPDX-License-Identifier: GPL-3.0-or-later
// Small ABI surface for amd64 d-i builds using the runtime libraries only.
// Use the vendor headers when present, including for development builds.
#if __has_include(<X11/Xlib.h>) && __has_include(<cairo/cairo-xlib.h>)
#include <X11/Xlib.h>
#include <cairo/cairo-xlib.h>
#else
typedef struct _XDisplay Display;
typedef unsigned long Window;
typedef union {
    int type;
    long pad[24];
    struct {
        int type;
        unsigned long serial;
        int sent;
        Display *display;
        Window window,root,child;
        unsigned long time;
        int x,y,root_x,root_y;
        unsigned int state,button;
        int same_screen;
    } xbutton;
    long xkey[24];
} XEvent;
Display *XOpenDisplay(const char *);
int XDefaultScreen(Display *);
int XDisplayWidth(Display *,int);
int XDisplayHeight(Display *,int);
void *XDefaultVisual(Display *,int);
Window XRootWindow(Display *,int);
Window XCreateSimpleWindow(Display *,Window,int,int,unsigned,unsigned,unsigned,unsigned long,unsigned long);
int XSelectInput(Display *,Window,long);
int XMapRaised(Display *,Window);
int XSync(Display *,int);
int XSetInputFocus(Display *,Window,int,unsigned long);
int XFlush(Display *);
int XConnectionNumber(Display *);
int XPending(Display *);
int XNextEvent(Display *,XEvent *);
unsigned long XLookupKeysym(void *,int);
int XCloseDisplay(Display *);
typedef struct _cairo cairo_t;
typedef struct _cairo_surface cairo_surface_t;
typedef struct _cairo_pattern cairo_pattern_t;
cairo_surface_t *cairo_xlib_surface_create(Display *,Window,void *,int,int);
cairo_surface_t *cairo_image_surface_create(int,int,int);
int cairo_surface_write_to_png(cairo_surface_t *,const char *);
cairo_surface_t *cairo_image_surface_create_for_data(unsigned char *,int,int,int,int);
void cairo_set_source_surface(cairo_t *,cairo_surface_t *,double,double);
void cairo_surface_destroy(cairo_surface_t *);
void cairo_surface_flush(cairo_surface_t *);
cairo_t *cairo_create(cairo_surface_t *);
void cairo_set_source_rgb(cairo_t *,double,double,double);
void cairo_set_source_rgba(cairo_t *,double,double,double,double);
void cairo_new_path(cairo_t *);
void cairo_arc(cairo_t *,double,double,double,double,double);
void cairo_close_path(cairo_t *);
void cairo_fill(cairo_t *);
void cairo_save(cairo_t *);
void cairo_restore(cairo_t *);
void cairo_rectangle(cairo_t *,double,double,double,double);
void cairo_clip(cairo_t *);
void cairo_select_font_face(cairo_t *,const char *,int,int);
void cairo_set_font_size(cairo_t *,double);
void cairo_move_to(cairo_t *,double,double);
void cairo_show_text(cairo_t *,const char *);
void cairo_paint(cairo_t *);
cairo_pattern_t *cairo_pattern_create_linear(double,double,double,double);
void cairo_pattern_add_color_stop_rgb(cairo_pattern_t *,double,double,double,double);
void cairo_set_source(cairo_t *,cairo_pattern_t *);
void cairo_pattern_destroy(cairo_pattern_t *);
void cairo_set_line_width(cairo_t *,double);
void cairo_curve_to(cairo_t *,double,double,double,double,double,double);
void cairo_stroke(cairo_t *);
void cairo_translate(cairo_t *,double,double);
void cairo_scale(cairo_t *,double,double);
#endif
