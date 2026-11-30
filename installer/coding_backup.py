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

RESTORE writes the saved NCD back after a flash. It is EXPERIMENTAL and SAFE-BY-CONSTRUCTION: it only
writes blocks this tool itself read from this same unit, to the same identifiers, and it re-reads and
compares every block (read-back verify) before it reports success. It refuses unless the car's CAFD
versions and VIN still match the backup. A wrong coding write is what leaves the HMI partly-coded, so
keep your E-Sys / Autel method ready and test restore on a unit you can recover.

The exact UDS mechanism for NCD on a real HU_MGU is the experimental part. It is isolated in
`CodingProtocol` below and reported transparently (lengths, which blocks answered). If your unit does
not hand the NCD over the default way, capture your Autel / E-Sys coding session with
`pid_capture.py` and the real request/replies are in the report; tell us and we set the protocol.

    python coding_backup.py backup  --out <dir> [--gateway auto] [--mgu-ip <ip>] [--arch id7] [--vin <VIN>] [--no-ncd]
    python coding_backup.py verify   --backup <file.json> [--gateway auto] ...
    python coding_backup.py restore  --backup <file.json> --confirm-restore [--dry-run] [--gateway auto] ...

Reuses the bundled idrive7-8-ssh-root 'mgu7' package; needs the `cryptography` package it needs.
Exit 0 on success, 1 on failure, 2 on a refused/guarded restore.
"""
import argparse
import binascii
import datetime
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SSHROOT_DIR = os.environ.get('BIMMHACKS_SSHROOT_DIR') or os.path.join(
    os.path.dirname(HERE), 'tools', 'idrive7-8-ssh-root')
if SSHROOT_DIR not in sys.path:
    sys.path.insert(0, SSHROOT_DIR)

SCHEMA = 2
MAX_NCD_BYTES = 64 * 1024          # a sane cap per block; a real NCD is a few hundred bytes to a few KB


# ============================================================ the UDS coding mechanism (UNVERIFIED)
# This is the ONE place the NCD read/write wire format lives. The default below (read 22 F5A0+i, write
# 2E F5A0+i) is an UNVERIFIED best-effort: it has NOT been confirmed against a real HU_MGU, and there is
# no capture backing it. So a backup taken with it is NOT treated as a restorable coding backup - it is
# labelled "unverified" and the reliable backup stays the SVK snapshot (which CAFD versions + VIN; you
# restore it by coding HU_MGU by FA). To make the NCD path REAL: capture one coding read/write with
# BimmerCode / E-Sys / Autel using pid_capture.py, which writes a coding-protocol.json; drop that next
# to this file (or point BIMMHACKS_CODING_PROTOCOL at it) and the protocol below is replaced and marked
# verified, so backups become genuinely restorable. The restore is safe either way: it re-reads every
# block and only reports success on an exact match, so a wrong identifier fails, it never mis-writes.

CODING_PROTOCOL_PATH = os.environ.get('BIMMHACKS_CODING_PROTOCOL') or os.path.join(HERE, 'coding-protocol.json')


def load_coding_protocol(log=None):
    """-> (block_did_base:int, security_access:bool, verified:bool). A coding-protocol.json produced by a
    confirmed capture (pid_capture.py) replaces the UNVERIFIED default and marks the protocol verified."""
    did_base, security, verified = 0xF5A0, False, False
    try:
        with open(CODING_PROTOCOL_PATH, encoding='utf-8') as f:
            p = json.load(f)
        b = p.get('block_did_base')
        did_base = int(b, 16) if isinstance(b, str) else (b or did_base)
        security = bool(p.get('security_access', security))
        verified = bool(p.get('verified'))
        if log:
            log('Loaded coding protocol from %s (verified=%s).' % (CODING_PROTOCOL_PATH, verified))
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return did_base, security, verified


class CodingProtocol(object):
    """Read and write a CAFD's NCD over UDS. Symmetric ReadDataByIdentifier / WriteDataByIdentifier on
    a per-coding-block identifier, so a restore writes back exactly what the backup read, to the same
    place, and can verify it by re-reading. The identifier base and security come from
    load_coding_protocol(): a confirmed capture marks it verified, otherwise it is the unverified guess."""

    EXTENDED_SESSION = bytes.fromhex('10 03')

    def __init__(self, client, diag, hsfz, log=None):
        self.client = client
        self.diag = diag
        self.hsfz = hsfz
        self.dst = hsfz.MGU
        self._session = False
        self.block_did_base, self.security_access, self.verified = load_coding_protocol(log)

    def _uds(self, req, profile=None):
        profile = profile or self.hsfz.P_MAIN
        frames = self.client.request(self.dst, req, profile)
        return self.hsfz.match_response(frames, self.dst)

    def _did(self, index):
        did = self.block_did_base + index
        return bytes((did >> 8 & 0xFF, did & 0xFF))

    def enter_session(self):
        if self._session:
            return
        x = self._uds(self.EXTENDED_SESSION, self.hsfz.P_ADVANCED)
        if x is None or x.negative:
            raise CodingError('The head unit would not enter the coding session (10 03).')
        self._session = True

    def read_block(self, index):
        """-> NCD bytes for coding block `index`, or None if the unit does not expose it (unsupported /
        refused). Non-destructive."""
        did = self._did(index)
        x = self._uds(b'\x22' + did, self.hsfz.P_SVK)
        if x is None or x.negative:
            return None
        body = x.data
        # positive ReadDataByIdentifier echoes 62 <did>
        if len(body) < 3 or body[0] != 0x62 or body[1:3] != did:
            return None
        ncd = body[3:]
        if not ncd or len(ncd) > MAX_NCD_BYTES:
            return None
        return bytes(ncd)

    def write_block(self, index, data):
        """Write NCD `data` to coding block `index`, then re-read and compare. -> (ok, read_back_bytes).
        Raises CodingError only on a transport failure; a refused/mismatched write returns ok=False."""
        self.enter_session()
        did = self._did(index)
        x = self._uds(b'\x2E' + did + bytes(data), self.hsfz.P_ADVANCED)
        if x is None:
            raise CodingError('No reply writing coding block %d.' % index)
        if x.negative:
            return (False, None, 'the unit refused the write (NRC 0x%02X)' % x.nrc)
        # positive WriteDataByIdentifier echoes 6E <did>
        if len(x.data) < 3 or x.data[0] != 0x6E or x.data[1:3] != did:
            return (False, None, 'unexpected write reply %s' % binascii.hexlify(x.data[:4]).decode())
        back = self.read_block(index)
        if back is None:
            return (False, None, 'could not read the block back to verify it')
        if back != bytes(data):
            return (False, back, 'read-back did not match what was written')
        return (True, back, None)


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
    client, gw, found_vin = _open_client(gateway, mgu_ip, vin, log)
    snap = {'tool': 'bimmhacks coding backup', 'schema': SCHEMA, 'taken': _now(),
            'gateway': gw, 'arch': arch, 'vin': found_vin, 'ncd_blocks': [], 'ncd_captured': False,
            'ncd_protocol': None}      # None | 'unverified' | 'confirmed'; only 'confirmed' is restorable
    try:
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

        if read_ncd and snap['cafd']:
            proto = CodingProtocol(client, diag, hsfz, log=log)
            snap['ncd_protocol'] = 'confirmed' if proto.verified else 'unverified'
            log('Reading the coding data (NCD) over the %s protocol ...'
                % ('CONFIRMED' if proto.verified else 'UNVERIFIED best-effort'))
            got = 0
            for i, c in enumerate(snap['cafd']):
                try:
                    data = proto.read_block(i)
                except Exception as e:
                    log('  CAFD_%s: read error (%s)' % (c['version'], e))
                    data = None
                block = {'index': i, 'cafd': c['version'], 'trip': c['trip'],
                         'ncd_hex': binascii.hexlify(data).decode() if data else None,
                         'ncd_len': len(data) if data else 0}
                snap['ncd_blocks'].append(block)
                if data:
                    got += 1
                    log('  CAFD_%s: %d bytes of coding captured.' % (c['version'], len(data)))
            snap['ncd_captured'] = got > 0
            if got and proto.verified:
                log('  Captured coding for %d of %d CAFD(s) over the CONFIRMED protocol - restorable.' % (got, len(snap['cafd'])))
            elif got:
                log('  Read %d of %d CAFD(s), but over the UNVERIFIED protocol - these bytes are NOT confirmed')
                log('  to be the real coding, so this is NOT a restorable backup. The reliable backup is the')
                log('  SVK snapshot above (restore by coding HU_MGU by FA). To make the NCD path real, capture')
                log('  one coding session with BimmerCode / E-Sys using pid_capture.py (writes coding-protocol.json).')
            else:
                log('  The unit did not hand coding data over - the snapshot is complete, but there is no NCD.')
                log('  Restore by coding HU_MGU by FA in E-Sys / BimmerCode (the saved CAFD versions tell you which).')
    finally:
        try:
            client.close()
        except OSError:
            pass
    return snap


def write(snap, out_dir, log=print):
    os.makedirs(out_dir, exist_ok=True)
    tag = (snap.get('vin') or 'unknown') + '-' + snap['taken']
    base = os.path.join(out_dir, 'coding-backup-' + tag)
    # the per-CAFD .ncd files (E-Sys / BimmerCode read these), in a folder next to the manifest
    ncd_dir = base + '.ncd'
    written = []
    for b in snap.get('ncd_blocks', []):
        if not b.get('ncd_hex'):
            continue
        os.makedirs(ncd_dir, exist_ok=True)
        name = 'CAFD_%s_%s.ncd' % (b['cafd'], b['trip'].replace('.', '_'))
        with open(os.path.join(ncd_dir, name), 'wb') as f:
            f.write(binascii.unhexlify(b['ncd_hex']))
        written.append(name)
    snap = dict(snap, ncd_files=written)
    with open(base + '.json', 'w', encoding='utf-8') as f:
        json.dump(snap, f, indent=2)

    confirmed = snap.get('ncd_protocol') == 'confirmed' and snap.get('ncd_captured')
    unverified = snap.get('ncd_protocol') == 'unverified' and snap.get('ncd_captured')
    if confirmed:
        headline = 'This backup captured the coding data (NCD) over a CONFIRMED protocol - it is restorable (see the .ncd folder).'
    elif unverified:
        headline = ('This records WHICH coding versions were on the car (restore by coding HU_MGU by FA). It also '
                    'read bytes over an UNVERIFIED protocol (the .ncd folder) - those are NOT confirmed to be the '
                    'real coding, so do NOT rely on them; use E-Sys / BimmerCode (code by FA) to restore.')
    else:
        headline = ('This records WHICH coding versions were on the car (so you know exactly what to put back), but '
                    'the coding DATA was not captured: restore by coding HU_MGU by FA in E-Sys / BimmerCode / Autel.')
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
        lines += ['', ('Coding data captured over a CONFIRMED protocol (restorable NCD blocks):' if confirmed
                       else 'Bytes read over the UNVERIFIED protocol (NOT confirmed coding - do not load blindly):')]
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
    with open(path, encoding='utf-8') as f:
        snap = json.load(f)
    if snap.get('schema') != SCHEMA or 'ncd_blocks' not in snap:
        raise CodingError('%s is not a Bimmhacks coding backup (schema %d).' % (path, SCHEMA))
    return snap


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


def _match_gate(backup, client, log):
    """Refuse unless the car in front of us is the one the backup came from: same CAFD versions, same
    VIN. Returns the live SVK CAFD version set."""
    from mgu7 import diag
    live = diag.read_svk(client)
    live_cafd = {r.version_hex() for r in live.records if r.name == 'CAFD'}
    want_cafd = {c['version'] for c in backup.get('cafd', [])}
    if not want_cafd:
        raise CodingError('The backup has no CAFD list; refusing to restore.')
    if not want_cafd <= live_cafd:
        missing = sorted(want_cafd - live_cafd)
        raise CodingError('This car\'s CAFD versions do not match the backup (missing on the car: %s). '
                          'This looks like a different unit or a different software level - refusing to '
                          'write coding to it.' % ', '.join('CAFD_' + m for m in missing))
    want_vin = (backup.get('vin') or '').upper()
    car_vin = _read_vin(client)
    if want_vin and car_vin and want_vin != car_vin:
        raise CodingError('The car reports VIN %s but the backup is for %s - refusing.' % (car_vin, want_vin))
    return live_cafd


def restore(backup, gateway='auto', mgu_ip=None, log=print, dry_run=False, confirm=False):
    """EXPERIMENTAL. Write the saved NCD back to the car, verifying each block. Gated hard. -> dict."""
    from mgu7 import diag, hsfz
    blocks = [b for b in backup.get('ncd_blocks', []) if b.get('ncd_hex')]
    if not blocks:
        raise CodingError('This backup captured no coding data (NCD), so there is nothing to restore. '
                          'Code HU_MGU by FA in E-Sys / BimmerCode (the saved CAFD versions tell you which).')
    if backup.get('ncd_protocol') != 'confirmed':
        raise CodingError('This backup\'s coding data was read over the UNVERIFIED protocol - it is NOT '
                          'confirmed to be the real coding, so this tool will not write it back (it could do '
                          'nothing useful, and you would think the car was coded when it was not). Restore by '
                          'coding HU_MGU by FA in E-Sys / BimmerCode. To make this path real, confirm the '
                          'protocol with pid_capture.py (coding-protocol.json), then re-take the backup.')
    if not dry_run and not confirm:
        raise CodingError('Refusing to write coding without confirmation. A wrong coding write can leave the '
                          'HMI partly-coded. Re-run with the confirmation (or restore with E-Sys / Autel). A '
                          'dry run (--dry-run) writes nothing.')
    client, gw, _car_vin = _open_client(gateway, mgu_ip, backup.get('vin'), log)
    report = {'written': [], 'verified': [], 'failed': [], 'dry_run': dry_run}
    try:
        _match_gate(backup, client, log)
        log('CAFD versions and VIN match the backup.')
        proto = CodingProtocol(client, diag, hsfz, log=log)
        if not proto.verified:
            raise CodingError('No confirmed coding protocol is configured on this PC (coding-protocol.json), '
                              'so the write would use the unverified guess - refusing. Confirm the protocol '
                              'with pid_capture.py first.')
        for b in blocks:
            data = binascii.unhexlify(b['ncd_hex'])
            tag = 'CAFD_%s (%d bytes)' % (b['cafd'], len(data))
            if dry_run:
                log('  would write %s' % tag)
                report['written'].append(b['cafd'])
                continue
            log('  writing %s ...' % tag)
            ok, _back, why = proto.write_block(b['index'], data)
            report['written'].append(b['cafd'])
            if ok:
                report['verified'].append(b['cafd'])
                log('    verified (read back matches).')
            else:
                report['failed'].append({'cafd': b['cafd'], 'why': why})
                log('    FAILED: %s' % why)
    finally:
        try:
            client.close()
        except OSError:
            pass
    if dry_run:
        log('Dry run only - nothing was written to the car.')
    elif report['failed']:
        log('RESTORE INCOMPLETE: %d block(s) did not verify. The coding may be only partly written - '
            'finish it with E-Sys / Autel from the saved NCD before relying on the car.' % len(report['failed']))
    else:
        log('Coding restore complete: every block was written and read back identical.')
    return report


def verify(backup, gateway='auto', mgu_ip=None, log=print):
    """Read-only: compare the car's current coding to the backup, block by block. Writes nothing. -> dict."""
    from mgu7 import diag, hsfz
    blocks = [b for b in backup.get('ncd_blocks', []) if b.get('ncd_hex')]
    if not blocks:
        raise CodingError('This backup captured no coding data (NCD) to compare against.')
    client, gw, _vin = _open_client(gateway, mgu_ip, backup.get('vin'), log)
    report = {'same': [], 'different': [], 'unreadable': []}
    try:
        _match_gate(backup, client, log)
        proto = CodingProtocol(client, diag, hsfz)
        for b in blocks:
            want = binascii.unhexlify(b['ncd_hex'])
            got = proto.read_block(b['index'])
            if got is None:
                report['unreadable'].append(b['cafd'])
                log('  CAFD_%s: could not read coding from the car now.' % b['cafd'])
            elif got == want:
                report['same'].append(b['cafd'])
                log('  CAFD_%s: matches the backup.' % b['cafd'])
            else:
                report['different'].append(b['cafd'])
                log('  CAFD_%s: DIFFERENT from the backup (%d vs %d bytes).' % (b['cafd'], len(got), len(want)))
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
            return 0 if not r['different'] and not r['unreadable'] else 1
        r = restore(bk, gateway=a.gateway, mgu_ip=a.mgu_ip, log=log, dry_run=a.dry_run, confirm=a.confirm_restore)
        return 1 if r['failed'] else 0
    except CodingError as e:
        print('ERROR: ' + str(e), file=sys.stderr, flush=True)
        return 2
    except Exception as e:
        print('ERROR: ' + str(e), file=sys.stderr, flush=True)
        return 1


if __name__ == '__main__':
    sys.exit(main())
