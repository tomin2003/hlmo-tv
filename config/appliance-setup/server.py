# SPDX-License-Identifier: GPL-3.0-or-later
"""Local-only setup UI and narrowly scoped installation API."""
import json
import mimetypes
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import threading
import subprocess
from urllib.parse import urlsplit

import backend
import disks
import network

HERE = Path(__file__).resolve().parent
HOST = '127.0.0.1:8080'


class APIError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def country_list():
    codes = dict(line.split('\t',1) for line in (backend.ZONES/'iso3166.tab').read_text().splitlines()
                 if line and not line.startswith('#'))
    data = {}
    for line in (backend.ZONES/'zone.tab').read_text().splitlines():
        if not line or line.startswith('#'):
            continue
        code, _, zone, *_ = line.split('\t')
        if code in codes:
            data.setdefault(code, []).append(zone)
    return sorted([dict(code=k,name=codes[k],zones=sorted(v)) for k,v in data.items()],
                  key=lambda item:item['name'].casefold())


class Setup:
    def __init__(self):
        self.job = backend.Job()
        self.token = secrets.token_urlsafe(32)
        self.operation = threading.Lock()
        self.ticket = None

    def authorize(self, method, headers):
        if headers.get('Host') != HOST:
            raise APIError(403,'Invalid host.')
        if method != 'GET':
            if headers.get('Origin') not in (None, 'http://'+HOST):
                raise APIError(403,'Invalid origin.')
            supplied = headers.get('X-Setup-Token','')
            if not supplied.isascii() or not secrets.compare_digest(supplied,self.token):
                raise APIError(403,'Invalid setup token.')

    def dispatch(self, method, path, headers, data=None):
        self.authorize(method,headers)
        if method=='GET':
            routes = {'/api/regions':country_list, '/api/network':network.network,
                      '/api/drives':disks.inventory, '/api/progress':self.job.snapshot}
            if path in routes:
                return routes[path]()
            raise APIError(404,'Unknown API request.')
        if method!='POST' or not isinstance(data,dict):
            raise APIError(400,'Invalid request.')
        with self.operation:
            if path == '/api/reboot':
                if self.job.snapshot()['state'] != 'complete':
                    raise APIError(409,'Installation is not complete.')
                subprocess.run(['systemctl','--no-block','reboot'],check=True,timeout=10)
                return dict(ok=True)
            if path == '/api/reset':
                if not self.job.reset():
                    raise APIError(409,'Restart the setup media before trying again.')
                self.ticket = None
                return dict(ok=True)
            if self.job.snapshot()['state'] != 'ready':
                raise APIError(409,'Setup has already started.')
            if path == '/api/scan':
                try:
                    network.nm('radio','wifi','on')
                    network.nm('--wait','15','device','wifi','list','--rescan','yes',timeout=20)
                except (RuntimeError, subprocess.TimeoutExpired):
                    pass  # Ethernet-only devices have no Wi-Fi scanner.
                return network.network()
            if path == '/api/connect':
                return self.connect(data)
            if path == '/api/check-network':
                backend.check_network()
                return dict(ok=True)
            if path == '/api/review':
                selected = next((d for d in disks.inventory() if d['path']==data.get('path')
                                 and d['sequence']==data.get('sequence')),None)
                if selected is None or not backend.zone_exists(data.get('zone')):
                    raise APIError(400,'Re-select the region and drive.')
                key = secrets.token_urlsafe(32)
                self.ticket = (key, selected, data['zone'])
                return dict(ticket=key, drive=selected)
            if path == '/api/install':
                if (self.ticket is None or data.get('ticket') != self.ticket[0]
                        or data.get('erase') is not True):
                    raise APIError(409,'Review the drive and explicitly confirm erasure.')
                _, selected, zone = self.ticket
                self.ticket = None
                disks.verify(selected)
                self.job.start(selected,zone)
                return self.job.snapshot()
            raise APIError(404,'Unknown API request.')

    def connect(self,data):
        state = network.network()
        match = next((ap for ap in state['networks'] if ap['bssid']==data.get('bssid')),None)
        interface = next((d['device'] for d in state['devices'] if d['type']=='wifi'),None)
        password = data.get('password','')
        if not match or not interface or not isinstance(password,str) or len(password)>128:
            raise APIError(400,'Select a Wi-Fi network.')
        try:
            import wifi
            wifi.connect(match['ssid'],password,match['security'],interface,match['bssid'])
        except Exception:
            # NetworkManager and D-Bus errors may include credentials.
            raise APIError(400,'Could not connect. Check the Wi-Fi password and signal.') from None
        return network.network()


class Handler(BaseHTTPRequestHandler):
    setup = Setup()

    def reply(self,status,body,mime='application/json'):
        self.send_response(status)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',
            "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
            "connect-src 'self'; frame-ancestors 'none'; form-action 'none'; object-src 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)

    def json_reply(self,status,value):
        self.reply(status,json.dumps(value,ensure_ascii=False).encode(), 'application/json; charset=utf-8')

    def handle_request(self):
        try:
            self.setup.authorize(self.command,self.headers)
            path = urlsplit(self.path).path
            if self.command == 'GET' and path=='/':
                page = (HERE/'static/index.html').read_text().replace('{{ token }}',self.setup.token)
                return self.reply(200,page.encode(),'text/html; charset=utf-8')
            if self.command == 'GET' and path.startswith('/static/'):
                root = (HERE/'static').resolve()
                file = (root/path.removeprefix('/static/')).resolve()
                if not file.is_relative_to(root) or not file.is_file():
                    raise APIError(404,'File not found.')
                return self.reply(200,file.read_bytes(),mimetypes.guess_type(file)[0] or 'application/octet-stream')
            data = None
            if self.command == 'POST':
                length = int(self.headers.get('Content-Length','0'))
                if length < 1 or length > 16384 or self.headers.get_content_type()!='application/json':
                    raise APIError(400,'Invalid request body.')
                data = json.loads(self.rfile.read(length))
            result = self.setup.dispatch(self.command,path,self.headers,data)
            self.json_reply(200,result)
        except APIError as exc:
            self.json_reply(exc.status,dict(error=str(exc)))
        except (ValueError,TypeError):
            self.json_reply(400,dict(error='Invalid request.'))
        except (RuntimeError,OSError,subprocess.SubprocessError):
            self.json_reply(503,dict(error='The operation could not be completed. Check the connection or try again.'))

    do_GET = handle_request
    do_POST = handle_request

    def log_message(self,*args):
        pass  # Never emit secrets or request-derived text to the journal.


if __name__ == '__main__':
    backend.require_live()
    ThreadingHTTPServer(('127.0.0.1',8080),Handler).serve_forever()
