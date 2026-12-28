# Boot and installation

## Standalone graphical HLMO Setup (experimental)

Build the reusable runtime with `sudo ./tools/build-setup-base` on Debian 13, then remaster it without root using `./tools/build-setup`. The ISO boots a dedicated Debian runtime with Xorg and a lightweight GTK/WebKit kiosk, not a full desktop or standalone browser. The local setup service runs independently from the renderer, so a display restart does not restart an installation. The installed system uses the usual HLMO TV services and Cog browser instead.

1. Boot the setup ISO on an amd64 machine or VM. Disable Secure Boot for this first implementation.
2. Connect Ethernet or select a Wi-Fi access point and enter its password. The installer checks access to the Debian archive before proceeding.
3. Choose a country and, when needed, a time zone. The installed system uses that time zone and automatic network time.
4. Choose a drive by model, capacity and device path. Drives in use, read-only media and drives smaller than 16 GiB are excluded. Review the selected drive and explicitly confirm that it may be erased.
5. The background installer creates a GPT layout, installs Debian from the signed archive, provisions HLMO TV and installs GRUB for the current firmware mode. The progress screen reports actual stages and optional command output. Installation cannot be cancelled safely after the disk write starts.
6. Restart and disconnect installation media when the firmware starts. First boot offers optional Bluetooth remote pairing.

The target receives a locked `hlmotv` account, English (US), hostname `hlmo-tv`, automatic archive selection and saved NetworkManager profiles. SSH starts disabled. The setup environment provides DHCP and personal/open Wi-Fi via the existing NetworkManager helpers. Enterprise, hidden networks, manual IP configuration, Secure Boot and custom partitioning are not implemented in the new UI. Use the native recovery installer if needed.

A failure before disk writes enables retry. After disk writes, errors retain technical details and require restarting the installer. There is no automatic rollback of an erased drive.

## Release build and runtime compatibility

The reusable base contains only boot, network, display and provisioning dependencies. The release builder injects the setup interface, installer backend, and target payload on the ISO outside the compressed root filesystem. The base is checksum-pinned and its runtime ABI must match the source checkout. The boot service verifies the embedded file manifest before running the installer. Only the base build needs root and live-build. A different boot distribution could implement the same ABI in the future; the current base remains Debian for hardware and provisioning compatibility.

Keep and distribute the verified base ISO and checksum together. For a release runner, set `HLMO_SETUP_BASE_SHA256` to a trusted pinned digest or provide the matching .sha256 companion. Run `./tools/build-setup /path/to/base.iso /path/to/output.iso`. Output sizes and real boot compatibility must be measured after building the base. The base by itself is not a functional installer.

## Native recovery and offline media

The existing full live ISO (`./tools/build`) supports live boot, optional persistence and offline installation using Debian's native installer. The legacy `./tools/build-netinst VERIFIED-DEBIAN-13-AMD64.iso` creates a native netinstall recovery image. Both retain an interactive whole-disk target confirmation and a locked appliance account. The experimental standalone setup does not invoke Debian Installer or its GTK frontend.

The native recovery image remains the versioned netinstall release artifact pending validation of the new builder and full install. The full live installer remains available when internet is unavailable.

## Graphics recovery

The live fail-safe entry passes `nomodeset nouveau.modeset=0`, masks the graphical manager for that boot and requests a tty2 console. Use Ctrl+Alt+F2 if necessary. Normal boot uses the packaged modesetting drivers, EGL/GBM and the Cog DRM renderer. See [hardware playback](playback.md) for NVIDIA driver selection and codec diagnostics. The HDMI/explicit connector path uses the existing Weston kiosk backend. Recovery provides a console for diagnostics.

```bash
uname -r
lspci -nnk
journalctl -k -b | grep -Ei 'nouveau|firmware|drm|gsp'
journalctl -b -u hlmo-tv -u hlmo-browser-bus -u hlmo-storage
ls -l /dev/dri
```

Record the first panic line and call trace on a failed normal boot. Record the connector, driver, playback result and any missing firmware on a successful one. A successful recovery boot alone does not establish accelerated rendering.



## VMware smoke test

Use new disposable VMs and attach two virtual disks with different capacities. Do not pass physical disks through. Boot `hlmo-tv-setup-amd64.iso` with Ethernet NAT, select Hungary and the second disk, and back out from the erase review. Check both disks remain unchanged. Repeat, confirm only the second disk and verify the installed system boots from it after removing the ISO. Check Europe/Budapest, SSH disabled, Bluetooth setup, preserved network connection and absence of setup-only services on the target. Repeat for BIOS and UEFI with Secure Boot off. Test a failed archive connection before erasure, a disconnect during package installation, an installer restart before confirmation, and booting the legacy recovery and offline images.

**Status:** source-level and staged-payload tests are available. Actual ISO builds, graphical boots, destructive disk operations and Wi-Fi authentication still need disposable-VM and hardware validation.
