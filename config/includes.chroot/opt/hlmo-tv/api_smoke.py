# SPDX-License-Identifier: GPL-3.0-or-later
"""Build-time Flask integration checks. No system-changing calls."""
from app import app, TOKEN
from unittest.mock import patch

def check():
    client=app.test_client()
    origin='http://127.0.0.1:8080'
    headers={'X-HLMO-Token':TOKEN,'Origin':origin}
    with patch('app.config_store.read',return_value={'theme':'sakura'}):
        page=client.get('/',base_url=origin)
        assert page.status_code==200 and page.cache_control.no_store
        assert b'data-theme="sakura"' in page.data.split(b'<head>')[0]
    assert client.get('/api/apps',base_url='http://foreign.example').status_code==403
    assert client.post('/api/launch',base_url=origin,json={'app':'YouTube'}).status_code==403
    assert client.post('/api/launch',base_url=origin,headers={**headers,'Origin':'https://media.example'},json={'app':'YouTube'}).status_code==403
    assert client.post('/api/launch',base_url=origin,headers=headers,json=['invalid']).status_code==400
    assert client.post('/api/settings/storage/reset',base_url=origin,headers=headers,json={'confirmed':False}).status_code==400
    path='/api/settings/display/idle'
    for key,value in [('minutes',False),('minutes',1),('blank',1),('protection','unknown'),('ssh',True)]:
        assert client.post(path,base_url=origin,headers=headers,json=dict(key=key,value=value)).status_code==400
    with patch('settings.device.save') as save, patch('settings.status',return_value={}):
        assert client.post(path,base_url=origin,headers=headers,json=dict(key='protection',value='oled')).status_code==200
        save.assert_called_once_with(protection='oled')
    with patch.object(app.config['HLMO_COMMANDS'],'put') as queue:
        path='/api/settings/power/menu'
        assert client.post(path,base_url=origin,json={}).status_code==403
        assert client.post(path,base_url=origin,headers=headers,json={}).status_code==200
        queue.assert_called_once_with('Power')
    assert client.post('/api/settings/power/suspend',base_url=origin,headers=headers,json={'confirmed':True}).status_code==404
    path='/api/settings/display/idle'
    with patch('idle.idle.set_timer') as timer, patch('settings.status',return_value={}):
        assert client.post(path,base_url=origin,headers=headers,json={'key':'sleep_timer','value':30}).status_code==200
        timer.assert_called_once_with(30)
    for value in (True, -1, 17, '30'):
        assert client.post(path,base_url=origin,headers=headers,json={'key':'sleep_timer','value':value}).status_code==400
    # Consolidated pages preserve the existing specialized status/actions.
    with patch('settings.network',return_value={'wifi':False}), patch('settings.network_details',return_value={'interfaces':[],'ssh':{'enabled':False}}):
        result=client.get('/api/settings/network-page',base_url=origin,headers=headers)
        assert result.status_code==200 and result.json['network']['wifi'] is False
        assert result.json['advanced']['ssh']['enabled'] is False
    with patch('settings.system_page_status',return_value={'storage':{'mode':'Installed'}}), patch('settings.power_status',return_value={'minutes':30,'timer':{'minutes':0}}):
        result=client.get('/api/settings/system-page',base_url=origin,headers=headers)
        assert result.status_code==200 and result.json['system']['storage']['mode']=='Installed'
        assert result.json['power']['minutes']==30
        with patch('idle.idle.set_timer') as timer:
            result=client.post('/api/settings/power-settings/idle',base_url=origin,headers=headers,json={'key':'sleep_timer','value':30})
            assert result.status_code==200 and result.json['minutes']==30
            timer.assert_called_once_with(30)
    assert client.post('/api/settings/power-settings/idle',base_url=origin,headers=headers,json={'key':'minutes','value':False}).status_code==400
    with patch('settings.device.set_ssh',return_value={'enabled':True}) as ssh:
        result=client.post('/api/settings/ssh/toggle',base_url=origin,headers=headers,json={'on':True})
        assert result.status_code==200 and result.json['enabled'] is True
        ssh.assert_called_once_with(True)
    assert client.post('/api/launch',base_url=origin,headers=headers,json={'app':'YouTube'}).status_code==200

if __name__=='__main__':check()
