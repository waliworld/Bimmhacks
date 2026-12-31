#!/usr/bin/env python3
"""coding_backup.py - back up (and, experimentally, restore) the head unit's coding over the ENET
diagnostic link, BEFORE the car is rooted or flashed.

Two things are saved, and they are different:

  1. A SNAPSHOT (always works): the SVK - every software module and, crucially, the exact CAFD
     coding-version identifiers - plus the VIN, the IP configuration and the fault memory. This tells
     you EXACTLY which CAFD versions to put back if a flash wipes the coding. It is proven and it is
     what makes any restore reliable.

  2. The CODING DATA itself (experimental): the per-CAFD NCD (netto coding data) the head unit hands
     over the diagnostic link, saved as `CAFD_<ver>_<trip>.ncd` (the format E-Sys / BimmerCode read)
     plus a manifest. If the unit hands it over, you have a real coding backup you can restore from -
     with this tool (experimental), or with E-Sys / Autel as the trusted fallback.

RESTORE writes the saved coding back after a flash, over the VERIFIED HU_MGU protocol (a 2E
WriteDataByIdentifier per coding DID; see `CodingProtocol`). It refuses unless the car's CAFD versions
and VIN still match the backup. The one piece this tool cannot compute is the SecurityAccess key: the
32-byte 27 02 response is a signed token, so a write needs a key provider, or you restore the saved
`.ncd` with E-Sys / BimmerUtility / Autel, which hold the coding credential. Without a key provider
restore stops at SecurityAccess having changed nothing - the backup is still fully restorable by those
tools. A wrong coding write is what leaves the HMI partly-coded, so test restore on a unit you can
recover.

The `.ncd` this writes is a real Motorola S-record (installer/srec.py), byte-identical to a
BimmerUtility backup for the same bytes, so it drops straight into Autel / E-Sys / BimmerCode.

    python coding_backup.py backup  --out <dir> [--gateway auto] [--mgu-ip <ip>] [--arch id7] [--vin <VIN>] [--no-ncd]
    python coding_backup.py verify   --backup <file.json> [--gateway auto] ...
    python coding_backup.py restore  --backup <file.json> --confirm-restore [--dry-run] [--gateway auto] ...

Reuses the bundled idrive7-8-ssh-root 'mgu7' package; needs the `cryptography` package it needs.
Exit 0 on success, 1 on failure, 2 on a refused restore. Restore returns 3
when the dry run finds a missing CAFD or the write cannot confirm CAFD recovery.
"""
import argparse
import binascii
import datetime
import hashlib
import json
import os
import re
import sys
import tempfile
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
SSHROOT_DIR = os.environ.get('BIMMHACKS_SSHROOT_DIR') or os.path.join(
    os.path.dirname(HERE), 'tools', 'idrive7-8-ssh-root')
if SSHROOT_DIR not in sys.path:
    sys.path.insert(0, SSHROOT_DIR)

import srec   # noqa: E402  the real NCD (S-record) file format

SCHEMA = 3     # 3: coding stored as DID->bytes (real SREC .ncd); 2 was the per-CAFD guess
VIN_RE = re.compile(r'[A-HJ-NPR-Z0-9]{17}')
MAX_NCD_BYTES = 64 * 1024          # a sane cap per block; a real NCD is a few hundred bytes to a few KB


# ====================================================== the HU_MGU coding protocol (VERIFIED)
# Reverse-engineered and VERIFIED from a real BimmerUtility NCD backup + a live ENET coding capture of a
# 2022 BMW M3 (G8x, iDrive 7, HU_MGU): coding is plain UDS 2E WriteDataByIdentifier across a contiguous
# block of coding DIDs (HU_MGU: 0x3000..0x3016), NOT a 0x34/0x36 download; reading is the symmetric 0x22.
# The .ncd file is Motorola S-record (installer/srec.py) and its bytes equal the 2E payloads on the wire.
# Apply order (verified, zero negative responses): 10 03, 10 41 (BMW author session), 27 01/02 Security-
# Access, 2E to each coding DID, 31 01 0F01 (finalise), 2E 37FE (short-VIN pairing), 11 01 reset, 14 clear.
# The one piece NOT derivable from a capture is the SecurityAccess key: the 32-byte 27 02 response is a
# signed token, so writing coding needs a key provider (or an external tool that holds the credential -
# E-Sys / BimmerUtility / Autel). Reading (the backup) needs no key; the .ncd it writes is restorable by
# those tools. A coding-protocol.json next to this file can override per-car values for other ECUs.
#
# CAFD vs the netto store (verified from diag.py): the CAFD *identifier* lives in the SVK, read with
# 22 F1 01 - a DIFFERENT region from the coding DIDs (0x3000..) this 2E writes. A flash resets the SVK's
# CAFD to FFFFFFFF. Writing the netto DIDs restores the coding VALUES; it only re-establishes the CAFD if
# the 0F01 finalise re-derives it (unverified on-car). So write_coding re-reads the SVK after finalise and
# reports cafd_after, and restore() reports cafd_restored: when the values write but the CAFD stays default,
# the unit still needs the CAFD set by FA coding (E-Sys / BimmerCode) or a tool that does the FA/SVT step -
# which is exactly what an Autel restore does. The App Store is held until the CAFD is actually back.

CODING_PROTOCOL_PATH = os.environ.get('BIMMHACKS_CODING_PROTOCOL') or os.path.join(HERE, 'coding-protocol.json')
CODING_DID_START = 0x3000          # first coding DID on HU_MGU (block i = START + i)
CODING_DID_MAX = 0x30FF            # stop block discovery here (well past the observed 0x3016)
SHORT_VIN_DID = 0x37FE             # ECU/VIN pairing DID written at the end of an apply (not coding data)
FINALISE_ROUTINE = 0x0F01          # RoutineControl startRoutine that finalises/validates the coding
AUTHOR_SESSION = 0x41              # BMW-specific DiagnosticSessionControl subfunction used for coding


