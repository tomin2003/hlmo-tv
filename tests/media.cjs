// SPDX-License-Identifier: GPL-3.0-or-later
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const script = fs.readFileSync(__dirname + '/../config/includes.chroot/opt/hlmo-tv/static/media-policy.js', 'utf8');
const jf = 'https://media.example:8443';
function browser(origin, profiles) {
    class Video { canPlayType(type) { return type.includes('native-deny') ? '' : 'probably'; } }
    class Source { static isTypeSupported() { return true; } }
    class XHR { open() {} send(body) { this.body = body; } }
    const mediaCapabilities = {async decodingInfo() { return {supported:true, smooth:true, powerEfficient:true}; }};
    const page = {location:new URL(origin+'/prefix/web/'), HTMLMediaElement:Video, MediaSource:Source,
        navigator:{mediaCapabilities}, URL, Request, XMLHttpRequest:XHR, fetch:async (input, init)=>init};
    page.window = page;
    vm.runInNewContext(script, page)({jellyfin:jf, profiles});
    return page;
}
const mime = codec => 'video/mp4; codecs="'+codec+', mp4a.40.2"';
(async()=>{
    const tested = ['h264-baseline','h264-high','hevc-main'];
    const page = browser(jf, tested);
    const video = new page.HTMLMediaElement();
    assert.equal(video.canPlayType(mime('avc1.640028')), 'probably');
    assert.equal(video.canPlayType(mime('avc1.6e0028')), '');
    assert.equal(video.canPlayType(mime('hvc1.1.4.L123')), 'probably');
    assert.equal(video.canPlayType(mime('hev1.2.4.L123')), '');
    assert.equal(video.canPlayType('audio/ogg; codecs="vorbis"'), 'probably');
    assert.equal(video.canPlayType('video/native-deny; codecs="avc1.640028"'), '');
    assert.equal(page.MediaSource.isTypeSupported(mime('av01.0.08M.10')), false);
    assert.equal((await page.navigator.mediaCapabilities.decodingInfo({video:{contentType:mime('vp09.02.10.10')}})).supported, false);
    const body = JSON.stringify({ItemId:'17', DeviceProfile:{
        DirectPlayProfiles:[{Type:'Video',VideoCodec:'hevc,av1'},{Type:'Video',Container:'mkv'},{Type:'Video', VideoCodec:'vp9'},
            {Type:'Audio',AudioCodec:'aac'}],
        TranscodingProfiles:[{Type:'Video', VideoCodec:'h264,hevc,av1',Protocol:'hls'}],
        CodecProfiles:[{Type:'Audio',Codec:'aac',Conditions:[]}]
    }});
    const url = jf+'/prefix/Items/abc/PlaybackInfo?UserId=x';
    function check(sent) {
        const p = JSON.parse(sent).DeviceProfile;
        assert.deepEqual(p.DirectPlayProfiles.map(x=>x.VideoCodec), ['hevc','h264,hevc',undefined]);
        assert.equal(p.DirectPlayProfiles[2].AudioCodec, 'aac');
        assert.equal(p.TranscodingProfiles[0].VideoCodec,'h264,hevc');
        assert.equal(p.CodecProfiles.find(x=>x.Codec==='hevc').Conditions[0].Value, 'main');
    }
    check((await page.fetch(new Request(url,{method:'POST',body}))).body);
    const xhr = new page.XMLHttpRequest();
    xhr.open('POST','../LiveStreams/Open'); xhr.send(body); check(xhr.body);
    xhr.open('POST','/unrelated'); xhr.send(body); assert.equal(xhr.body, body);
    assert.equal((await page.fetch('https://elsewhere.test/Items/1/PlaybackInfo',{method:'POST',body})).body,body);
    const yt = browser('https://www.youtube.com',['vp9-2','av1-8']);
    assert.equal(yt.MediaSource.isTypeSupported(mime('vp09.02.40.10')), true);
    for(const codec of ['vp09.02.40.12','av01.0.08M.10','av01.1.08M.08','dvhe.05.01'])
        assert.equal(yt.MediaSource.isTypeSupported(mime(codec)),false);
    assert.equal(yt.MediaSource.isTypeSupported(mime('av01.0.08M.08')),true);
    assert.equal(browser(jf,[]).MediaSource.isTypeSupported(mime('av01.0.08M.10')),true);
    assert.equal(browser('https://other.example',tested).MediaSource.isTypeSupported(mime('av01.0.08M.10')),true);
    console.log('Media negotiation passed for Jellyfin, YouTube and software fallback.');
})().catch(err=>{console.error(err);process.exitCode=1;});
