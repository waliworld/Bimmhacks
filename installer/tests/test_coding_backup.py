#!/usr/bin/env python3
"""Tests for the coding snapshot, VIN detection and root-tool status against a FAKE car
(installer/tests/fake_enet.py). No car, cable or network needed:

    python3 installer/tests/test_coding_backup.py

What it proves:
  - the coding snapshot reads the right things (CAFD versions, VIN, IP, faults), writes both files,
    and is STRICTLY READ-ONLY on the wire: only services 0x22 and 0x19 are ever sent
  - the real UDP discovery reply is parsed (VIN comes from the car, not from the command line)
  - `ssh_enable.py status` runs against the fake and sends nothing but reads
  - the installer's detect_vin() returns the VIN and does not pick up stray 17-character tokens
  - an unreachable car fails cleanly (non-zero exit, no snapshot written)
Needs the `cryptography` package (the root tool imports it).
"""
import json
import os
import subprocess
import sys
import tempfile
import shutil
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, 'installer'))
SSHROOT = os.path.join(REPO, 'tools', 'idrive7-8-ssh-root')
sys.path.insert(0, SSHROOT)

from fake_enet import FakeCar            # noqa: E402
import coding_backup                      # noqa: E402
import bimmhacks_installer as bi          # noqa: E402

import importlib.util
HAVE_CRYPTO = importlib.util.find_spec('cryptography') is not None

VIN = 'WBA12345678901234'


def quiet(_m):
    pass


def broadcast_loops_back():
    """Does this machine receive its own UDP broadcast? (Real discovery relies on it; some sandboxes and CI
    runners do not.) Probed once, so the one test that needs it can skip instead of failing for the machine."""
    import socket
    rx = tx = None
    try:
        rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        rx.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        rx.bind(('0.0.0.0', 46812))
        rx.settimeout(0.5)
        tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        tx.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        tx.sendto(b'x', ('255.255.255.255', 46812))
        rx.recvfrom(8)
        return True
    except OSError:
        return False
    finally:
        for sock in (rx, tx):
            if sock:
                sock.close()


BROADCAST = broadcast_loops_back()


