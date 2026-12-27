"""Bimmhacks desktop update. No downloads, subprocesses, or vehicle access."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile

HERE = Path(__file__).resolve().parent
VERSION = '1.33.0'
MANIFEST = '38da3559d315847e897626fb2c97202917347050c8eab5c3af267ed80e1c3ac8'
MAIN = 'installer/bimmhacks_installer.py'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_target(root, name):
    path = root / name
    if path.is_symlink() or path.resolve() != path or not path.parent.is_dir():
        raise ValueError('Unexpected location for ' + name + '. Select an extracted desktop installation.')
    if not path.exists():
        return None
    if not path.is_file() or path.stat().st_size > 4 * 1024 * 1024:
        raise ValueError('Unexpected file type or size for ' + name)
    return path.read_bytes()


def normal(data):
    return data.replace(b'\r\n', b'\n') if data is not None else b''


def plan(root):
    raw = (HERE / 'desktop-update.json').read_bytes()
    if digest(raw) != MANIFEST:
        raise ValueError('The update data is damaged. Extract a fresh copy of this update.')
    payload = json.loads(raw)
    if not (root / 'installer').is_dir() or not (root / MAIN).is_file():
        raise ValueError('Select the existing Bimmhacks desktop folder that contains the installer folder.')
    if not (root / 'Install Bimmhacks Apps.cmd').is_file():
        raise ValueError('Choose a desktop installation. Pocket and the standalone checker are unsupported.')
    main_hash = digest(normal(read_target(root, MAIN)))
    source = payload['versions'].get(main_hash)
    if not source:
        raise ValueError('This desktop version is unsupported or modified. No files have changed.')
    changes = {}
    for name, spec in payload['files'].items():
        old = read_target(root, name)
        current = normal(old)
        key = 'missing' if old is None else digest(current)
        if key == spec['target']:
            continue
        edits = spec['from'].get(key)
        if edits is None:
            raise ValueError('The file ' + name + ' is modified or incomplete. No files have changed.')
        lines = current.decode('utf-8').splitlines(keepends=True)
        for start, stop, replacement in reversed(edits):
            lines[start:stop] = [replacement]
        updated = ''.join(lines).encode('utf-8')
        if digest(updated) != spec['target']:
            raise ValueError('Verification failed for ' + name + '. No files have changed.')
        if name.endswith('.py'):
            compile(updated, name, 'exec')
        changes[name] = (old, updated)
    # Update the picture in the local README only when it is the stock preview.
    picture = 'installer/screenshot.png'
    old = read_target(root, picture)
    if old and digest(old) in payload['preview']['previous'] and digest(old) != payload['preview']['target']:
        image = (HERE / 'Desktop.png').read_bytes()
        if digest(image) != payload['preview']['target']:
            raise ValueError('The desktop screenshot is damaged. Extract a fresh copy of the update.')
        changes[picture] = (old, image)
    return source, changes


def install(root, changes):
    if not changes:
        return None
    backup = Path(tempfile.mkdtemp(prefix='Desktop-backup-1.33.0-', dir=str(root)))
    done = []
    # The version-bearing file is always installed last.
    order = sorted(changes, key=lambda key: key == MAIN)
    with tempfile.TemporaryDirectory(prefix='.desktop-stage-', dir=str(root)) as work:
        stage = Path(work)
        added = []
        for name in order:
            old, new = changes[name]
            saved = backup / name
            candidate = stage / name
            candidate.parent.mkdir(parents=True, exist_ok=True)
            candidate.write_bytes(new)
            if old is None:
                added.append(name)
            else:
                saved.parent.mkdir(parents=True, exist_ok=True)
                saved.write_bytes(old)
                mode = stat.S_IMODE((root / name).stat().st_mode) & 0o777
                saved.chmod(mode)
                candidate.chmod(mode)
        (backup / 'Added files.txt').write_text('\n'.join(added) + '\n', encoding='utf-8')
        try:
            for name in order:
                if read_target(root, name) != changes[name][0]:
                    raise ValueError('A file changed during the update. Close Bimmhacks and try again.')
                os.replace(stage / name, root / name)
                done.append(name)
            for name in done:
                if read_target(root, name) != changes[name][1]:
                    raise ValueError('The updated file could not be verified.')
        except BaseException as error:
            failures = []
            for name in reversed(done):
                try:
                    if changes[name][0] is None:
                        (root / name).unlink()
                    else:
                        shutil.copy2(backup / name, stage / name)
                        os.replace(stage / name, root / name)
                except OSError:
                    failures.append(name)
            if failures:
                raise RuntimeError('Some files need manual recovery. Your original files are in ' + str(backup)) from error
            raise RuntimeError('Update stopped. Original files retained. ' + str(error)) from error
    return backup


def main():
    import tkinter as tk
    from tkinter import filedialog, messagebox
    window = tk.Tk()
    window.withdraw()
    title = 'Bimmhacks desktop ' + VERSION
    try:
        folder = filedialog.askdirectory(parent=window, mustexist=True,
                                         title='Select your existing Bimmhacks desktop folder')
        if not folder:
            return
        root = Path(folder).resolve()
        source, changes = plan(root)
        if not changes:
            messagebox.showinfo(title, 'This installation is already up to date.', parent=window)
            return
        question = ('Update Bimmhacks ' + source + ' to ' + VERSION + '?\n\n' + str(root) +
                    '\n\nClose Bimmhacks before continuing. The update saves a copy of the old app files. '
                    'Your vehicle data and settings stay in place.')
        if not messagebox.askokcancel(title, question, parent=window):
            return
        backup = install(root, changes)
        messagebox.showinfo(title, 'Update complete. Reopen Bimmhacks and look for v' + VERSION +
                            ' beside the logo.\n\nPrevious app files are in\n' + str(backup), parent=window)
    except Exception as error:
        messagebox.showerror(title, str(error), parent=window)
    finally:
        window.destroy()


if __name__ == '__main__':
    main()
