# Verification record

## v0.18 playback and installation

The split-image candidate passed 33 Python tests and all three JavaScript fixtures. The netinstall ISO was built from the Debian 13.8 amd64 image after verifying its signed SHA512 checksum. The result is 796,196,864 bytes. Both installer initrds contain the expected preseed, the complete ISO file checksum manifest verified, and its BIOS, UEFI and hybrid media metadata is present. The live package list and NVIDIA detection package also resolve against signed Trixie repositories. These are build and source checks. A fresh live image build, an actual installation and an SSH password change on booted media remain pending.

The source tests exercise Jellyfin playback and live-stream requests, YouTube codec queries, the no-GPU fallback, partial probe results, browser credentials and nested cache migration. All eleven synthetic samples produced a frame in Debian Trixie GStreamer using software decoders as a pipeline control. The WPE web-process extension compiled and linked against the Trixie libraries. APT fetched signed indexes for all three configured suites and resolved the complete image package list from an empty package state. The [playback checks](playback.md) cover physical Intel, AMD and NVIDIA playback in the three boot modes.

## v0.17 package updates and volume feedback

The user reported that Bluetooth and NVIDIA booting work with v0.16. v0.17 keeps those configurations unchanged. Validate manual APT update/upgrade, the configured minute, package-count refresh, lock contention and interruption on a disposable installed system and persistent live overlay. Test the volume indicator on the launcher and in both apps at different resolutions, with mute, fixed output, repeated remote input and video fullscreen. Native WebKit compilation and cold boot still require a Trixie build.

Local checks: 24 Python unit/integration tests passed, including mocked manual and automatic APT operations, exact-minute scheduling, live pin setup and volume state publication. The keyboard and volume JavaScript DOM fixtures passed, and JavaScript and shell syntax checks passed. The systemd calendar expression and APT configuration parsed successfully. The available Chromium wrapper lacks its executable, and Flask and WPE extension development headers are absent from this environment; the full browser suite, build-time Flask smoke test, native extension build and actual package transactions remain target checks.

## v0.16 input and update iteration

The user confirmed that v0.15 boots and renders on their RTX 4060 desktop and that the external keyboard works. v0.16 adds a bounded repeat state machine, release reconciliation, Home remapping regression coverage, BlueZ defaults, targeted USB power settings, matched OSK controls and installed-system update scheduling. Real BLE, WPE rendering, update transactions and the rebuilt ISO require a fresh hardware/integration run. See remote-diagnostics.md for exact checks.

This candidate was produced from the supplied v0.14 archive. The source configuration and tests are included. No ISO build, VM boot or physical device test was completed in the development environment.

| Area | Verified here | Still requires verification |
|---|---|---|
| Configuration and persistence | Legacy JSON migration on save, atomic serialization, permissions, malformed JSON failure, classification fixtures, candidate disk safeguards | Real initramfs overlay paths, read-only/full media, capacity, initialization and all resets on disposable media |
| Input | Duplicate-down/repeat handling, disconnect release, short and long Back, transition coalescing, capture conflict/save/cancel tests | USB and Bluetooth hotplug, Xiaomi HID reports, actual SYN events, rapid input, browser hangs and recovery |
| Launcher and keyboard | Python and JavaScript syntax, scripts referenced by the launcher, shared keyboard editor actions in a DOM fixture | Complete Playwright suite, WPE extension compilation/loading, real focus, password masking, Jellyfin and YouTube framework behavior |
| Updates | Service guard files and live policy selection, APT policy syntax | Installed security update transaction with a contending package lock, interrupted update, reboot reporting, live timers after cold boot |
| GPU and installer | Trixie firmware package and extension headers checked against Debian package lists, source hooks and image verifier provided | ISO contents, installer boot, matching kernel and initramfs, Intel/AMD/NVIDIA initialization, accelerated video and recovery console |
| Security and release | Private Jellyfin default removed. No authorized keys, host keys, cookies or profiles packaged. Source license and asset notice provided | Live Flask smoke test inside build, actual browser UID/group access on DRM and Weston, distribution review of third-party artwork |

