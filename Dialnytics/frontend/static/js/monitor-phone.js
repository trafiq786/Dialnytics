/* Listen-only phone for pages without the dialer (super admin, resellers).
   Signs in with the viewer's own calling login and only ever answers the silent
   "live call listening" leg the server sends after Listen is pressed. Works on
   both Telnyx (SIP WebRTC) and Twilio (Voice SDK, conference coaching) lines.
   Exposes the same window.DNMonitor API as dialer.js. */
(function () {
    if (window.DNMonitor) return;
    let client = null, ready = null, call = null, expect = null, muted = true, kind = '';
    const audio = document.createElement('audio');
    audio.id = 'monitorAudio';
    audio.autoplay = true;
    audio.hidden = true;
    document.body.appendChild(audio);

    const digits = (v) => String(v || '').replace(/\D/g, '').slice(-9);
    const emit = (state) => document.dispatchEvent(new CustomEvent('dn-monitor', { detail: { state } }));
    function loadScript(src) {
        return new Promise((resolve, reject) => {
            const el = document.createElement('script');
            el.src = src; el.onload = resolve; el.onerror = () => reject(new Error('Could not load ' + src));
            document.head.appendChild(el);
        });
    }

    // ------------------------------------------------------------- Telnyx
    function dead(c) {
        const st = String((c && c.state) || '').toLowerCase();
        return ['hangup', 'destroy', 'purge', 'done'].includes(st);
    }
    function isOffer(c) {
        if (!expect || Date.now() > expect.until) return false;
        const o = c.options || {};
        const hs = o.customHeaders || o.custom_headers || [];
        if (Array.isArray(hs) && hs.some((h) => String(h.name || '').toLowerCase() === 'x-dn-monitor')) return true;
        const from = digits(o.remoteCallerNumber || o.callerNumber || '');
        return !!from && from === digits(expect.from);
    }
    async function connectTelnyx() {
        if (!(window.TelnyxWebRTC && window.TelnyxWebRTC.TelnyxRTC)) {
            await loadScript('https://unpkg.com/@telnyx/webrtc@2.22.15/lib/bundle.js');
        }
        const Klass = window.TelnyxWebRTC && window.TelnyxWebRTC.TelnyxRTC;
        if (!Klass) throw new Error('Calling service failed to load');
        const res = await fetch('/api/webrtc-token', { cache: 'no-store' });
        const data = await res.json().catch(() => ({}));
        if (!res.ok || !data.token) throw new Error(data.detail || 'Could not sign in the listening phone');
        kind = 'telnyx';
        client = new Klass({ login_token: data.token });
        await new Promise((resolve, reject) => {
            const t = setTimeout(() => reject(new Error('Listening phone did not connect')), 15000);
            client.on('telnyx.ready', () => { clearTimeout(t); resolve(); });
            client.on('telnyx.error', () => { clearTimeout(t); reject(new Error('Listening phone could not sign in')); });
            client.on('telnyx.notification', (n) => {
                const c = n && (n.call || n);
                if (!c || !c.state) return;
                const st = String(c.state).toLowerCase();
                if (call && c.id === call.id) {
                    if (dead(c)) { call = null; emit('ended'); return; }
                    if (st === 'active') {
                        try { if (muted) c.muteAudio(); } catch (e) {}
                        if (c.remoteStream && audio.srcObject !== c.remoteStream) {
                            audio.srcObject = c.remoteStream;
                            audio.play().catch(() => {});
                        }
                        emit('active');
                    }
                    return;
                }
                if (!call && (st === 'ringing' || st === 'new') && isOffer(c)) {
                    expect = null;
                    call = c;
                    try { c.answer(); } catch (e) {}
                    return;
                }
                if (st === 'ringing' && !isOffer(c)) { try { c.hangup(); } catch (e) {} }
            });
            client.connect();
        });
    }

    // ------------------------------------------------------------- Twilio
    async function twilioToken() {
        const res = await fetch('/api/twilio-token', { cache: 'no-store' });
        const data = await res.json().catch(() => ({}));
        return { ok: res.ok, status: res.status, token: data.token };
    }
    function twWrap(tw) {
        return {
            _tw: tw,
            muteAudio() { try { tw.mute(true); } catch (e) {} },
            unmuteAudio() { try { tw.mute(false); } catch (e) {} },
            hangup() { try { tw.disconnect(); } catch (e) {} }
        };
    }
    async function connectTwilio(firstToken) {
        if (!(window.Twilio && window.Twilio.Device)) {
            await loadScript('https://cdn.jsdelivr.net/npm/@twilio/voice-sdk@2.18.1/dist/twilio.min.js');
        }
        const Device = window.Twilio && window.Twilio.Device;
        if (!Device) throw new Error('Calling service failed to load');
        kind = 'twilio';
        client = new Device(firstToken, { codecPreferences: ['opus', 'pcmu'], logLevel: 'warn' });
        try { if (client.audio) { client.audio.incoming(false); client.audio.disconnect(false); } } catch (e) {}
        client.on('incoming', (tw) => {
            const from = (tw.parameters && tw.parameters.From) || '';
            if (call || !expect || Date.now() > expect.until || digits(from) !== digits(expect.from)) {
                try { tw.reject(); } catch (e) {}
                return;
            }
            expect = null;
            call = twWrap(tw);
            tw.on('accept', () => { try { if (muted) tw.mute(true); } catch (e) {} emit('active'); });
            const end = () => { if (call && call._tw === tw) { call = null; emit('ended'); } };
            tw.on('disconnect', end); tw.on('cancel', end); tw.on('reject', end); tw.on('error', end);
            try { tw.accept(); } catch (e) {}
        });
        client.on('tokenWillExpire', async () => {
            try { const t = await twilioToken(); if (t.token) client.updateToken(t.token); } catch (e) {}
        });
        await client.register();
    }

    // ------------------------------------------------------------- shared
    function connect() {
        if (ready) return ready;
        ready = (async () => {
            // Twilio viewers get a Twilio listening phone; everyone else Telnyx.
            let tw = null;
            try { tw = await twilioToken(); } catch (e) {}
            if (tw && tw.ok && tw.token) {
                await connectTwilio(tw.token);
            } else {
                await connectTelnyx();
            }
        })();
        ready.catch(() => { ready = null; });
        return ready;
    }

    window.DNMonitor = {
        standalone: true,
        prepare: connect,
        busy: () => false,
        expect: (from) => { expect = { from: from || '', until: Date.now() + 45000 }; },
        cancel: () => { expect = null; },
        setMuted: (m) => {
            muted = !!m;
            if (!call) return;
            try { if (m) call.muteAudio(); else call.unmuteAudio(); } catch (e) {}
        },
        hangup: () => {
            expect = null;
            const c = call;
            call = null;
            if (c) { try { c.hangup(); } catch (e) {} }
        },
        active: () => !!call
    };
})();
