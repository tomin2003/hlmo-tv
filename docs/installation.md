# Boot and installation

Build the two hybrid ISOs as described in the README. Each supports BIOS or UEFI boot. The live ISO boots the appliance directly with all supported drivers and optional persistence, and its offline installer copies the bundled filesystem to disk. The netinstall ISO uses Debian Installer to install a minimal base and then provisions the same HLMO TV application and services from its included payload. The netinstall requires an internet connection.

1. Boot the ISO with a disposable target disk first. Choose the live entry to check the display, sound and remote.
2. Choose **Graphical install**. Choose your country and, if needed, a time zone. Type a letter to jump through countries. On netinstall select automatic (DHCP) or manual IP configuration. Debian handles Wi-Fi discovery, credentials and address entry using a GTK 2 theme built from Mistral colors, wallpaper and the same outline icon. Offline installation skips networking.
3. If early graphics were unavailable, select the region here. Choose the drive by model, size and device name. **All data on the selected drive will be lost if you confirm.** Check the target again on Debian’s final write screen. Cancel if anything looks wrong.
4. Remove the ISO and boot the installed disk. Open Settings → System → Storage & persistence. It should report Installed. SSH should start disabled. Enabling SSH should generate host keys unique to this installation.

The offline installer copies the bundled driver set and restores the Debian APT sources for future updates. The netinstaller handles network firmware and saves its network configuration through NetworkManager. Its target receives CPU microcode and graphics packages based on detected PCI devices, with NVIDIA's Debian detection tool determining eligibility for the bundled driver series. Live-session login data stays on its own volume. Test the installer with the persistent drive disconnected to reduce ambiguity at target selection.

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



## Setup defaults and recovery

Both installers use English (US), a US keyboard during setup, hostname `hlmo-tv`, a locked `hlmotv` account and a guided whole-disk layout. Common regional keyboard layouts are applied on the installed system with US as the fallback. Netinstall uses `deb.debian.org` automatically. Both skip scanning additional installation media, task selection and the package survey.

Debian handles network setup, partitioning, write confirmation, the base installation and reboot. Native progress bars retain their actual progress and all interactive warnings remain available. During HLMO provisioning press Enter for details. Esc from drive selection goes back to region. Esc from region or booting with `hlmo.advanced=1` uses Debian's disk chooser with the same appliance defaults. Text mode and unavailable graphics also use that chooser. Existing RAID, LVM or unusual firmware may require extra prompts.

## VMware smoke test

Build a new ISO from this branch. Launcher deployment cannot change the boot media. Attach two disposable blank virtual disks of different sizes, with no physical disks passed through. Boot Graphical install, select Hungary and the second disk, and decline the write confirmation on the first pass. Check both disks remain unchanged. Repeat and accept only for the disposable second disk. Verify the installed clock uses Europe/Budapest, SSH is disabled, and first boot offers remote pairing. Repeat for BIOS and UEFI, with networking disconnected on the offline image. Check that the text installer still offers drive selection.
