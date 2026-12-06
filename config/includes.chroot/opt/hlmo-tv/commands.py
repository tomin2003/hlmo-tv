# SPDX-License-Identifier: GPL-3.0-or-later
import os, subprocess

def execute(*args,timeout=8):
    # Keep machine-readable command output in the C locale without losing
    # Unicode network names, device labels or other user-provided text.
    p=subprocess.run(args,capture_output=True,encoding='utf-8',timeout=timeout,
                     env={**os.environ,'LC_ALL':'C.UTF-8','LANGUAGE':'C'})
    if p.returncode: raise RuntimeError(p.stderr.strip() or p.stdout.strip() or 'Operation failed')
    return p.stdout.strip()

