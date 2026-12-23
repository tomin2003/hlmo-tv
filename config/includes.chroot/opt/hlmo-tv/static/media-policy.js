// SPDX-License-Identifier: GPL-3.0-or-later
(function installMediaPolicy(policy) {
    const profiles = new Set(policy.profiles);
    const jellyfin = policy.jellyfin && location.origin === new URL(policy.jellyfin).origin;
    const youtube = /(^|\.)youtube\.com$/.test(location.hostname);
    const leanback = location.origin === 'https://www.youtube.com' && /^\/tv(?:\/|$)/.test(location.pathname);
    if (!profiles.size || (!jellyfin && !youtube)) return;

    const groups = {
        h264: ['h264-baseline', 'h264-main', 'h264-high'],
        hevc: ['hevc-main', 'hevc-main10'],
        vp8: ['vp8'], vp9: ['vp9-0', 'vp9-2'],
        av1: ['av1-8', 'av1-10'], mpeg2video: ['mpeg2-main']
    };
    const supports = codec => groups[codec]?.some(p => profiles.has(p));
    function supportsToken(token) {
        const [codec, profile, , depth] = token.trim().toLowerCase().split('.');
        switch (codec) {
        case 'avc1': case 'avc3': {
            if (!profile) return supports('h264');
            const name = {42:'baseline', '4d':'main', '64':'high'}[profile.slice(0, 2)];
            return profiles.has('h264-' + name);
        }
        case 'hev1': case 'hvc1':
            if (!profile) return supports('hevc');
            return profiles.has(({1:'hevc-main', 2:'hevc-main10'})[profile]);
        case 'vp09': case 'vp9':
            if (profile === undefined) return profiles.has('vp9-0');
            return (Number(profile) === 0 && (!depth || Number(depth) === 8) && profiles.has('vp9-0')) ||
                (Number(profile) === 2 && (!depth || Number(depth) === 10) && profiles.has('vp9-2'));
        case 'av01':
            return (!profile || Number(profile) === 0) && profiles.has('av1-' + Number(depth || 8));
        case 'vp8': case 'vp08': return profiles.has('vp8');
        case 'mp2v': return profiles.has('mpeg2-main');
        case 'mp4a': case 'opus': case 'vorbis': case 'flac': case 'ac-3': case 'ec-3':
        case 'alac': case 'mp3': case 'aac': return true;
        default: return false;
        }
    }
    function blocked(type) {
        if (typeof type !== 'string' || !/^\s*video\//i.test(type)) return false;
        const match = /;\s*codecs\s*=\s*(?:"([^"]+)"|'([^']+)'|([^;\s]+))/i.exec(type);
        return match && !(match[1] || match[2] || match[3]).split(',').every(supportsToken);
    }
    function filter(target, key, reject, normalize) {
        const original = target?.[key];
        if (typeof original !== 'function') return;
        target[key] = function(type, ...rest) {
            if (blocked(type)) return reject;
            const query = normalize ? normalize(type) : type;
            return query === null && typeof type === 'string' ? reject : original.call(this, query, ...rest);
        };
    }
    // Cobalt's MSE MIME queries can include width, height, framerate and
    // bitrate. Standard WebKit may ignore or reject those extra attributes.
    // Emulate only the measured AVC capability, then ask the real browser
    // whether it accepts the remaining MIME type and codecs.
    function normalizeAvcHfr(type) {
        if (!leanback || typeof type !== 'string' || !/^\s*video\/mp4\s*(?:;|$)/i.test(type))
            return type;
        const codec = /;\s*codecs\s*=\s*(?:"([^"]+)"|'([^']+)'|([^;\s]+))/i.exec(type);
        const avc = (codec?.[1] || codec?.[2] || codec?.[3] || '').split(',')
            .map(token => /^avc[13]\.([0-9a-f]{2})[0-9a-f]{4}$/i.exec(token.trim()))
            .find(Boolean);
        const profile = 'h264-' + ({'4d':'main', '64':'high'})[avc?.[1]?.toLowerCase()];
        const cap = policy.hfr?.[profile];
        if (!profiles.has(profile) || !cap ||
            !['width','height','framerate','bitrate'].every(key => Number.isFinite(cap[key]) && cap[key] > 0))
            return type;
        const kept = [], parts = [];
        let quote = '', start = 0;
        for (let i=0; i<type.length; i++) {
            const char = type[i];
            if (quote) {
                if (char === '\\') i++;
                else if (char === quote) quote = '';
            } else if (char === '"' || char === "'") quote = char;
            else if (char === ';') { parts.push(type.slice(start,i)); start = i+1; }
        }
        if (quote) return type;
        parts.push(type.slice(start));
        const values = {};
        let nonSdr = false;
        for (const part of parts) {
            const param = /^\s*([\w-]+)\s*=\s*(.*?)\s*$/.exec(part);
            const key = param?.[1]?.toLowerCase();
            const value = param?.[2]?.replace(/^(["'])(.*)\1$/, '$2');
            if (key === 'eotf') {
                if (value?.toLowerCase() === 'bt709') continue;
                nonSdr = true;
            }
            if (!['width','height','framerate','bitrate'].includes(key)) {
                kept.push(part);
                continue;
            }
            const number = Number(value);
            if (Object.hasOwn(values,key) || !/^\d+(?:\.\d+)?$/.test(value) ||
                !Number.isFinite(number) || number <= 0 ||
                (key !== 'framerate' && !Number.isInteger(number))) return null;
            values[key] = number;
        }
        if (!Object.keys(values).length) return type;
        // Reject obviously impossible capability-test values and never
        // report an unmeasured HFR mode. For normal-rate requests beyond the
        // HFR sample, retain WebKit's existing negotiation unchanged.
        if (values.framerate > cap.framerate || values.width > 8192 ||
            values.height > 8192 || values.bitrate > 200000000) return null;
        const outside = Object.keys(values).some(key => values[key] > cap[key]);
        if (outside || nonSdr) return values.framerate > 30 ? null : type;
        return kept.join(';');
    }
    // Cobalt's TV platform API lets the player use a different maximum video
    // container size without lying about the UI viewport or hardware output.
    // Round the physical 16:9 video area up to the next standard stream tier.
    function videoContainerOverride() {
        const valid = value => Number.isFinite(value) && value > 0;
        const dpr = valid(window.devicePixelRatio) ? window.devicePixelRatio : 1;
        let width = window.innerWidth, height = window.innerHeight;
        if (!valid(width) || !valid(height)) {
            width = window.screen?.width;
            height = window.screen?.height;
        }
        if (!valid(width) || !valid(height)) return '';
        const videoHeight = Math.round(Math.min(height, width * 9 / 16) * dpr);
        const tiers = [[256,144], [426,240], [640,360], [854,480], [1280,720],
            [1920,1080], [2560,1440], [3840,2160]];
        const next = tiers.find(([, h]) => h >= videoHeight);
        // Do not change exact tiers or reduce the normal limit on >4K displays.
        return videoHeight > 0 && next && next[1] > videoHeight ? next.join('x') : '';
    }
    function installYouTubeResolutionHint(sources) {
        if (policy.youtubeResolutionBoost === false || window.top !== window || !leanback)
            return;
        try {
            if (!videoContainerOverride()) return;
            // Require at least one hardware-probed YouTube codec also exposed
            // through WPE's real MSE support. This does not certify resolution
            // or frame rate; never force a stream or change codec negotiation.
            const types = [
                'video/mp4; codecs="avc1.420028"',
                'video/mp4; codecs="avc1.4d4028"',
                'video/mp4; codecs="avc1.640028"',
                'video/webm; codecs="vp09.00.40.08"',
                'video/webm; codecs="vp09.02.40.10"',
                'video/mp4; codecs="av01.0.08M.08"',
                'video/mp4; codecs="av01.0.08M.10"'
            ];
            if (!types.some(type => [...sources].some(source => source?.isTypeSupported?.(type))))
                return;
            // Add only this capability, preserving any native implementation
            // or other platform APIs. If injection is unavailable, fail open.
            window.h5vcc ??= {};
            window.h5vcc.system ??= {};
            if (!('getVideoContainerSizeOverride' in window.h5vcc.system))
                window.h5vcc.system.getVideoContainerSizeOverride = videoContainerOverride;
        } catch {
            // The optional quality hint must never prevent playback.
        }
    }
    if (youtube) {
        filter(HTMLMediaElement.prototype, 'canPlayType', '', normalizeAvcHfr);
        const sources = new Set([window.MediaSource, window.ManagedMediaSource, window.WebKitMediaSource]);
        for (const source of sources) {
            filter(source, 'isTypeSupported', false, normalizeAvcHfr);
        }
        const media = navigator.mediaCapabilities;
        if (media?.decodingInfo) {
            const original = media.decodingInfo;
            media.decodingInfo = async function(config) {
                const result = await original.call(this, config);
                return blocked(config?.video?.contentType)
                    ? {...result, supported:false, smooth:false, powerEfficient:false} : result;
            };
        }
        installYouTubeResolutionHint(sources);
    }

    if (!jellyfin) return;
    // Jellyfin Web also enables codecs from its Tizen user-agent table.
    // Constrain the actual device profile sent for playback and live streams.
    // A standalone GStreamer decoder can work even when WPE cannot expose
    // that codec through the HTML media stack.
    const nativeTypes = {
        'h264-baseline': ['video/mp4; codecs="avc1.42E01E"'],
        'h264-main': ['video/mp4; codecs="avc1.4D401F"'],
        'h264-high': ['video/mp4; codecs="avc1.640028"'],
        'hevc-main': ['video/mp4; codecs="hvc1.1.6.L120.B0"', 'video/mp4; codecs="hev1.1.6.L120.B0"'],
        'hevc-main10': ['video/mp4; codecs="hvc1.2.4.L123.B0"', 'video/mp4; codecs="hev1.2.4.L123.B0"'],
        'vp8': ['video/webm; codecs="vp8"'],
        'vp9-0': ['video/webm; codecs="vp09.00.10.08"', 'video/webm; codecs="vp9"'],
        'vp9-2': ['video/webm; codecs="vp09.02.10.10"'],
        'av1-8': ['video/mp4; codecs="av01.0.08M.08"', 'video/webm; codecs="av01.0.08M.08"'],
        'av1-10': ['video/mp4; codecs="av01.0.08M.10"', 'video/webm; codecs="av01.0.08M.10"'],
        'mpeg2-main': ['video/mpeg']
    };
    const video = document.createElement('video');
    const nativePlayback = type => !!video.canPlayType(type).replace(/^no$/, '');
    for (const profile of profiles) {
        if (!nativeTypes[profile]?.some(type => nativePlayback(type) ||
            window.MediaSource?.isTypeSupported?.(type))) profiles.delete(profile);
    }
    if (!profiles.size) return;
    // The global TV user agent identifies as Tizen, which makes Jellyfin
    // bypass HLS.js even on WPE. Use its browser MSE path when H.264/AAC
    // is supported, retaining the SMART-TV layout identification.
    let mseHls = groups.h264.some(profile => profiles.has(profile) &&
        nativeTypes[profile].some(type => window.MediaSource?.isTypeSupported?.(
            type.replace(/"$/, ', mp4a.40.2"'))));
    if (mseHls) {
        const ua = navigator.userAgent;
        if (typeof ua === 'string' && /Tizen/i.test(ua)) {
            try {
                Object.defineProperty(navigator, 'userAgent', {
                    value: ua.replace(/;\s*Tizen\s+[^;)]+/i, '').replace(/\s*SamsungBrowser\/[^\s]+/i, ''),
                    configurable: true
                });
            } catch {
                mseHls = false;
            }
        }
        if (mseHls) {
            const original = HTMLMediaElement.prototype.canPlayType;
            HTMLMediaElement.prototype.canPlayType = function(type) {
                if (/^application\/(?:x-mpegurl|vnd\.apple\.mpegurl)(?:\s*;|$)/i.test(type)) return '';
                return original.call(this, type);
            };
        }
    }
    function restrict(entries) {
        return entries.flatMap(entry => {
            if (entry.Type !== 'Video') return [entry];
            const codecs = (entry.VideoCodec ? entry.VideoCodec.split(',') : Object.keys(groups))
                .map(c => c.trim().toLowerCase()).filter(supports);
            return codecs.length ? [{...entry, VideoCodec:codecs.join(',')}] : [];
        });
    }
    // Keep the browser's real MIME/MSE checks available to Jellyfin's HLS
    // player. Enforce hardware capability at the server negotiation boundary.
    // Prefer H.264 + AAC for a transcode, especially on older Intel GPUs.
    const targets = ['h264', 'hevc', 'av1', 'vp9', 'vp8', 'mpeg2video'];
    function transcodingProfiles(entries) {
        const restricted = restrict(entries);
        const streaming = restricted.filter(entry => entry.Type === 'Video' &&
            entry.Context !== 'Static');
        if (mseHls && !streaming.some(entry => entry.Protocol === 'hls' &&
                entry.VideoCodec.split(',').includes('h264'))) {
            streaming.push({Type:'Video', Context:'Streaming', Protocol:'hls',
                Container:'mp4', VideoCodec:'h264', AudioCodec:'aac',
                MaxAudioChannels:'2', MinSegments:'1', BreakOnNonKeyFrames:true});
        }
        const target = targets.find(codec => streaming.some(entry =>
            entry.VideoCodec.split(',').includes(codec)));
        if (!target) return restricted;
        let preferred = streaming.filter(entry => entry.VideoCodec.split(',').includes(target))
            .map(entry => ({
                ...entry, VideoCodec:target,
                AudioCodec:entry.AudioCodec?.split(',').includes('aac') ? 'aac' : entry.AudioCodec
            }));
        // Prefer fragmented MP4 on MSE, keeping TS as an alternate
        // transport for servers requiring MPEG-TS.
        if (target === 'h264' && mseHls) {
            const ts = preferred.find(entry => entry.Protocol === 'hls' && entry.Container === 'ts');
            if (ts && !preferred.some(entry => entry.Protocol === 'hls' && entry.Container === 'mp4')) {
                preferred.unshift({...ts, Container:'mp4', AudioCodec:'aac'});
            }
            preferred.sort((a,b) => Number(b.Protocol === 'hls' && b.Container === 'mp4') -
                Number(a.Protocol === 'hls' && a.Container === 'mp4'));
        }
        return preferred.concat(restricted.filter(entry => entry.Type !== 'Video' || entry.Context === 'Static'));
    }
    const names = {
        h264: {'h264-baseline':'baseline|constrained baseline', 'h264-main':'main', 'h264-high':'high'},
        hevc: {'hevc-main':'main', 'hevc-main10':'main 10'},
        vp9: {'vp9-0':'profile 0', 'vp9-2':'profile 2'},
        av1: {'av1-8':'main', 'av1-10':'main'}, mpeg2video: {'mpeg2-main':'main'}
    };
    function limitProfile(profile) {
        const rules = [];
        for (const [codec, mapping] of Object.entries(names)) {
            const tested = Object.keys(mapping).filter(p => profiles.has(p));
            if (!tested.length) continue;
            const values = [...new Set(tested.map(p => mapping[p]))].join('|');
            const tenBit = tested.some(p => ['hevc-main10','vp9-2','av1-10'].includes(p));
            const eightBit = tested.some(p => !['hevc-main10','vp9-2','av1-10'].includes(p));
            const conditions = [
                {Property:'VideoProfile', Condition:'EqualsAny', Value:values, IsRequired:true},
                // H.264/HEVC/VP9 profiles already distinguish bit depths.
                // AV1 Main does not; a missing bit depth is ambiguous there.
                {Property:'VideoBitDepth', Condition:eightBit?'LessThanEqual':'Equals', Value:tenBit?'10':'8',
                    IsRequired:codec === 'av1' && !(tenBit && eightBit)}
            ];
            rules.push({Type:'Video', Codec:codec, Conditions:conditions});
        }
        // Replace the synthetic TV profile's global profile/depth assumptions
        // while keeping its level, range, bitrate and container limits.
        const existing = (profile.CodecProfiles || []).map(rule =>
            rule.Type === 'Video' && !rule.Container && !rule.SubContainer &&
            !(rule.ApplyConditions || []).length && rules.some(r => r.Codec === rule.Codec)
                ? {...rule, Conditions:(rule.Conditions || []).filter(c =>
                    !['VideoProfile','VideoBitDepth'].includes(c.Property))}
                : rule);
        return {...profile, DirectPlayProfiles:restrict(profile.DirectPlayProfiles),
            TranscodingProfiles:transcodingProfiles(profile.TranscodingProfiles),
            CodecProfiles:[...rules, ...existing]};
    }
    function isNegotiation(method, url) {
        if (String(method).toUpperCase() !== 'POST') return false;
        try {
            const target = new URL(url, location.href);
            return target.origin === location.origin &&
                /\/(?:Items\/[^/]+\/PlaybackInfo|LiveStreams\/Open)\/?$/i.test(target.pathname);
        } catch { return false; }
    }
    // Older Jellyfin clients can put these flags in the URL. The server
    // gives query parameters precedence over the request body.
    function negotiationUrl(url) {
        const target = new URL(url, location.href);
        let changed = false;
        for (const key of new Set(target.searchParams.keys())) {
            if (['allowvideostreamcopy','enabledirectstream'].includes(key.toLowerCase())) {
                target.searchParams.set(key, 'false');
                changed = true;
            }
        }
        return changed ? target.href : url;
    }
    function playbackBody(body) {
        if (typeof body !== 'string') return body;
        let value;
        try { value = JSON.parse(body); } catch { return body; }
        const profile = value?.DeviceProfile;
        if (!Array.isArray(profile?.DirectPlayProfiles) || !Array.isArray(profile.TranscodingProfiles))
            return body;
        value.DeviceProfile = limitProfile(profile);
        // A direct play can still be selected for a compatible file. If
        // Jellyfin needs to convert it, prevent the original video stream
        // from being copied into an otherwise compatible output container.
        if (value.DeviceProfile.TranscodingProfiles.some(entry => entry.Type === 'Video' && entry.Context !== 'Static')) {
            value.AllowVideoStreamCopy = false;
            value.EnableDirectStream = false;
        }
        return JSON.stringify(value);
    }
    if (window.fetch) {
        const fetch = window.fetch;
        window.fetch = async function(input, init) {
            const request = input instanceof Request;
            if (isNegotiation(init?.method || (request && input.method), request ? input.url : input)) {
                const body = init?.body ?? (request ? await input.clone().text() : undefined);
                const rewritten = playbackBody(body);
                init = {...init, body:rewritten};
                if (rewritten !== body) {
                    const originalUrl = request ? input.url : input;
                    const url = negotiationUrl(originalUrl);
                    if (url !== originalUrl) input = request ? new Request(url, input) : url;
                }
            }
            return fetch.call(this, input, init);
        };
    }
    if (window.XMLHttpRequest) {
        const requests = new WeakSet();
        const proto = XMLHttpRequest.prototype;
        const {open, send} = proto;
        proto.open = function(method, url, ...args) {
            if (isNegotiation(method, url)) {
                requests.add(this);
                url = negotiationUrl(url);
            } else requests.delete(this);
            return open.call(this, method, url, ...args);
        };
        proto.send = function(body) {
            return send.call(this, requests.has(this) ? playbackBody(body) : body);
        };
    }
})
