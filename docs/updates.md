# Debian package updates

The live image and Debian Installer target both ship `/etc/apt/sources.list.d/debian.sources` for Trixie, Trixie updates and Trixie security, signed by the Debian archive keyring. There is no HLMO TV image updater.

| Mode | Scheduled updates | Manual updates |
|---|---|---|
| Installed | Daily APT refresh and unattended-upgrade | Refresh APT and upgrade available packages |
| Persistent live | Same, with live boot packages pinned | Same, with live boot packages pinned |
| Stateless live | Daily, for this boot | Upgrade in the temporary overlay until reboot |
| Read-only root | Disabled | Disabled |

Settings → Updates shows whether unattended updates are active, the daily local time (04:00 by default), the number of eligible upgradable packages, the current maintenance phase, separate successful refresh and upgrade times, transaction errors, and whether a restart is required. Select any hour and minute. Automatic updates refresh package lists and run unattended-upgrade for official Debian stable, updates and security origins. Select Update now to run apt-get update and apt-get upgrade (including new dependencies but never removing installed packages). The list refreshes while the transaction runs. It shows eligibility before and after the install step and compares installed package versions to distinguish a real upgrade from a successful no-op. A zero remaining count is normal after successful upgrades; before a successful list refresh the available count describes cached lists only. The recent update log exposes APT and service output on screen. Unknown counts are not reported as zero.

The timer starts after storage preparation and catches up missed runs. The scheduled and manual services serialize transactions with a shared lock; APT retains its own native locks. Automatic reboot is disabled. HLMO software standby temporarily restores Wi-Fi only if standby previously turned an enabled radio off; it waits for NetworkManager to reconnect, then parks Wi-Fi again after the transaction (including failures) if still in standby. Waking while package maintenance is running leaves Wi-Fi on; entering standby during a transaction does not cut the connection. Bluetooth and display standby state are unchanged. See journalctl -u hlmo-update.service -u hlmo-manual-update.service and /var/log/unattended-upgrades/ for details.

Persistent live roots must have a verified disk-backed writable overlay. APT pins and an unattended-upgrade blacklist protect kernel, firmware, matching NVIDIA libraries, bootloader, initramfs and live boot/config packages, since the ISO's boot artifacts cannot be changed by overlay package transactions. Other packages can be updated. The available package count reflects APT eligibility, not protected boot packages. Ensure adequate free storage and test against a disposable persistent drive before using these transactions on important installations. Stateless sessions use the same boot package pins and lose installed updates on reboot.


Settings has six categories: Network & Internet (including advanced networking and SSH), Remotes & accessories, Display & sound, Preferences, Updates, and System (including power, storage, diagnostics and resets). Existing settings and API routes are retained.
