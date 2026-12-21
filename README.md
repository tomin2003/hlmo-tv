# HLMO TV

HLMO TV is a Linux-based alternative to Android TV on x86-64 PCs. It is built on Debian 13 (Trixie) and provides a remote-controlled television interface for Jellyfin and YouTube TV, without an Android runtime, bundled heavyweight apps or HLMO TV telemetry. The web services themselves retain their own privacy policies.

## Features

- D-pad navigation with USB and Bluetooth remote mapping.
- Jellyfin and YouTube TV through Cog and WPEWebKit.
- On-screen keyboard, volume feedback and audio output selection.
- Wi-Fi, Bluetooth, display and system settings from the launcher.
- Live USB boot, optional persistence and installation to disk.
- Debian package updates with configurable scheduling.

## Build

This branch contains the experimental **0.18 native C17 rewrite candidate**. Build on a Debian 13 amd64 system, or Debian 13 under WSL2 using its Linux filesystem. Run the commands from the repository root in a fresh checkout. Two separate images share the application and system configuration:

| Image | Purpose |
|---|---|
| Live | Offline boot and disk installation, optional persistence, all supported drivers bundled |
| Netinstall | Online installation, hardware-aware package selection |

### Live ISO

```bash
sudo apt update
sudo apt install live-build debootstrap xorriso squashfs-tools initramfs-tools-core file cpio
sudo ./tools/build
```

The expected output is `live-image-amd64.hybrid.iso` alongside `build.log`. The script reports the time spent in each live-build stage, installs the factory APT sources and verifies the ISO. Routine rebuilds automatically clean the previous build stages while retaining the bootstrap and downloaded package caches under `cache/`. Move an existing ISO elsewhere if you want to retain it. Keep the same checkout (on WSL, use the Linux filesystem rather than `/mnt/c`). Binary builds refresh signed package indexes, but skip source-package indexes and package-description translations. Package versions may change between builds.

```bash
sudo ./tools/build                          # routine rebuild, preserve package cache
sudo ./tools/build --resume                 # retry an interrupted, unchanged build
sudo ./tools/build --purge                  # discard cache after changing suite/architecture
```

For frequent rebuilds, or multiple build worktrees on the same host, an optional [apt-cacher-ng](https://wiki.debian.org/AptCacherNg) proxy keeps downloaded packages even across live-build cache purges. Install it on the **build host**, restrict its listener to localhost (or a trusted private network), and start it. Then use:

```bash
sudo ./tools/build --apt-proxy http://127.0.0.1:3142
```

The proxy is optional, not part of the ISO; the first uncached download still takes time. The default Debian CDN remains the upstream and APT signature checks stay enabled. APT build options do not configure the installed appliance's proxy. For distributing an accompanying source image, separately enable the source archive and source image settings in `config/common` and `config/source`, and consult the licensing notice.

### Netinstall ISO

Download a Debian 13 amd64 netinst ISO and verify its signed SHA512 checksum using the Debian CD signing key as described on the [Debian download verification page](https://www.debian.org/CD/verify). Then run:

```bash
sudo apt install xorriso cpio
./tools/build-netinst /path/to/debian-13-amd64-netinst.iso
```

The output is `hlmo-tv-netinst-amd64.iso`. The installer retains Debian's network firmware, BIOS/UEFI loaders and interactive disk confirmation. It downloads the shared package list and detects graphics hardware at installation time.

The generated ISO is not part of this source repository.

## First boot

Select the normal live entry. Open Settings → Storage to see the actual operating mode. Use Network & Internet to connect, then Applications to set the Jellyfin server. A bare hostname uses HTTP port 8096. A full HTTPS URL preserves the specified port and reverse-proxy path. YouTube retains the existing TV user agent.

Arrow keys navigate, Enter selects and Esc goes back. F12 goes Home. A managed remote can map Back, hold it to restart the launcher, and map F8 for the application keyboard. Sound automatically prefers connected Bluetooth headphones and offers HDMI and speaker outputs. Display changes retain the confirmation timer. SSH is off initially. Configure its key or password login under System.

Bluetooth discovery runs in the background, updates the device list while scanning, and can be cancelled. Pairing prompts have deadlines; switching Bluetooth off cancels the current operation before powering the adapter down. The status bar distinguishes Wi-Fi association and signal strength, Ethernet connectivity, and Bluetooth off/on/connected/busy states. Under **Date & time**, enable **OSD clock** for a persistent white, black-outlined broadcast-style clock over the launcher and supported WebKit page/fullscreen playback. It respects the configured timezone and 12/24-hour preference. Native video surfaces and some non-DOM fullscreen modes may not show WebKit overlays.


## Source layout

| Path | Contents |
| --- | --- |
| `config/` | Debian live-build configuration, boot and installer settings, package lists and build hooks |
| `config/includes.chroot/opt/hlmo-tv/` | Native C appliance manager, WPE extensions and web launcher |
| `config/includes.chroot/etc/` | System services and appliance configuration |
| `config/includes.chroot/usr/share/plymouth/` | Boot splash theme |
| `tools/` | ISO build and verification scripts |
| `tests/` | Regression tests |
| `docs/` | Installation, architecture and development documentation |

## Tests

Run the native C and integration regression tests with a C17 compiler (GCC or Clang with Linux sanitizers), Make, Python 3 (build-wrapper tests only), Node.js (browser fixtures), curl, dbus-daemon and the native development libraries:

```bash
./tools/test
```

The suite runs the C regression groups and native manager under AddressSanitizer, UndefinedBehaviorSanitizer and LeakSanitizer, including a private BlueZ D-Bus fixture and local HTTP boundary tests. The build-wrapper and netinstall tests use Python only in development; browser DOM fixtures use Node.js. Install `libglib2.0-dev libjson-c-dev libmicrohttpd-dev libevdev-dev libgstreamer1.0-dev`. For dependency-free core tests run `./tools/test-native`. CI always requires LeakSanitizer.

See [C migration](docs/c-migration.md) for the native/JavaScript boundaries and [architecture and development](docs/architecture.md) for the service architecture. A source test pass does not replace building and booting the ISO on target hardware.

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
