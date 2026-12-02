#!/usr/bin/env python3
"""mgu_coding_signer.py - DELEGATED signer for HU_MGU coding writes (SecurityAccess 27 01 -> 27 02).

Reading / backing up coding needs NO key (it is plain 0x22). Writing coding needs SecurityAccess, and on
HU_MGU the 27 02 response is a ~132-byte value (a 00 00 00 20 prefix + 128 bytes) - a CRYPTOGRAPHIC
SIGNATURE over the 8-byte seed (BMW signed / "secure" security access). That is produced with a private
signing credential, so it is NOT a pasteable key and NOT a seed->key formula:

  * it cannot be learned from captured seed->key pairs, and reproducing one captured pair proves nothing
    about the next seed;
  * "it works offline" means the signer holds an embedded private credential, not that there is an
    algorithm to copy.

So the installer does NOT hold any BMW credential. It DELEGATES each seed to a signer that the OPERATOR
runs and controls, and sends back whatever that signer returns. Point it at your team's signing service
and a coding write can only be authorised through you (customers cannot self-code); point it at a local
signer for your own cars. The car itself rejects a bad signature with a UDS negative response, so a
mis-configured signer can never write.

Configure in `mgu-coding-signer.json` next to this file (git-ignored), or $BIMMHACKS_CODING_SIGNER:

  Local command (a signer binary / wrapper on the coding laptop):
    { "type": "command",
      "command": ["mgu-sign", "{seed_hex}"],     # {seed_hex} -> the 8-byte seed as lowercase hex
      "encoding": "hex",                          # or "base64"; signer PRINTS the full 27 02 payload
      "timeout": 30 }

  Operator signing service (your team is the gate):
    { "type": "http",
      "url": "https://sign.example.internal/mgu",
      "request_field": "seed_hex",
      "response_field": "key_hex",               # hex of the full 27 02 payload (00000020 + 128 bytes)
      "headers": { "Authorization": "Bearer ..." },
      "timeout": 20 }

Contract: sign_seed(seed: bytes) -> the bytes to send AFTER `27 02` (the full payload, prefix included).
is_available() is True when a signer is CONFIGURED. The credential/secret lives with the signer, never here.
"""
import base64
import binascii
import json
import os
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))


class CodingSignerError(Exception):
    pass


def signer_conf_path():
    """Where the (git-ignored) signer config lives: $BIMMHACKS_CODING_SIGNER or mgu-coding-signer.json."""
    return os.environ.get('BIMMHACKS_CODING_SIGNER') or os.path.join(HERE, 'mgu-coding-signer.json')


def _conf():
    try:
        with open(signer_conf_path(), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def is_available():
    """True when a usable signer is configured (type command/http with its required fields). Does not
    contact the signer - reachability is proven at call time, and the car validates the signature."""
    c = _conf()
    t = c.get('type')
    if t == 'command':
        return bool(c.get('command'))
    if t == 'http':
        return bool(c.get('url'))
    return False


def _decode(raw, encoding):
    encoding = (encoding or 'hex').lower()
    if encoding == 'hex':
        return binascii.unhexlify(raw.strip())
    if encoding == 'base64':
        return base64.b64decode(raw.strip())
    raise CodingSignerError('unknown signer encoding %r' % encoding)


def _sign_command(c, seed_hex):
    argv = [str(a).replace('{seed_hex}', seed_hex) for a in c['command']]
    try:
        out = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             timeout=c.get('timeout', 30), universal_newlines=True)
    except (OSError, subprocess.SubprocessError) as e:
        raise CodingSignerError('coding signer command failed to run: %s' % e)
    if out.returncode != 0:
        raise CodingSignerError('coding signer command exited %d: %s'
                                % (out.returncode, (out.stderr or '').strip()[:200]))
    return _decode(out.stdout, c.get('encoding', 'hex'))


def _sign_http(c, seed_hex):
    import urllib.request
    body = json.dumps({c.get('request_field', 'seed_hex'): seed_hex}).encode('utf-8')
    req = urllib.request.Request(c['url'], data=body, method='POST')
    req.add_header('Content-Type', 'application/json')
    for k, v in (c.get('headers') or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=c.get('timeout', 20)) as r:
            payload = json.loads(r.read().decode('utf-8'))
    except Exception as e:
        raise CodingSignerError('coding signer service did not answer: %s' % e)
    field = c.get('response_field', 'key_hex')
    if field not in payload:
        raise CodingSignerError('coding signer response has no %r field' % field)
    return _decode(payload[field], c.get('encoding', 'hex'))


def sign_seed(seed):
    """seed: bytes (8 bytes on HU_MGU). -> the bytes to send after `27 02` (full payload incl. prefix).
    Delegates to the configured signer; raises CodingSignerError if none is configured or it fails."""
    c = _conf()
    seed_hex = binascii.hexlify(bytes(seed)).decode()
    if c.get('type') == 'command':
        return _sign_command(c, seed_hex)
    if c.get('type') == 'http':
        return _sign_http(c, seed_hex)
    raise CodingSignerError(
        'No coding signer is configured, so a coding WRITE is not possible from this tool. Point '
        'installer/mgu-coding-signer.json at your signing service (or a local signer), or restore the '
        'saved .ncd with Autel / E-Sys / BimmerUtility. Reading / backing up coding needs no signer.')


def self_test(log=print):
    if not is_available():
        log('No coding signer configured. Coding WRITES are disabled; backup/read still works. '
            'See installer/mgu_coding_signer.py to point it at your signer.')
        return False
    log('Coding signer configured: type=%s (contacted only when a write actually runs).' % _conf().get('type'))
    return True


if __name__ == '__main__':
    import sys
    sys.exit(0 if self_test() else 1)
