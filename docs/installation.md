# Boot and installation

Build the two hybrid ISOs as described in the README. Each supports BIOS or UEFI boot. The live ISO boots the appliance directly with all supported drivers and optional persistence. The netinstall ISO uses Debian Installer to install a minimal base and then provisions the same HLMO TV application and services from its included payload. An internet connection is required for package installation.

1. Boot the ISO with a disposable target disk first. Choose the live entry to check the display, sound and remote.
2. Boot the netinstall ISO. Choose locale, network, target disk and partition layout in Debian Installer. Read the device model, capacity and final write confirmation. Disk selection and confirmation are interactive.
3. Use the appliance account name `hlmotv` if prompted. Supply your own password. In UEFI mode, allow the installer to configure an EFI System Partition on the target. In BIOS mode, select the target disk for GRUB.
4. Remove the ISO and boot the installed disk. Open Settings → Storage. It should report Installed. SSH should start disabled. Enabling SSH should generate host keys unique to this installation.

Installation takes its initial configuration from the packaged payload. Debian Installer handles network firmware and saves its network configuration through NetworkManager. The target receives CPU microcode and graphics packages based on detected PCI devices, with NVIDIA's Debian detection tool determining eligibility for the bundled driver series. Live-session login data stays on its own volume. Test the installer with the persistent drive disconnected to reduce ambiguity at target selection.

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
