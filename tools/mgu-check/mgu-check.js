'use strict';
/*
 * mgu-check.js - a read-only report on the cluster: the phone's map (Maps on
 * cluster) and the cluster renderer, for the first drives of a new release.
 * Run on the head unit (Node 8), as root or as any user in tm_oap_app:
 *
 *   node mgu-check.js            the report, as text
 *   node mgu-check.js --json     the same, as one JSON object
 *
 * It changes nothing: it reads files, and asks the cluster renderer for its
 * status over its socket as a client that draws nothing (no layer, no asset,
 * no host). It never writes a file. It prints no VIN and no phone or network
 * names.
 * Every step has its own time limit and its own error, so one missing part
 * never stops the rest of the report.
 *
 * Exit code: 0 the report was made (whatever it says), 2 bad arguments.
 */

var fs = require('fs');
var path = require('path');
var net = require('net');

var VERSION = '1.1.0';
var RENDER_SOCK = process.env.MGU_CHECK_SOCK || '/dev/shm/cluster-render/render.sock';
var WAZE_STATUS = process.env.MGU_CHECK_WAZE || '/run/waze-on-cluster/status.json';
var TOOLS_ROOT = process.env.MGU_CHECK_TOOLS || '/var/opt';
var RENDER_MS = 5000;

function readJson(f) { return JSON.parse(fs.readFileSync(f, 'utf8')); }
function errText(e) { return (e && (e.code || e.message)) || String(e); }

/* ---------------------------------------------------- installed tools */
function tools() {
    var out = {};
    ['cluster-render', 'waze-on-cluster', 'mgu-deploy', 'mgu-render'].forEach(function (id) {
        var dir = path.join(TOOLS_ROOT, id), v = null;
        ['current/component.json', 'component.json'].some(function (rel) {
            try { v = readJson(path.join(dir, rel)).version || null; return !!v; } catch (e) { return false; }
        });
        if (!v) { try { v = fs.readlinkSync(path.join(dir, 'current')).split('/').pop(); } catch (e) { /* none */ } }
        var there = false;
        try { there = fs.statSync(dir).isDirectory(); } catch (e) { /* none */ }
        out[id] = there ? (v || 'installed, version unknown') : 'not installed';
    });
    return out;
}

/* ---------------------------------------------------- the phone's map */
function waze() {
    try {
        var st = fs.statSync(WAZE_STATUS), j = readJson(WAZE_STATUS);
        var age = Math.round((Date.now() - st.mtime.getTime()) / 1000);
        return { running: age < 10, age_s: age, state: j.state || null, target: j.target == null ? null : j.target,
                 cluster: !(j.cluster === 0 || j.cluster === false), hud: j.hud === 1 || j.hud === true,
                 reason: typeof j.reason === 'string' ? j.reason.slice(0, 80) : '' };
    } catch (e) { return { running: false, error: errText(e) }; }
}

/* ---------------------------------------------------- the cluster renderer */
/* Its protocol (cluster-render PROTOCOL.md): u32 LE length, u8 type, body; 'J' is a flat JSON object. */
function frame(obj) {
    var b = Buffer.from(JSON.stringify(obj)), m = Buffer.alloc(5 + b.length);
    m.writeUInt32LE(b.length + 1, 0); m[4] = 0x4a; b.copy(m, 5);
    return m;
}

function renderer(cb) {
    var out = { reachable: false }, buf = Buffer.alloc(0), done = false, sock;
    function finish(err) {
        if (done) return;
        done = true;
        clearTimeout(timer);
        if (err) out.error = err;
        try { sock.destroy(); } catch (e) { /* closed */ }
        cb(out);
    }
    var timer = setTimeout(function () { finish(out.reachable ? 'no status within ' + RENDER_MS + ' ms' : 'no answer within ' + RENDER_MS + ' ms'); }, RENDER_MS);
    try { sock = net.connect(RENDER_SOCK); } catch (e) { return finish(errText(e)); }
    sock.on('error', function (e) { finish(errText(e)); });
    sock.on('close', function () { finish(out.status ? null : 'the renderer closed the connection'); });
    sock.on('connect', function () {
        out.reachable = true;
        sock.write(frame({ op: 'hello', app: 'mgu-check', proto: 1 }));
        sock.write(frame({ op: 'status' }));
    });
    sock.on('data', function (d) {
        buf = Buffer.concat([buf, d]);
        while (buf.length >= 5) {
            var len = buf.readUInt32LE(0);
            if (len > 8 * 1024 * 1024) return finish('a message too large to be the renderer\'s');
            if (buf.length < 4 + len) return;
            var type = buf[4], body = buf.slice(5, 4 + len);
            buf = buf.slice(4 + len);
            if (type !== 0x4a) continue;
            var ev;
            try { ev = JSON.parse(body.toString('utf8')); } catch (e) { continue; }
            if (ev.ev === 'hello') {
                out.backend = ev.backend; out.targets = ev.targets;
                out.host_layers = ev.host_layers === 1;
            } else if (ev.ev === 'status') {
                out.status = String(ev.text || '');
                return finish(null);
            } else if (ev.ev === 'error' && /not supported/.test(String(ev.reason))) {
                out.unsupported = String(ev.reason);
            }
        }
    });
}

