# Contributing

HLMO TV is a Debian live-build project. Keep changes in the source tree rather than only modifying an installed system.

1. Make a change in the relevant module or configuration file.
2. Run `./tools/test` from the repository root.
3. If the change affects boot, services, storage, hardware or WPE extensions, build an ISO and test it on a disposable target.
4. Describe the change, tested hardware and known limitations in the pull request.

When reporting a problem, include the HLMO TV version, boot mode (live, persistent live or installed), relevant hardware and steps to reproduce it. Consult [the validation record](docs/validation.md) and [remote diagnostics](docs/remote-diagnostics.md) for hardware-specific checks.

Do not commit build output, private server addresses, Wi-Fi credentials, SSH keys, browser profiles or unredacted logs. Include license and origin information when adding artwork, sounds or third-party source files.

## Opening AI-assisted changes for independent review

The maintainer can open a pull request under the GitHub Actions bot identity instead of their own account, so the maintainer can formally approve it under the existing `main` ruleset.

1. In repository Settings → Actions → General → Workflow permissions, enable **Allow GitHub Actions to create and approve pull requests**. Keep the default token permissions read-only and the `main` review requirement enabled. GitHub combines the creation/approval permission in one setting; the workflow below only creates pull requests and requests review.
2. Push proposed changes to an existing `codex/` branch and supply the review title and description. Do not open a human-authored PR for the same branch.
3. In Actions, select **Open Codex PR for review**, run it from `main`, and enter the branch, title and description. Only `tomin2003` can run the job in this repository. It requests the maintainer's review and assignment using GitHub's short-lived built-in token.
4. If GitHub asks to approve workflow runs on a bot-created PR, approve the source CI runs. Review, approve and merge the pull request normally. The opener never approves or merges PRs itself.

The workflow does not check out or execute code from the proposed branch. Re-running it for an existing bot-authored open PR requests review again without creating a duplicate. Existing human-authored PRs are left unchanged.

## Release versions

For new releases, update `config/includes.chroot/opt/hlmo-tv/VERSION` without a leading v and put the matching version at the top of CHANGELOG.md. Tag the reviewed commit with a leading v. Source tests compare the changelog with Settings and check the tag on GitHub Actions tag pushes.

### Release candidate promotion

Use a version such as `0.23.0-rc.1` on a candidate branch and merge it into
`main` when reviewed and ready to release. The **Promote release candidate to
stable** Actions workflow detects a VERSION change on main, runs the source
regression suite, and promotes the matching version/changelog to `0.23.0`.
It commits only those two files, creates a new immutable `v0.23.0` tag, and
explicitly dispatches the existing verified netinstall ISO workflow with the
stable release marked as latest. Candidate tags and assets are left unchanged.

If main's protection rules reject an automated version commit, the workflow
creates or reuses a release promotion PR instead. Merge that reviewed PR to
tag the stable version and trigger the same ISO pipeline. This requires
Actions permission to create pull requests; if unavailable, prepare the two
version files with `python3 tools/promote-release.py promote` on a branch,
open a PR, and merge it normally. No protection rules are disabled.

The workflow can also be dispatched on main to retry promotion of a current
candidate after a failed test or a stale-main check. If a reviewed stable
version is already on main but its tag is still missing, explicitly enable
Retry stable when dispatching promotion. When a stable tag was
already created but ISO dispatch/build failed, run **Build and publish
netinstall ISO** for that tag with Publish and Make latest enabled; existing
assets are never overwritten. Do not move an existing tag. Stable promotion
means source tests passed and the maintainer accepted the candidate, not that
the ISO was booted on physical hardware.


The five retrospective tags from v0.18.1 to v0.21.0 preserve the original source commits, including their 0.18 version file. To build one with the corresponding Settings label, run this from a full checkout containing the helper, then build inside the new directory using that revision's instructions.

```sh
python3 tools/milestones.py v0.20.0 ../hlmo-0.20.0
```

With no arguments the helper lists the milestones and checks ancestry and any local tags. It never pushes or moves tags. The detached build directory has one intentional local edit to VERSION. Existing installations keep their old label until updated.

### Automated netinstall assets

Pushing a reviewed version tag containing the **Build and publish netinstall ISO**
workflow builds and publishes the amd64 netinstaller. For the existing historical
tags (v0.18 and later), dispatch this workflow from main in Actions and enter
the tag. Leave Publish enabled to attach assets to the existing release, or
disable it to retain only a seven-day Actions artifact for testing. A release
candidate created by the workflow is marked as a prerelease. Old tags that
predate the workflow require manual dispatch. The v0.17 tree has no netinstall builder.

The build uses the current signed Debian 13 amd64 netinst image from Debian's
CD mirror. The checksum manifest must have a valid signature from an official
stable Debian CD signing key in the distribution's debian-keyring package.
The ISO cache is keyed by the signed SHA512 and checked again before use.
The reviewed tag must be an ancestor of main, and the installer VERSION must
match it, with the exact five retrospective commits as documented exceptions.

Each build checks bootable BIOS and EFI entries, both embedded preseed files,
the installer script, payload version and modified MD5 manifest entries.
It publishes the ISO, SHA256 file and build-info metadata (including the
Debian base digest, signer and source/build revisions). This verifies image
structure and provenance but does not boot the ISO or test installation.
The netinstaller installs current packages from Debian mirrors at install time.

The publish job has write permission, while the build job has read permission.
Published assets are never overwritten. Existing releases retain their notes
and status. If even one expected asset already exists, publication stops to
avoid mixing independently built images. For an interrupted upload, inspect the
release and the original run's artifact before manually completing the upload.
A historical build uses today's signed Debian 13 base, so it is not a
bit-for-bit reproduction of an installer from the historical release date.