def load_coding_protocol(log=None):
    """-> config dict. The sequence is built in and verified; a coding-protocol.json can override per-car
    values (did_start, did_max) for other ECUs / head-unit families."""
    cfg = {'did_start': CODING_DID_START, 'did_max': CODING_DID_MAX, 'source': 'built-in (verified)'}
    try:
        with open(CODING_PROTOCOL_PATH, encoding='utf-8') as f:
            p = json.load(f)
        for k in ('did_start', 'did_max'):
            v = p.get(k)
            if v is not None:
                cfg[k] = int(v, 16) if isinstance(v, str) else v
        cfg['source'] = CODING_PROTOCOL_PATH
        if log:
            log('Loaded coding-protocol overrides from %s.' % CODING_PROTOCOL_PATH)
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return cfg


class CodingProtocol(object):
    """The VERIFIED HU_MGU coding protocol over HSFZ/ENET. read_coding() = 0x22 per DID -> {did: bytes}
    (no SecurityAccess); write_coding() = the full verified apply sequence, which needs a security-access
    key provider for 27 02 (the 32-byte signed token this tool cannot compute). dst/tester addressing is
    the transport's (HSFZ 0x63 / 0xF4)."""

    def __init__(self, client, diag, hsfz, log=None, security_key=None):
        self.client, self.diag, self.hsfz = client, diag, hsfz
        self.dst = hsfz.MGU
        self.log = log or (lambda m: None)
        self.security_key = security_key        # callable(seed_bytes) -> key_bytes, or None
        cfg = load_coding_protocol(log)
        self.did_start, self.did_max = cfg['did_start'], cfg['did_max']

    def _uds(self, req, profile=None):
        frames = self.client.request(self.dst, req, profile or self.hsfz.P_ADVANCED)
        return self.hsfz.match_response(frames, self.dst)

    @staticmethod
    def _did_bytes(did):
        return bytes((did >> 8 & 0xFF, did & 0xFF))

    def session(self, sub):
        x = self._uds(bytes((0x10, sub)))
        if x is None or x.negative:
            raise CodingError('DiagnosticSessionControl 10 %02X refused%s.'
                              % (sub, '' if x is None else ' (NRC 0x%02X)' % x.nrc))

    def read_did(self, did, *, strict=False):
        """Read a coding block. A strict backup read treats only an out-of-range reply as the end."""
        d = self._did_bytes(did)
        x = self._uds(b'\x22' + d, self.hsfz.P_SVK)
        if x is not None and not x.negative and x.data[:3] == b'\x62' + d and len(x.data) > 3:
            return bytes(x.data[3:])
        if strict and (x is None or not x.negative or x.nrc != 0x31):
            raise CodingError('Incomplete coding read at DID 0x%04X (missing, invalid or refused reply).' % did)
        return None

    def _begin_read(self, first_did):
        self.session(0x03)
        if self.read_did(first_did) is None:
            try:
                self.session(AUTHOR_SESSION)
            except CodingError:
                pass

    def read_coding(self):
        """Read the contiguous block of coding DIDs (did_start.. until the first that does not read).
        -> {did:int -> bytes}. Enters the extended session; tries the author session if the plain read
        is refused. No SecurityAccess (reading coding is not key-gated)."""
        self._begin_read(self.did_start)
        out = {}
        for did in range(self.did_start, self.did_max + 1):
            data = self.read_did(did, strict=True)
            if data is None:
                return out
            out[did] = data
        return out

    def _security_access(self):
        if self.security_key is None:
            raise CodingError('Coding needs SecurityAccess (27 02), and no coding signer is configured. The 27 02 '
                              'response is a signature over the seed, so point installer/mgu-coding-signer.json at '
                              'your signing service (or a local signer) to write from here, or restore the saved '
                              '.ncd with Autel / E-Sys. (Reading / backing up coding needs no signer.)')
        seed = self._uds(b'\x27\x01\xFF\xFF\xFF\xFF')
        if seed is None or seed.negative or len(seed.data) < 2 or seed.data[0] != 0x67:
            raise CodingError('SecurityAccess requestSeed (27 01) was refused.')
        key = self.security_key(bytes(seed.data[2:]))
        x = self._uds(b'\x27\x02' + bytes(key))
        if x is None or x.negative or x.data[:1] != b'\x67':
            raise CodingError('SecurityAccess sendKey (27 02) was rejected - the signature the signer returned was '
                              'not accepted by the car.')

    def write_coding(self, did_data, short_vin=None):
        """Apply coding via the VERIFIED sequence: 10 03 / 10 41 / SecurityAccess / 2E per DID / finalise /
        short-VIN / reset / clear. Needs a security-access key provider; raises BEFORE any write if there is
        none. did_data: {did:int -> bytes}. -> report {written, failed}."""
        self.session(0x03)
        self.session(AUTHOR_SESSION)
        self._security_access()                 # raises if no key provider -> nothing is written
        report = {'written': [], 'failed': []}
        for did, data in did_data.items():
            d = self._did_bytes(did)
            x = self._uds(b'\x2E' + d + bytes(data))
            if x is None or x.negative or len(x.data) < 3 or x.data[0] != 0x6E or x.data[1:3] != d:
                report['failed'].append({'did': '0x%04X' % did,
                                         'why': ('NRC 0x%02X' % x.nrc) if (x is not None and x.negative) else 'unexpected / no reply'})
            else:
                report['written'].append('0x%04X' % did)
        self._uds(b'\x31\x01' + self._did_bytes(FINALISE_ROUTINE))         # finalise / validate
        acknowledged = set(report['written'])
        for did, data in did_data.items():
            tag = '0x%04X' % did
            if tag not in acknowledged:
                continue
            try:
                actual = self.read_did(did)
            except self.hsfz.HsfzError:
                actual = None
            if actual != data:
                report['failed'].append({'did': tag, 'why': 'coding could not be confirmed by read-back'})
        # Read the SVK back NOW (link still up, before the 11 01 reset) to see whether the CAFD identifier
        # was actually re-established. The CAFD lives in the SVK (22 F1 01), a DIFFERENT region from the
        # coding DIDs we just wrote (0x3000..), so a positive 2E on every DID does NOT prove the CAFD is
        # back - only that the netto coding VALUES are. If finalise did not re-derive the CAFD, it still
        # reads default/FFFFFFFF and the unit needs the CAFD set by FA coding (the exact post-flash step).
        try:
            live = self.diag.read_svk(self.client)
            records = _cafd_versions(live)
            report['cafd_after'] = sorted({cafd_id for cafd_id, _ in records})
            report['cafd_versions_after'] = sorted(records)
        except Exception as e:
            report['cafd_after'] = None
            report['cafd_versions_after'] = None
            self.log('  (could not re-read the SVK/CAFD after the write: %s)' % e)
        if short_vin:
            self._uds(b'\x2E' + self._did_bytes(SHORT_VIN_DID) + short_vin.encode('ascii')[:7])
        self._uds(b'\x11\x01')                                             # ECU hard reset
        self._uds(b'\x14\xFF\xFF\xFF')                                   # clear DTCs
        return report


