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

The five retrospective tags from v0.18.1 to v0.21.0 preserve the original source commits, including their 0.18 version file. To build one with the corresponding Settings label, run this from a full checkout containing the helper, then build inside the new directory using that revision's instructions.

```sh
python3 tools/milestones.py v0.20.0 ../hlmo-0.20.0
```

With no arguments the helper lists the milestones and checks ancestry and any local tags. It never pushes or moves tags. The detached build directory has one intentional local edit to VERSION. Existing installations keep their old label until updated.
