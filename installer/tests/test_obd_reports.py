"""Offline reports use simulated VINs and saved JSON only."""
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
        first = self.load({'vehicle': {'VIN': VIN.lower(), 'Engine': 'B58', 'chassis': 'G20',
                                      'Generation': 'G', 'PRG': 'Demo'},
                           'fault_codes': ['P0123', 'p0123', {'code': 'ab0001'}]})
        self.assertEqual([first[k] for k in reports.FIELDS], [VIN, 'B58', 'G20', 'G', 'Demo'])
        later = self.load({'vin': VIN, 'dtcs': ['P0123', 'P0100']})
        self.assertEqual(reports.compare_reports(first, later),
                         [('New', {'P0100'}), ('In both', {'P0123'}), ('Only in first', {'AB0001'})])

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
