"""Offline Tk integration tests. Run on a desktop or under xvfb-run."""
import io
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bimmhacks_installer as app
import coding_backup as cb

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
except ImportError:
    tk = None


def widgets(parent):
    for child in parent.winfo_children():
        yield child
        yield from widgets(child)


class Version(unittest.TestCase):
    def test_version_matches_the_guides_and_cli(self):
        for guide in ('README.md', 'CLIENT-GUIDE.md'):
            with self.subTest(guide=guide):
                text = (Path(__file__).resolve().parents[2] / guide).read_text(encoding='utf-8')
                self.assertIn('v' + app.VERSION, text.split('\n\n')[1])
        with patch('sys.stdout', new_callable=io.StringIO) as output, self.assertRaises(SystemExit) as done:
            app.main(['--version'])
        self.assertEqual(done.exception.code, 0)
        self.assertEqual(output.getvalue().strip(), 'Bimmhacks ' + app.VERSION)


@unittest.skipUnless(tk and (sys.platform in ('win32', 'darwin') or os.getenv('DISPLAY')), 'Tk display required')
class Desktop(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for mock in (patch.object(app, 'CONFIG', str(Path(tmp.name) / 'config.json')),
                     patch.object(app, 'CODING_BACKUP_DIR', tmp.name),
                     patch.object(app, 'coding_write_ready', return_value=False),
                     patch.object(app, 'coding_signer_configured', return_value=False),
                     patch.dict(os.environ, BIMMHACKS_ASSISTANCE_URL='https://support.example.org')):
            mock.start()
            self.addCleanup(mock.stop)

    def open_window(self, run):
        def exercise(root):
            def close():
                for timer in root.tk.splitlist(root.tk.call('after', 'info')):
                    root.after_cancel(timer)
                root.destroy()

            self.addCleanup(close)
            self.root = root
            errors = []
            root.report_callback_exception = lambda *args: errors.append(args)
            root.geometry('1170x880+0+0')
            root.update()
            self.tabs = [w for w in widgets(root) if isinstance(w, tk.Label) and w.cget('cursor') == 'hand2']
            self.vin = next(w for w in widgets(root) if isinstance(w, ttk.Entry))
            run()
            self.assertFalse(errors)
        with patch.object(tk.Tk, 'mainloop', exercise):
            app.run_gui()

    def control(self, name):
        return next(w for w in widgets(self.root) if isinstance(w, (ttk.Button, ttk.Checkbutton))
                    and w.cget('text') == name)

    def tab(self, index):
        self.tabs[index].event_generate('<Button-1>')
        self.root.update()

    def wait_for_dialog(self, dialog):
        end = time.monotonic() + 3
        while not dialog.called and time.monotonic() < end:
            self.root.update()
            time.sleep(.01)
        dialog.assert_called_once()

    def test_unavailable_restore_offers_only_backup_without_store_dependencies(self):
        def check():
            self.vin.insert(0, 'WBA12345678901234')
            next(w for w in widgets(self.root) if isinstance(w, ttk.Combobox)).current(0)
            with patch.object(app, 'find_node', return_value=None) as node, \
                    patch.object(app, 'find_ssh', return_value=None) as ssh, \
                    patch.object(app, 'do_full_setup', return_value=app.Done('NCD checked')) as setup, \
                    patch.object(messagebox, 'askokcancel', return_value=False) as confirm, \
                    patch.object(messagebox, 'showerror') as error, \
                    patch.object(messagebox, 'showwarning') as warning:
                self.control('Run all').invoke()
                setup.assert_not_called()
                self.assertIn('Back up only', confirm.call_args[0][0])
                self.assertIn('Automatic restore is unavailable', confirm.call_args[0][1])
                confirm.return_value = True
                self.control('Run all').invoke()
                self.wait_for_dialog(warning)
                setup.assert_called_once()
                self.assertEqual(setup.call_args[0][3], ['backup'])
                self.assertIn('NCD checked', warning.call_args[0][1])
                self.assertIn('Backup only', warning.call_args[0][1])
                error.assert_not_called()
                node.assert_not_called()
                ssh.assert_not_called()
        self.open_window(check)

    def save_backup(self, log, taken='20261130T120000Z', data='abcd', **kwargs):
        snap = {'schema': cb.SCHEMA, 'vin': 'WBA12345678901234', 'taken': taken,
                'ncd_captured': True, 'ncd_protocol': 'confirmed',
                'cafd': [{'version': '000000AB', 'trip': '001.002.003'}],
                'coding': {'cafd': '000000AB', 'version': '001.002.003', 'dids': {'0x3000': data}}}
        return cb.write(snap, app.CODING_BACKUP_DIR, log=log)

    def test_recovery_opens_with_saved_backups_and_verifies_the_selected_original(self):
        original = self.save_backup(lambda _: None, '20260101T000000Z', 'aabb')[:-4] + '.json'
        self.save_backup(lambda _: None, '20260201T000000Z', 'bbcc')

        def check():
            self.vin.insert(0, 'WBA12345678901234')
            self.control('Flash and enable SSH').invoke()
            table = next(w for w in widgets(self.root) if isinstance(w, ttk.Treeview) and w.winfo_viewable())
            table.selection_set(table.get_children()[-1])
            with patch.object(app, 'do_backup_coding', side_effect=self.save_backup), \
                    patch.object(app, 'find_ssh', return_value='test'), patch.object(app, 'find_node', return_value='test'), \
                    patch.object(app, 'newest_enrolled_key', return_value='test'), patch.object(app, 'ip_from_key'), \
                    patch.object(app, 'coding_mode', return_value='signer'), patch.object(app, 'do_root') as flash, \
                    patch.object(app, 'do_restore_coding', return_value=0) as restore, \
                    patch.object(app, 'do_verify_coding', return_value=True) as verify, \
                    patch.object(app, 'do_restart_head_unit') as restart, patch.object(app, 'do_store_install') as store, \
                    patch.object(messagebox, 'askokcancel', return_value=True) as confirm, \
                    patch.object(messagebox, 'showinfo') as info, patch.object(messagebox, 'showerror') as error, \
                    patch.object(messagebox, 'showwarning') as warning:
                self.control('Run all').invoke()
                self.wait_for_dialog(info)
                warning.assert_not_called()
                error.assert_not_called()
                flash.assert_not_called()
                self.assertIn(Path(original).name, confirm.call_args[0][1])
                self.assertEqual(restore.call_args[0][1], original)
                self.assertEqual(verify.call_args[0][1], original)
                restart.assert_called_once()
                store.assert_called_once()
                self.assertIn('verified after restart', info.call_args[0][1])
                self.assertEqual(len(table.get_children()), 3)
        with patch.object(app, 'coding_write_ready', return_value=True):
            self.open_window(check)

    def test_store_prerequisite_failure_still_allows_a_checked_backup(self):
        vin = 'WBA12345678901234'

        def check():
            self.vin.insert(0, vin)
            self.control('Flash and enable SSH').invoke()
            self.control('Restore saved coding').invoke()
            with patch.object(app, 'find_node', return_value=None), \
                    patch.object(app, 'do_backup_coding', side_effect=self.save_backup) as backup, \
                    patch.object(app, 'do_store_install') as store, \
                    patch.object(app, 'do_root') as flash, \
                    patch.object(app, 'do_restore_coding') as restore, \
                    patch.object(messagebox, 'askokcancel', return_value=True) as confirm, \
                    patch.object(messagebox, 'showerror') as error, \
                    patch.object(messagebox, 'showwarning') as warning:
                self.control('Run all').invoke()
                self.wait_for_dialog(warning)
                self.assertIn('Node.js', confirm.call_args[0][1])
                self.assertIn('NCD checked', warning.call_args[0][1])
                backup.assert_called_once()
                self.assertEqual(backup.call_args[1]['vin'], vin)
                flash.assert_not_called()
                restore.assert_not_called()
                store.assert_not_called()
                error.assert_not_called()
                table = next(w for w in widgets(self.root) if isinstance(w, ttk.Treeview))
                item, = table.get_children()
                self.assertEqual(table.set(item, 'data'), 'full')
        self.open_window(check)

    def test_file_comparison_opens_without_a_vehicle(self):
        def check():
            with patch.object(app, '_run_coding') as vehicle:
                self.control('Compare files…').invoke()
                self.root.update()
                self.assertFalse(any(isinstance(w, tk.Toplevel) for w in self.root.winfo_children()))
                self.assertFalse(self.vin.winfo_viewable())
                self.assertFalse(self.control('Clear').winfo_viewable())
                run = self.control('Compare files')
                self.assertTrue(run.winfo_viewable() and run.instate(['disabled']))
                files = [Path(app.CODING_BACKUP_DIR, name) for name in ('original.zip', 'current.zip')]
                for path in files:
                    path.write_bytes(b'same content')
                selectors = [w for w in widgets(self.root) if isinstance(w, ttk.Button) and w['text'] == 'Choose file…']
                with patch.object(filedialog, 'askopenfilename', side_effect=[str(p) for p in files]):
                    for choose in selectors:
                        choose.invoke()
                self.assertFalse(run.instate(['disabled']))
                run.invoke()
                deadline = time.monotonic() + 3
                while run.instate(['disabled']) and time.monotonic() < deadline:
                    self.root.update()
                    time.sleep(.01)
                self.assertTrue(any(isinstance(w, ttk.Label) and w['text'] == 'Identical files'
                                    for w in widgets(self.root)))
                self.control('Clear files').invoke()
                self.assertTrue(run.instate(['disabled']))
                self.assertEqual(sum(w['text'] == 'No file selected' for w in widgets(self.root)
                                     if isinstance(w, ttk.Label)), 2)
                with patch.object(filedialog, 'askopenfilename', side_effect=[str(p) for p in files]):
                    for choose in selectors:
                        choose.invoke()
                self.assertFalse(run.instate(['disabled']))
                self.control('Back to One-click').invoke()
                self.root.update()
                self.assertTrue(self.vin.winfo_viewable())
                self.vin.insert(0, 'WBA12345678901234')
                self.control('Compare files…').invoke()
                self.root.update()
                self.assertTrue(run.instate(['disabled']))
                vehicle.assert_not_called()
        self.open_window(check)

    @patch.object(app, '_open_url')
    def test_dme_uses_only_public_links_and_never_sends_the_vin(self, launch):
        def check():
            self.vin.insert(0, 'WBA12345678901234')
            with patch.object(app, '_run_coding') as vehicle:
                self.tab(5)
                launch.assert_not_called()
                self.control('Open BMW TIS').invoke()
                launch.assert_called_once_with('https://bmwtechinfo.bmwgroup.com/tisUI/')
                region = next(w for w in widgets(self.root) if isinstance(w, ttk.Combobox) and w.winfo_viewable())
                region.current(1)
                region.event_generate('<<ComboboxSelected>>')
                self.root.update()
                self.control('Check prices').invoke()
                launch.assert_called_with('https://aos.bmwgroup.com/price-list')
                self.control('Open BMW AOS').invoke()
                launch.assert_called_with('https://aos.bmwgroup.com/')
                vehicle.assert_not_called()
        self.open_window(check)

    def test_report_comparison_resets_on_vin_change(self):
        def check():
            self.tab(4)
            files = []
            for k, faults in enumerate([['P0301', 'P0302'], ['P0302', 'P0303']]):
                path = Path(app.CODING_BACKUP_DIR, '%d.json' % k)
                path.write_text(json.dumps({'vin': 'WBA12345678901234', 'module': 'DME', 'dtcs': faults}))
                files.append(str(path))
            with patch.object(filedialog, 'askopenfilename', side_effect=files), \
                    patch.object(app, '_run_coding') as vehicle:
                self.control('Open first report…').invoke()
                self.control('Open second report…').invoke()
                table = next(w for w in widgets(self.root) if isinstance(w, ttk.Treeview) and w.winfo_viewable())
                self.assertEqual([table.set(k, 'status') for k in table.get_children()], ['New', 'In both', 'Only in first'])
                self.tab(0)
                self.vin.insert(0, 'WBA12345678901235')
                self.assertFalse(table.get_children())
                self.assertTrue(self.control('Open second report…').instate(['disabled']))
                vehicle.assert_not_called()
        self.open_window(check)

    def test_view_faults_and_failed_replacement(self):
        vin = 'WBA12345678901234'
        cb.write({'tool': 'bimmhacks coding backup', 'schema': cb.SCHEMA, 'vin': vin, 'arch': 'id7',
                  'taken': '20261201T123000Z', 'cafd': [], 'dtcs': ['480A01'], 'ncd_captured': False},
                 app.CODING_BACKUP_DIR, log=lambda _: None)

        def check():
            def visible():
                return ' '.join(str(w.cget('text')) for w in widgets(self.root)
                                if isinstance(w, (tk.Label, ttk.Label)) and w.winfo_viewable())

            def table():
                return next(w for w in widgets(self.root) if isinstance(w, ttk.Treeview) and w.winfo_viewable())

            def codes():
                view = table()
                return {view.set(i, 'code') for i in view.get_children()}

            self.vin.insert(0, vin)
            table().selection_set(table().get_children()[0])
            self.control('View faults').invoke()
            self.root.update()
            self.assertEqual(codes(), {'480A01'})
            self.assertIn('MGU', visible())
            self.assertNotIn(vin, visible())
            self.assertFalse(self.vin.winfo_viewable())
            self.assertFalse(self.control('Clear').winfo_viewable())
            later = Path(app.CODING_BACKUP_DIR, vin + '.txt')
            second = self.control('Open second report…')
            with patch.object(filedialog, 'askopenfilename', return_value=str(later)):
                later.write_text('Module: MGU\nVIN: %s\nDTCs: 1234AB' % vin)
                second.invoke()
                self.root.update()
                self.assertEqual(codes(), {'480A01', '1234AB'})
                self.assertNotIn(vin, visible())
                with patch.object(messagebox, 'showerror') as error:
                    later.write_text('Module: DME\nVIN: %s\nDTCs: P0300' % vin)
                    second.invoke()
                    self.assertIn('modules differ', error.call_args.args[1])
                    self.assertEqual(codes(), {'480A01'})
                    later.write_text('Module: MGU\nVIN: WBA12345678901235\nDTCs: P0300')
                    second.invoke()
                    self.assertIn('Vehicle details', error.call_args.args[1])
                    self.assertEqual(codes(), {'480A01'})
                    later.write_text('Module: MGU\nVIN: %s' % vin)
                    self.control('Open first report…').invoke()
                    self.root.update()
                    self.assertIn('unknown', visible())
                    self.assertTrue(second.instate(['disabled']))
                    self.assertFalse(codes())
                self.control('Clear reports').invoke()
                self.root.update()
                self.assertIn('No report selected', visible())
        with patch.object(app, '_run_coding') as vehicle, patch.object(app, '_open_url') as browser:
            self.open_window(check)
            vehicle.assert_not_called()
            browser.assert_not_called()

    def test_wrap_width_is_independent_of_text_length(self):
        def check():
            # The former 477/478 px oscillation was caused by labels requesting a
            # different column width after each reflow.
            from desktop_ui import wrapped
            frame = tk.Frame(self.root)
            frame.place(x=0, y=0, width=478, height=220)
            label = wrapped(frame, 'Select the original backup for recovery. ' * 6, padx=0)
            widths = set()
            for allocated in (477, 478, 825, 836, 477):
                frame.place_configure(width=allocated)
                self.root.update()
                self.assertEqual(label.winfo_width(), allocated)
                widths.add(label.winfo_reqwidth())
            self.assertEqual(len(widths), 1)
        self.open_window(check)

    def test_help_navigation_and_privacy(self):
        def tour():
            self.assertIn('v' + app.VERSION, self.root.title())
            self.assertTrue(any(isinstance(w, tk.Label) and w['text'] == 'v' + app.VERSION
                                for w in widgets(self.root)))
            self.assertEqual([t['text'] for t in self.tabs], [
                'One-click', 'Compare files', 'Root access', 'App Store', 'OBD Reports', 'DME Services', 'Credits', 'Remote Assistance'])
            self.control('Get help from a technician').invoke()
            self.root.update()
            self.assertFalse(self.vin.winfo_viewable())
            self.assertFalse(self.control('Clear').winfo_viewable())
            with patch.object(app, '_open_url') as launch:
                for label, path in [('Windows setup', '/windows'), ('Customer portal', '/'),
                                    ('Technician portal', '/technician')]:
                    self.control(label).invoke()
                    launch.assert_called_with('https://support.example.org' + path)
            for size in ('720x540', '1170x880'):
                self.root.geometry(size)
                for index, tab in enumerate(self.tabs):
                    self.tab(index)
                    self.assertEqual(self.vin.winfo_viewable(), tab['text'] in ('One-click', 'Root access', 'App Store'))
                    for w in widgets(self.root):
                        if isinstance(w, (ttk.Button, ttk.Checkbutton)) and w.winfo_viewable():
                            self.assertGreaterEqual(w.winfo_width() + 2, w.winfo_reqwidth(), w.cget('text'))
            self.tab(0)
            self.assertTrue(self.control('Clear').winfo_viewable())
            self.assertTrue(self.control('Back up coding (required)').instate(['selected', 'disabled']))
        self.open_window(tour)

    def test_backup_confirmation_clears_on_vin_change_and_failure(self):
        def check():
            self.tab(2)
            box = self.control('I have a coding backup for this vehicle')
            box.invoke()
            self.assertTrue(box.instate(['selected']))
            self.vin.insert(0, 'WBA12345678901234')
            self.assertTrue(box.instate(['!selected']))
            box.invoke()
            with patch.object(app, 'do_preflight_backup', side_effect=app.InstallerError('Incomplete')), \
                    patch.object(messagebox, 'showerror') as error, patch.object(messagebox, 'showinfo') as info:
                self.control('Read-only backup').invoke()
                self.assertTrue(self.vin.instate(['readonly']))
                self.wait_for_dialog(error)
                error.assert_called_once_with('Bimmhacks', 'Incomplete')
                info.assert_not_called()
            self.assertTrue(box.instate(['!selected']))
            self.assertTrue(self.vin.instate(['!readonly']))
        self.open_window(check)


if __name__ == '__main__':
    unittest.main()