class CodingError(Exception):
    pass


# ============================================================ backup
def _now():
    return datetime.datetime.now().strftime('%Y%m%dT%H%M%S')


SUPPORTED_BTLD = '00003F36'      # the MGU bootloader id the root tool's debug catalog covers (all iDrive 7/8)
# MGU hardware (HWEL id) seen on a VERIFIED-rooting iDrive 7 car (2023 X3M40i). The early / base units
# (e.g. a 2020 F90 M5) report a DIFFERENT HWEL (00005F34) and a much older software level, even though the
# BTLD id is the same - that hardware/software difference, not the bootloader, is the real "base" signal.
KNOWN_GOOD_ID7_HWEL = {'00009537'}


def read_identity(gateway='auto', mgu_ip=None, vin=None, out=None, log=print):
    """Read-only unit identity for the iDrive 7 Base diagnostic: the full SVK (BTLD / SWFL / CAFD / HWEL),
    the VIN, the bootloader id and software level, and the MGU hardware (HWEL). The BTLD id is the SAME
    (00003F36) on the base units as on the verified cars - what differs is the HWEL (hardware) and the
    software level - so is_supported_mgu is not the whole story. Writes a profile file when out is given.
    It never writes to the car. -> the identity dict."""
    from mgu7 import diag
    client, gw, found_vin = _open_client(gateway, mgu_ip, vin, log)
    try:
        log('Reading the unit identity (software versions / SVK) ...')
        svk = diag.read_svk(client)
        btld = svk.find('BTLD')
        hwel = svk.find('HWEL')
        hwel_id = hwel.version_hex() if hwel else None
        hwel_known = hwel_id in KNOWN_GOOD_ID7_HWEL if hwel_id else None
        info = {'tool': 'bimmhacks base identity', 'taken': _now(), 'gateway': gw, 'vin': found_vin,
                'svk': [str(r) for r in svk.records],
                'btld': btld.version_hex() if btld else None,
                'btld_trip': btld.trip_text() if btld else None,
                'sw_level': btld.trip_text() if btld else None,
                'hwel': hwel_id,
                'hwel_verified_id7': sorted(KNOWN_GOOD_ID7_HWEL),
                'hwel_matches_verified': hwel_known,
                'supported_btld': SUPPORTED_BTLD,
                'is_supported_mgu': bool(svk.is_supported_mgu()),
                'is_nbt': bool(svk.is_nbt())}
        for r in svk.records:
            log('  ' + str(r))
        if info['is_nbt']:
            log('This is an NBT / EVO (iDrive 6) unit, not an MGU - root over ENET is not available.')
        elif not info['is_supported_mgu']:
            log('BTLD %s -> NOT the supported %s. The bootloader id itself is different - this unit is '
                'outside the root tool\'s debug catalog entirely.' % (info['btld'], SUPPORTED_BTLD))
        elif hwel_known:
            log('BTLD %s (sw %s), HWEL %s -> matches a VERIFIED iDrive 7 car. Root it on the "Root access" '
                'tab; if login is refused there, use "Fix refusing key".' % (info['btld'], info['sw_level'], hwel_id))
        else:
            log('BTLD %s is supported, BUT the hardware/software differ from the verified cars:' % info['btld'])
            log('  HWEL (MGU hardware): %s   vs verified %s' % (hwel_id, ', '.join(sorted(KNOWN_GOOD_ID7_HWEL))))
            log('  software level:      %s   (the verified iDrive 7 car is on 030.016.x)' % info['sw_level'])
            log('This is the early / base MGU class (e.g. a pre-LCI F90 M5). The flash itself is NOT refused')
            log('and uses the same image + security (both keyed to the bootloader id, which matches). The')
            log('sticking point is usually the SIGNED root key the unit trusts, which lives in its OLDER')
            log('software (SWFL) - so port 22 opens but login is refused. Try the normal Root access flash')
            log('and SEND the full log: login refused -> "Fix refusing key"; a flash that aborts at the')
            log('security step -> the base unit needs its own capture. (HWEL just marks the older hardware.)')
        if out:
            os.makedirs(out, exist_ok=True)
            path = os.path.join(out, 'base-profile-%s-%s.json' % (found_vin or 'unknown', info['taken']))
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(info, f, indent=2)
            info['profile'] = path
            log('Unit profile written to: ' + path)
        return info
    finally:
        try:
            client.close()
        except OSError:
            pass


