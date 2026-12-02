# SPDX-License-Identifier: GPL-3.0-or-later
"""Run only as the browser account. A profile counts once a decoder outputs a frame."""
from pathlib import Path
import json
import os

SAMPLES = Path(__file__).with_name('media-samples')
FORMATS = {
    'h264': ('video/x-h264', 'h264parse'),
    'hevc': ('video/x-h265', 'h265parse'),
    'vp8': ('video/x-vp8', ''),
    'vp9': ('video/x-vp9', 'vp9parse'),
    'av1': ('video/x-av1', 'av1parse'),
    'mpeg2': ('video/mpeg,mpegversion=(int)2', 'mpegvideoparse'),
}


def outputs_frame(Gst, sample, parser, factory):
    pipeline = None
    try:
        # Only the demuxer chooses a pad dynamically. The decoder is explicit.
        chain = ['filesrc name=source', 'matroskademux', parser, factory,
                 'fakesink name=sink sync=false enable-last-sample=true']
        pipeline = Gst.parse_launch(' ! '.join(part for part in chain if part))
        pipeline.get_by_name('source').set_property('location', str(sample))
        pipeline.set_state(Gst.State.PLAYING)
        message = pipeline.get_bus().timed_pop_filtered(
            2 * Gst.SECOND, Gst.MessageType.ERROR | Gst.MessageType.EOS)
        return bool(message and message.type == Gst.MessageType.EOS and
                    pipeline.get_by_name('sink').get_property('last-sample'))
    except Exception:
        return False
    finally:
        if pipeline:
            pipeline.set_state(Gst.State.NULL)


def main():
    import gi
    gi.require_version('Gst', '1.0')
    from gi.repository import Gst
    Gst.init(None)
    disabled = {pair.split(':')[0] for pair in os.environ.get('GST_PLUGIN_FEATURE_RANK', '').split(',')
                if pair.lower().endswith((':0', ':none'))}
    factories = Gst.Registry.get().get_feature_list(Gst.ElementFactory)
    for family, (mime, parser) in FORMATS.items():
        caps = Gst.Caps.from_string(mime)
        candidates = [f for f in factories
                      if 'Decoder' in (f.get_metadata('klass') or '')
                      and ('Hardware' in f.get_metadata('klass') or
                           f.get_plugin_name() in ('va', 'vaapi', 'nvcodec', 'v4l2codecs', 'vulkan'))
                      and f.get_name() not in disabled
                      and not (f.get_plugin_name() == 'vaapi' and
                               os.environ.get('WEBKIT_GST_ENABLE_LEGACY_VAAPI') == '0')
                      and f.can_sink_any_caps(caps)]
        for sample in sorted(SAMPLES.glob(family + '*.mkv')):
            for factory in sorted(candidates, key=lambda f: (-f.get_rank(), f.get_name())):
                if outputs_frame(Gst, sample, parser, factory.get_name()):
                    print(json.dumps([sample.stem, factory.get_name()]), flush=True)
                    break


if __name__ == '__main__':
    main()
