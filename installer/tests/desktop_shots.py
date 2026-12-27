#!/usr/bin/env python3
"""Screenshots of the Bimmhacks MGU Tool window (developer tool, not shipped):

    xvfb-run -a -s "-screen 0 1200x1320x24" python3 installer/tests/desktop_shots.py

Needs Tk (python3-tk), Xvfb and ImageMagick (`import`; `convert`/`montage` optional). Nothing else -
it captures all eight tabs as they open (static views), so there is no car, no network and no Store
checkout to set up. Writes installer/screenshots/NN-name.png + a one-page overview, and refreshes
installer/screenshot.png (the README's picture). Only you see the result.
"""
import json, os, shutil, tempfile, subprocess, sys, tkinter as tk

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
OUT = os.environ.get('OUT') or os.path.join(REPO, 'installer', 'screenshots')
os.makedirs(OUT, exist_ok=True)
W, H = 1170, 1290
SCREENS = [
    ('One-click', '01-one-click'),
    ('Compare files', '06-compare-files'),
    ('Root access', '02-root-access'),
    ('App Store', '03-app-store'),
    ('OBD Reports', '07-obd-reports'),
    ('DME Services', '08-dme-services'),
    ('Credits', '04-credits'),
    ('Remote Assistance', '05-remote-assistance'),
]
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(REPO, 'installer'))
sys.path.insert(0, os.path.join(REPO, 'tools', 'idrive7-8-ssh-root'))
from unittest.mock import patch
import coding_backup as cb
import bimmhacks_installer as bi  # noqa: E402
from tkinter import filedialog, messagebox    # noqa: E402

VIN = 'WBA5R1C0XLFJ12345'
demo = os.environ.get('DEMO_DIR') or os.path.join(tempfile.gettempdir(), 'bimmhacks')
MARKER = '.bimmhacks-screenshot-demo'
if os.path.exists(demo):
    if not os.path.isfile(os.path.join(demo, MARKER)):
        sys.exit('%s exists and was not made by this script: set DEMO_DIR' % demo)
    shutil.rmtree(demo)
os.makedirs(demo)
open(os.path.join(demo, MARKER), 'w').close()
keydir = os.path.join(demo, 'enrollments', VIN)
os.makedirs(keydir)
key = os.path.join(keydir, 'id_rsa')
open(key, 'w').write('-----BEGIN RSA PRIVATE KEY-----\nfake\n-----END RSA PRIVATE KEY-----\n')

bi.CONFIG = os.path.join(demo, 'config.json')
bi.CODING_BACKUP_DIR = os.path.join(demo, 'coding-backups')
json.dump({'vin': VIN, 'key': key, 'ip': '169.254.36.47', 'arch': 'id7'}, open(bi.CONFIG, 'w'))
# two demo backups so the One-click tab's Backups list shows what it looks like with real rows
os.makedirs(bi.CODING_BACKUP_DIR)
for taken, ncd in (('20261128T191502Z', True), ('20261102T101144Z', False)):
    cb.write({'tool': 'bimmhacks coding backup', 'schema': cb.SCHEMA, 'taken': taken, 'vin': VIN,
              'arch': 'id7', 'ncd_captured': ncd, 'ncd_protocol': 'confirmed' if ncd else None,
              'cafd': [{'version': '00003E52', 'trip': '008.040.031'}],
              'coding': {'cafd': '00003E52', 'version': '008.040.031', 'dids': {'0x3000': 'abcd'}}
              if ncd else None}, bi.CODING_BACKUP_DIR, log=lambda _: None)

os.environ['BIMMHACKS_ASSISTANCE_URL'] = 'https://support.example.org'
bi.coding_write_ready = bi.coding_signer_configured = lambda: False

# the window never talks to a car or shows a blocking dialog in this static tour
messagebox.showinfo = messagebox.showerror = messagebox.showwarning = lambda *a, **k: None
messagebox.askyesno = messagebox.askokcancel = lambda *a, **k: True


def all_of(w, pred, out=None):
    out = [] if out is None else out
    for c in w.winfo_children():
        try:
            if pred(c):
                out.append(c)
        except Exception:
            pass
        all_of(c, pred, out)
    return out


orig_mainloop = tk.Tk.mainloop


def mainloop(root, *a):
    root.geometry('%dx%d+0+0' % (W, H))
    shots = []

    def shot(name):
        root.update(); root.update_idletasks()
        canvas = next(w for w in root.winfo_children() if isinstance(w, tk.Canvas))
        content_height = int(canvas.cget('scrollregion').split()[-1])
        height = min(H, canvas.winfo_y() + content_height + 4)
        root.geometry('%dx%d+0+0' % (W, height))
        root.update()
        subprocess.run(['import', '-window', 'root', '-crop', '%dx%d+0+0' % (W, height),
                        os.path.join(OUT, name + '.png')], check=True)
        shots.append(name)

    def run():
        tabs = {w.cget('text'): w for w in all_of(
            root, lambda c: isinstance(c, tk.Label) and c.cget('cursor') == 'hand2')}
        for label, name in SCREENS:
            tabs[label].event_generate('<Button-1>')
            if label == 'OBD Reports':
                paths = []
                for day, codes in (('01', ['P0301', 'P0302']), ('08', ['P0301', 'P0171'])):
                    path = os.path.join(demo, 'Example scan - April ' + day + '.json')
                    with open(path, 'w', encoding='utf-8') as stream:
                        json.dump(dict(vin=VIN, module='DME', engine='B58', chassis='G20', generation='G',
                                       prg='Demo', dtcs=codes), stream)
                    paths.append(path)
                with patch.object(filedialog, 'askopenfilename', side_effect=paths):
                    for label in ('Open first report…', 'Open second report…'):
                        all_of(root, lambda w: w.cget('text') == label)[0].invoke()
            shot(name)
        print('shots:', len(shots))
        root.destroy()

    root.after(600, run)
    orig_mainloop(root, *a)


tk.Tk.mainloop = mainloop
try:
    bi.run_gui()
finally:
    shutil.rmtree(demo, ignore_errors=True)


def finish():
    names = sorted(n for n in os.listdir(OUT) if n[:2].isdigit() and n.endswith('.png') and not n.startswith('00-'))
    if shutil.which('convert'):
        for n in names:
            p = os.path.join(OUT, n)
            subprocess.run(['convert', p, '-colors', '256', '-define', 'png:compression-level=9', p], check=True)
    sheet = os.path.join(OUT, '00-overview.png')
    tiles = [name + '.png' for _, name in SCREENS]
    if shutil.which('montage') and all(t in names for t in tiles):
        paths = [os.path.join(OUT, t) for t in tiles]
        subprocess.run(['montage'] + paths + ['-tile', '2x4', '-geometry',
                       '680x730+8+8', '-background', '#dae2ee', sheet], check=True)
        if shutil.which('convert'):
            subprocess.run(['convert', sheet, '-depth', '8', '-colors', '256', '-define',
                            'png:compression-level=9', 'PNG8:' + sheet], check=True)
    if '01-one-click.png' in names and not os.environ.get('OUT'):
        shutil.copyfile(os.path.join(OUT, '01-one-click.png'), os.path.join(REPO, 'installer', 'screenshot.png'))
    print('screenshots in', OUT, '-', len(names), 'steps')


finish()
