# Experimental C migration

The intent is to move appliance-controlled computation and file operations into
small testable C17 modules while preserving the appliance's API, settings
schema, web UI and Debian live/netinstall paths. This is an incremental
migration, not yet a Python-free or JavaScript-free appliance. The main branch
is unchanged.

## Native paths

| Area | C source | Integration |
| --- | --- | --- |
| Physical key state, repeat, lost release, Back hold | `native/keys.c` | `key_state.py` calls C; no duplicate state machine |
| FIFO, in-flight transition deduplication | `native/transitions.c` | `dispatch.py` calls the bounded pthread queue |
| nmcli escaping, AP preference, storage classification and persistence guards, Jellyfin address normalization, date validation, volume event decision | `native/core.c` | Existing API adapters marshal strings and structures |
| Atomic config and feedback publication; live APT pins and boot policy | `native/files.c` | Existing config, update and volume adapters; no native JSON parser in this phase |
| Hardware package selection | `config/netinst/detect-hardware.c` | Standalone target-compiled executable replaces the Python installer script |
| Codec family/profile/MIME decisions | `native/media.c` | WPE passes a pure function to the existing media-policy JS closure; no command or filesystem bridge |
| Keyboard CSS bundling | `native/css_literal.c` | Native executable replaces the build-time Python encoder |

The shared library uses a versioned ABI, explicit C argument types, synchronous
borrowed buffers, explicit key/queue ownership, bounded inputs, and fail-closed
storage guards. It is built with warnings-as-errors, stack protection, FORTIFY,
RELRO, immediate binding and a non-executable stack. The production library is
not linked with sanitizers; the tests compile the same sources with ASan, UBSan
and LSan. Do not copy a host-built binary into a target image. The common chroot
hook performs a clean compile; the netinstall payload excludes local build
products and checks the native sources before installing.

The wrappers keep Flask routes, JSON handling and external service orchestration
unchanged. Python Unicode casefolding stays at the network-string boundary.
The native URL validator rejects malformed ports, controls, credentials, query
and fragment; date validation accepts only ASCII systemd calendar syntax. The
queue permits at most 32 distinct pending transition names (63 UTF-8 bytes
each); the existing fixed set is much smaller. Key ownership is bounded to
Linux evdev's 768 key codes.

## Validation

From the repository root:

```sh
./tools/test-native  # direct C regression suite + C installer/CSS/media fixtures under ASan/UBSan/LSan
./tools/test         # native suite followed by existing Python & Node integration tests
```

The C suite covers duplicate/repeated keys and timeout/reconciliation, concurrent
transition coalescing, Unicode parsing, sorting, persistence safety, URL/date
edge cases, MIME decisions, atomic file permissions and error cleanup, update
policy and volume changes. The installer test uses temporary sysfs and CPU
fixtures; it does not install packages. The media fixture exercises the exact
native decision function via a CLI; DOM-specific behavior remains in Node.

In restricted environments only, an explicit `--no-lsan` argument disables the
unavailable LeakSanitizer thread suspension and adds linker-wrapped direct
allocation accounting to the C unit executable. This does not account for
every allocation inside system libraries and is not equivalent to LSan. The
normal CI command does not use this flag. Sanitizer failures are fatal and
there is no automatic skip. The target-extension CI job separately builds the
actual WPE extension on Debian 13 and runs the Flask API smoke checks.

## Remaining migration and hardware validation

The privileged Flask API, lifecycle, evdev discovery, UInput, remote learning,
D-Bus/BlueZ/NetworkManager, PulseAudio, APT transaction driving and GStreamer
probe remain Python. They require a carefully validated native service
migration, especially privilege separation, secrets, timeouts and rollback.
The DOM, keyboard rendering/editing, browser media API interception,
navigation and web request/response manipulation remain JavaScript because
they integrate directly with WebKit APIs. The original UI and API contracts
are preserved.

The source tests are not a substitute for building the live and netinstall
images, signing/booting them, and running the [hardware validation matrix](validation.md).
No physical hardware, actual package transaction or full image boot is implied
by a unit-test pass. Review this branch before merging.
