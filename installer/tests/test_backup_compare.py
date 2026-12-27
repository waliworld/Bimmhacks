"""Exercise the offline comparison without a car, network or customer files."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import backup_compare
import srec


class BackupComparison(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.left = Path(folder.name) / 'a.ncd'
        self.right = Path(folder.name) / 'b.NCD'
        self.ncd = srec.write_ncd('00000123', (1, 2, 3), {0x3000: b'ab', 0x3001: b'cd'})
        self.left.write_bytes(self.ncd.encode('ascii'))

    def check(self):
        return backup_compare.compare(self.left, self.right)

    def test_equal_values_ignore_line_endings_and_leave_files_alone(self):
        self.right.write_bytes(self.ncd.replace('\r\n', '\n').encode('ascii'))
        originals = [file.read_bytes() for file in (self.left, self.right)]
        self.assertTrue(self.check().matched)
        self.assertEqual(originals, [file.read_bytes() for file in (self.left, self.right)])

    def test_comparison_detects_all_three_kinds_of_difference(self):
        self.right.write_text(srec.write_ncd('00000123', (1, 2, 3), {0x3000: b'ax', 0x3002: b'xy'}))
        result = self.check()
        self.assertFalse(result.matched)
        self.assertIn('1 changed, 1 missing and 1 additional', result.detail)

    def test_wrong_cafd_or_version(self):
        for identifier, version in (('00000456', (1, 2, 3)), ('00000123', (1, 2, 4))):
            self.right.write_text(srec.write_ncd(identifier, version, {0x3000: b'ab', 0x3001: b'cd'}))
            self.assertIn('Different CAFD', self.check().headline)

    def test_no_count_never_confirms_success(self):
        self.right.write_text('\n'.join(self.ncd.splitlines()[:-1]))
        self.assertFalse(self.check().matched)
        self.assertIn('record count', self.check().detail)

    def test_rejects_corruption_empty_and_same_file(self):
        with self.assertRaisesRegex(ValueError, 'same file'):
            backup_compare.compare(self.left, self.left)
        for content in ('', 'invalid', self.ncd.replace('6162', '6364'),
                        srec.write_ncd('FFFFFFFF', (1, 2, 3), {0x3000: b'x'})):
            self.right.write_text(content)
            with self.assertRaises(ValueError):
                self.check()

    def test_unlike_file_types_and_binary_comparison(self):
        self.right = self.right.with_suffix('.zip')
        data = b'a' * (1024 * 1024 + 1)
        self.right.write_bytes(data)
        with self.assertRaisesRegex(ValueError, 'two NCD'):
            self.check()
        self.left = self.left.with_suffix('.zip')
        self.left.write_bytes(data)
        self.assertTrue(self.check().matched)
        self.right.write_bytes(data[:-1])
        self.assertFalse(self.check().matched)


if __name__ == '__main__':
    unittest.main()
