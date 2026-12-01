# SPDX-License-Identifier: GPL-3.0-or-later
"""Build-time Flask integration checks. No system-changing calls."""
from app import app, TOKEN

def check():
    client=app.test_client()
    origin='http://127.0.0.1:8080'
    headers={'X-HLMO-Token':TOKEN,'Origin':origin}
    assert client.get('/',base_url=origin).status_code==200
    assert client.get('/api/apps',base_url='http://foreign.example').status_code==403
    assert client.post('/api/launch',base_url=origin,json={'app':'YouTube'}).status_code==403
    assert client.post('/api/launch',base_url=origin,headers={**headers,'Origin':'https://media.example'},json={'app':'YouTube'}).status_code==403
    assert client.post('/api/launch',base_url=origin,headers=headers,json=['invalid']).status_code==400
    assert client.post('/api/settings/storage/reset',base_url=origin,headers=headers,json={'confirmed':False}).status_code==400
    assert client.post('/api/launch',base_url=origin,headers=headers,json={'app':'YouTube'}).status_code==200

if __name__=='__main__':check()