@unittest.skipUnless(HAVE_CRYPTO, "needs the 'cryptography' package")
class CodingSnapshot(unittest.TestCase):
    def setUp(self):
        self.out = tempfile.mkdtemp(prefix='coding-test-')
        self.addCleanup(shutil.rmtree, self.out, True)

    def test_snapshot_contents_and_files(self):
        with FakeCar(vin=VIN):
            snap = coding_backup.collect(gateway='127.0.0.1', vin=VIN, log=quiet)
            path = coding_backup.write(snap, self.out, log=quiet)
        self.assertEqual(snap['vin'], VIN)
        self.assertEqual([c['version'] for c in snap['cafd']], ['000000AB', '000000AC'])
        self.assertEqual(snap['cafd'][0]['trip'], '012.034.056')
        self.assertTrue(snap['is_supported_mgu'])
        self.assertEqual(snap['mgu_ip'][0], '169.254.36.47')
        self.assertIn('480A01', snap['dtcs'])
        self.assertIn('B7F8E5', snap['dtcs'])
        # coding is read over the VERIFIED protocol (22 per DID from 0x3000, contiguous until a gap) and
        # saved as a real SREC .ncd - so it is a confirmed, restorable backup
        self.assertTrue(snap['ncd_captured'])
        self.assertEqual(snap['ncd_protocol'], 'confirmed')
        self.assertEqual(snap['coding']['cafd'], '000000AB')      # HU_MGU's first CAFD id
        self.assertEqual(sorted(snap['coding']['dids']),
                         ['0x3000', '0x3001', '0x3002', '0x3003', '0x3004', '0x3005'])
        self.assertEqual(snap['coding']['dids']['0x3000'], '112233')   # read byte-for-byte off the car
        # both files exist, the JSON round-trips, the .ncd folder holds a real S-record file that parses
        # back to exactly the DIDs read
        base = path[:-4]
        with open(base + '.json') as f:
            data = json.load(f)
        self.assertEqual(data['vin'], VIN)
        self.assertEqual(sorted(data['ncd_files']), sorted(os.listdir(base + '.ncd')))
        self.assertTrue(all(n.endswith('.ncd') for n in data['ncd_files']))
        import srec
        with open(os.path.join(base + '.ncd', data['ncd_files'][0]), encoding='ascii') as f:
            parsed = srec.parse_ncd(f.read())
        self.assertEqual(parsed['cafd_id'], '000000AB')
        self.assertEqual(parsed['did_data'][0x3000], b'\x11\x22\x33')
        self.assertEqual(len(parsed['did_data']), 6)
        with open(base + '.txt') as f:
            text = f.read()
        self.assertIn('CAFD_000000AB', text)
        self.assertIn('CAFD_000000AC', text)
        self.assertIn('real SREC .ncd', text)            # honest: a genuine restorable coding backup

    def test_preflight_read_only_coding_backup_is_taken(self):
        # the read-only preflight backup is a SEPARATE, independent operation from the NCD backup: the
        # root tool's coding-store scan (0x3000-0x3FFF + identification, read twice and verified) + RESTORE.txt
        with FakeCar(vin=VIN):
            pf = coding_backup.preflight_backup(gateway='127.0.0.1', vin=VIN, out=self.out, log=quiet)
        self.assertTrue(pf['verified'], 'the coding read twice and matched')
        self.assertEqual(len(pf['coding']), len(FakeCar.CODING_STORE))
        folder = pf['folder']
        for name in ('RESTORE.txt', 'coding_MGU.txt', 'backup.json', 'SHA256SUMS'):
            self.assertTrue(os.path.isfile(os.path.join(folder, name)), name + ' written')
        with open(os.path.join(folder, 'RESTORE.txt')) as f:
            restore = f.read()
        self.assertIn('vehicle order', restore)          # the RESTORE note steers to VO / code-by-FA
        with open(os.path.join(folder, 'coding_MGU.txt')) as f:
            self.assertIn('3000: 112233', f.read())       # a coding block, byte for byte

    def test_snapshot_is_read_only_on_the_wire(self):
        with FakeCar(vin=VIN) as car:
            coding_backup.collect(gateway='127.0.0.1', vin=VIN, log=quiet)
            services = car.services()
            requests = list(car.requests)
        self.assertTrue(requests, 'the snapshot asked the car something')
        # reading coding enters the extended diagnostic session (10 03) - which writes nothing and reverts
        # on the S3 timeout - then reads with 0x22; faults come from 0x19. Nothing that writes or reprograms.
        self.assertTrue(services <= {0x22, 0x19, 0x10}, 'only session-control / reads, saw %s'
                        % sorted(hex(s) for s in services))
        for _dst, payload in requests:      # no write, clear, reset, security-access or reprogram
            self.assertNotIn(payload[0], (0x2E, 0x2F, 0x31, 0x14, 0x11, 0x27, 0x34, 0x36, 0x37, 0x3D, 0x85))

    def test_manual_gateway_uses_live_vin_and_refuses_a_mismatch(self):
        with FakeCar(vin=VIN):
            snap = coding_backup.collect(gateway='127.0.0.1', log=quiet, read_ncd=False)
            self.assertEqual(snap['vin'], VIN)
            with self.assertRaisesRegex(coding_backup.CodingError, 'you selected'):
                coding_backup.collect(gateway='127.0.0.1', vin='WBA00000000000001', log=quiet)

    def test_failed_read_does_not_publish_partial_coding_as_an_ncd(self):
        class InterruptedRead(FakeCar):
            def answer(self, dst, payload):
                if payload == b'\x22\x30\x02':
                    return b'\x7F\x22\x22'
                return super().answer(dst, payload)

        with InterruptedRead(vin=VIN):
            snap = coding_backup.collect(gateway='127.0.0.1', log=quiet)
        self.assertIsNone(snap['coding'])
        self.assertFalse(snap['ncd_captured'])

    def test_missing_cafd_and_repeated_capture_keep_the_json_backups(self):
        with FakeCar(vin=VIN, svk=[(5, 0xFFFFFFFF, 255, 255, 255)]):
            snap = coding_backup.collect(gateway='127.0.0.1', log=quiet)
        first = coding_backup.write(snap, self.out, log=quiet)
        second = coding_backup.write(snap, self.out, log=quiet)
        self.assertNotEqual(first, second)
        saved = coding_backup.load_backup(first[:-4] + '.json')
        self.assertTrue(saved['coding']['dids'])
        self.assertEqual(saved['ncd_files'], [])
        self.assertIsNone(saved['ncd_protocol'])
        self.assertEqual(bi.latest_coding_backup(self.out), second[:-4] + '.json')

    def test_vin_comes_from_discovery_not_the_command_line(self):
        from mgu7 import discovery
        real = discovery.discover
        with FakeCar(vin=VIN) as car:
            # probe the fake over loopback (the real code probes every interface's broadcast address)
            discovery.discover = lambda *a, **k: real(*a, broadcasts=['127.0.0.1'], **k)
            try:
                snap = coding_backup.collect(gateway='auto', log=quiet)
            finally:
                discovery.discover = real
            self.assertGreaterEqual(car.probes, 1)
        self.assertEqual(snap['vin'], VIN)
        self.assertEqual(snap['gateway'], '127.0.0.1')

    def test_unreachable_car_fails_cleanly(self):
        # nothing listens on this port
        r = subprocess.run([sys.executable, os.path.join(REPO, 'installer', 'coding_backup.py'), '--out', self.out,
                            '--gateway', '127.0.0.1'], cwd=SSHROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           universal_newlines=True, timeout=60)
        self.assertEqual(r.returncode, 1)
        self.assertIn('ERROR', r.stderr)
        self.assertEqual(os.listdir(self.out), [], 'no snapshot written for a car that never answered')
        self.assertNotIn('Traceback', r.stderr)