The browser automation suite was attempted. The available Chromium launcher pointed to a missing executable. The smaller Node keyboard fixture ran without a browser. The environment also lacked Debian live-build, the WPE development runtime, QEMU and a target GPU. The archive's build hook compiles the extension, checks the installed Cog cookie formats, then runs the Flask smoke checks. The build wrapper runs tools/verify-image after ISO creation. Those target checks have not run here.

## Manual test matrix

Record ISO SHA-256, firmware mode, kernel version, GPU driver, result and relevant log excerpt for each row. Begin with disposable disks. Repeat both live and installed boots wherever the device is available.

| Target | Checks |
|---|---|
| VirtualBox BIOS and UEFI | Start the live ISO without a persistence disk, then boot the netinstall ISO against an empty virtual disk, disconnect the ISO and boot directly to HLMO TV. Confirm independent machine IDs and SSH fingerprints on two installs. |
| Persistent live | Initialize an empty labelled second disk. Cancel a reset first. Save Wi-Fi, Bluetooth pairing, mapping, resolution, audio/volume, timezone/NTP, SSH policy and Jellyfin login. Power off, cold boot, verify effective settings and media access. Repeat after Cog restart. Remove the disk and confirm visible stateless mode. |
| ThinkPad including X270, Acer Aspire ES1-572 | Test normal acceleration and the existing splash, look for a TTY flash, check laptop speakers and HDMI on boot, hotplug and suspend/resume. |
| AMD, Ryzen desktop with RTX 4060 | Test normal KMS first. Record PCI ID, kernel trace, selected DRM card and renderer, early GSP loading and first playback. Exercise graphics recovery separately. |
| USB keyboard, USB remote, Bluetooth remote | Map every action, provoke conflicts, cancel, save and reset. Hold directional keys, disconnect while pressed, reconnect after event number changes. Hold Back while the external app ignores Escape. |
| HDMI display/audio, Bluetooth headset | Select a mode and let the display rollback timer expire. Listen for output chime. Connect/disconnect headset during playback, check HDMI fallback and fixed volume. Restart BlueZ during pairing and retry. |
| In-app keyboard | Enter search and password text, insert/delete in the middle, shift and symbols, dismiss with Back and reopen manually. Check cursor, focus and framework updates. Test actual Jellyfin and YouTube versions. |
| Updates | Inspect hlmo-update.timer, hlmo-update.service and hlmo-manual-update.service. Change the daily time, trigger a manual package update, check locks and remaining package count. Confirm stateless sessions lose package changes on reboot and persistent live boot packages remain pinned. Boot the updated installation or overlay. |
| Volume | Check volume and mute update the Home and Settings header without a popup. In Jellyfin and YouTube, check the themed right-side meter, dismissal, fixed output and Bluetooth playback. |
| Factory reset | On a disposable target record identity and state. Cancel once, then confirm. Reboot and verify the advertised data was removed. Confirm unrelated files remain. |
| Release | Verify image contents with tools/verify-image, review package copyright and asset provenance, preserve logs with secret values removed. |

## Known limitations

- Graphics recovery is a text console. A hardware-specific panic may still need a kernel or driver change once a failing trace is available.
- Successful cold boots and sound/video playback have not been established for this build. The new browser account especially needs validation on direct DRM and Weston.
- The external keyboard targets ordinary DOM inputs and textareas. Canvas-based entry, proprietary widgets, closed application shadow trees and site restrictions can require app-specific integration. Enter handling and IME behavior need live-site testing.
- Unmanaged keyboards and remotes retain their native short Back handling while a long hold is observed. A managed remote can defer the short press until release.
- The appliance reset preserves Linux accounts and administrator-owned settings. Reinstallation is the complete operating-system reset. Only supported empty partitions can be initialized through Settings.
- The package updater does not download or replace HLMO TV images. Native video fullscreen and WebKit process visibility of the runtime feedback file require physical testing.
- The system manager is privileged. Local OS accounts are trusted. TPM-backed secrets, encrypted live persistence, vendor DRM streaming and HDMI-CEC are outside this implementation.
- No new rights or provenance have been established for the supplied branded artwork. Review NOTICE.md before publishing.

## Display protection and standby

1. Start with a paired remote and a keyboard. Leave both standby timers off.
   Confirm Power offers Standby, Restart, Power off and Cancel.
