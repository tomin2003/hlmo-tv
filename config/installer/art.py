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
with (out/'art.raw').open('wb') as stream:
    for name, w, h in [('mistral',1100,680), ('icons/settings-glass',48,48), ('icons/wifi',48,48)]:
        image = surface(0,w,h)
        handle = load(bytes(assets/(name+'.svg')), None)
        if not handle or not render(handle, context(image), (c.c_double*4)(0,0,w,h), None):
            sys.exit('Cannot render '+name)
        flush(image)
        stream.write(c.string_at(pixels(image), w*h*4))

(out/'palette.h').write_text(''.join(f'#define {k.upper()} 0x{v}\n' for k,v in colors.items()))
theme = Path('config/installer/gtkrc').read_text()
for key, value in colors.items():
    theme = theme.replace('@'+key+'@', '#'+value)
(out/'gtkrc').write_text(theme)