def _open_client(gateway, mgu_ip, vin, log):
    from mgu7 import discovery, hsfz
    found_vin = (vin or '').strip().upper() or None
    gw = gateway
    if gateway == 'auto':
        log('Finding the ENET gateway (UDP discovery) ...')
        gws = discovery.discover()
        if not gws:
            raise RuntimeError('No ENET gateway answered. Is the ENET cable in and the car awake?')
        gw = gws[0].ip
        if gws[0].vin and not found_vin:
            found_vin = gws[0].vin
        log('Gateway %s%s' % (gw, ' | VIN ' + gws[0].vin if gws[0].vin else ''))
    client = hsfz.EnetClient(gw)
    client.connect()
    return client, gw, found_vin


def collect(gateway='auto', mgu_ip=None, arch='id7', vin=None, log=print, read_ncd=True):
    """Read the backup from the car. -> dict. Raises on a link that cannot be reached. The NCD read is
    best-effort: if the unit does not hand it over, the snapshot is still complete."""
    from mgu7 import diag, hsfz
    client, gw, discovered_vin = _open_client(gateway, mgu_ip, None, log)
    try:
        expected_vin = (vin or '').strip().upper()
        live_vin = _read_vin(client)
        reported_vins = {v for v in (live_vin, discovered_vin) if v and VIN_RE.fullmatch(v)}
        if len(reported_vins) > 1:
            raise CodingError('The head unit and gateway report different VINs. Reconnect and identify the car.')
        found_vin = next(iter(reported_vins), None)
        if expected_vin and found_vin and expected_vin != found_vin:
            raise CodingError('The car reports VIN %s, but you selected %s.' % (found_vin, expected_vin))
        if not found_vin:
            log('VIN could not be read from the car. This backup will be saved under Unknown VIN.')
        snap = {'tool': 'bimmhacks coding backup', 'schema': SCHEMA, 'taken': _now(),
                'gateway': gw, 'arch': arch, 'vin': found_vin, 'coding': None, 'ncd_captured': False,
                'ncd_protocol': None}
        log('Reading software versions (SVK) ...')
        svk = diag.read_svk(client)
        snap['svk_summary'] = svk.summary()
        snap['svk'] = [{'type': r.name, 'version': r.version_hex(), 'trip': r.trip_text()} for r in svk.records]
        snap['cafd'] = [{'version': r.version_hex(), 'trip': r.trip_text()}
                        for r in svk.records if r.name == 'CAFD']
        snap['is_supported_mgu'] = svk.is_supported_mgu()
        log('  %d software records, %d CAFD coding identifiers.' % (len(snap['svk']), len(snap['cafd'])))

        try:
            log('Reading the head unit IP configuration ...')
            snap['mgu_ip'] = list(diag.read_mgu_ip(client))
        except Exception as e:
            log('  (IP read skipped: %s)' % e)
        try:
            log('Reading fault memory (DTCs) ...')
            snap['dtcs'] = diag.read_dtcs(client)
            log('  %d fault code(s).' % len(snap['dtcs']))
        except Exception as e:
            log('  (DTC read skipped: %s)' % e)

        if read_ncd:
            proto = CodingProtocol(client, diag, hsfz, log=log)
            log('Reading the coding data over the verified protocol (0x22 per DID from 0x%04X) ...' % proto.did_start)
            try:
                did_data = proto.read_coding()
            except Exception as e:
                log('  coding read failed (%s) - keeping the SVK snapshot only.' % e)
                did_data = {}
            if did_data:
                cafd = next((c for c in snap['cafd'] if not _is_wiped_cafd(c['version'])), {})
                snap['coding'] = {'cafd': cafd.get('version'), 'version': cafd.get('trip'),
                                  'dids': {'0x%04X' % d: binascii.hexlify(b).decode() for d, b in did_data.items()}}
                snap['ncd_captured'] = True
                snap['ncd_protocol'] = 'confirmed' if cafd else None
                total = sum(len(b) for b in did_data.values())
                log('  Captured %d coding DIDs (0x%04X..0x%04X), %d bytes.'
                    % (len(did_data), min(did_data), max(did_data), total))
            else:
                log('  No coding DIDs read - the SVK snapshot (CAFD versions + VIN) is the backup. Restore by')
                log('  coding HU_MGU by FA, or with Autel / E-Sys.')
    finally:
        try:
            client.close()
        except OSError:
            pass
    return snap


