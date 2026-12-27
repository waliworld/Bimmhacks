"""Offline reports use simulated VINs and saved TXT and JSON only."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import obd_reports as reports

VIN = 'WBA12345678901234'


class Reports(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name, 'Rapport véhicule.json')

    def load(self, data):
        content = json.dumps(data).encode('utf-8-sig')
        self.path.write_bytes(content)
        result = reports.load_report(self.path)
        self.assertEqual(self.path.read_bytes(), content)
        return result

    def test_vehicle_and_combined_fault_formats(self):
        first = self.load({'vehicle': {'module': 'DME', 'VIN': VIN.lower(), 'Engine': 'B58', 'chassis': 'G20',
                                      'Generation': 'G', 'PRG': 'Demo'},
                           'fault_codes': ['P0123', 'p0123', {'code': 'ab0001'}]})
        self.assertEqual([first[k] for k in reports.FIELDS], [VIN, 'B58', 'G20', 'G', 'Demo'])
        later = self.load({'vin': VIN, 'module': 'DME', 'dtcs': ['P0123', 'P0100']})
        self.assertEqual(reports.compare_reports(first, later),
                         [('New', {'P0100'}), ('In both', {'P0123'}), ('Only in first', {'AB0001'})])

    def test_text_scan_and_nested_json_compare(self):
        txt = self.path.with_suffix('.TXT')
        content = ('\ufeffECU=dme\nVIN: ' + VIN + '\nEngine code: B58\nChassis code: G20\n'
                   'DME generation: Gen 2\nProgram ID: Demo-01\nDTC: P0300\nDTC: 480a01\nDTC: P0300')
        txt.write_bytes(content.encode())
        first = reports.load_report(txt)
        self.assertEqual(txt.read_bytes(), content.encode())
        self.assertEqual(first['module'], 'DME')
        self.assertEqual(first['prg'], 'Demo-01')
        current = self.load({'vehicle': {'vin': VIN, 'module': 'DME'}, 'faults': [{'code': 'P0300'}]})
        self.assertEqual(reports.compare_reports(first, current),
                         [('New', set()), ('In both', {'P0300'}), ('Only in first', {'480A01'})])

    def test_mixed_or_unknown_modules_cannot_be_compared(self):
        first = self.load({'vin': VIN, 'module': 'DME', 'dtcs': ['P0300']})
        for details in ({'module': 'MGU'}, {'tool': 'bimmhacks coding backup'}, {},
                        {'module': 'UNKNOWN'}, {'module': 'N/A'}):
            with self.subTest(details=details):
                second = self.load(dict(details, vin=VIN, dtcs=['480A01']))
                with self.assertRaisesRegex(ValueError, 'module'):
                    reports.compare_reports(first, second)

    def test_nested_conflicts_and_unrecognized_codes(self):
        for report in ({'vehicle': {'ECU': 'MGU'}}, {'ecu': 'MGU'}, {'tool': 'bimmhacks coding backup'},
                       {'dtcs': [{'code': 'P0123', 'module': 'MGU'}]}, {'dtcs': ['Unknown']},
                       {'dtcs': ['P12345']}, {'dtcs': ['P0100'] * 5001}):
            with self.subTest(report=str(report)[:48]), self.assertRaises(ValueError):
                self.load(dict({'vin': VIN, 'module': 'DME', 'dtcs': []}, **report))

    def test_partial_metadata_can_be_viewed_but_never_compared(self):
        for data in ({'engine': 'B58'}, {'dtcs': ['P0123']}, {'module': 'DME', 'vin': VIN},
                     {'tool': 'bimmhacks coding backup', 'vin': VIN, 'dtcs': None}):
            report = self.load(data)
            self.assertTrue(reports.missing_data(report))
            with self.assertRaises(ValueError):
                reports.compare_reports(report, report)

    def test_plain_text_none_and_invalid_inputs(self):
        path = self.path.with_suffix('.txt')
        path.write_text('DTCs: none')
        self.assertEqual(reports.load_report(path)['codes'], set())
        for value in ('VIN: BAD', 'DTC: none\nDTC: P0300', 'DTC: P0300\n' * 5001,
                      'Module: DME\nECU: MGU', 'Engine: ' + VIN, 'DTCs: P0100\x00', 'DTCs: '):
            path.write_text(value)
            with self.assertRaises(ValueError):
                reports.load_report(path)
        other = self.path.with_suffix('.bin')
        other.write_text('Module: DME')
        with self.assertRaises(ValueError):
            reports.load_report(other)

    def test_explicit_empty_and_missing_are_distinct(self):
        old = self.load({'tool': 'bimmhacks coding backup', 'vin': VIN, 'dtcs': ['480A01']})
        self.assertEqual(old['module'], 'MGU')
        second = self.load({'vin': VIN, 'module': 'mgu', 'dtcs': []})
        self.assertEqual(reports.compare_reports(old, second)[2][1], {'480A01'})
        partial = self.load({'vin': VIN, 'module': 'MGU'})
        self.assertIsNone(partial['codes'])
        with self.assertRaisesRegex(ValueError, 'not recorded'):
            reports.compare_reports(old, partial)

    def test_missing_codes_do_not_mean_no_faults(self):
        for case in ({}, {'dtcs': None}, {'faults': 'P0010'}, {'faults': [], 'dtcs': []},
                     {'dtcs': [1]}, {'dtcs': [{}]}, {'dtcs': ['\n']}):
            with self.subTest(case=case), self.assertRaises(ValueError):
                self.load(dict(case, vin=VIN))
        self.assertEqual(self.load({'vin': VIN, 'faults': []})['codes'], set())

    def test_reject_invalid_or_conflicting_vins(self):
        for vin in ('', VIN + '1', 'WBI12345678901234', 'WBQ12345678901234', 'WBO12345678901234'):
            with self.subTest(vin=vin), self.assertRaises(ValueError):
                self.load({'vin': vin, 'dtcs': []})
        other = VIN[:-1] + '5'
        with self.assertRaises(ValueError):
            self.load({'vin': VIN, 'vehicle': {'vin': other}, 'dtcs': []})
        with self.assertRaisesRegex(ValueError, 'VINs differ'):
            reports.compare_reports(self.load({'vin': VIN, 'dtcs': []}), self.load({'vin': other, 'dtcs': []}))

    def test_reject_ambiguous_and_oversized_files(self):
        for data in (b'{"vin":"x","VIN":"y","dtcs":[]}', b'{', b'[]', b'a' * (reports.MAX_SIZE + 1)):
            self.path.write_bytes(data)
            with self.assertRaises(ValueError):
                reports.load_report(self.path)


if __name__ == '__main__':
    unittest.main()
