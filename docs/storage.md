# Storage and reset behavior

Installed systems use the writable root filesystem. Debian live-boot mounts a configured persistence partition in the initramfs and constructs the live root overlay before systemd starts. The storage service inspects the mounted root, resolves its upper directory with findmnt and reports whether a writable disk backs it. A missing or unverified upper layer shows Stateless live and a warning when persistence was requested. A read-only root is reported separately. Capacity comes from the appliance state filesystem.

## Set up persistent live storage

Prepare a separate, otherwise unused disk with a single empty ext4 partition labelled `persistence`. The UI works with existing partitions. It does not partition or format disks. Start a live session, then attach the prepared disk and reopen Settings → System → Storage & persistence. Select the device and confirm the displayed identity. Initialization writes `persistence.conf` containing one line:

```text
/ union
```

Reboot from the same ISO with the disk attached. Confirm **Persistent live** before signing into services. Debian also accepts an externally prepared labelled partition with this file at its root. Use exactly one persistence volume for the appliance. For a deliberately stateless session, disconnect it or remove `persistence` from the live boot parameters.

Initialization checks filesystem type, label, partition type, read-only state, mounts on the disk and child devices, filesystem UUID and the contents of the candidate. A nonempty partition is refused. Network and credential storage is protected by Unix permissions. The persistence volume is unencrypted and provides no protection against offline disk access.

| State | Location or owner |
|---|---|
| Jellyfin URL, input mappings, audio/display preferences | /var/lib/hlmo-tv/device.json, root-only |
| Cookies | /var/lib/hlmo-tv/data/cookies.sqlite, browser UID |
| IndexedDB, localStorage and cache | Persistent XDG data and cache roots under /var/lib/hlmo-tv |
| Wi-Fi, Bluetooth | NetworkManager system connections and /var/lib/bluetooth |
| Time | /etc/localtime, service state and the launcher time-format file |
| SSH | System sshd policy, account authentication and per-device host keys |
| Updates | APT configuration, metadata, logs and dpkg state |

Browser navigation uses cogctl within one process where possible. Process restarts reuse the private profile. Service-issued session expiration still applies. Never include these directories in a source release.

## Resets

Storage presents individual browser and preference resets plus an appliance factory reset. A confirmation records the filesystem UUID. The early service checks that identity and applies the request on the next boot. Factory reset clears browser data, launcher preferences, system NetworkManager connection profiles, Bluetooth pairing data, PulseAudio state, appliance SSH keys and password-login policy, and returns the timezone to UTC. The Linux account password, unrelated user files, installed packages and administrator customizations remain. A full disk reinstall is the path to a fresh operating system. Backup the volume offline before testing resets.

Unversioned v0.14 device settings retain existing values when first saved in schema 1. Writes use temporary files, fsync and atomic replacement. Invalid JSON or an unknown schema raises an error. For recovery, stop hlmo-tv.service and restore device.json from a backup. Browser profile ownership migrates on startup. To diagnose a persistence failure, inspect `findmnt -T /`, `findmnt -R /run/live`, `lsblk -f` and `journalctl -b -u hlmo-storage`.
