#!/usr/bin/env python3
"""coding_external.py - DELEGATE coding backup / restore to an EXTERNAL tool the operator runs.

This is the "full handoff" sibling of mgu_coding_signer.py. Where the signer only answers the
SecurityAccess seed (and we still do the 0x2E write), this hands the WHOLE backup and/or restore to
another tool - the operator's own coding utility (Autel / E-Sys / a vendored CLI / a local service) -
and this installer just orchestrates: identify -> [tool backs up] -> flash -> [tool restores] -> store.

The installer auto-invokes the tool (a subprocess, or an HTTP call) and waits for it; no human step.
Nothing here holds a BMW credential - the credential lives inside the operator's tool.

Configure in `mgu-coding-tool.json` next to this file (git-ignored), or $BIMMHACKS_CODING_TOOL. Each of
`backup` and `restore` is optional - configure only the handoff you want. Missing -> that op falls back
(see the one-click cascade: external tool -> coding signer -> saved .ncd + Autel).

  Local command tool (a CLI / wrapper on the coding laptop):
    { "type": "command",
      "backup":  { "command": ["mgu-code-tool","backup","--vin","{vin}","--ip","{ip}","--out","{ncd_out}"],
                   "produces": "{ncd_out}",          # file the tool writes the .ncd to (we create the path)
                   "timeout": 300 },
      "restore": { "command": ["mgu-code-tool","restore","--vin","{vin}","--ip","{ip}","--in","{ncd_in}"],
                   "success_regex": "RESTORE OK",     # optional; default is just exit 0
                   "timeout": 300 } }

  Operator service (your team is the gate):
    { "type": "http",
      "restore": { "url": "https://code.example.internal/restore", "timeout": 300,
                   "fields": {"vin":"{vin}","ip":"{ip}","ncd_b64":"{ncd_b64}"},
                   "success_field": "ok" } }

Placeholders substituted in command argv / http fields:
  {vin} {ip} {gateway} {out_dir} {ncd_out} {ncd_in} {ncd_b64} {backup_json}
"""
import base64
import json
import os
import re
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))


class CodingToolError(Exception):
    pass


def tool_conf_path():
    """Where the (git-ignored) external-tool config lives: $BIMMHACKS_CODING_TOOL or mgu-coding-tool.json."""
    return os.environ.get('BIMMHACKS_CODING_TOOL') or os.path.join(HERE, 'mgu-coding-tool.json')


def _conf():
    try:
        with open(tool_conf_path(), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def is_available(op):
    """True when an external tool is configured for `op` ('backup' or 'restore'). Does not contact it."""
    c = _conf()
    spec = c.get(op) or {}
    t = c.get('type')
    if t == 'command':
        return bool(spec.get('command'))
    if t == 'http':
        return bool(spec.get('url'))
    return False


def available_ops():
    return [op for op in ('backup', 'restore') if is_available(op)]


def _subst(value, subs):
    if isinstance(value, str):
        for k, v in subs.items():
            value = value.replace('{%s}' % k, '' if v is None else str(v))
        return value
    if isinstance(value, list):
        return [_subst(x, subs) for x in value]
    if isinstance(value, dict):
        return {k: _subst(v, subs) for k, v in value.items()}
    return value


def _run_command(spec, subs, log):
    argv = _subst(list(spec['command']), subs)
    log('Running the external coding tool: %s' % ' '.join(argv))
    try:
        out = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             timeout=spec.get('timeout', 300), universal_newlines=True)
    except (OSError, subprocess.SubprocessError) as e:
        raise CodingToolError('the external coding tool failed to run: %s' % e)
    for line in (out.stdout or '').splitlines():
        log('  [tool] ' + line)
    if out.returncode != 0:
        raise CodingToolError('the external coding tool exited %d (see the log above)' % out.returncode)
    rx = spec.get('success_regex')
    if rx and not re.search(rx, out.stdout or ''):
        raise CodingToolError('the external coding tool did not report success (expected /%s/)' % rx)
    return out.stdout or ''


def _run_http(spec, subs, log):
    import urllib.request
    fields = _subst(spec.get('fields') or {}, subs)
    body = json.dumps(fields).encode('utf-8')
    req = urllib.request.Request(spec['url'], data=body, method='POST')
    req.add_header('Content-Type', 'application/json')
    for k, v in (spec.get('headers') or {}).items():
        req.add_header(k, v)
    log('Calling the external coding service: %s' % spec['url'])
    try:
        with urllib.request.urlopen(req, timeout=spec.get('timeout', 300)) as r:
            payload = json.loads(r.read().decode('utf-8'))
    except Exception as e:
        raise CodingToolError('the external coding service did not answer: %s' % e)
    field = spec.get('success_field', 'ok')
    if not payload.get(field):
        raise CodingToolError('the external coding service did not report success (%r not true)' % field)
    return payload


def _run(op, subs, log):
    c = _conf()
    spec = c.get(op) or {}
    if c.get('type') == 'command' and spec.get('command'):
        return _run_command(spec, subs, log)
    if c.get('type') == 'http' and spec.get('url'):
        return _run_http(spec, subs, log)
    raise CodingToolError('no external coding tool is configured for %r' % op)


def backup(vin, ip, ncd_out, gateway='auto', log=print):
    """Have the external tool read the car's coding and write a .ncd to ncd_out (an exact path the caller
    chooses). Returns ncd_out on success. Raises CodingToolError."""
    out_dir = os.path.dirname(ncd_out) or '.'
    os.makedirs(out_dir, exist_ok=True)
    subs = {'vin': vin or '', 'ip': ip or '', 'gateway': gateway, 'out_dir': out_dir,
            'ncd_out': ncd_out, 'ncd_in': '', 'ncd_b64': '', 'backup_json': ''}
    _run('backup', subs, log)
    if not os.path.isfile(ncd_out):
        raise CodingToolError('the external tool reported success but wrote no file at %s' % ncd_out)
    return ncd_out


def restore(ncd_path, vin, ip, gateway='auto', backup_json=None, log=print):
    """Have the external tool write a saved .ncd back to the car. Raises CodingToolError on failure."""
    if ncd_path and not os.path.exists(ncd_path):
        raise CodingToolError('the .ncd to restore was not found: %s' % ncd_path)
    ncd_b64 = ''
    if ncd_path and os.path.isfile(ncd_path):
        with open(ncd_path, 'rb') as f:
            ncd_b64 = base64.b64encode(f.read()).decode()
    subs = {'vin': vin or '', 'ip': ip or '', 'gateway': gateway, 'out_dir': '',
            'ncd_out': '', 'ncd_in': ncd_path or '', 'ncd_b64': ncd_b64, 'backup_json': backup_json or ''}
    _run('restore', subs, log)


def self_test(log=print):
    ops = available_ops()
    if not ops:
        log('No external coding tool configured. (Coding falls back to the signer, then the saved .ncd.) '
            'See installer/external/README.md to configure one.')
        return False
    log('External coding tool configured for: %s (type=%s; contacted only when a step runs).'
        % (', '.join(ops), _conf().get('type')))
    return True


if __name__ == '__main__':
    import sys
    sys.exit(0 if self_test() else 1)
