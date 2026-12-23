# Hardware video playback

Open **Settings → System → Diagnostics** to see the DRM render nodes, kernel drivers, tested video profiles and GStreamer decoder names. A profile appears after the browser account decodes a synthetic frame on this boot. The probe checks H.264 Baseline/Main/High, HEVC Main/Main10, VP8, VP9 profiles 0/2, AV1 Main at 8/10 bits and MPEG-2 Main. Frame size, frame rate, HDR output and the decoder actually used for a particular stream still depend on the playback pipeline.

Cog prefers the tested hardware elements and keeps software decoders available. Jellyfin Web sends a narrower playback profile for Direct Play and transcoding, including profile and bit-depth limits derived from the hardware tests and WPE media support. Compatible files can direct play. When conversion is needed, the policy prefers H.264 with AAC and disables video stream copying so an unsupported source cannot pass through a remux. If WPE supports H.264/AAC Media Source Extensions, Jellyfin retains its TV layout but uses its HLS.js browser player, preferring fragmented MP4 HLS and retaining MPEG-TS as an alternate. This avoids its Tizen-specific native HLS path. Other tested codecs are considered if H.264 is unavailable. The server account must have permission to transcode video. YouTube TV receives hardware limits through its browser format queries and chooses among the streams it offers. A machine without a successful hardware/browser match keeps the browser's normal software playback behavior.

The same files and service run in stateless live, persistent live and installed systems. The probe runs when the appliance service starts. Moving a USB stick between machines triggers a fresh probe on boot. The browser owns its private cache in each mode. Data on a stateless overlay lasts for the session.

## YouTube stream resolution

On displays between standard video resolutions, HLMO TV can hint the next higher stream tier to YouTube Leanback. For example, a 1366×768 viewport can request a 1920×1080 stream while the display stays at 1366×768. The hint uses Cobalt's `h5vcc.system.getVideoContainerSizeOverride()` platform interface ([reference](https://cobalt.googlesource.com/cobalt/+/COBALT_4/src/cobalt/h5vcc/h5vcc_system.cc)), not a display mode change or browser zoom. It considers the physical 16:9 video area and leaves exact tiers and displays above 4K alone.

The hint is provided only when a YouTube codec has passed the hardware probe and WPE's real MSE format check. Software-only playback, Jellyfin, native platform implementations and browser codec filtering are unchanged. YouTube still chooses its adaptive quality and may ignore the hint; the probe does not establish smooth playback at the higher resolution. If needed, set `HLMO_YOUTUBE_NATIVE_RESOLUTION=1` in `/etc/default/hlmo-media` and restart `hlmo-tv.service` to disable the hint.

## YouTube high-frame-rate streams

The boot probe separately tests H.264 Main and High with synthetic 1920×1080, 60 fps, Level 4.2 SDR samples encoded with an 8 Mbps bitrate limit. The hardware decoder must output all 60 frames without drops within one second, including pipeline startup. The samples can be regenerated with `tools/make-media-samples`. A successful profile appears in System diagnostics under Hardware high-frame-rate test and in the Hardware playback journal entry.

Cobalt-compatible extended MIME queries on YouTube Leanback can include width, height, framerate, bitrate and transfer function. For a measured AVC profile within its tested limits, HLMO TV checks the corresponding standard MIME type with WPE rather than relying on WebKit to interpret those platform-specific parameters. Native format rejection is preserved. Additional codecs and non-Leanback sites are unchanged. This test does not guarantee real-world HFR playback, and YouTube may still omit a stream. To disable the additional capability handling, set `HLMO_YOUTUBE_HFR_NATIVE=1` in `/etc/default/hlmo-media` and restart the service.

## Drivers

The image includes Intel and Mesa VA drivers, GStreamer's VA and NVIDIA decoders, and Debian's NVIDIA DKMS and NVDEC userspace. The build compiles the NVIDIA module for the image kernel. Normal boot attempts the packaged NVIDIA driver on NVIDIA graphics devices, with Nouveau available for devices the module cannot bind. Secure Boot can reject the image-built DKMS module. Nouveau's decoding support varies by generation. Live updates pin the NVIDIA userspace to the booted module version. Installed systems can update the driver and kernel together.

## Playback checks

1. On each boot mode, open System diagnostics. Compare the reported GPU and profiles with the following commands.
2. On Jellyfin play an 8-bit H.264 file and an HEVC Main10 file. Open Playback Info and the server dashboard to check Direct Play, remux or transcode and the outgoing video codec. On YouTube open Stats for nerds and check Codecs and dropped frames.
   On a 1366×768 display, try a video known to have 1080p available. Check whether 1080p now appears in the quality menu and whether Current / Optimal Res, dropped frames, remote menus and the unchanged display mode are correct. Repeat on 720p and 1080p displays, after changing display mode, and with the hint disabled.
   For HFR, compare a known 1080p30 upload and a known 1080p60 upload. Record the tested HFR profiles, the quality options, actual stream resolution/frame rate, codec and dropped frames. Repeat with native HFR negotiation to isolate the effect of the additional MIME handling.
3. For an actual decoder trace, temporarily set the following in `/etc/default/hlmo-media` and restart `hlmo-tv.service`. GStreamer traces can contain media URLs. Remove the settings and trace after testing.

```sh
GST_DEBUG=videodecoder:5
GST_DEBUG_FILE=/var/lib/hlmo-tv/cache/gstreamer-%p.log
```

```sh
id hlmo-browser
ls -l /dev/dri
sudo -u hlmo-browser vainfo --display drm --device /dev/dri/renderD128
journalctl -b -u hlmo-tv.service -g 'Hardware playback'
```

The device path in the example is the first render node. Use the node shown on the target. An administrator can set `GST_PLUGIN_FEATURE_RANK` in the same file to override the automatic ranks. The default configuration leaves verbose logging off.