/* What the renderer's status text says about its targets (cluster-render server.cpp status_text). */
function readStatus(text) {
    var r = { targets: {}, upload: null };
    String(text || '').split('\n').forEach(function (l) {
        var m = /^target ([a-z0-9_-]+): slot \S+ scene \S+ \d+x\d+: (.*)$/.exec(l);
        if (m) { r.targets[m[1]] = m[2].trim(); return; }
        if (/^upload: /.test(l)) r.upload = l.slice(8);
    });
    return r;
}

/* ---------------------------------------------------- the verdict */
function verdict(rep) {
    var v = [], w = rep.waze, r = rep.renderer, s = r.parsed || {}, t = s.targets || {};
    function line(ok, text) { v.push((ok === true ? 'OK   ' : ok === false ? 'NO   ' : '--   ') + text); }

    line(r.reachable && !!r.status, r.reachable ? (r.status ? 'cluster renderer answering' + (r.backend ? ' (' + r.backend + ')' : '')
        : 'cluster renderer reached, but no status: ' + r.error) : 'cluster renderer not reachable: ' + (r.error || '?'));
    if (r.reachable) line(r.host_layers, r.host_layers ? 'renderer can place the phone map in a style\'s opening (0.8.2 or later)'
        : 'renderer too old to place the map in the opening (needs cluster-render 0.8.2): the map stays at its own place');
    if (r.status) line(null, 'panel: ' + (t.panel || '?') + ' | map slot: ' + (t.map || '?'));
    line(w.running, w.running ? 'Maps on cluster running: phone map ' + (w.state || '?') + (w.cluster ? '' : ' (cluster map switched off)') +
        (w.target ? ', drawn on ' + w.target : '') : 'Maps on cluster not running' + (w.error ? ' (' + w.error + ')' : ''));
    return v;
}

function report(json) {
    var rep = { tool: 'mgu-check ' + VERSION, at: new Date().toISOString(), tools: null, waze: null, renderer: null };
    try { rep.tools = tools(); } catch (e) { rep.tools = { error: errText(e) }; }
    try { rep.waze = waze(); } catch (e) { rep.waze = { running: false, error: errText(e) }; }
    renderer(function (r) {
        rep.renderer = r;
        try { r.parsed = readStatus(r.status); } catch (e) { r.parsed = { error: errText(e) }; }
        try { rep.verdict = verdict(rep); } catch (e) { rep.verdict = ['--   could not judge: ' + errText(e)]; }
        if (json) { process.stdout.write(JSON.stringify(rep, null, 1) + '\n'); return; }
        var o = [];
        o.push('== mgu-check ' + VERSION + ' - ' + rep.at);
        o.push('');
        rep.verdict.forEach(function (l) { o.push(l); });
        o.push('');
        o.push('== installed tools');
        Object.keys(rep.tools || {}).forEach(function (k) { o.push('  ' + k + ': ' + rep.tools[k]); });
        o.push('== Maps on cluster: ' + JSON.stringify(rep.waze));
        o.push('== cluster renderer status');
        String(r.status || r.error || '').split('\n').forEach(function (l) { if (l) o.push('  ' + l); });
        process.stdout.write(o.join('\n') + '\n');
    });
}

var args = process.argv.slice(2);
if (args.some(function (a) { return a !== '--json'; })) {
    process.stderr.write('usage: node mgu-check.js [--json]\n');
    process.exitCode = 2;
} else {
    report(args.indexOf('--json') >= 0);
}
