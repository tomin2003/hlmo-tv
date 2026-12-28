# SPDX-License-Identifier: GPL-3.0-or-later
import json,secrets
from pathlib import Path
from flask import Flask, request, abort
import config_store
from appearance import launcher_html
from dispatch import Transitions

BASE = Path(__file__).resolve().parent
APPS = json.loads((BASE / 'apps.json').read_text())
UA = 'Mozilla/5.0 (SMART-TV; Linux; Tizen 6.0) AppleWebKit/537.36 (KHTML, like Gecko) SamsungBrowser/3.0 Chrome/76.0.3809.146 TV Safari/537.36'
TOKEN = secrets.token_urlsafe(32)
commands = Transitions()
app = Flask(__name__)
from settings import settings
app.config["HLMO_TOKEN"] = TOKEN
app.config['HLMO_COMMANDS']=commands
app.register_blueprint(settings)
recovery={}
@app.before_request
def local_only():
    if request.headers.get('Origin') not in (None,'http://127.0.0.1:8080'): abort(403)
    if request.host!='127.0.0.1:8080': abort(403)
@app.after_request
def secure_response(response):
    response.headers['Content-Security-Policy']="frame-ancestors 'none'; object-src 'none'; base-uri 'none'"
    response.headers['X-Content-Type-Options']='nosniff'
    if request.path.startswith('/api/'):response.headers['Cache-Control']='no-store'
    return response

@app.get('/')
def home():
    template = (BASE / 'static/index.html').read_text()
    from first_boot import pending
    if pending():
        template=template.replace('data-theme="classic"', 'data-theme="classic" data-first-boot="pending"', 1)
    return launcher_html(template, config_store.read()), 200, {'Cache-Control':'no-store'}
@app.get('/api/apps')
def apps():
    return {'apps': list(APPS), 'token': TOKEN}
@app.post('/api/launch')
def launch():
    if request.headers.get('X-HLMO-Token') != TOKEN or request.host != '127.0.0.1:8080':
        abort(403)
    data=request.get_json(silent=True)
    if not isinstance(data,dict):abort(400)
    name=data.get('app')
    if not isinstance(name,str) or name not in APPS: abort(400)
    commands.put(name)
    return {'ok': True}

@app.get('/api/recovery')
def recovery_info():
    if request.headers.get('X-HLMO-Token')!=TOKEN: abort(403)
    return dict(recovery)

from display_preview import Preview
display_state=Preview(commands)
app.config['HLMO_DISPLAY']=display_state.control

if __name__=='__main__':
    from lifecycle import run
    import faulthandler
    import traceback
    faulthandler.enable()
    try:
        run(app,commands,recovery,display_state,APPS,UA)
    except Exception as exc:
        frames = traceback.extract_tb(exc.__traceback__)
        where = ' > '.join(f'{Path(f.filename).name}:{f.lineno} {f.name}' for f in frames[-5:])
        print(f'<3>Launcher exit: {type(exc).__name__} at {where}', flush=True)
        raise