2. Select Aggressive (OLED). On each theme check the edges at native resolution,
   the focused row, scroll position and dialogs during the one-minute orbit.
   Check dimming at 60 and 120 seconds, black at 180 seconds and optional
   backlight blanking at 600 seconds. Press and hold a direction or Power.
   Verify the display wakes without moving focus or opening the power menu.
   Check the next separate key works.
3. Play Jellyfin and YouTube past the idle timeout, including fullscreen and
   muted video. Check for an HLMO TV sleep lock in `systemd-inhibit --list`.
   Pause and wait five seconds for the playback lock to expire. Confirm the
   idle sequence starts again. Check a missing heartbeat prevents automatic
   entry, and package maintenance can continue if standby starts.
4. Set Idle standby to 15 minutes. Leave a paused app open, allow standby
   to start, wake with the remote and verify the same app is open. Repeat
   with active playback and verify that the app stays awake.
5. Turn Idle standby off. Start a 15-minute Sleep timer, check the remaining
   minutes and verify Off cancels it. Set it again, start a video and use
   the remote during playback. Confirm standby occurs at expiry, without a
   prompt. Wake and check the countdown has cleared.
6. On Home or Settings with UI sounds enabled, repeat the idle and sleep
   timer tests as well as manual standby. Verify wake itself is silent and
   the next separate navigation, select and Back actions play the chosen
   theme's cues. Repeat with Quiet and Off and across multiple standby cycles.
   Check video sound separately; the launcher must not restart or lose focus.

### Software standby

With a local keyboard available, open a playing app, confirm Power → Standby
and hold the confirmation button briefly. The screen should remain dark and
audio paused past 60 seconds and past the idle deadline. Check
the panel backlight or HDMI-CEC TV power separately from a black image.

1. With CEC disabled on the TV, check for loss of signal and compare
   `grep . /sys/class/drm/card*-*/dpms` over Ethernet before standby,
   during standby and after wake. Expect On → Off → On on supported active
   ports. Check `journalctl -u hlmo-tv` for fallback messages. Test both a
   selected Weston output and direct Cog DRM where available.
2. Run `bluetoothctl info <remote-address>` before and during standby.
   Check for `Connected: yes` and monitor disconnect events during a long
   standby. Confirm a single press wakes the TV without pairing again.
3. Compare wall power after five minutes against a static black screen at
   the same resolution. Check `intel_pstate/no_turbo` or `cpufreq/boost`
   under `/sys/devices/system/cpu/` when available. Verify the original
   value returns on wake. Repeat with CEC enabled and after a cable replug.

Over Ethernet compare `nmcli radio`, `bluetoothctl show`, and the CPU policies
under `/sys/devices/system/cpu/cpufreq/policy*/` before, during and after.
Use a remote volume key to wake. Check the volume is unchanged, the app is
still open, and the next press works. Repeat with Wi-Fi initially off and
with a previously saved idle interval. Verify that restarting the launcher during
standby restores a previously enabled Wi-Fi radio.

On a disposable writable installation, schedule an update a few minutes ahead
and enter standby using Wi-Fi. Verify it reconnects before APT refresh, that
Bluetooth and display remain in standby, and that Wi-Fi parks again after both
success and a failed refresh. Repeat waking during an update, and entering
standby during a running update. Confirm Wi-Fi initially disabled is not
enabled by maintenance. In Settings → Updates, compare the refresh and upgrade
timestamps, before/after counts, actual installed-version changes, and journal
output; a successful no-op must report no packages changed. Interrupt the
service and verify failed/interrupted status and Wi-Fi cleanup.

### In-app power menu

On both Cog DRM and Weston, open Power from the launcher and from a playing
and paused Jellyfin or YouTube video, including fullscreen. Verify the blurred
frame stays visible, audio pauses, D-pad changes only the menu and Cancel is
selected first on the confirmation screen. Dismiss with Back, Power and the
45-second timeout. Check URL, focus, scroll and playback position, including
that previously paused media stays paused. Check a held direction cannot leak
into the app. Test a blocked standby request and a successful standby/wake cycle.

On a local test page with a counter driven by a JavaScript timer, check that
the counter stops between menu repaints and resumes on dismissal. Check the
journal for WebProcess watchdog or recovery messages. Verify that consecutive
Power presses never reload the app. A missing frame acknowledgement should
dismiss the menu after three seconds without issuing a power action.