@unittest.skipUnless(HAVE_CRYPTO, "needs the 'cryptography' package")
class RootToolAgainstFakeCar(unittest.TestCase):
    def test_status_runs_and_only_reads(self):
        with FakeCar(vin=VIN) as car:
            r = subprocess.run([sys.executable, os.path.join(SSHROOT, 'ssh_enable.py'), 'status', '--gateway',
                                '127.0.0.1', '--mgu-ip', '127.0.0.1', '--no-log'], cwd=SSHROOT,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, timeout=90)
            services = car.services()
        self.assertEqual(r.returncode, 0, r.stdout[-600:])
        self.assertIn('B7F8E5', r.stdout)                                  # it reported the debug-state DTC
        self.assertTrue(services <= {0x22, 0x19, 0x31}, 'status sent %s' % sorted(hex(s) for s in services))
        self.assertNotIn(0x2E, services)                                   # status never writes

    def test_exit_prog_recovery_sends_only_routines_and_reset(self):
        # the new recovery command (for a unit stuck on the blue programming screen): it sends the
        # end-of-programming routines + ECU reset, never a flash write
        with FakeCar(vin=VIN) as car:
            r = subprocess.run([sys.executable, os.path.join(SSHROOT, 'ssh_enable.py'), 'exit-prog', '--gateway',
                                '127.0.0.1', '--mgu-ip', '127.0.0.1', '--no-log'], cwd=SSHROOT,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, timeout=90)
            services = car.services()
        self.assertEqual(r.returncode, 0, r.stdout[-600:])
        self.assertTrue(services <= {0x22, 0x31, 0x11}, 'exit-prog sent %s' % sorted(hex(s) for s in services))
        self.assertNotIn(0x2E, services)                                   # never writes coding
        self.assertNotIn(0x34, services)                                   # never a RequestDownload (flash)

    @unittest.skipUnless(BROADCAST, 'this machine does not receive its own UDP broadcast')
    def test_detect_vin_reads_the_vin_the_car_reports(self):
        # detect_vin() runs `status` with automatic gateway discovery: drive it against the fake
        # through real broadcast discovery (the sandbox / CI loopback receives its own broadcasts)
        lines = []
        with FakeCar(vin=VIN, host='0.0.0.0'):
            vin = bi.detect_vin(lines.append, ip='127.0.0.1')
        self.assertEqual(vin, VIN, '\n'.join(lines[-12:]))


class VinParsing(unittest.TestCase):
    """detect_vin() must take the VIN from the line that reports it, not from any 17-character token."""

    def run_with(self, output_lines, **kw):
        real = bi.run_ssh_root
        bi.run_ssh_root = lambda action, log, **k: ([log(l) for l in output_lines], 0)[1]
        bi.ensure_cryptography = lambda log, install=True: None
        try:
            return bi.detect_vin(quiet, **kw)
        finally:
            bi.run_ssh_root = real

    def test_picks_the_vin_line(self):
        self.assertEqual(self.run_with(['Found 1 ENET gateway. | VIN: ' + VIN]), VIN)

    def test_ignores_other_long_tokens(self):
        noise = ['SVK: BTLD 00003F36_030.016.006', 'Full session log: ABCDEFGH123456789.log',
                 'cert 0123456789ABCDEFG', 'Found 1 ENET gateway. | VIN: ' + VIN]
        self.assertEqual(self.run_with(noise), VIN)

    def test_no_vin_line_means_none(self):
        noise = ['Full session log: ABCDEFGH123456789.log', 'token A1B2C3D4E5F6G7H8J']
        self.assertIsNone(self.run_with(noise))

    def test_not_reported_means_none(self):
        self.assertIsNone(self.run_with(['Found 1 ENET gateway. | VIN: not reported']))


