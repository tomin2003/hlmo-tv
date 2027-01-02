# Bluetooth remote and input diagnostics

v0.15 was reported to boot and work on the user's RTX 4060 PC. Intermittent BLE remote latency, ghosting and capture loops were still observed, particularly in Jellyfin. v0.16 addresses multiple possible causes. Real hardware verification remains necessary.

## What changed

- Bluetooth media remotes identified by their HID capabilities are managed even without custom mappings. Related Bluetooth event interfaces with a shared unique address are grouped. An existing interface-specific mapping is resolved to the group when possible. Full Bluetooth keyboards remain native unless explicitly selected.
- Managed presses are short down/up pairs. Direction and volume repeat after 500 ms at at most six repeats per second; a missing release cannot produce more than four seconds of repeat. Physical autorepeat events are ignored by this path. Weston uses the same delay and rate for native keys. Short Back is emitted on release, long Back goes Home once.
- A device disappearing during an evdev ioctl (including the Python 3.13 `ioctl_EVIOCG_bits` SystemError seen when unplugging a Razer mouse) is handled as a per-device disconnect. The input reader remains active for the other devices and retries discovery on its next scan. The launcher restarts only if the input worker itself unexpectedly exits.
- The reader drains events before timers. It reconciles the actual pressed keys with EVIOCGKEY (evdev active_keys), resets on SYN_DROPPED, defers grabbing a device until idle, and releases state on unplug. Duplicate reports of the same logical action from sibling interfaces are suppressed within a short window.
- Capture is armed only once all selected interfaces have been grabbed and are idle. It consumes the captured press, release and repeat before review. Home and Power-button capture remains quarantined during review. A separate keyboard can cancel if mapping is interrupted.
- BlueZ now uses the kernel defaults for LE connections. The previous global 7.5–11.25 ms interval and zero latency override have been removed for interoperability. Existing device-specific parameters may still apply. USB autosuspend is disabled for btusb controllers only, via modprobe and a targeted udev rule. These changes can increase idle power consumption.
- The WPE extension reduces card transitions and backdrop blur on recognizable Jellyfin web pages and suppresses stale directional events when their browser timestamps indicate an old event. Video hardware acceleration and focus cues remain available. Disable theme videos and backdrops in Jellyfin's own Display preferences if they still cause rendering stalls.

## Isolating the layers over SSH

Identify the physical remote and HLMO virtual keyboard:

```bash
sudo evtest
```

Select the virtual HLMO TV Remote while the launcher is active. Press and hold Right for several seconds, release, and then tap Left/Right rapidly. Expect one down/up pair per step with no synthetic repeat after release. At rest, no continuous key events should appear.

The managed physical remote is exclusively grabbed, so evtest cannot see its events while the manager owns it. To measure the original kernel reports, close media playback and temporarily stop the service from a separate SSH session:

```bash
sudo systemctl stop hlmo-tv.service
sudo evtest
# select the physical Bluetooth remote's event node; Ctrl+C to exit
sudo systemctl start hlmo-tv.service
```

Compare raw press/release pairs and timing after 10 seconds idle. Persistent unmatched key-down events, delays or disconnects at this layer implicate the remote/link/kernel. Clean raw events and virtual pulses while the Jellyfin grid still stalls suggest browser workload. Event timestamps measure the event arrival and spacing at each layer; an external timing reference is needed to measure physical button-to-display latency.

```bash
sudo journalctl -b -u hlmo-tv.service -u bluetooth.service
cat /sys/module/btusb/parameters/enable_autosuspend
sudo btmgmt info
sudo btmon
```

The journal reports queue overruns, reconciled releases and repeat limits without logging individual typed keys. Use btmon only while diagnosing your own remote; inspect connection parameter updates when reconnecting, and stop it with Ctrl+C. Bluetooth configuration takes effect at boot/adapter initialization. Check /etc/bluetooth/main.conf for old overrides on upgraded systems. For graphics, inspect the detected DRM driver and GStreamer plugin diagnostics in the HLMO journal; Cog is not Chromium and has no chrome://gpu page.

## Hardware checks

### v0.18 Bluetooth service recovery

The reported advertisement-monitor power-down warning, invalid wake-device flags and HID-over-GATT report-read failures originate in BlueZ. They were observed together with an HLMO TV service crash; the exact exception still needs a journal trace. HLMO TV now avoids redundant power and discovery requests, prevents conflicting changes during pairing, and isolates audio initialization and routing failures so temporary invalid or unavailable PulseAudio data does not exit the launcher. It retains the first traceback for each distinct failure and retries audio routing. It does not disable wake features globally or hide BlueZ warnings.

After reproducing, compare `journalctl -b -u bluetooth.service -u hlmo-tv.service -o short-monotonic` with the original trace. Record the controller, `bluetoothctl --version`, kernel version and actual peripheral behavior. Test repeated power toggles, scan and pair, remote reconnect after idle/reboot, and headset connect/disconnect while playing. Confirm that HLMO TV's service remains active with the same main PID throughout. An upstream HID or wake flag issue may still require a Debian BlueZ/kernel update or controller-specific investigation.

- Wake remote after idle and compare first press response, including after suspend.
- Tap directions rapidly in launcher and Jellyfin, hold and release, and disconnect while held.
- Learn Home, learn another action using the previously mapped Home button, release, confirm the conflict and save. Repeat with Back, Cancel and device reconnect.
- Reconnect a multi-interface Bluetooth remote and check that one physical press produces one logical step.
- Compare keyboard and playback on normal DRM and explicit HDMI/Weston modes.
- Test an ordinary physical keyboard too. Confirm that the remapping menu can be cancelled from it.

## Xiaomi Mi Remote 4 and Intel 8260NGW

Record the service state before and after each attempt. Keep the keyboard available.
Try cancelling during pairing, then pair again. Test navigation, Back, volume,
media keys and the input mapper, then wake the remote after idle. Do not remove
a working bond just to collect logs.

```bash
systemctl show hlmo-tv.service -p MainPID -p NRestarts -p ExecMainStatus
sudo journalctl -b -u hlmo-tv.service -u bluetooth.service -u hlmo-audio.service -o short-monotonic --no-pager
sudo journalctl -b -k --no-pager | grep -Ei 'Bluetooth|btusb|firmware|uhid|hid-generic'
dpkg-query -W bluez firmware-iwlwifi pulseaudio
sudo pactl --server=unix:/run/pulse/native list short modules | grep -E 'bluetooth|bluez'
```

Look for the first launcher traceback, child exit or agent status near the failure.
The warning panel omits lower-priority traceback lines. Redact addresses, PINs,
URLs and tokens before sharing logs. The agent runs as a separate process and
registers only for its own Pair call. When a HID UUID is present it waits up to
15 seconds for service resolution and a matching Bluetooth EV_KEY node.
A node can exist even if no button notifications arrive, and devices without a
matching unique address may show an input warning. Verify actual keys separately.

In BlueZ 5.82, [report_reference_cb](https://github.com/bluez/bluez/blob/5.82/profiles/input/hog-lib.c)
identifies input reports before configuring notifications. A failed descriptor
read can therefore matter even after bonding. A report value read is a separate
operation. [set_wake_allowed_complete](https://github.com/bluez/bluez/blob/5.82/src/device.c)
handles a wake flag update. The 1108 and 111f profile conflicts involve headset
audio. Identify the registering bus client while it is still running with
`sudo busctl --system status :1.19` (substitute the unique name from that boot).
Check for multiple audio servers before changing profiles. Keep the full journal
for comparison across boots.
