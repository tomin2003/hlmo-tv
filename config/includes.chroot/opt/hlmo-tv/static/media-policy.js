// SPDX-License-Identifier: GPL-3.0-or-later
(function installMediaPolicy(policy) {
    const profiles = new Set(policy.profiles);
    const jellyfin = policy.jellyfin && location.origin === new URL(policy.jellyfin).origin;
    const youtube = /(^|\.)youtube\.com$/.test(location.hostname);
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
    function filter(target, key, reject) {
        const original = target?.[key];
        if (typeof original !== 'function') return;
        target[key] = function(type, ...rest) {
            return blocked(type) ? reject : original.call(this, type, ...rest);
        };
    }
    filter(HTMLMediaElement.prototype, 'canPlayType', '');
    for (const source of new Set([window.MediaSource, window.ManagedMediaSource, window.WebKitMediaSource])) {
        filter(source, 'isTypeSupported', false);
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

    if (!jellyfin) return;
    // Jellyfin Web also enables codecs from its Tizen user-agent table.
    // Constrain the actual device profile sent for playback and live streams.
    function restrict(entries) {
        return entries.flatMap(entry => {
            if (entry.Type !== 'Video') return [entry];
            const codecs = (entry.VideoCodec ? entry.VideoCodec.split(',') : Object.keys(groups))
                .map(c => c.trim()).filter(supports);
            return codecs.length ? [{...entry, VideoCodec:codecs.join(',')}] : [];
        });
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
            const conditions = [
                {Property:'VideoProfile', Condition:'EqualsAny', Value:values, IsRequired:true},
                {Property:'VideoBitDepth', Condition:'LessThanEqual', Value:tenBit?'10':'8', IsRequired:false}
            ];
            rules.push({Type:'Video', Codec:codec, Conditions:conditions});
        }
        return {...profile, DirectPlayProfiles:restrict(profile.DirectPlayProfiles),
            TranscodingProfiles:restrict(profile.TranscodingProfiles), CodecProfiles:[...rules, ...(profile.CodecProfiles || [])]};
    }
    function isNegotiation(method, url) {
        if (String(method).toUpperCase() !== 'POST') return false;
        try {
            const target = new URL(url, location.href);
            return target.origin === location.origin &&
                /\/(?:Items\/[^/]+\/PlaybackInfo|LiveStreams\/Open)\/?$/i.test(target.pathname);
        } catch { return false; }
    }
    function playbackBody(body) {
        if (typeof body !== 'string') return body;
        let value;
        try { value = JSON.parse(body); } catch { return body; }
        const profile = value?.DeviceProfile;
        if (!Array.isArray(profile?.DirectPlayProfiles) || !Array.isArray(profile.TranscodingProfiles))
            return body;
        value.DeviceProfile = limitProfile(profile);
        return JSON.stringify(value);
    }
    if (window.fetch) {
        const fetch = window.fetch;
        window.fetch = async function(input, init) {
            const request = input instanceof Request;
            if (isNegotiation(init?.method || (request && input.method), request ? input.url : input)) {
                const body = init?.body ?? (request ? await input.clone().text() : undefined);
                init = {...init, body:playbackBody(body)};
            }
            return fetch.call(this, input, init);
        };
    }
    if (window.XMLHttpRequest) {
        const requests = new WeakSet();
        const proto = XMLHttpRequest.prototype;
        const {open, send} = proto;
        proto.open = function(method, url, ...args) {
            if (isNegotiation(method, url)) requests.add(this);
            else requests.delete(this);
            return open.call(this, method, url, ...args);
        };
        proto.send = function(body) {
            return send.call(this, requests.has(this) ? playbackBody(body) : body);
        };
    }
})
