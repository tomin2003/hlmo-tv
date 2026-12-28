# HLMO TV

HLMO TV (Home Linux Media OS) is a Linux-based alternative to Android TV for x86-64 PCs. Built on Debian 13 (Trixie), it provides a remote-controlled television interface for Jellyfin and YouTube TV through Cog and WPEWebKit, without an Android runtime, bundled heavyweight applications or HLMO TV telemetry. The web services themselves retain their own privacy policies.

Run it from a live USB, keep settings in optional persistent storage or install it directly to disk. Standard Debian administration remains available, including optional SSH access and the ability to develop and deploy launcher changes without rebuilding the operating system.

## Try it in your browser

[![Theme Studio Preview](docs/theme-studio/theme-studio-prev.png)](https://tomin2003.github.io/hlmo-tv/theme-studio/)

The [interactive Theme Studio](https://tomin2003.github.io/hlmo-tv/theme-studio/) uses the launcher styles and synthesized menu sounds. Explore all seven themes, navigate simulated settings and audition each sound with a keyboard or mouse. No ISO is required. The preview does not change your computer or any HLMO TV appliance. See [Theme Studio documentation](docs/theme-studio/README.md) to run or regenerate it locally.

## Features

| Area | Capabilities |
| --- | --- |
| Media | Jellyfin and YouTube TV, hardware-aware codec selection, software playback fallback, persistent browser sessions on writable installations |
| Navigation | D-pad interface, USB and Bluetooth remote mapping, hold Back for Home, on-screen keyboard, automatic remote/keyboard hints |
| Appearance | Seven selectable themes with live previews, consistent dialogs and control states, distinct synthesized menu sounds and configurable cue volume |
| Audio | Hardware volume and mute, Bluetooth/HDMI/speaker output selection, fixed-volume mode, live header indicators and themed in-app volume feedback |
| Power | Power menu over the current app, software standby and two standby timers, restart and power off |
| Display | Resolution/output selection with automatic rollback, pixel shifting and idle dimming/blanking, supported backlight and HDMI-CEC power control |
| Connectivity | Wi-Fi, Ethernet and Bluetooth status, network selection, device pairing and optional SSH |
| Installation | Standalone graphical HLMO Setup netinstaller, offline live media and native Debian recovery installer |
| Maintenance | Scheduled Debian package updates, manual upgrades, diagnostics, configurable storage resets, SSH launcher deployment and rollback |

Hardware acceleration, display power control and peripherals depend on the machine, drivers and connected equipment. HLMO TV is not a certified Android TV runtime and does not provide vendor DRM streaming certification.

### Themes and interface

Choose HLMO Classic, Aqua, Cinema, Sakura, Midnight, Mistral or Frutiger Aero under **Settings → Preferences → Appearance**. Preview a theme with the arrow keys before saving it. The saved theme is applied before the launcher first paints, including when returning from an app.

Settings uses six icon-labelled categories: Network & Internet, Remotes & accessories, Display & sound, Preferences, Updates and System. Secondary screens keep button mapping, advanced networking/SSH, diagnostics and reset controls available without cluttering the primary menus.

The power menu, IPv4 address picker, unavailable controls and in-app volume meter use the selected theme's palette. Frutiger Aero uses horizontally reflected teal glass controls and a matching navigation hint bar. Move, select and back have theme-specific sound cues, with Normal, Quiet and Off settings. The cues have softer attacks and reduced brightness in all themes except Midnight, whose sound design is retained.

Automatic control hints follow currently connected remotes, including custom mappings when the mapped device is connected. Disconnect the remote to return to keyboard hints without restarting the launcher. Remote, Keyboard and Off overrides remain available.

## First boot

1. Boot HLMO Setup, connect Ethernet or Wi-Fi, choose your country and installation drive, then confirm erasure. The appliance account starts locked with SSH disabled. Offline live media and the Debian recovery installer are also available. See [installation and recovery options](docs/installation.md).
2. On the first installed boot (or after a factory reset), put the remote into pairing mode. HLMO TV searches for a single advertising Bluetooth input device, pairs and verifies input automatically, then continues to Home. Choose **Skip for now** or **Manual setup** using a keyboard or mouse if needed. Existing installations are not prompted by normal updates. Open **Settings → System** to check storage mode.
3. Connect to the network in **Settings → Network & Internet**.
4. Set the Jellyfin server under **Applications**. A bare hostname uses HTTP port 8096; a full HTTPS URL preserves the specified port and reverse-proxy path. YouTube uses the existing TV user agent.
5. Pair a Bluetooth remote under **Bluetooth**, and optionally map it under **Remote & input**. Connected Bluetooth headphones are preferred automatically; HDMI and speaker outputs can also be selected under **Sound**.
6. Choose your theme, hint mode, sound cues and standby preferences. SSH is off initially. Configure key or password login under **System** if needed.

| Keyboard | Action |
| --- | --- |
| Arrow keys | Navigate, including scrolling the settings lists |
| Enter | Select / confirm |
| Esc | Back |
| F12 | Home |
| F11 | Open or dismiss the power menu |
| F8 | Open the application keyboard |

A managed remote can map these actions and hold Back to restart the launcher and return Home. Volume changes update the header on Home and Settings; the vertical volume popup appears only inside running WebKit apps. Display mode changes must be confirmed before the rollback timer expires.

## Screen protection and power

### In-app power menu

Press Power (F11) from Home, Settings, Jellyfin or YouTube to open a themed, translucent popup with a soft blurred backdrop. The current page stays in place. The menu provides Standby, Restart, Power off and Cancel. Back returns from confirmation, and Back at the menu, a second Power press or 45 seconds of inactivity dismisses it.

The WPE extension pauses playing HTML media and parks the page's main thread between menu repaints, briefly releasing it for each change. Worker threads, networking and compositor animations can continue. On dismissal the extension asks the same media elements to resume if their source has not changed; app playback policies can prevent automatic resume.

### Screen protection

Under **Settings → Display & sound**, screen protection is Off by default. Choose a preset to reduce the risk of image retention during idle periods.

| Preset | Dim | Black screen | Optional supported backlight blanking |
| --- | --- | --- | --- |
| Standard | After 2 and 4 min | 6 min | 15 min |
| Aggressive (OLED) | After 1 and 2 min | 3 min | 10 min |

The launcher shifts by up to three physical pixels once a minute. Detected HTML audio/video playback pauses idle protection. The first remote or keyboard press wakes the display without moving focus. Displays without supported backlight controls show black. These measures cannot guarantee burn-in prevention or replace panel maintenance.

### Software standby

**Power → Standby** pauses media, confirms a black frame and parks the browser and compositor. HLMO TV requests DRM display power-off (DPMS) on active outputs. A monitor may show “No signal” before sleeping. If the driver or session denies control, the black frame remains. HLMO TV also blanks supported backlights and requests TV standby and wake with a connected HDMI output and exactly one Linux CEC adapter.

Linux, Bluetooth input and Ethernet stay awake. Standby turns off Wi-Fi (including Wi-Fi SSH sessions), except while HLMO package maintenance needs it, reduces polling, requests a power-saving CPU preference or governor and disables CPU boost where supported. USB, ACPI and Bluetooth wake settings stay unchanged. Actual power draw depends on the hardware.

Press any remote or keyboard key to wake. HLMO TV consumes that press, restores outputs, CPU settings and previously enabled Wi-Fi, then returns to the app. If output restoration repeatedly fails, the display session restarts and the app may reload. NetworkManager handles reconnection. Streaming apps can require a moment or a retry.

### Sleep and idle timers

**Settings → System → Power & standby** offers two independent timers, both off by default.

| Timer | Intervals | Behavior |
| --- | --- | --- |
| Sleep timer | 15, 30, 45, 60, 90, 120 min | One-shot countdown, even during playback. Displays remaining minutes; Off cancels it. Standby entry or launcher restart clears it. |
| Idle standby | 15, 30, 60, 120 min | Enters standby after inactivity without detected playback. Preference persists on writable systems and reuses the saved automatic suspend interval. |

Both wait for a responsive browser and defer during interactive operations such as display previews and pairing. Package maintenance can continue in standby without interrupting network access. The first applicable timer to expire enters standby without a confirmation dialog. See [standby and power validation](docs/validation.md#display-protection-and-standby).

## Develop on a running TV

A compatible live, persistent or installed HLMO TV appliance can receive launcher updates from a Linux or WSL checkout without rebuilding or reflashing its ISO.

Enable SSH in **Settings → Network & Internet → Advanced networking** and configure authenticated access. The development machine needs Git, Python 3, Node.js and OpenSSH. The appliance needs sudo access and compatible compiler/WPE development headers (included in the standard image).

From the repository root:

```bash
TV=hlmotv@YOUR_TV
./tools/dev-deploy "$TV" --dry-run
./tools/dev-deploy "$TV"
```

The dry run stages and validates the checkout without replacing launcher files. Deployment sends the current Git-tracked launcher files, including uncommitted edits, builds native extensions and checks the API on the appliance, installs only changed files and restarts the launcher. It checks that the launcher and its Cog process become stable, and attempts automatic rollback if startup fails. Add new source files to Git before deploying. Only deploy trusted code: the staged build runs with root privileges, even in a dry run.

Restore the previous deployment if necessary:

```bash
./tools/dev-deploy "$TV" --rollback
```

User settings, browser profiles and remote pairings are left in place. Restarting closes the current app; stateless live sessions lose changes on reboot. Use Ethernet when developing standby behavior, since standby disables Wi-Fi. System package changes, boot configuration, service units and kernel updates are outside the deployer's scope; rebuild and test the ISO for those changes and for release validation.

See [live deployment and rollback](docs/architecture.md#live-deployment) for requirements, recovery details and limitations.

## Build

See the [changelog](CHANGELOG.md) for milestones and [release instructions](CONTRIBUTING.md#release-versions) for builds from retrospective tags. Build on a Debian 13 amd64 system, or Debian 13 under WSL2 using its Linux filesystem. Run the commands from the repository root in a fresh checkout. Two separate images share the application and system configuration:

| Image | Purpose |
|---|---|
| Live | Offline boot and disk installation, optional persistence, all supported drivers bundled |
| Netinstall | Online installation, hardware-aware package selection |

### Live ISO

```bash
sudo apt update
sudo apt install live-build debootstrap xorriso squashfs-tools initramfs-tools-core file cpio git util-linux python3
sudo ./tools/build
```

The expected output is `live-image-amd64.hybrid.iso` alongside `build.log`. Each run starts with clean stages in `.hlmo-build/live/` and retains compatible live-build caches (including downloaded packages and the bootstrap), even after switching branches. It runs the image checks before replacing an existing ISO. There is no need to run `lb clean` manually. Use `sudo ./tools/build --purge` to discard caches, or optionally `sudo ./tools/build --apt-proxy http://127.0.0.1:3142` with an existing trusted APT caching proxy. Package indices remain fresh and archive signatures are still checked. Bootstrap, package installation, firmware and installer acquisition are distinct live-build stages; they cannot safely be reduced to a single APT download. Old root-level build directories from previous versions are ignored and may be cleaned separately with the old live-build configuration.

Both builders take a snapshot of Git-tracked files (including local edits) under `config/`, `tools/` and `auto/`. Git-add new input files before building; ignored/generated files are not included. Each successful output has adjacent `.sha256` and `.build-info` files recording its checksum, source commit, and input snapshot digest. Run `sha256sum -c live-image-amd64.hybrid.iso.sha256` to check the published image. The source commit alone does not identify local edits; the snapshot digest covers them. Debian mirrors may supply updated package versions between runs.

### Standalone HLMO Setup ISO (experimental)

Build a dedicated netinstaller that boots into the HLMO TV interface and downloads the target operating system from signed Debian archives. No Debian installer frontend or desktop is used.

Build the reusable boot runtime once on Debian 13:

```bash
sudo apt install live-build debootstrap xorriso squashfs-tools git util-linux python3
sudo ./tools/build-setup-base
```

Keep `hlmo-tv-setup-base-amd64.iso` and its trusted checksum. For each HLMO TV release, including changes to the setup UI or provisioning code:

```bash
./tools/build-setup
```

Only the second command is required on a release runner (with xorriso, Git, Python and standard utilities). It runs without sudo, chroot or live-build. It verifies the base digest and runtime ABI, remasters the ISO and checks the injected files before replacing `hlmo-tv-setup-amd64.iso`. The output is still a netinstall, not a full live TV image. Rebuild the base when its kernel, firmware, packages or runtime ABI change. See [installation](docs/installation.md) for limitations and test instructions.


### Native Debian netinstall (recovery)

Versioned netinstall images can be published automatically to [GitHub Releases](https://github.com/tomin2003/hlmo-tv/releases). See [automated netinstall assets](CONTRIBUTING.md#automated-netinstall-assets) to build a historical tag or run an artifact-only build in Actions.

Download a Debian 13 amd64 netinst ISO and verify its signed SHA512 checksum using the Debian CD signing key as described on the [Debian download verification page](https://www.debian.org/CD/verify). Then run:

```bash
sudo apt install xorriso cpio python3
./tools/build-netinst /path/to/debian-13-amd64-netinst.iso
```

The output is `hlmo-tv-netinst-amd64.iso` (or an optional second path argument). Each run uses a temporary workspace on the output filesystem, verifies the embedded payload and both text/graphical installer initrds, and replaces the previous output only after verification. Its build-info also records the base ISO checksum. The installer retains Debian's network firmware, BIOS/UEFI loaders and interactive disk confirmation. It downloads packages and detects graphics hardware at installation time, not during ISO remastering, so there is no build-time APT cache to share with the live build. Keep the verified Debian base ISO to reuse it.

The generated ISO is not part of this source repository.

## Source layout

| Path | Contents |
| --- | --- |
| `config/` | Debian live-build configuration, boot and installer settings, package lists and build hooks |
| `config/includes.chroot/opt/hlmo-tv/` | Python system manager, native WPE extensions and web launcher |
| `config/includes.chroot/etc/` | System services and appliance configuration |
| `config/includes.chroot/usr/share/plymouth/` | Boot splash theme |
| `tools/` | ISO builders, verification and SSH development deployment |
| `tests/` | Regression tests |
| `docs/` | Installation, architecture and development documentation |

## Tests

Run the dependency-light regression tests with Python 3 and Node.js:

```bash
./tools/test
```

The suite covers Python system logic, JavaScript navigation and input, theme styling and sound cues, power overlays, protection, standby, image verification and deployment recovery. Google Chrome and private D-Bus tests run when their dependencies are available. See [architecture and development](docs/architecture.md) for the optional Playwright UI test and [validation](docs/validation.md) for physical-device checks. Source tests do not replace building and booting the ISO on target hardware.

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
