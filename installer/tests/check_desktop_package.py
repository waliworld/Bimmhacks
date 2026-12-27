"""Check the exact desktop ZIP, including Tk navigation and the Windows launcher files."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[2]


def main():
    package, = (ROOT / 'dist').glob('Bimmhacks-MGU-Installer-*.zip')
    with tempfile.TemporaryDirectory() as directory, zipfile.ZipFile(package) as archive:
        target = Path(directory, 'Desktop test')
        archive.extractall(target)
        app = target / package.stem
        for rel in ('installer/desktop_ui.py', 'installer/bimmhacks_installer.py', 'installer/backup_compare.py',
                    'installer/dme_services.py', 'installer/obd_reports.py', 'installer/coding_backup.py',
                    'docs/DME-SERVICES.md', 'CLIENT-GUIDE.md', 'README.md'):
            if (app / rel).read_bytes() != (ROOT / rel).read_bytes():
                raise RuntimeError('Stale package file: ' + rel)
        for rel in ('Install Bimmhacks Apps.cmd', 'installer/windows/bootstrap.ps1'):
            data = (app / rel).read_bytes()
            if b'\r\n' not in data or b'\n' in data.replace(b'\r\n', b''):
                raise RuntimeError('Expected Windows line endings: ' + rel)
        tests = app / 'installer' / 'tests'
        tests.mkdir()
        script = shutil.copyfile(Path(__file__).with_name('test_desktop_ui.py'), tests / 'test_desktop_ui.py')
        env = {k: v for k, v in os.environ.items() if k != 'PYTHONPATH'}
        subprocess.run([sys.executable, str(script)], cwd=app, env=env, check=True, timeout=90)
        print('Checked desktop package', package.name)


if __name__ == '__main__':
    main()
