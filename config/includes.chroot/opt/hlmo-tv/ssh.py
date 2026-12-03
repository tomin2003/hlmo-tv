# SPDX-License-Identifier: GPL-3.0-or-later
import threading, subprocess, pwd
from pathlib import Path
from commands import execute
from config_store import save

def ssh_status():
    p=subprocess.run(['systemctl','is-active','ssh.service'],capture_output=True,text=True,timeout=5)
    try: addresses=execute('hostname','-I').split()
    except (RuntimeError,OSError): addresses=[]
    keys=Path('/etc/ssh/authorized_keys/hlmotv')
    fingerprint=''
    try: fingerprint=execute('ssh-keygen','-lf','/etc/ssh/ssh_host_ed25519_key.pub')
    except (RuntimeError,OSError,subprocess.TimeoutExpired): pass
    return {'enabled':p.stdout.strip()=='active','addresses':addresses,'username':'hlmotv','port':22,
            'password_login':PASSWORD_POLICY.is_file(),'key_installed':keys.is_file(),'fingerprint':fingerprint}

def set_ssh(enabled):
    if enabled:
        execute('systemctl','start','ssh.service')
    else:
        subprocess.run(['systemctl','stop','ssh.socket'],capture_output=True,timeout=8)
        execute('systemctl','stop','ssh.service')
    save(ssh=enabled)
    return ssh_status()

PASSWORD_POLICY=Path('/etc/ssh/sshd_config.d/00-00-hlmo-password.conf')
ssh_lock=threading.Lock()

def password_login(enabled,password=None):
    with ssh_lock:
        if enabled and (not isinstance(password,str) or not 8<=len(password)<=128 or any(c in password for c in ('\n','\r','\0'))):
            raise RuntimeError('Enter a password of 8 to 128 characters on one line.')
        if enabled:
            try: pwd.getpwnam('hlmotv')
            except KeyError:
                raise RuntimeError('The hlmotv account is missing. Check live user provisioning.') from None
        old=PASSWORD_POLICY.read_bytes() if PASSWORD_POLICY.exists() else None
        execute('ssh-keygen','-A')
        Path('/run/sshd').mkdir(mode=0o755,exist_ok=True)
        def install(content):
            if content is None:
                PASSWORD_POLICY.unlink(missing_ok=True)
            else:
                tmp=PASSWORD_POLICY.with_suffix('.tmp')
                tmp.write_bytes(content)
                tmp.replace(PASSWORD_POLICY)
        try:
            install(b'PasswordAuthentication yes\nAllowUsers hlmotv\n' if enabled else None)
            execute('/usr/sbin/sshd','-t')
            if enabled:
                result=subprocess.run(['/usr/sbin/chpasswd'],input='hlmotv:'+password+'\n',text=True,capture_output=True,timeout=8)
                if result.returncode:
                    detail = result.stderr.strip().replace(password, '[redacted]')[:500]
                    raise RuntimeError('Could not update the hlmotv account password: ' + (detail or f'exit status {result.returncode}'))
            if ssh_status()['enabled']: execute('systemctl','reload','ssh.service')
        except Exception:
            install(old)
            raise

