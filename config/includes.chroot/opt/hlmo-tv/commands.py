# SPDX-License-Identifier: GPL-3.0-or-later
import os, subprocess

def execute(*args,timeout=8):
    p=subprocess.run(args,capture_output=True,text=True,timeout=timeout,env={**os.environ,'LC_ALL':'C'})
    if p.returncode: raise RuntimeError(p.stderr.strip() or p.stdout.strip() or 'Operation failed')
    return p.stdout.strip()