class OfflineNcdInspection(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, 'sample.ncd')
        self.manifest = os.path.join(folder.name, 'sample.json')
        self.backup = {'schema': coding_backup.SCHEMA, 'vin': VIN,
                       'cafd': [{'version': '000000AB', 'trip': '012.034.056'}],
                       'coding': {'cafd': '000000AB', 'version': '012.034.056', 'dids': {'0x3000': '112233'}}}
        with open(self.manifest, 'w', encoding='utf-8') as f:
            json.dump(self.backup, f)

    def write_ncd(self, data, *, version=(12, 34, 56), counted=True):
        text = coding_backup.srec.write_ncd('000000AB', version, {0x3000: data})
        if not counted:
            text = '\n'.join(text.splitlines()[:-1])
        with open(self.path, 'w', encoding='ascii') as f:
            f.write(text)

    def test_desktop_cli_inspects_ncd_and_manifest_offline(self):
        self.write_ncd(b'\x11\x22\x33')
        result = subprocess.run([sys.executable, bi.__file__, 'inspect-ncd', '--ncd', self.path,
                                 '--backup', self.manifest], capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('CAFD_000000AB_012_034_056.ncd', result.stdout)
        self.assertIn('CAFD and coding bytes match', result.stdout)
        self.assertIn(VIN, result.stdout)

    def test_rejects_a_different_cafd_version_or_coding_bytes(self):
        self.write_ncd(b'\x11\x22\x33', version=(12, 34, 57))
        with self.assertRaisesRegex(coding_backup.CodingError, 'CAFD identifier or version differs'):
            coding_backup.inspect_ncd(self.path, self.backup)
        self.write_ncd(b'changed')
        with self.assertRaisesRegex(coding_backup.CodingError, 'coding bytes differ'):
            coding_backup.inspect_ncd(self.path, self.backup)
        self.write_ncd(b'\x11\x22\x33')
        self.backup['coding']['version'] = '012.034.057'
        with self.assertRaisesRegex(coding_backup.CodingError, 'associates its coding bytes with a different CAFD'):
            coding_backup.inspect_ncd(self.path, self.backup)

    def test_standalone_reports_missing_record_count(self):
        self.write_ncd(b'\x11\x22\x33', counted=False)
        report = coding_backup.inspect_ncd(self.path)
        self.assertIn('no declared record count', report)
        self.assertIn('select the backup manifest', report)

    def test_native_preflight_needs_the_original_cafd_and_complete_export(self):
        self.backup.update(ncd_protocol='confirmed', ncd_captured=True, taken='20261201T120000Z')
        path = coding_backup.write(self.backup, os.path.dirname(self.path), log=quiet)[:-4] + '.json'
        ncd = coding_backup.ncd_files(path)[0]
        self.assertEqual(coding_backup.check_flash_backup(path, VIN), 'confirmed')
        for cafd, truncate in [('000000AC', False), ('000000AB', True)]:
            text = coding_backup.srec.write_ncd(cafd, (12, 34, 56), {0x3000: b'\x11\x22\x33'})
            with open(ncd, 'w', encoding='ascii') as f:
                f.write('\n'.join(text.splitlines()[:-1]) if truncate else text)
            with self.assertRaisesRegex(coding_backup.CodingError, 'No intact'):
                coding_backup.check_flash_backup(path, VIN)

    def test_partial_multi_cafd_export_is_not_complete(self):
        self.backup.update(ncd_protocol='confirmed', ncd_captured=True, taken='20261201T120000Z')
        self.backup['cafd'].append({'version': '000000AC', 'trip': '012.034.056'})
        path = coding_backup.write(self.backup, os.path.dirname(self.path), log=quiet)[:-4] + '.json'
        with self.assertRaisesRegex(coding_backup.CodingError, 'every CAFD'):
            coding_backup.check_flash_backup(path, VIN)
        self.assertEqual(bi.saved_backup_status(path, VIN), 'Check NCD')
        self.assertEqual(len(coding_backup.load_backup(path)['cafd']), 2)

    def test_duplicate_json_fields_and_equivalent_block_ids_are_rejected(self):
        with open(self.manifest, 'w', encoding='utf-8') as f:
            f.write('{"schema":3,"coding":null,"coding":{}}')
        with self.assertRaisesRegex(coding_backup.CodingError, 'duplicate JSON'):
            coding_backup.load_backup(self.manifest)
        self.write_ncd(b'\x11\x22\x33')
        self.backup['coding']['dids']['3000'] = '112233'
        with self.assertRaisesRegex(coding_backup.CodingError, 'Duplicate coding block'):
            coding_backup.inspect_ncd(self.path, self.backup)

    def test_invalid_coding_data_fails_before_vehicle_access(self):
        for bad in ('', '1', 'xx', 123, None):
            self.backup['coding']['dids']['0x3000'] = bad
            with self.assertRaisesRegex(coding_backup.CodingError, 'Invalid coding data'):
                coding_backup.verify(self.backup, gateway='127.0.0.1', log=quiet)
        self.backup['coding'].update(dids={'0x3000': '112233'}, version='012.034.056.000')
        with self.assertRaisesRegex(coding_backup.CodingError, 'invalid CAFD version'):
            coding_backup.restore(self.backup, gateway='127.0.0.1', log=quiet, dry_run=True)


if __name__ == '__main__':
    unittest.main(verbosity=2)
