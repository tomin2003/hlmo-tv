# Native C17 appliance manager

The rewrite branch replaces the appliance's Python service entry points with `native/build/hlmo-tv`. It links core key ownership, transition queue, persistence, media policy and validation directly, not through an interpreter or FFI.

| Subsystem | Implementation |
|---|---|
| Local HTTP API and static assets | manager/http.c, libmicrohttpd |
| Device configuration / subprocess execution | manager/common.c, json-c and GIO |
| NetworkManager / Bluetooth operations | manager/network.c, manager/bluetooth.c, GDBus and bounded nmcli snapshots |
| Input learning and virtual remote | manager/input.c, Linux evdev and uinput, libevdev key names |
| Audio routing and mixer | manager/audio.c, bounded PulseAudio CLI JSON parsed in C |
| Storage, reset, updates | manager/storage.c, descriptor-relative operations and validated system commands |
| Date, time, SSH, applications | manager/system.c |
| Display and rollback | manager/display.c |
| Media codec probing | manager/media_probe.c, native GStreamer |
| Cog/Weston process supervision | manager/lifecycle.c |

The browser UI and isolated-world DOM scripts remain JavaScript. Debian's own package tools may use Python; HLMO's runtime does not. Python build-wrapper/netinstall tests remain development-only. Native integration fixtures cover the C manager and use a private D-Bus service rather than the host radio. The earlier Python manager and validation fixtures are preserved at the hotfix branch.

Physical hardware validation remains required for Bluetooth accessories, audio routing, DRM/Weston, input learning, persistence and updates. A passing simulated test is not a hardware test.
