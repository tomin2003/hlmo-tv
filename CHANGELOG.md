# v0.18 source candidate

- Validate the netinstall payload before provisioning, require both essential hooks, and report the name of any failed hook rather than invoking a literal unmatched glob.
- Replace dangling target symlinks at paths supplied by the netinstall overlay without touching unrelated links.
- Constrain Jellyfin server transcodes to one hardware-tested output codec, preferring H.264/AAC and fragmented MP4 HLS via HLS.js when MSE is available; retain compatible Direct Play and prevent unsupported video stream copying.

- Provide offline live media with a disk installer and a separate compact Debian-based netinstaller. The netinstaller selects target graphics drivers, CPU microcode and network firmware during installation.
- Avoid modifying the existing SSH account during graphics initialization and provision missing live accounts with a locked password. Surface password-update errors with password redaction.

- Preserve UTF-8 Wi-Fi names in command output and use the exact advertised SSID bytes when connecting to a scanned access point.

- Contain transient Bluetooth/PulseAudio failures at the launcher audio boundary, retry failed routing, avoid redundant radio/discovery requests and recover pairing state after a BlueZ restart.

- Probe video profiles under the Cog account, prefer working hardware decoders and show the results in System diagnostics.
- Filter Jellyfin playback negotiation and YouTube format queries using the detected profiles. Keep native software playback available on machines without a working hardware decoder.
- Package NVIDIA DKMS and NVDEC alongside Intel and Mesa drivers. Restore browser cache ownership and graphics access on live and installed systems.
- Supply signed Debian Trixie, updates and security repositories in the live filesystem and fresh installation.

# v0.17 source candidate

- Separate scheduled unattended upgrades from manual APT refresh and upgrade; report remaining available packages directly in the Updates list.
- Keep the selected daily local update time, serialize package transactions, and allow persistent live user-space updates while protecting live boot packages.
- Publish mixer feedback immediately after remote adjustments. Refresh the launcher top bar from cached state and show a translucent numeric vertical volume meter in external apps through an isolated WebKit script world.
- Retain v0.16 Bluetooth configuration and GPU/initramfs settings. The user reported successful Bluetooth and NVIDIA booting with v0.16.

# v0.16 source candidate

- Matched the external keyboard action row to the launcher, including the delete icon, Shift indicator and OK label.
- Reworked managed remote input into bounded press/release pulses with release reconciliation and capture quarantine. Grouped Bluetooth siblings by stable identity when available.
- Added LE connection defaults, targeted USB Bluetooth power tuning, Weston repeat settings and evtest/libinput diagnostics.
- Reduced expensive Jellyfin card transitions and backdrop blur, and filtered stale directional events in the web extension.
- Added manual security updates and configurable daily scheduling for installed systems.
- User reported successful RTX 4060 boot, playback and external keyboard operation on v0.15. v0.16 hardware validation remains outstanding.

# v0.15 source candidate

## Audit of the supplied v0.14 archive

The source reported v0.14 in the System settings response and README. It used Debian Trixie, Syslinux/GRUB, a single root systemd service for Flask and Cog, and optional Weston for explicit display selection. The base already shipped Wi-Fi firmware, Mesa, VA drivers, a bounded pairing prompt, keyboard dialogs, connection recovery, a display rollback timer, XDG profile paths, evdev identity and selective grabbing. These implementations formed the baseline.

Confirmed in source: the persistence indicator used the boot request alone, no partition initializer was provided, the installer was disabled, the Jellyfin default contained a private address, the mapper saved captures immediately and loaded JSON in the event path, and the Wi-Fi connect command carried the passphrase in argv. The BlueZ agent registered without requesting default-agent status. Browser apps shared the manager's privileges.

Observed by the user on v0.14: an RTX 4060 machine panicked and booted with modesetting disabled. The failure trace was unavailable. Neither Nouveau nor missing firmware has been established as the sole cause. Device-specific playback, profile availability, pairing and boot splash timing require measurements on the target.

## Changes

- Added early storage preparation, filesystem-backed status, schema migration, persistent cookie configuration and explicit reset controls.
- Added disk installation, NVIDIA firmware and early-boot packaging, console recovery and an ISO verifier.
- Separated browser credentials and session bus, input processing, OS integration and launcher features. Reused the original launcher assets, keyboard rows, key grid and sound effects.
- Staged remote capture and conflict review, explicit releases, controlled repeats and an emergency launcher restart.
- Added a WPE WebProcess extension for external text fields, hidden Wi-Fi setup, D-Bus secret submission and default-agent registration.
- Added mode-aware security updates, development documentation and regression tests.

## Binary hook build fix

Removed the optional boot menu title rewrite after a Trixie build stopped at binary_hooks. Debian live-build supplies the live, installer and fail-safe menu titles. Their commands and recovery parameters come from config/binary. When resuming an existing build, move config/hooks/live/0910-boot-menu.hook.binary outside config/hooks before running lb build again. Extracting a new archive over an older tree does not remove obsolete hooks.
