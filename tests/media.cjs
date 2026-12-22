// SPDX-License-Identifier: GPL-3.0-or-later
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const script = fs.readFileSync(__dirname + '/../config/includes.chroot/opt/hlmo-tv/static/media-policy.js', 'utf8');
const jf = 'https://media.example:8443';
function browser(origin, profiles, deny = () => false, options = {}) {
    class Video { canPlayType(type) { return type.includes('native-deny') || deny(type) ? '' : 'probably'; } }
    class Source { static isTypeSupported(type) { return !deny(type); } }
    class XHR { open(method,url) { this.url=url; } send(body) { this.body = body; } }
    const mediaCapabilities = {async decodingInfo() { return {supported:true, smooth:true, powerEfficient:true}; }};
    const page = {location:new URL(origin+(options.path || '/prefix/web/')), HTMLMediaElement:Video, MediaSource:Source,
        document:{createElement:()=>new Video()}, navigator:{mediaCapabilities,
            userAgent:'Mozilla/5.0 (SMART-TV; Linux; Tizen 6.0) SamsungBrowser/3.0 Chrome/76.0.3809.146 TV Safari/537.36'}, URL, Request, XMLHttpRequest:XHR,
        fetch:async (input, init)=>({...init,url:input instanceof Request?input.url:input})};
    Object.assign(page, options.geometry, options.platform);
    page.window = page;
    page.top = options.subframe ? {} : page;
    vm.runInNewContext(script, page)({jellyfin:jf, profiles, youtubeResolutionBoost:options.boost, hfr:options.hfr});
    return page;
}
const mime = codec => 'video/mp4; codecs="'+codec+', mp4a.40.2"';
(async()=>{
    const tested = ['h264-baseline','h264-high','hevc-main'];
    const page = browser(jf, tested);
    const video = new page.HTMLMediaElement();
    assert(!page.navigator.userAgent.includes('Tizen'));
    assert(page.navigator.userAgent.includes('SMART-TV'));
    assert.equal(video.canPlayType('application/vnd.apple.mpegurl'), '');
    assert.equal(video.canPlayType(mime('avc1.640028')), 'probably');
    assert.equal(video.canPlayType(mime('avc1.6e0028')), 'probably');
    assert.equal(video.canPlayType(mime('hvc1.1.4.L123')), 'probably');
    assert.equal(video.canPlayType(mime('hev1.2.4.L123')), 'probably');
    assert.equal(video.canPlayType('audio/ogg; codecs="vorbis"'), 'probably');
    assert.equal(video.canPlayType('video/native-deny; codecs="avc1.640028"'), '');
    assert.equal(page.MediaSource.isTypeSupported(mime('av01.0.08M.10')), true);
    assert.equal((await page.navigator.mediaCapabilities.decodingInfo({video:{contentType:mime('vp09.02.10.10')}})).supported, true);
    const body = JSON.stringify({ItemId:'17', DeviceProfile:{
        DirectPlayProfiles:[{Type:'Video',VideoCodec:'hevc,av1'},{Type:'Video',Container:'mkv'},{Type:'Video', VideoCodec:'vp9'},
            {Type:'Audio',AudioCodec:'aac'}],
        TranscodingProfiles:[
            {Type:'Video', VideoCodec:'av1,hevc,h264', AudioCodec:'aac,ac3',Protocol:'hls',Container:'mp4',Context:'Streaming'},
            {Type:'Video', VideoCodec:'h264,hevc', AudioCodec:'aac,ac3',Protocol:'hls',Container:'ts',Context:'Streaming'},
            {Type:'Audio', AudioCodec:'mp3',Protocol:'http',Context:'Streaming'}
        ],
        CodecProfiles:[
            {Type:'Audio',Codec:'aac',Conditions:[]},
            {Type:'Video',Codec:'hevc',Conditions:[
                {Property:'VideoProfile',Condition:'EqualsAny',Value:'main|main 10'},
                {Property:'VideoLevel',Condition:'LessThanEqual',Value:'153'}
            ]}
        ]
    }});
    const url = jf+'/prefix/Items/abc/PlaybackInfo?UserId=x';
    function check(sent) {
        const request = JSON.parse(sent);
        const p = request.DeviceProfile;
        assert.equal(request.EnableDirectStream, false);
        assert.equal(request.AllowVideoStreamCopy, false);
        assert.equal(request.EnableDirectPlay, undefined);
        assert.deepEqual(p.DirectPlayProfiles.map(x=>x.VideoCodec), ['hevc','h264,hevc',undefined]);
        assert.equal(p.DirectPlayProfiles[2].AudioCodec, 'aac');
        assert.deepEqual(p.TranscodingProfiles.filter(x=>x.Type==='Video').map(x=>[x.VideoCodec,x.AudioCodec,x.Container]),
            [['h264','aac','mp4'],['h264','aac','ts']]);
        assert.equal(p.TranscodingProfiles[2].AudioCodec, 'mp3');
        assert.equal(p.CodecProfiles.find(x=>x.Codec==='hevc').Conditions[0].Value, 'main');
        assert.deepEqual(p.CodecProfiles.filter(x=>x.Codec==='hevc').flatMap(x=>x.Conditions).filter(x=>x.Property==='VideoProfile').map(x=>x.Value),['main']);
        assert(p.CodecProfiles.some(x=>x.Codec==='hevc' && x.Conditions.some(c=>c.Property==='VideoLevel')));
    }
    check((await page.fetch(new Request(url,{method:'POST',body}))).body);
    const xhr = new page.XMLHttpRequest();
    xhr.open('POST','../LiveStreams/Open'); xhr.send(body); check(xhr.body);
    xhr.open('POST',url+'&EnableDirectStream=true'); xhr.send(body); check(xhr.body);
    assert.equal(new URL(xhr.url).searchParams.get('EnableDirectStream'),'false');
    const requestWithQuery = new Request(url+'&allowVideoStreamCopy=true',{method:'POST',body});
    const rewritten = await page.fetch(requestWithQuery);
    assert.equal(new URL(rewritten.url).searchParams.get('allowVideoStreamCopy'),'false');
    check(rewritten.body);
    xhr.open('POST','/unrelated'); xhr.send(body); assert.equal(xhr.body, body);
    assert.equal((await page.fetch('https://elsewhere.test/Items/1/PlaybackInfo',{method:'POST',body})).body,body);
    const hevc = browser(jf,['hevc-main10']);
    const hevcBody = JSON.parse((await hevc.fetch(url,{method:'POST',body})).body);
    assert.equal(hevcBody.DeviceProfile.TranscodingProfiles[0].VideoCodec,'hevc');
    const hevcRule = hevcBody.DeviceProfile.CodecProfiles.find(x=>x.Codec==='hevc');
    assert.equal(hevcRule.Conditions[0].Value,'main 10');
    assert.equal(hevcRule.Conditions[1].Condition,'Equals');
    assert.equal(hevcRule.Conditions[1].Value,'10');
    const fallback = browser(jf,[]);
    assert.equal((await fallback.fetch(url,{method:'POST',body})).body,body);
    const native = browser(jf,tested,type=>type.includes('hvc1') || type.includes('hev1'));
    const nativeBody = JSON.parse((await native.fetch(url,{method:'POST',body})).body);
    assert.deepEqual(nativeBody.DeviceProfile.DirectPlayProfiles.filter(x=>x.Type==='Video').map(x=>x.VideoCodec),['h264']);
    assert(!nativeBody.DeviceProfile.DirectPlayProfiles.some(x=>x.VideoCodec?.includes('hevc')));
    const mse = browser(jf,tested,type=>type.startsWith('application/'));
    const mseBody = JSON.parse((await mse.fetch(url,{method:'POST',body})).body);
    assert.deepEqual(mseBody.DeviceProfile.TranscodingProfiles.filter(x=>x.Type==='Video').map(x=>x.VideoCodec),['h264','h264']);
    const tsOnly = JSON.parse(body);
    tsOnly.DeviceProfile.TranscodingProfiles = tsOnly.DeviceProfile.TranscodingProfiles.filter(x=>x.Container==='ts');
    const corrected = JSON.parse((await page.fetch(url,{method:'POST',body:JSON.stringify(tsOnly)})).body);
    assert.deepEqual(corrected.DeviceProfile.TranscodingProfiles.map(x=>[x.VideoCodec,x.Container]),[['h264','mp4'],['h264','ts']]);
    const noMse = browser(jf,tested,type=>type.includes('mp4a.40.2'));
    assert(noMse.navigator.userAgent.includes('Tizen'));
    assert.equal(new noMse.HTMLMediaElement().canPlayType('application/vnd.apple.mpegurl'),'probably');
    const yt = browser('https://www.youtube.com',['vp9-2','av1-8']);
    assert(yt.navigator.userAgent.includes('Tizen'));
    assert.equal(yt.MediaSource.isTypeSupported(mime('vp09.02.40.10')), true);
    for(const codec of ['vp09.02.40.12','av01.0.08M.10','av01.1.08M.08','dvhe.05.01'])
        assert.equal(yt.MediaSource.isTypeSupported(mime(codec)),false);
    assert.equal(yt.MediaSource.isTypeSupported(mime('av01.0.08M.08')),true);
    assert.equal(browser(jf,[]).MediaSource.isTypeSupported(mime('av01.0.08M.10')),true);
    assert.equal(browser('https://other.example',tested).MediaSource.isTypeSupported(mime('av01.0.08M.10')),true);
    // Screen geometry, rendering scale and native decoder checks stay intact.
    const leanback = 'https://www.youtube.com';
    const geometry = {innerWidth:1366, innerHeight:768, devicePixelRatio:1, screen:{width:1366, height:768}};
    const tvOptions = {path:'/tv', geometry};
    const tv = (profiles = ['h264-high'], options = {}, deny = () => false) =>
        browser(leanback, profiles, deny, {...tvOptions, ...options});
    const hint = page => page.h5vcc?.system?.getVideoContainerSizeOverride?.();
    const hdReady = tv();
    assert.equal(hint(hdReady), '1920x1080');
    assert.equal(hdReady.innerWidth, 1366);
    assert.equal(hdReady.innerHeight, 768);
    assert.equal(hdReady.screen.width, 1366);
    assert.equal(hdReady.screen.height, 768);
    assert.equal(hdReady.devicePixelRatio, 1);
    assert.equal(hdReady.MediaSource.isTypeSupported(mime('av01.0.08M.08')), false);
    assert.equal(hdReady.MediaSource.isTypeSupported(mime('avc1.640028')), true);
    assert.equal(hint(tv(['vp9-0'])), '1920x1080');
    assert.equal(hint(tv(['av1-8'])), '1920x1080');
    for (const [w,h,expected] of [
        [1280,720,undefined], [1360,768,'1920x1080'], [1600,900,'1920x1080'],
        [1920,1080,undefined], [2048,1152,'2560x1440'], [2560,1440,undefined],
        [3200,1800,'3840x2160'], [3840,2160,undefined], [7680,4320,undefined],
        [2560,1080,undefined], [1920,1200,undefined], [0,0,undefined]
    ]) {
        assert.equal(hint(tv(['vp9-0'], {geometry:{innerWidth:w, innerHeight:h, devicePixelRatio:1}})), expected);
    }
    assert.equal(hint(tv(['h264-high'], {geometry:{innerWidth:683, innerHeight:384, devicePixelRatio:2}})), '1920x1080');
    assert.equal(hint(tv(['h264-high'], {geometry:{innerWidth:0, innerHeight:0, screen:geometry.screen}})), '1920x1080');
    assert.equal(hint(tv([])), undefined);
    assert.equal(hint(tv(['mpeg2-main'])), undefined);
    assert.equal(hint(tv(['h264-high'], {}, () => true)), undefined);
    assert.equal(hint(tv(['h264-high'], {boost:false})), undefined);
    assert.equal(hint(tv(['h264-high'], {path:'/watch'})), undefined);
    assert.equal(hint(tv(['h264-high'], {subframe:true})), undefined);
    assert.equal(hint(browser(jf, ['h264-high'], undefined, tvOptions)), undefined);
    assert.equal(hint(browser('https://www.youtube.com.example', ['h264-high'], undefined, tvOptions)), undefined);
    const platform = {h5vcc:{system:{getVideoContainerSizeOverride:()=> 'native', other:123}}};
    const nativeHint = tv(['h264-high'], {platform});
    assert.equal(hint(nativeHint), 'native');
    assert.equal(nativeHint.h5vcc.system.other, 123);
    const locked = tv(['h264-high'], {platform:{h5vcc:Object.freeze({system:Object.freeze({})})}});
    assert.equal(hint(locked), undefined);
    assert.equal(locked.MediaSource.isTypeSupported(mime('avc1.640028')), true);
    // The hint reads live geometry rather than caching the initial viewport.
    hdReady.innerWidth = 1920;
    hdReady.innerHeight = 1080;
    assert.equal(hint(hdReady), '');
    // Cobalt's extended MIME attributes are adapted only for a measured AVC
    // profile and never override a native rejection of the base codec.
    const cap = {width:1920,height:1080,framerate:60,bitrate:8000000};
    const hfr = {'h264-high':cap};
    const extended = mime('avc1.64002a')+'; width=1920; height=1080; framerate="60"; bitrate=8000000; eotf=bt709';
    const extra = type => /;\s*(width|height|framerate|bitrate)\s*=/i.test(type);
    const hfrReady = tv(['h264-high'], {hfr}, extra);
    assert.equal(hfrReady.MediaSource.isTypeSupported(extended), true);
    assert.equal(new hfrReady.HTMLMediaElement().canPlayType(extended), 'probably');
    assert.equal(hfrReady.MediaSource.isTypeSupported(mime('avc1.64002a')), true);
    for (const query of [
        extended.replace('"60"', '120'), extended.replace('"60"', '9999'),
        extended.replace('width=1920','width=3840'),
        extended.replace('height=1080','height=2160'),
        extended.replace('bitrate=8000000','bitrate=8000001'),
        extended.replace('eotf=bt709','eotf=smpte2084'),
        extended+'; framerate=30', extended.replace('"60"','NaN')
    ]) assert.equal(hfrReady.MediaSource.isTypeSupported(query), false, query);
    assert.equal(tv(['h264-high'], {hfr}, () => true).MediaSource.isTypeSupported(extended), false);
    assert.equal(tv(['h264-high'], {}, extra).MediaSource.isTypeSupported(extended), false);
    assert.equal(tv(['h264-main'], {hfr}, extra).MediaSource.isTypeSupported(extended), false);
    assert.equal(tv(['h264-main','h264-high'], {hfr}, extra).MediaSource.isTypeSupported(
        extended.replace('64002a','4d402a')), false);
    assert.equal(tv(['h264-high'], {hfr,path:'/watch'}, extra).MediaSource.isTypeSupported(extended), false);
    assert.equal(tv(['vp9-0','h264-high'], {hfr}, extra).MediaSource.isTypeSupported(
        extended.replace('avc1.64002a','vp09.00.40.08')), false);
    assert.equal(tv(['h264-high'], {hfr}, extra).MediaSource.isTypeSupported(
        extended.replace('width=1920','width=3840').replace('"60"','30')), false);
    console.log('Media negotiation passed for Jellyfin, YouTube and software fallback.');
})().catch(err=>{console.error(err);process.exitCode=1;});
