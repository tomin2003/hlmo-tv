# Appliance architecture

| Component | Responsibility |
|---|---|
| Boot and storage | `hlmo-tv --storage-prepare` validates root mode, applies confirmed resets, prepares the private browser account, and installs the APT policy. |
| Launcher and API | Native libmicrohttpd loopback server, strict Host/Origin/token checks, bounded JSON requests, transition queue. |
| Browser | Cog/WPEWebKit runs as hlmo-browser with its own session bus. The native supervisor owns process groups, crash recovery and display preview rollback. |
| Hardware | C modules use GDBus for Bluetooth and NetworkManager secrets, bounded system commands for hardware/status operations, and native GStreamer media probing. |
| Input | Linux evdev devices, grouping, learning, controlled grabs, native repeat/Back state, uinput, asynchronous volume keys. |
| Maintenance | Native update runner serializes APT operations and preserves operating-mode protections. |
| Feedback | C writes bounded read-only feedback JSON; the isolated WPE extension renders volume and clock OSDs. |
| UI | HTML, CSS and JavaScript for DOM rendering and navigation; no privileged system API is available to external web pages. |

See [native migration](c-migration.md) and [validation](validation.md).
