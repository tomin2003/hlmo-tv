# HLMO TV

HLMO TV (Home Linux Media OS) is a Linux-based alternative to Android TV on x86-64 PCs. It is built on Debian 13 (Trixie) and provides a remote-controlled television interface for Jellyfin and YouTube TV, without an Android runtime, bundled heavyweight apps or HLMO TV telemetry. The web services themselves retain their own privacy policies.

## Have a feel for yourself

Seven themes, seven distinct sound identities. Explore the look, feel and sound of HLMO TV in your browser without downloading an ISO.

[![Theme Studio Preview](docs/theme-studio/theme-studio-prev.png)](https://tomin2003.github.io/hlmo-tv/theme-studio/)

Use your arrow keys, Enter and Escape, or click the controls to preview themes, settings and menu sounds. For further customization options and local experimenting, see [Theme Studio documentation](docs/theme-studio/README.md).

## Features

- D-pad navigation with USB and Bluetooth remote mapping.
- Jellyfin and YouTube TV through Cog and WPEWebKit.
- On-screen keyboard, volume feedback and audio output selection.
- Wi-Fi, Bluetooth, display and system settings from the launcher.
- Live USB boot, optional persistence and installation to disk.
- Debian package updates with configurable scheduling.

## Develop on a running TV

Enable SSH under System on a development TV and run
`./tools/dev-deploy hlmotv@YOUR_TV` from your checkout to update the launcher
without rebuilding the ISO. See [live deployment and rollback](docs/architecture.md#live-deployment).

## Build

This branch contains the **0.18 source candidate**. Build on a Debian 13 amd64 system, or Debian 13 under WSL2 using its Linux filesystem. Run the commands from the repository root in a fresh checkout. Two separate images share the application and system configuration:

| Image | Purpose |
|---|---|
| Live | Offline boot and disk installation, optional persistence, all supported drivers bundled |
| Netinstall | Online installation, hardware-aware package selection |

### Live ISO

```bash
sudo apt update
sudo apt install live-build debootstrap xorriso squashfs-tools initramfs-tools-core file cpio git util-linux
sudo ./tools/build
```

The expected output is `live-image-amd64.hybrid.iso` alongside `build.log`. Each run starts with clean stages in `.hlmo-build/live/` and retains compatible live-build caches (including downloaded packages and the bootstrap), even after switching branches. It runs the image checks before replacing an existing ISO. There is no need to run `lb clean` manually. Use `sudo ./tools/build --purge` to discard caches, or optionally `sudo ./tools/build --apt-proxy http://127.0.0.1:3142` with an existing trusted APT caching proxy. Package indices remain fresh and archive signatures are still checked. Bootstrap, package installation, firmware and installer acquisition are distinct live-build stages; they cannot safely be reduced to a single APT download. Old root-level build directories from previous versions are ignored and may be cleaned separately with the old live-build configuration.

Both builders take a snapshot of Git-tracked files (including local edits) under `config/`, `tools/` and `auto/`. Git-add new input files before building; ignored/generated files are not included. Each successful output has adjacent `.sha256` and `.build-info` files recording its checksum, source commit, and input snapshot digest. Run `sha256sum -c live-image-amd64.hybrid.iso.sha256` to check the published image. The source commit alone does not identify local edits; the snapshot digest covers them. Debian mirrors may supply updated package versions between runs.

### Netinstall ISO

Download a Debian 13 amd64 netinst ISO and verify its signed SHA512 checksum using the Debian CD signing key as described on the [Debian download verification page](https://www.debian.org/CD/verify). Then run:

```bash
sudo apt install xorriso cpio
./tools/build-netinst /path/to/debian-13-amd64-netinst.iso
```

The output is `hlmo-tv-netinst-amd64.iso` (or an optional second path argument). Each run uses a temporary workspace on the output filesystem, verifies the embedded payload and both text/graphical installer initrds, and replaces the previous output only after verification. Its build-info also records the base ISO checksum. The installer retains Debian's network firmware, BIOS/UEFI loaders and interactive disk confirmation. It downloads packages and detects graphics hardware at installation time, not during ISO remastering, so there is no build-time APT cache to share with the live build. Keep the verified Debian base ISO to reuse it.

The generated ISO is not part of this source repository.

## First boot

Select the normal live entry. Open Settings → Storage to see the actual operating mode. Use Network & Internet to connect, then Applications to set the Jellyfin server. A bare hostname uses HTTP port 8096. A full HTTPS URL preserves the specified port and reverse-proxy path. YouTube retains the existing TV user agent.

Arrow keys navigate, Enter selects and Esc goes back. F12 goes Home. Automatic hints follow connected remotes and fall back to keyboard shortcuts on disconnect. A managed remote can map Back, hold it to restart the launcher, and map F8 for the application keyboard. Sound automatically prefers connected Bluetooth headphones and offers HDMI and speaker outputs. Display changes retain the confirmation timer. SSH is off initially. Configure its key or password login under System.

### Screen protection and standby

Under **Settings → Display**, choose Off (default), Standard or Aggressive (OLED).
The launcher shifts up to three physical pixels once a minute. Standard dims
after 2 and 4 minutes and turns black after 6. OLED dims after 1 and 2 minutes
and turns black after 3. Optional blanking powers down supported backlights
after 15 or 10 minutes respectively. HDMI displays without backlight controls
keep a black picture. The first remote press wakes the screen. Detected HTML
audio and video playback pauses screen protection and idle standby. Pixel shifting cannot guarantee
burn-in prevention or replace panel maintenance.

Press Power (F11) to show a translucent power menu over the current app.
Use the D-pad and OK to select and confirm. Back returns from confirmation,
and Back at the menu or a second Power press dismisses it. Home still leaves
the app. The menu closes after 45 seconds without input.

The WPE extension pauses playing HTML media and parks the page's main thread
between menu repaints. It briefly runs for each change. Worker threads,
network activity and compositor animations can continue. On dismissal the
extension asks the same media elements to resume if their source is unchanged.
The app's own playback policy can prevent automatic resume.

Power → Standby keeps Linux and Bluetooth running. Press any remote or
keyboard key to return to the same app. The first press is consumed. Standby
pauses media, switches off Wi-Fi (including Wi-Fi SSH sessions), and requests
the CPU's power-saving preference or governor where available. Ethernet stays
up. On wake the launcher restores the previous CPU settings and re-enables
Wi-Fi if it was on. NetworkManager handles reconnection. Streaming apps may
need a moment to reconnect or require a retry.

Standby powers down supported backlights and requests TV standby and wake
when HDMI is connected and exactly one Linux CEC adapter is present. Other
displays show black and can still draw power. Standby does not require
Bluetooth WakeAllowed. The launcher no longer requests Linux suspend or
changes Bluetooth, ACPI or USB wake permissions.

**Settings → Display → Standby** offers two independent timers, both off
by default.

- **Sleep timer** enters standby once after 15, 30, 45, 60, 90 or 120 minutes,
  even during playback. The row shows minutes remaining. Choose Off to cancel.
  Entering standby or restarting the launcher clears this countdown.
- **Idle standby** waits for 15, 30, 60 or 120 minutes without input or
  playback. It reuses the saved automatic suspend interval. This preference
  survives reboot on persistent systems.

Both wait for a responsive browser and defer during busy operations such as
updates. The first timer to expire enters standby without a confirmation
dialog. See [standby checks](docs/validation.md#software-standby).

## Source layout

| Path | Contents |
| --- | --- |
| `config/` | Debian live-build configuration, boot and installer settings, package lists and build hooks |
| `config/includes.chroot/opt/hlmo-tv/` | Python system manager, native WPE extensions and web launcher |
| `config/includes.chroot/etc/` | System services and appliance configuration |
| `config/includes.chroot/usr/share/plymouth/` | Boot splash theme |
| `tools/` | ISO build and verification scripts |
| `tests/` | Regression tests |
| `docs/` | Installation, architecture and development documentation |

## Tests

Run the dependency-light regression tests with Python 3 and Node.js:

```bash
./tools/test
```

See [architecture and development](docs/architecture.md) for the optional Chromium UI test. A source test pass does not replace building and booting the ISO on target hardware.

## Documentation

- [Installation](docs/installation.md) covers BIOS, UEFI, recovery and writable installations.
- [Storage](docs/storage.md) covers persistent live setup, browser storage, migrations and reset scope.
- [Hardware playback](docs/playback.md) covers GPU detection, codec negotiation and checking actual playback.
- [Updates](docs/updates.md) describes daily unattended Debian package updates, manual APT upgrades and live boot protection.
- [Remote diagnostics](docs/remote-diagnostics.md) describes BLE tuning, remote learning and how to isolate input delays.
- [Architecture and development](docs/architecture.md) maps the source, trust boundaries and UI editing workflow.
- [Validation and limitations](docs/validation.md) records completed checks and the hardware checklist.
- [Changelog](CHANGELOG.md) distinguishes source findings from hardware hypotheses.
- [Licensing and assets](NOTICE.md) covers the project license and third-party material.

## AI disclosure

HLMO TV is a human-directed, AI-assisted open-source project. Significant portions of its source code, build infrastructure and documentation were generated with the assistance of OpenAI's ChatGPT.

The project's direction, requirements, integration, hardware testing and release decisions are managed by its human maintainer.

AI is used as a development tool, not as a runtime dependency. HLMO TV does not require access to any AI service to operate.

## Agentic Development Testbed

Beyond its practical purpose as a television operating system, HLMO TV serves as a personal experimental testbed for agentic software engineering.

The project explores a human-led, AI-assisted development workflow in which AI agents participate in implementation, debugging, documentation, and maintenance, while the human maintainer retains responsibility for:

- System architecture and technical direction
- Requirements engineering and feature prioritization
- Issue tracking and development coordination
- Code review and change approval
- Physical hardware testing and regression validation
- Release management and quality assurance

Unlike isolated coding experiments, HLMO TV provides a real-world environment involving operating system integration, hardware compatibility, multimedia pipelines, network services, and deployment infrastructure.

The objective is to investigate the capabilities, limitations, and reliability of agentic development workflows throughout the lifecycle of a functional software product.

## License

HLMO TV project code is licensed under GPL-3.0-or-later. See [LICENSE](LICENSE) and [NOTICE.md](NOTICE.md) for third-party components, trademarks and asset provenance. Review the asset notice before public redistribution.

HLMO TV is an independent project and is not affiliated with Google, YouTube or Jellyfin.
