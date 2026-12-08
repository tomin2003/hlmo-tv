# Bluetooth remote and input diagnostics

v0.15 was reported to boot and work on the user's RTX 4060 PC. Intermittent BLE remote latency, ghosting and capture loops were still observed, particularly in Jellyfin. v0.16 addresses multiple possible causes. Real hardware verification remains necessary.

## What changed

- Bluetooth media remotes identified by their HID capabilities are managed even without custom mappings. Related Bluetooth event interfaces with a shared unique address are grouped. An existing interface-specific mapping is resolved to the group when possible. Full Bluetooth keyboards remain native unless explicitly selected.
- Managed presses are short down/up pairs. Direction and volume repeat after 500 ms at at most six repeats per second; a missing release cannot produce more than four seconds of repeat. Physical autorepeat events are ignored by this path. Weston uses the same delay and rate for native keys. Short Back is emitted on release, long Back goes Home once.
- The reader drains events before timers. It reconciles the actual pressed keys with EVIOCGKEY (evdev active_keys), resets on SYN_DROPPED, defers grabbing a device until idle, and releases state on unplug. Duplicate reports of the same logical action from sibling interfaces are suppressed within a short window.
- Capture is armed only once all selected interfaces have been grabbed and are idle. It consumes the captured press, release and repeat before review. Home and Power-button capture remains quarantined during review. A separate keyboard can cancel if mapping is interrupted.
- BlueZ requests default LE intervals of 6–9 (7.5–11.25 ms) with zero peripheral latency. The remote still negotiates its own parameters, and pre-existing per-device parameters may override these defaults. USB autosuspend is disabled for btusb controllers only, via modprobe and a targeted udev rule. These changes can increase idle power consumption.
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

The journal reports queue overruns, reconciled releases and repeat limits without logging individual typed keys. Use btmon only while diagnosing your own remote; inspect connection parameter updates when reconnecting, and stop it with Ctrl+C. Bluetooth configuration takes effect at boot/adapter initialization. If a remote becomes less reliable, revert the LE overrides in /etc/bluetooth/main.conf and reboot/reconnect to compare. For graphics, inspect the detected DRM driver and GStreamer plugin diagnostics in the HLMO journal; Cog is not Chromium and has no chrome://gpu page.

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

### Bluetooth wake and automatic suspend

The Power menu suspends through systemd. The HLMO TV image selects Linux suspend-to-idle (`freeze`). In **Settings → Sleep**, you can allow wake for a paired Bluetooth LE HID remote and choose an inactivity timeout of 5, 15, 30 or 60 minutes. Automatic suspend defaults to Off and runs only while the launcher is active. It requires a paired input device with BlueZ wake permission on a powered controller that Linux reports as wake-enabled.

The kernel may disconnect the remote and listen for it to reconnect during suspend. Actual wake depends on the remote, controller and host firmware. Keep the system power button available for the first test.

1. Pair the remote and check its wake permission in Sleep settings. Check the effective systemd configuration with `systemd-analyze cat-config systemd/sleep.conf`.
2. Select **Power → Suspend**, wait for the display to go dark, then press the remote button you intend to use for wake. Repeat after a longer sleep and check that ordinary remote input works after resume.
3. Set a short timeout and verify that input restarts the countdown. Leave the launcher idle and check wake again. Repeat with Bluetooth turned off and with a video playing to confirm that automatic suspend stays paused in both cases.
4. If wake fails, check `journalctl -b -u systemd-suspend.service -u bluetooth.service` and record the remote, adapter, firmware and kernel versions.
