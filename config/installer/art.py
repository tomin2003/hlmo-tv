# SPDX-License-Identifier: GPL-3.0-or-later
"""Rasterize launcher assets at build time. No SVG loader needed in d-i."""
import ctypes as c
from pathlib import Path
import re
import sys

assets = Path('config/includes.chroot/opt/hlmo-tv/static')
out = Path(sys.argv[1])
palette = (assets/'palette.css').read_text().split('[data-theme=mistral]{', 1)[1].split('}', 1)[0]
colors = dict(re.findall(r'--(\w+):#([0-9a-f]{6})', palette))
try:
    svg = c.CDLL('librsvg-2.so.2')
    cairo = c.CDLL('libcairo.so.2')
except OSError:
    sys.exit('Install librsvg2-2 and libcairo2 to build the installer graphics.')


def bind(lib, name, result, *args):
    fn = getattr(lib, name)
    fn.restype = result
    fn.argtypes = args
    return fn


ptr = c.c_void_p
surface = bind(cairo, 'cairo_image_surface_create', ptr, c.c_int, c.c_int, c.c_int)
context = bind(cairo, 'cairo_create', ptr, ptr)
load = bind(svg, 'rsvg_handle_new_from_file', ptr, c.c_char_p, ptr)
render = bind(svg, 'rsvg_handle_render_document', c.c_int, ptr, ptr, ptr, ptr)
pixels = bind(cairo, 'cairo_image_surface_get_data', ptr, ptr)
flush = bind(cairo, 'cairo_surface_flush', None, ptr)
# Draw the same gradient and SVG for both the custom UI and GTK's native
# installation pages. GTK2 reads a PNG background without an SVG loader.
double = c.c_double
rgb = bind(cairo, 'cairo_set_source_rgb', None, ptr, double, double, double)
paint = bind(cairo, 'cairo_paint', None, ptr)
linear = bind(cairo, 'cairo_pattern_create_linear', ptr, double, double, double, double)
stop = bind(cairo, 'cairo_pattern_add_color_stop_rgb', None, ptr, double, double, double, double)
source = bind(cairo, 'cairo_set_source', None, ptr, ptr)
destroy_pattern = bind(cairo, 'cairo_pattern_destroy', None, ptr)
destroy_context = bind(cairo, 'cairo_destroy', None, ptr)
destroy_surface = bind(cairo, 'cairo_surface_destroy', None, ptr)
png = bind(cairo, 'cairo_surface_write_to_png', c.c_int, ptr, c.c_char_p)
font = bind(cairo, 'cairo_select_font_face', None, ptr, c.c_char_p, c.c_int, c.c_int)
font_size = bind(cairo, 'cairo_set_font_size', None, ptr, double)
move = bind(cairo, 'cairo_move_to', None, ptr, double, double)
text = bind(cairo, 'cairo_show_text', None, ptr, c.c_char_p)
unref = bind(c.CDLL('libgobject-2.0.so.0'), 'g_object_unref', None, ptr)


def asset(cr, name, x, y, w, h):
    handle = load(bytes(assets/(name+'.svg')), None)
    if not handle:
        sys.exit('Cannot load '+name)
    ok = render(handle, cr, (double*4)(x,y,w,h), None)
    unref(handle)
    if not ok:
        sys.exit('Cannot render '+name)


def backdrop(cr, w, h):
    gradient = linear(0,0,w,h)
    stop(gradient,0,.035,.09,.19)
    stop(gradient,.65,.085,.18,.33)
    stop(gradient,1,.20,.15,.36)
    source(cr,gradient)
    paint(cr)
    destroy_pattern(gradient)
    asset(cr,'mistral',0,0,w,h)


def write_png(image, path):
    if png(image, bytes(path)):
        sys.exit('Cannot write '+str(path))


with (out/'art.raw').open('wb') as stream:
    for name, w, h in [('mistral',1100,680), ('icons/settings',48,48), ('icons/wifi',48,48)]:
        image = surface(0,w,h)
        cr = context(image)
        if name == 'mistral':
            backdrop(cr,w,h)
        else:
            asset(cr,name,0,0,w,h)
        flush(image)
        stream.write(c.string_at(pixels(image), w*h*4))
        destroy_context(cr)
        destroy_surface(image)

# d-i's typical 800x600 graphical framebuffer. Use its native aspect
# ratio so the banner and backdrop match the custom screens at that size.
image = surface(0,800,600)
cr = context(image)
backdrop(cr,800,600)
write_png(image,out/'wallpaper.png')
destroy_context(cr)
destroy_surface(image)

# Recreate the installer banner using the same actual launcher icon and
# lettering as the custom screens. The GTK header centers this small image.
banner = out.parent/'usr/share/graphics/logo_debian.png'
banner.parent.mkdir(parents=True,exist_ok=True)
image = surface(0,320,60)
cr = context(image)
asset(cr,'icons/settings',16,13,34,34)
rgb(cr,.95,.97,1)
font(cr,b'sans-serif',0,0)
font_size(cr,24)
move(cr,64,39)
text(cr,b'H L M O   T V')
write_png(image,banner)
destroy_context(cr)
destroy_surface(image)

(out/'palette.h').write_text(''.join(f'#define {k.upper()} 0x{v}\n' for k,v in colors.items()))
theme = Path('config/installer/gtkrc').read_text()
for key, value in colors.items():
    theme = theme.replace('@'+key+'@', '#'+value)
(out/'gtkrc').write_text(theme)
