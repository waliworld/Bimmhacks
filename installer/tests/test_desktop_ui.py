"""Offline Tk integration tests. Run on a desktop or under xvfb-run."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bimmhacks_installer as app

try:
    import tkinter as tk
    from tkinter import messagebox, ttk
except ImportError:
    tk = None


def widgets(parent):
    for child in parent.winfo_children():
        yield child
        yield from widgets(child)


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

    def test_help_navigation_and_privacy(self):
        def tour():
            self.assertEqual(len(self.tabs), 5)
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
                for index in range(5):
                    self.tab(index)
                    self.assertEqual(self.vin.winfo_viewable(), index < 3)
                    for w in widgets(self.root):
                        if isinstance(w, (ttk.Button, ttk.Checkbutton)) and w.winfo_viewable():
                            self.assertGreaterEqual(w.winfo_width() + 2, w.winfo_reqwidth(), w.cget('text'))
            self.tab(0)
            self.assertTrue(self.control('Clear').winfo_viewable())
            self.assertTrue(self.control('Back up coding (required)').instate(['selected', 'disabled']))
        self.open_window(tour)

    def test_backup_confirmation_clears_on_vin_change_and_failure(self):
        def check():
            self.tab(1)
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
                end = time.monotonic() + 3
                while not error.called and time.monotonic() < end:
                    self.root.update()
                    time.sleep(.01)
                error.assert_called_once_with('Bimmhacks', 'Incomplete')
                info.assert_not_called()
            self.assertTrue(box.instate(['!selected']))
            self.assertTrue(self.vin.instate(['!readonly']))
        self.open_window(check)


if __name__ == '__main__':
    unittest.main()