def write(snap, out_dir, log=print):
    os.makedirs(out_dir, exist_ok=True)
    tag = '%s-%s-%d-%s' % (snap.get('vin') or 'unknown', snap['taken'], time.time_ns(), uuid.uuid4().hex[:8])
    base = os.path.join(out_dir, 'coding-backup-' + tag)
    # the real SREC .ncd (Autel / E-Sys / BimmerUtility restore this), in a folder next to the manifest
    ncd_dir = base + '.ncd'
    written = []
    coding = snap.get('coding')
    export_error = 'the head unit did not report a usable CAFD'
    if coding and coding.get('dids') and not _is_wiped_cafd(coding.get('cafd')):
        try:
            text = srec.write_ncd(coding['cafd'], coding['version'], _coding_from_backup(snap))
            name = srec.ncd_filename(coding['cafd'], coding['version'])
        except srec.SrecError as e:
            export_error = str(e)
        else:
            os.makedirs(ncd_dir, exist_ok=True)
            with open(os.path.join(ncd_dir, name), 'w', newline='', encoding='ascii') as f:
                f.write(text)
            written.append(name)
    snap = dict(snap, ncd_files=written)
    if not written:
        snap['ncd_protocol'] = None

    if written:
        headline = ('This captured the car\'s coding as a real SREC .ncd (see the .ncd folder). Restore it with '
                    'E-Sys once the matching CAFD is present. The CAFD versions and VIN are recorded here.')
    elif coding and coding.get('dids'):
        headline = 'Coding bytes were saved in the JSON only. .ncd export unavailable (%s).' % export_error
        log(headline)
    else:
        headline = ('This records WHICH coding versions were on the car (so you know exactly what to put back), but '
                    'the coding DATA was not read. E-Sys vehicle-order coding can rebuild the factory values.')
    lines = ['BMW MGU coding backup (diagnostic link)',
             '=======================================',
             'Taken:   %s' % snap['taken'],
             'VIN:     %s' % (snap.get('vin') or 'unknown'),
             'Gateway: %s' % snap.get('gateway', ''),
             '',
             headline,
             '',
             'CAFD coding identifiers:']
    for c in snap.get('cafd', []):
        lines.append('  CAFD_%s  (%s)' % (c['version'], c['trip']))
    if not snap.get('cafd'):
        lines.append('  (none read)')
    if written:
        lines += ['', 'Coding data (real SREC .ncd):']
        for n in written:
            lines.append('  ' + n)
    lines += ['', 'All software (SVK):']
    for r in snap.get('svk', []):
        lines.append('  %-5s %s_%s' % (r['type'], r['version'], r['trip']))
    if snap.get('mgu_ip'):
        lines += ['', 'Head unit IP configuration:', '  ' + ', '.join(snap['mgu_ip'])]
    if snap.get('dtcs') is not None:
        lines += ['', 'Fault codes at backup time (%d):' % len(snap['dtcs']),
                  '  ' + (', '.join(snap['dtcs']) or 'none')]
    with open(base + '.txt', 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    with tempfile.TemporaryDirectory(dir=out_dir) as staging:
        manifest = os.path.join(staging, 'backup.json')
        with open(manifest, 'w', encoding='utf-8') as f:
            json.dump(snap, f, indent=2)
        os.replace(manifest, base + '.json')
    log('Coding backup saved:')
    log('  ' + base + '.txt')
    log('  ' + base + '.json')
    if written:
        log('  ' + ncd_dir + '/  (%d NCD file(s), E-Sys / BimmerCode compatible)' % len(written))
    return base + '.txt'


# ============================================================ verify + restore (experimental)
def preflight_backup(gateway='auto', mgu_ip=None, vin=None, out=None, log=print):
    """The root tool's READ-ONLY coding backup, standalone and independent of the NCD backup above.

    Reuses cauliflowermossgrape/idrive7-8-ssh-root's mgu7/preflight.py over our own ENET connection:
    it scans the coding store (DID 0x3000-0x3FFF) and identification, reads them twice and verifies,
    and writes coding_MGU.txt + a RESTORE.txt (VO / code-by-FA re-coding). It never writes to the car.
    -> the preflight result dict (its 'folder' and 'verified')."""
    from mgu7 import diag, preflight
    out = out or '.'
    os.makedirs(out, exist_ok=True)
    client, gw, found_vin = _open_client(gateway, mgu_ip, vin, log)
    try:
        log('Reading software versions (SVK) ...')
        svk = diag.read_svk(client)
        log('Taking the read-only coding backup (coding store 0x3000-0x3FFF + identification) ...')
        result = preflight.backup(client, svk, out, vin=found_vin, log=log)
        log('Read-only coding backup written to: ' + result.get('folder', out))
        if not result.get('verified'):
            log('WARNING: the coding read is incomplete or did not verify - do not rely on it as your only backup.')
        else:
            log('After a flash, re-code HU_MGU by vehicle order (E-Sys / BimmerCode); see RESTORE.txt in the folder.')
        return result
    finally:
        try:
            client.close()
        except OSError:
            pass


def load_backup(path):
    def unique_fields(pairs):
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise CodingError('The backup contains duplicate JSON fields. Select an intact backup.')
        return fields

    with open(path, encoding='utf-8') as f:
        snap = json.load(f, object_pairs_hook=unique_fields)
    if not isinstance(snap, dict) or snap.get('schema') != SCHEMA or 'coding' not in snap:
        raise CodingError('%s is not a Bimmhacks coding backup (schema %d).' % (path, SCHEMA))
    return snap


def ncd_files(backup_json):
    """Return regular NCD files from the backup's sibling directory, without following symlinks."""
    folder = os.path.splitext(backup_json)[0] + '.ncd'
    if os.path.islink(folder) or not os.path.isdir(folder):
        return []
    with os.scandir(folder) as entries:
        return sorted(e.path for e in entries if e.name.lower().endswith('.ncd') and e.is_file(follow_symlinks=False))


def _cafd_pair(cafd_id, trip):
    if not isinstance(cafd_id, str) or not re.fullmatch(r'[0-9A-Fa-f]{8}', cafd_id) or _is_wiped_cafd(cafd_id):
        raise CodingError('The backup has an invalid CAFD identifier.')
    if isinstance(trip, str):
        if not re.fullmatch(r'[0-9]{1,3}(?:[._][0-9]{1,3}){2}', trip.strip()):
            raise CodingError('The backup has an invalid CAFD version.')
    elif not isinstance(trip, (list, tuple)) or any(type(v) is not int for v in trip):
        raise CodingError('The backup has an invalid CAFD version.')
    version = srec.version_tuple(trip)
    if len(version) != 3 or any(not 0 <= v <= 255 for v in version):
        raise CodingError('The backup has an invalid CAFD version.')
    return cafd_id.upper(), version


def _backup_cafds(backup):
    """Return exact (CAFD ID, version triplet) pairs recorded by the backup."""
    pairs = set()
    for entry in backup.get('cafd') or []:
        if not isinstance(entry, dict):
            raise CodingError('The backup has an invalid CAFD record.')
        cafd_id = entry.get('version')
        if isinstance(cafd_id, str) and _is_wiped_cafd(cafd_id):
            continue
        pairs.add(_cafd_pair(cafd_id, entry.get('trip')))
    return pairs


def _coding_cafd(backup):
    coding = backup.get('coding') or {}
    pair = _cafd_pair(coding.get('cafd'), coding.get('version'))
    if pair not in _backup_cafds(backup):
        raise CodingError('The manifest associates its coding bytes with a different CAFD.')
    return pair


def _cafd_versions(svk):
    return {(record.version_hex(), srec.version_tuple(record.trip_text()))
            for record in svk.records if record.name == 'CAFD'}


def _cafd_labels(records):
    return [srec.ncd_filename(*record)[:-4] for record in sorted(records)]


def inspect_ncd(path, backup=None):
    """Validate an offline NCD and optionally compare it with a Bimmhacks manifest."""
    try:
        with open(path, encoding='ascii') as f:
            ncd = srec.parse_ncd(f.read())
    except (ValueError, srec.SrecError) as e:
        raise CodingError('Invalid S-record NCD: %s' % e) from e
    dids = ncd['did_data']
    cafd_id, version = ncd['cafd_id'], ncd['version']
    if not dids or _is_wiped_cafd(cafd_id):
        raise CodingError('The NCD needs a real CAFD identifier and coding data.')
    report = [srec.ncd_filename(cafd_id, version),
              '%d coding blocks, %d bytes.' % (len(dids), sum(map(len, dids.values()))),
              'Record checksums and declared record count match.' if ncd['record_count_verified'] else
              'Record checksums match. The file has no declared record count.']
    if backup is None:
        report.append('The NCD carries no VIN. To check which VIN and coding values were recorded, select the backup manifest.')
        return '\n'.join(report)
    if (cafd_id, version) not in _backup_cafds(backup):
        raise CodingError('The NCD CAFD identifier or version differs from the backup manifest.')
    expected = _coding_from_backup(backup)
    if expected and (cafd_id, version) != _coding_cafd(backup):
        raise CodingError('The manifest associates its coding bytes with a different CAFD.')
    if expected and dids != expected:
        raise CodingError('The NCD coding bytes differ from the backup manifest.')
    report.append('CAFD and coding bytes match the manifest.' if expected else
                  'CAFD matches the manifest. The manifest has no coding bytes for comparison.')
    vin = backup.get('vin') or ''
    report.append('VIN recorded in the manifest: %s.' % vin if VIN_RE.fullmatch(vin) else
                  'The manifest has no confirmed VIN.')
    return '\n'.join(report)


def check_flash_backup(backup_json, vin):
    """Refuse an automatic flash unless the backup contains a usable NCD for the selected vehicle."""
    return validate_backup_files(backup_json, load_backup(backup_json), vin)


def validate_backup_files(backup_json, snap, vin):
    """Check all recorded CAFDs against the NCD set without contacting a vehicle."""
    if not VIN_RE.fullmatch((vin or '').upper()) or snap.get('vin') != vin.upper():
        raise CodingError('The backup VIN could not be confirmed for the selected car.')
    protocol = snap.get('ncd_protocol')
    if snap.get('ncd_captured') is not True or protocol not in ('confirmed', 'external'):
        raise CodingError('The backup has no usable .ncd. Keep the snapshot and obtain a complete coding backup.')
    expected = _backup_cafds(snap)
    want = _coding_from_backup(snap)
    if not expected or len(expected) != len(snap['cafd']):
        raise CodingError('The backup has missing or ambiguous CAFD versions.')
    if protocol == 'confirmed' and (not want or expected != {_coding_cafd(snap)}):
        raise CodingError('This capture does not cover every CAFD in the backup. Keep the original files.')
    files = ncd_files(backup_json)
    # Older external manifests did not list the exported file. Never accept an
    # unlisted second file or hand an ambiguous directory to a coding tool.
    declared = snap.get('ncd_files')
    if declared is not None and not (protocol == 'external' and declared == []):
        if not isinstance(declared, list) or not all(isinstance(name, str) for name in declared):
            raise CodingError('Invalid NCD file list in the backup manifest.')
        if sorted(declared) != [os.path.basename(p) for p in files]:
            raise CodingError('The NCD file list differs from the backup manifest.')
    hashes = snap.get('ncd_sha256')
    if hashes is not None and (not isinstance(hashes, dict) or set(hashes) != {os.path.basename(p) for p in files}):
        raise CodingError('The NCD checksums do not cover this file set.')
    error = 'No intact .ncd set matches all saved CAFD versions and coding data. Keep the original backup.'
    if len(files) != len(expected):
        raise CodingError(error)
    remaining = expected.copy()
    for path in files:
        try:
            with open(path, 'rb') as stream:
                data = stream.read()
            ncd = srec.parse_ncd(data.decode('ascii'))
            if hashes is not None and hashlib.sha256(data).hexdigest() != hashes[os.path.basename(path)]:
                raise CodingError('The NCD file has changed since capture. Keep the original backup.')
        except (OSError, ValueError, srec.SrecError) as exc:
            raise CodingError(error) from exc
        pair = ncd['cafd_id'], ncd['version']
        if pair not in remaining or not ncd['did_data'] or not ncd['record_count_verified']:
            raise CodingError(error)
        if want and pair == _coding_cafd(snap) and ncd['did_data'] != want:
            raise CodingError(error)
        remaining.remove(pair)
    return protocol


def _read_vin(client):
    """The VIN the head unit reports now (22 F1 90), or None."""
    from mgu7 import hsfz
    try:
        frames = client.request(hsfz.MGU, b'\x22\xF1\x90', hsfz.P_MAIN)
        x = hsfz.match_response(frames, hsfz.MGU)
        if x and not x.negative and x.data[:3] == b'\x62\xF1\x90':
            return x.data[3:].decode('ascii', 'replace').strip('\x00 ').upper() or None
    except Exception:
        pass
    return None


def _is_wiped_cafd(v):
    """True if a CAFD id is the wiped / default sentinel a flash leaves behind (e.g. FFFFFFFF), or empty.
    A flash reprograms the head unit and resets the coding identifier to all-F; that is the EXPECTED state
    when a restore runs, not a different unit."""
    return not v or set(v.upper()) <= {'F'}


def _matching_vin(backup, client):
    want_vin = (backup.get('vin') or '').upper()
    car_vin = _read_vin(client)
    if not VIN_RE.fullmatch(want_vin) or not VIN_RE.fullmatch(car_vin or ''):
        raise CodingError('Could not confirm a valid VIN from both the car and backup.')
    if want_vin != car_vin:
        raise CodingError('The car reports VIN %s but the backup is for %s - refusing.' % (car_vin, want_vin))
    return car_vin


def _match_gate(backup, expected_cafds, client, log):
    """Check the vehicle identity and versions of any installed CAFDs before a write."""
    from mgu7 import diag
    car_vin = _matching_vin(backup, client)
    records = _cafd_versions(diag.read_svk(client))
    live_cafd = {cafd_id for cafd_id, _ in records}
    installed = {record for record in records if not _is_wiped_cafd(record[0])}

    if not installed:
        log('VIN %s matches. The head unit reports a wiped or missing CAFD (%s).'
            % (car_vin, ', '.join(sorted(live_cafd)) or 'absent'))
        log('The backup requires %s. The NCD alone cannot confirm CAFD recovery.'
            % ', '.join(_cafd_labels(expected_cafds)))
        return live_cafd, False
    if not expected_cafds <= installed:
        raise CodingError('The installed CAFD versions do not match the backup. The head unit reports %s. '
                          'The backup requires %s.' % (', '.join(_cafd_labels(installed)),
                                                     ', '.join(_cafd_labels(expected_cafds))))
    log('VIN %s and all expected CAFD versions match the backup.' % car_vin)
    return live_cafd, True


def default_security_key():
    """The delegated HU_MGU coding signer, IF one is configured (installer/mgu_coding_signer.py). The 27 02
    response is a cryptographic signature over the seed (BMW signed security access), so the installer holds
    no credential - it hands each seed to the operator's signer. -> callable(seed)->27 02 payload, or None.
    None means a coding WRITE stops safely at SecurityAccess and the .ncd is restored with Autel / E-Sys."""
    try:
        import mgu_coding_signer as sg
    except ImportError:
        return None
    try:
        return sg.sign_seed if sg.is_available() else None
    except Exception:
        return None


def _coding_from_backup(backup):
    """{did:int -> bytes} from a schema-3 backup's coding block, or {}."""
    coding = backup.get('coding') or {}
    if not isinstance(coding, dict) or not isinstance(coding.get('dids', {}), dict):
        raise CodingError('Invalid coding data in the backup.')
    blocks = {}
    for key, value in coding.get('dids', {}).items():
        if not isinstance(key, str) or not re.fullmatch(r'(?:0[xX])?[0-9A-Fa-f]{4}', key):
            raise CodingError('Invalid coding block identifier in the backup.')
        did = int(key, 16)
        if did in blocks:
            raise CodingError('Duplicate coding block 0x%04X in the backup.' % did)
        if not isinstance(value, str) or not value or len(value) > MAX_NCD_BYTES * 2:
            raise CodingError('Invalid coding data for block 0x%04X.' % did)
        try:
            blocks[did] = binascii.unhexlify(value)
        except ValueError as e:
            raise CodingError('Invalid coding data for block 0x%04X.' % did) from e
    return blocks


def restore(backup, gateway='auto', mgu_ip=None, log=print, dry_run=False, confirm=False, security_key=None):
    """Write the saved coding back via the VERIFIED apply sequence (10 03 / 10 41 / SecurityAccess / 2E per
    DID / finalise / short-VIN / reset / clear). Gated by a CAFD+VIN match and a confirmation. SecurityAccess
    is delegated to a coding signer (installer/mgu_coding_signer.py, once configured) or a `security_key`
    passed in. With no signer it stops at SecurityAccess having changed nothing - the .ncd stays restorable
    with Autel / E-Sys. -> dict."""
    from mgu7 import diag, hsfz
    did_data = _coding_from_backup(backup)
    if not did_data:
        raise CodingError('This backup has no coding data to restore. Code HU_MGU by FA in E-Sys / BimmerCode, '
                          'or restore the .ncd with Autel.')
    if not dry_run and not confirm:
        raise CodingError('Refusing to write coding without confirmation. A wrong coding write can leave the HMI '
                          'partly-coded. Re-run with the confirmation. A dry run (--dry-run) writes nothing.')
    expected_cafds = _backup_cafds(backup)
    if not expected_cafds:
        raise CodingError('The backup has no valid CAFD identifier and version to verify.')
    _coding_cafd(backup)
    if security_key is None:
        security_key = default_security_key()    # the built-in key, if one is installed and verified
    client, gw, _ = _open_client(gateway, mgu_ip, backup.get('vin'), log)
    report = {'written': [], 'failed': [], 'dry_run': dry_run}
    try:
        cafd_before, cafd_matched = _match_gate(backup, expected_cafds, client, log)
        report['cafd_before'] = sorted(cafd_before)
        report['cafd_matched_before'] = cafd_matched
        if dry_run:
            if not cafd_matched:
                report['cafd_missing'] = _cafd_labels(expected_cafds)
                log('Dry run incomplete. Confirm the original CAFD assignment before relying on this backup. '
                    'Nothing was written to the car.')
                return report
            for d in sorted(did_data):
                log('  would write 0x%04X (%d bytes)' % (d, len(did_data[d])))
            report['written'] = ['0x%04X' % d for d in sorted(did_data)]
            log('Dry run only - nothing was written to the car.')
            return report
        proto = CodingProtocol(client, diag, hsfz, log=log, security_key=security_key)
        short_vin = (backup.get('vin') or '')[-7:] or None
        r = proto.write_coding(did_data, short_vin=short_vin)    # raises before any write if no key provider
        report['written'], report['failed'] = r['written'], r['failed']
        versions_after = r['cafd_versions_after']
        report['cafd_after'] = r['cafd_after'] or []
        report['cafd_restored'] = None if versions_after is None else expected_cafds <= set(versions_after)
        report['cafd_versions_after'] = _cafd_labels(versions_after or [])
        report['cafd_missing'] = None if versions_after is None else _cafd_labels(expected_cafds.difference(versions_after))
    finally:
        try:
            client.close()
        except OSError:
            pass
    if report['failed']:
        log('RESTORE INCOMPLETE: %d coding block(s) failed to write or verify.'
            % len(report['failed']))
        for failed in report['failed']:
            log('  %s: %s.' % (failed['did'], failed['why']))
    elif report.get('cafd_restored') is False:
        log('Coding values matched on read-back. Expected CAFD missing or at a different version: %s.'
            % ', '.join(report['cafd_missing']))
        log('CAFD reported by the head unit: ' + (', '.join(report['cafd_versions_after']) or 'none'))
    elif report.get('cafd_restored') is None:
        log('Coding values matched on read-back. CAFD recovery could not be confirmed because the software list '
            'could not be read. Verify it before installing the Store.')
    else:
        log('Every coding block and expected CAFD version matched before reset. '
            'Verify again after the head unit restarts to confirm that the coding persisted.')
    return report


def verify(backup, gateway='auto', mgu_ip=None, log=print):
    """Compare the head unit's exact CAFD versions and coding blocks to a saved backup, read-only."""
    from mgu7 import diag, hsfz
    want = _coding_from_backup(backup)
    if not want:
        raise CodingError('This backup has no coding data to compare against.')
    expected_cafds = _backup_cafds(backup)
    if not expected_cafds:
        raise CodingError('This backup has no valid CAFD version to compare against.')
    _coding_cafd(backup)
    client, gw, _vin = _open_client(gateway, mgu_ip, backup.get('vin'), log)
    report = {'same': [], 'different': [], 'unreadable': []}
    try:
        car_vin = _matching_vin(backup, client)
        live = diag.read_svk(client)
        present = _cafd_versions(live)
        report['cafd_missing'] = _cafd_labels(expected_cafds - present)
        if report['cafd_missing']:
            log('Expected CAFD missing or at a different version: ' + ', '.join(report['cafd_missing']))
            installed = {record for record in present if not _is_wiped_cafd(record[0])}
            log('CAFD reported by the head unit: ' + (', '.join(_cafd_labels(installed)) or 'none'))
        else:
            log('All expected CAFD identifiers and versions match VIN %s.' % car_vin)
        proto = CodingProtocol(client, diag, hsfz, log=log)
        dids = sorted(want)
        proto._begin_read(dids[0])
        for did in dids:
            tag = '0x%04X' % did
            got = proto.read_did(did)
            if got is None:
                report['unreadable'].append(tag)
                log('  %s: could not read from the car now.' % tag)
            elif got == want[did]:
                report['same'].append(tag)
                log('  %s: matches the backup.' % tag)
            else:
                report['different'].append(tag)
                log('  %s: DIFFERENT (%d vs %d bytes).' % (tag, len(got), len(want[did])))
    finally:
        try:
            client.close()
        except OSError:
            pass
    return report


# ============================================================ CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description='Bimmhacks MGU coding backup / restore (experimental).')
    ap.add_argument('action', nargs='?', default='backup', choices=['backup', 'restore', 'verify', 'preflight', 'identity'])
    ap.add_argument('--out', help='backup: folder to write the backup into')
    ap.add_argument('--backup', help='restore / verify: the backup .json to use')
    ap.add_argument('--gateway', default='auto')
    ap.add_argument('--mgu-ip', default=None)
    ap.add_argument('--arch', default='id7')
    ap.add_argument('--vin', default=None)
    ap.add_argument('--no-ncd', action='store_true', help='backup: snapshot only, do not read the coding data')
    ap.add_argument('--dry-run', action='store_true', help='restore: show what would be written, write nothing')
    ap.add_argument('--confirm-restore', action='store_true',
                    help='restore: I accept this is experimental and can leave the HMI partly-coded, and I have '
                         'E-Sys / Autel ready')
    a = ap.parse_args(argv)

    def log(m):
        print(m, flush=True)
    try:
        if a.action == 'backup':
            if not a.out:
                ap.error('--out is needed for a backup')
            snap = collect(gateway=a.gateway, mgu_ip=a.mgu_ip, arch=a.arch, vin=a.vin, log=log, read_ncd=not a.no_ncd)
            write(snap, a.out, log=log)
            return 0
        if a.action == 'preflight':
            if not a.out:
                ap.error('--out is needed for the read-only preflight backup')
            r = preflight_backup(gateway=a.gateway, mgu_ip=a.mgu_ip, vin=a.vin, out=a.out, log=log)
            return 0 if r.get('verified') else 1
        if a.action == 'identity':
            info = read_identity(gateway=a.gateway, mgu_ip=a.mgu_ip, vin=a.vin, out=a.out, log=log)
            if not info.get('is_supported_mgu'):
                return 4                                       # 4: bootloader id itself not supported (or NBT)
            return 0 if info.get('hwel_matches_verified') else 3   # 0: verified match | 3: supported BTLD, base hardware
        if not a.backup:
            ap.error('--backup <file.json> is needed')
        bk = load_backup(a.backup)
        if a.action == 'verify':
            r = verify(bk, gateway=a.gateway, mgu_ip=a.mgu_ip, log=log)
            return 1 if r['different'] or r['unreadable'] or r['cafd_missing'] else 0
        r = restore(bk, gateway=a.gateway, mgu_ip=a.mgu_ip, log=log, dry_run=a.dry_run, confirm=a.confirm_restore)
        if r['failed']:
            return 1
        if a.dry_run:
            return 0 if r['cafd_matched_before'] else 3
        if r.get('cafd_restored') is not True:
            return 3     # coding values written, but CAFD recovery was not confirmed
        return 0
    except CodingError as e:
        print('ERROR: ' + str(e), file=sys.stderr, flush=True)
        return 2
    except Exception as e:
        print('ERROR: ' + str(e), file=sys.stderr, flush=True)
        return 1


if __name__ == '__main__':
    sys.exit(main())
