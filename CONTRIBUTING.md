# Contributing

HLMO TV is a Debian live-build project. Keep changes in the source tree rather than only modifying an installed system.

1. Make a change in the relevant module or configuration file.
2. Run `./tools/test` from the repository root.
3. If the change affects boot, services, storage, hardware or WPE extensions, build an ISO and test it on a disposable target.
4. Describe the change, tested hardware and known limitations in the pull request.

When reporting a problem, include the HLMO TV version, boot mode (live, persistent live or installed), relevant hardware and steps to reproduce it. Consult [the validation record](docs/validation.md) and [remote diagnostics](docs/remote-diagnostics.md) for hardware-specific checks.

Do not commit build output, private server addresses, Wi-Fi credentials, SSH keys, browser profiles or unredacted logs. Include license and origin information when adding artwork, sounds or third-party source files.
