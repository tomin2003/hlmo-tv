# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the actual build wrappers with fake privileged/image tools."""
import hashlib
import gzip
import fcntl
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class BuildSuite(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name) / "repo"
        self.repo.mkdir()
        (self.repo / "tools").mkdir()
        for name in ("build", "build-common", "build-netinst", "build-setup"):
            shutil.copy2(ROOT / "tools" / name, self.repo / "tools")
        shutil.copytree(ROOT / "config", self.repo / "config", symlinks=True,
                        ignore=shutil.ignore_patterns("__pycache__"))
        self.bin = Path(self.temp.name) / "bin"
        self.bin.mkdir()
        self.log = Path(self.temp.name) / "stages"
        self.env = dict(os.environ, PATH=str(self.bin) + ":" + os.environ["PATH"],
                        STAGE_LOG=str(self.log))
        for name in ("debootstrap", "chroot", "xorriso", "unsquashfs", "lsinitramfs", "cpio"):
            self.fake(name, "exit 0")
        self.fake("dpkg-query", "echo 'live-build 20250505; debootstrap 1'")
        self.fake("lb", r'''
echo "$*" >> "$STAGE_LOG"
case "$1" in
    clean)
        rm -rf .build chroot binary
        if [ "$2" = --purge ]; then rm -rf cache; fi ;;
    bootstrap)
        mkdir -p cache chroot/etc/apt/sources.list.d
        echo 'deb http://deb.debian.org/debian trixie main' > chroot/etc/apt/sources.list
        touch chroot/etc/apt/sources.list.d/debian.sources
        touch cache/package.deb ;;
    chroot)
        test ! -e chroot/etc/apt/sources.list.d/debian.sources || exit 23
        if [ "${FAIL_STAGE:-}" = chroot ]; then exit 24; fi ;;
    binary)
        mkdir -p .build
        if [ "${FAIL_STAGE:-}" = noiso ]; then exit 0; fi
        printf '%s' "${IMAGE_CONTENT:-fresh}" > live-image-amd64.hybrid.iso ;;
esac
''')
        verifier = self.repo / "tools" / "verify-image"
        verifier.write_text('#!/bin/sh\n[ "${FAIL_STAGE:-}" != verify ] && test -s "$1"\n')
        verifier.chmod(0o755)
        self.git("init", "-q")
        self.git("add", ".")
        self.git("-c", "user.name=Tests", "-c", "user.email=tests@example.invalid",
                 "commit", "-qm", "fixture")
        self.iso = self.repo / "live-image-amd64.hybrid.iso"

    def fake(self, name, body):
        path = self.bin / name
        path.write_text("#!/bin/sh\nset -e\n" + body + "\n")
        path.chmod(0o755)

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo, text=True).strip()

    def build(self, *args, **env):
        return subprocess.run([str(self.repo / "tools" / "build"), *args],
                              cwd=self.repo, env=dict(self.env, **env),
                              text=True, capture_output=True)

    def ok(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def manifest(self, image):
        return dict(line.split("=", 1) for line in
                    Path(str(image) + ".build-info").read_text().splitlines())

    def test_repeat_and_source_change_rebuild_with_cache(self):
        self.ok(self.build())
        first = self.manifest(self.iso)
        self.assertEqual(first["revision"], self.git("rev-parse", "HEAD"))
        self.assertEqual(first["iso_sha256"], hashlib.sha256(self.iso.read_bytes()).hexdigest())
        (self.repo / "config" / "netinst" / "preseed.cfg").write_text("local edit")
        self.ok(self.build(IMAGE_CONTENT="second"))
        self.assertEqual(self.iso.read_text(), "second")
        self.assertNotEqual(first["input_sha256"], self.manifest(self.iso)["input_sha256"])
        stages = self.log.read_text().splitlines()
        self.assertEqual(stages.count("binary"), 2)
        self.assertEqual(stages.count("clean --purge"), 1)
        self.assertIn("clean --all", stages)
        self.assertTrue((self.repo / ".hlmo-build/live/cache/package.deb").exists())

    def test_failed_or_missing_output_does_not_replace_previous_iso(self):
        self.ok(self.build())
        old = self.iso.read_bytes()
        manifest = self.manifest(self.iso)
        for failure in ("chroot", "noiso", "verify"):
            self.log.write_text("")
            result = self.build(FAIL_STAGE=failure, IMAGE_CONTENT="bad")
            self.assertNotEqual(result.returncode, 0, result.stdout)
            if failure == "verify":
                self.assertIn("Unverified ISO retained at", result.stdout)
                self.assertEqual((self.repo / ".hlmo-build/live" / self.iso.name).read_text(), "bad")
            self.assertEqual(self.iso.read_bytes(), old)
            self.assertEqual(self.manifest(self.iso), manifest)
            if failure == "chroot":
                self.assertNotIn("binary", self.log.read_text().splitlines())
        self.ok(self.build(IMAGE_CONTENT="recovered"))
        self.assertEqual(self.iso.read_text(), "recovered")

    def test_live_lock_prevents_concurrent_cleanup(self):
        lock = self.repo / ".hlmo-build/live/build.lock"
        lock.parent.mkdir(parents=True)
        with lock.open("w") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = self.build()
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("already running", result.stderr)
            self.assertFalse(self.log.exists())

    def test_purge_and_config_change(self):
        self.ok(self.build())
        self.ok(self.build("--purge"))
        with (self.repo / "config" / "bootstrap").open("a") as out:
            out.write("\n# new config\n")
        self.ok(self.build())
        self.assertEqual(self.log.read_text().splitlines().count("clean --purge"), 3)

    def test_netinst_rebuild_and_failed_remaster(self):
        # Fake only the ISO and cpio codecs, retaining real tar, gzip,
        # payload preflight, md5 generation, snapshots and publication.
        disc = Path(self.temp.name) / "base-disc"
        (disc / ".disk").mkdir(parents=True)
        (disc / "install.amd/gtk").mkdir(parents=True)
        (disc / ".disk/info").write_text("Debian GNU/Linux 13 amd64")
        (disc / "md5sum.txt").write_text("")
        for name in ("install.amd/initrd.gz", "install.amd/gtk/initrd.gz"):
            (disc / name).write_bytes(gzip.compress(b"old initrd"))
        self.env["BASE_DISC"] = str(disc)
        self.fake("cpio", r'''
case " $* " in
    *" -o "*)
        for last do :; done
        # Simulate the original Debian entry plus the appended HLMO override.
        mkdir -p base/usr/share/graphics
        echo Debian > base/usr/share/graphics/logo_debian.png
        tar -cf "$last" -C base usr/share/graphics/logo_debian.png
        tar --no-recursion -rf "$last" -T -
        if [ "${FAIL_STAGE:-}" = theme ] && tar -tf "$last" | grep -q '^usr/share/graphics/logo_debian.png$'; then
            tar -rf "$last" -C base usr/share/graphics/logo_debian.png
        fi ;;
    *" -idu "*) shift 4; tar -xf - "$@" ;;
    *) for last do :; done; tar -xOf - "$last" ;;
esac
''')
        xorriso = self.bin / "xorriso"
        xorriso.write_text(r'''#!/usr/bin/env python3
import os, shutil, sys
from pathlib import Path
args = sys.argv[1:]
if "-outdev" in args:
    out = Path(args[args.index("-outdev") + 1])
    disc = out.parent / "remastered"
    shutil.copytree(os.environ["BASE_DISC"], disc)
    for i, arg in enumerate(args):
        if arg == "-map":
            src, dst = Path(args[i+1]), disc / args[i+2].lstrip("/")
            if src.is_dir():
                shutil.copytree(src, dst)
            else:
                shutil.copyfile(src, dst)
    out.write_bytes((disc / "hlmo/payload.tar").read_bytes())
    if os.environ.get("FAIL_STAGE") == "netinst":
        (disc / "install.amd/gtk/initrd.gz").write_bytes(b"corrupt")
else:
    image = Path(args[args.index("-indev") + 1])
    disc = (image.parent / "remastered" if image.name == "netinst.iso"
            else Path(os.environ["BASE_DISC"]))
    for i, arg in enumerate(args):
        if arg == "-extract":
            src, dst = disc / args[i+1].lstrip("/"), Path(args[i+2])
            if src.is_dir(): shutil.copytree(src, dst)
            else: shutil.copyfile(src, dst)
''')
        xorriso.chmod(0o755)
        base = self.repo / "debian.iso"
        base.write_bytes(b"verified base fixture")
        output = self.repo / "output with spaces.iso"
        def build(**env):
            return subprocess.run([str(self.repo / "tools/build-netinst"), str(base),
                                   str(output)], cwd=self.repo, text=True,
                                  env=dict(self.env, **env), capture_output=True)
        self.ok(build())
        old = output.read_bytes()
        manifest = self.manifest(output)
        self.assertEqual(manifest["base_sha256"], hashlib.sha256(base.read_bytes()).hexdigest())
        self.assertEqual(manifest["iso_sha256"], hashlib.sha256(old).hexdigest())
        (self.repo / "config/netinst/preseed.cfg").write_text("changed preseed")
        (self.repo / "config/includes.chroot/opt/hlmo-tv/app.py").write_text("# new payload")
        wrong_theme = build(FAIL_STAGE="theme")
        self.assertNotEqual(wrong_theme.returncode, 0)
        self.assertIn("logo_debian.png", wrong_theme.stdout + wrong_theme.stderr)
        self.assertEqual(output.read_bytes(), old)
        self.assertNotEqual(build(FAIL_STAGE="netinst").returncode, 0)
        self.assertEqual(output.read_bytes(), old)
        self.assertEqual(self.manifest(output), manifest)
        self.ok(build())
        self.assertNotEqual(output.read_bytes(), old)
        self.assertNotEqual(self.manifest(output)["input_sha256"], manifest["input_sha256"])
        self.assertFalse(list(self.repo.glob(".hlmo-netinst.*")))

    def test_netinst_refuses_to_overwrite_base(self):
        base = self.repo / "debian.iso"
        base.write_bytes(b"base")
        for destination in (base, self.repo / "hardlink.iso"):
            if destination != base:
                os.link(base, destination)
            result = subprocess.run([str(self.repo / "tools/build-netinst"), str(base),
                                     str(destination)], env=self.env, cwd=self.repo,
                                    capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(base.read_bytes(), b"base")


    def test_setup_remaster_checks_base_and_payload(self):
        base = self.repo / "base.iso"
        base.write_bytes(b"verified base")
        digest = hashlib.sha256(base.read_bytes()).hexdigest()
        Path(str(base) + ".sha256").write_text(digest + "  base.iso\n")
        output = self.repo / "setup.iso"
        abi = self.repo / "config/appliance-setup/runtime-abi"
        fixture = self.repo / "disc"
        (fixture / "hlmo-runtime").mkdir(parents=True)
        shutil.copy2(abi, fixture / "hlmo-runtime/runtime-abi")
        fake = self.bin / "xorriso"
        fake.write_text("""#!/usr/bin/env python3
import os, shutil, sys
from pathlib import Path
a = sys.argv[1:]
disc = Path(os.environ["DISC"])
if "-map" in a:
    assert a[a.index("-boot_image")+1:a.index("-boot_image")+3] == ["any", "replay"]
    out = Path(a[a.index("-outdev")+1])
    out.write_bytes(b"remastered")
    shutil.copytree(disc, out.parent/"remastered")
    shutil.copytree(a[a.index("-map")+1], out.parent/"remastered/hlmo")
    if os.environ.get("CORRUPT") == "1":
        (out.parent/"remastered/hlmo/setup/static/setup.js").write_text("wrong")
else:
    src = Path(a[a.index("-indev")+1])
    tree = disc if src.name == "base.iso" else src.parent/"remastered"
    for i, arg in enumerate(a):
        if arg == "-extract":
            source = tree/a[i+1].lstrip("/")
            target = Path(a[i+2])
            if source.is_dir():
                shutil.copytree(source, target)
            else:
                shutil.copyfile(source, target)
""")
        fake.chmod(0o755)
        def run(**env):
            return subprocess.run([str(self.repo/"tools/build-setup"),str(base),str(output)],
                                  cwd=self.repo, env=dict(self.env,DISC=str(fixture),**env),
                                  text=True,capture_output=True)
        self.ok(run())
        original = output.read_bytes()
        meta = self.manifest(output)
        self.assertEqual(meta["kind"], "setup")
        self.assertEqual(meta["base_sha256"], digest)
        self.assertNotEqual(run(CORRUPT="1").returncode,0)
        self.assertEqual(output.read_bytes(),original)
        (fixture/"hlmo-runtime/runtime-abi").write_text("incompatible")
        self.assertNotEqual(run().returncode,0)
        self.assertEqual(output.read_bytes(),original)
        base.write_bytes(b"tampered base")
        self.assertNotEqual(run().returncode,0)
        self.assertEqual(output.read_bytes(),original)
        self.assertEqual(self.manifest(output),meta)

if __name__ == "__main__":
    unittest.main()


