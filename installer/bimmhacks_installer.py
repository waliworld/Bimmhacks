#!/usr/bin/env python3
"""Bimmhacks MGU Flash & App Studio (BMW iDrive 7 and iDrive 8 head units).

One tool that takes a client from a stock car to installed apps, in three stages:

  A. ROOT ACCESS - enable root SSH on the head unit over an ENET cable, with the bundled
     idrive7-8-ssh-root tool. One flash per unit; it writes out the car's SSH key for every
     later step. (Skip this if the car is already rooted and you have its key.)
  B. APPS - the MGU custom apps, against the client's own car:
       1. connects to the head unit over SSH (the root key from stage A)
       2. copies BMW's x_call app off THAT car and extracts the oap-sdk from it
          (BMW's SDK is copyrighted and is never shipped with this installer)
       3. builds the chosen apps in the chosen language and packs the car kit
       4. copies the kit to the car, verifies it, runs the read-only check, then installs
       5. deletes the local SDK copy and build output again (they contain BMW's code)
  C. APP STORE - installs the on-car MGU App Store (mgu-store), so the client browses,
     installs and updates apps from the car's own screen afterwards.

Status and "back to stock" (restore) work the same way.

    python bimmhacks_installer.py                 # the window (default)
    python bimmhacks_installer.py install --key id_rsa [--ip 169.254.36.47] [--language en] [apps ...]
    python bimmhacks_installer.py test|status|restore --key id_rsa [--ip ...]
    python bimmhacks_installer.py root-status|root-flash|root-enable|root-fix-key [--vin ...] [--ip ...]
    python bimmhacks_installer.py store-install --key id_rsa [--ip ...]
    python bimmhacks_installer.py full-setup --yes-flash [--vin ...] [--arch id7|id8-bdc3|id8-bcp]
                                  [--no-flash] [--no-restore] [--no-store]   # one-click: backup -> flash -> restore -> Store
    python bimmhacks_installer.py list-backups    # every coding backup, every car
    python bimmhacks_installer.py apps            # list the apps

Needs Python 3.6+, Node.js 14+ and the OpenSSH client (built into Windows 10/11, macOS, Linux).
Stage A (root access) also needs the `cryptography` Python package; the installer offers to add
it. Stage C (App Store) needs internet at the car (or a prepared USB stick).
"""
import argparse, hashlib, json, os, queue, re, shutil, stat, subprocess, sys, tempfile, threading, time

VERSION = '1.30.6'
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DEFAULT_IP = '169.254.36.47'                # the unit's address with the idrive7-8-ssh-root tool
CONFIG = os.path.join(os.path.expanduser('~'), '.bimmhacks-installer.json')
IS_WIN = os.name == 'nt'
NULL = 'NUL' if IS_WIN else '/dev/null'

# bundled tools (see UPSTREAM.md / tools/*/LICENSE)
SSHROOT_DIR = os.environ.get('BIMMHACKS_SSHROOT_DIR') or os.path.join(REPO, 'tools', 'idrive7-8-ssh-root')
SSHROOT_PY = os.path.join(SSHROOT_DIR, 'ssh_enable.py')
SSHROOT_ENROLL = os.path.join(SSHROOT_DIR, 'data', 'enrollments')
STORE_DIR = os.environ.get('BIMMHACKS_STORE_DIR') or os.path.join(REPO, 'tools', 'mgu-store')
STORE_JS = os.path.join(STORE_DIR, 'mgu-install.js')
BEEM_DIR = os.environ.get('BIMMHACKS_BEEM_DIR') or os.path.join(REPO, 'tools', 'beem-flash')
MGUCHECK_DIR = os.environ.get('BIMMHACKS_MGUCHECK_DIR') or os.path.join(REPO, 'tools', 'mgu-check')
MGUCHECK_JS = os.path.join(MGUCHECK_DIR, 'mgu-check.js')
# The Wireless Bridge tab is experimental and access-gated during testing: the tab is locked until the
# tester enters the access code the owner gave them. Only the SHA-256 of the code is stored (never the
# code itself), so reading the source does not reveal it. The owner changes the shared code with
# `bimmhacks_installer.py bridge-set-code` (it rewrites this line), or overrides it per machine with the
# BIMMHACKS_BRIDGE_CODE_HASH env var. Default code: "beem-test" - CHANGE IT before you hand builds out.
BRIDGE_CODE_HASH = 'feed624f9eb3a60c70d8e3a862b29763e381eb0b8814e574209f5ea24579efea'
ARCHES = ('id7', 'id8-bdc3', 'id8-bcp')


def bridge_code_hash():
    return (os.environ.get('BIMMHACKS_BRIDGE_CODE_HASH') or BRIDGE_CODE_HASH).strip().lower()


def bridge_code_ok(code):
    """True if `code` matches the Wireless Bridge access code (compared by SHA-256; never stored plain)."""
    return bool(code) and hashlib.sha256(code.strip().encode('utf-8')).hexdigest() == bridge_code_hash()
CODING_BACKUP_PY = os.path.join(HERE, 'coding_backup.py')


class Done(str):
    """a worker's return value that replaces the window's fixed completion message"""


class InstallerError(Exception):
    pass


# ----------------------------------------------------------------------------- environment

def find_node():
    for c in (os.environ.get('BIMMHACKS_NODE'), shutil.which('node')):
        if c and os.path.isfile(c):
            return c
    if IS_WIN:
        for base in (os.environ.get('ProgramFiles'), os.environ.get('ProgramFiles(x86)'),
                     os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Programs')):
            if base and os.path.isfile(os.path.join(base, 'nodejs', 'node.exe')):
                return os.path.join(base, 'nodejs', 'node.exe')
    else:
        for p in ('/usr/local/bin/node', '/opt/homebrew/bin/node', '/usr/bin/node'):
            if os.path.isfile(p):
                return p
    return None


def find_ssh():
    p = shutil.which('ssh')
    if p:
        return p
    if IS_WIN:
        p = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'OpenSSH', 'ssh.exe')
        if os.path.isfile(p):
            return p
    return None


def popen_noinput(argv, **kw):
    """Start a child that is never asked anything. Its stdin is CLOSED (an empty pipe) rather than the NUL
    device: on Windows Python reports NUL as a terminal (os.isatty is True there), so a tool that asks
    "continue? [y/N]" whenever stdin is a terminal asked, got end-of-input and crashed - the apps build did,
    on a real PC. A closed pipe is not a terminal anywhere."""
    p = subprocess.Popen(argv, stdin=subprocess.PIPE, **kw)
    p.stdin.close()
    p.stdin = None    # the child already has its (closed) read end; drop ours so communicate()/wait() do
    return p          # not try to flush a closed file (ValueError on Python 3.12+)


def preflight(log, need_ssh=True):
    """Node (for the App Store installer) and, when need_ssh, the OpenSSH client. -> (node, ssh)."""
    problems = []
    if sys.version_info < (3, 6):
        problems.append('Python 3.6 or newer is needed (this is %s)' % sys.version.split()[0])
    node = find_node()
    if not node:
        problems.append('Node.js is not installed: get the LTS version from https://nodejs.org/')
    else:
        out = subprocess.run([node, '--version'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        m = re.match(r'v(\d+)', out.stdout.decode('ascii', 'replace').strip())
        if not m or int(m.group(1)) < 14:
            problems.append('Node.js 14 or newer is needed (found %s): https://nodejs.org/'
                            % out.stdout.decode('ascii', 'replace').strip())
    ssh = find_ssh()
    if need_ssh and not ssh:
        problems.append('The OpenSSH client is missing. Windows: Settings > Apps > Optional features > '
                        'add "OpenSSH Client"')
    if problems:
        raise InstallerError('\n'.join(problems))
    return node, ssh


def ip_from_key(key):
    """the idrive7-8-ssh-root tool writes connect.txt (with the unit's address) next to id_rsa"""
    try:
        with open(os.path.join(os.path.dirname(key), 'connect.txt'), encoding='utf-8', errors='replace') as f:
            m = re.search(r'\b(\d{1,3}(?:\.\d{1,3}){3})\b', f.read())
        return m.group(1) if m else None
    except OSError:
        return None


def load_config():
    try:
        with open(CONFIG, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_config(cfg):
    try:
        with open(CONFIG, 'w', encoding='utf-8') as f:
            json.dump(cfg, f, indent=1)
    except OSError:
        pass


# ----------------------------------------------------------------------------- the car

class Car:
    """SSH to the head unit as root. The key is copied to a private temp file first: OpenSSH refuses
    keys other users can read, and keys from a USB stick or a download often are."""

    def __init__(self, ssh, ip, key, port=22, log=print):
        if not key or not os.path.isfile(key):
            raise InstallerError('SSH key not found: %s' % key)
        if not re.match(r'^[A-Za-z0-9.:\-\[\]%]+$', ip or ''):
            raise InstallerError('Not a valid head unit address: %r' % ip)
        self.ssh, self.ip, self.port, self.log = ssh, ip, int(port), log
        self.tmp = tempfile.mkdtemp(prefix='bimmhacks-')
        self.key = os.path.join(self.tmp, 'id_key')
        with open(key, 'rb') as f:
            data = f.read().replace(b'\r\n', b'\n')
        with open(self.key, 'wb') as f:
            f.write(data)
        if IS_WIN:
            user = os.environ.get('USERNAME', '')
            subprocess.run(['icacls', self.key, '/inheritance:r', '/grant:r', '%s:F' % user],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            os.chmod(self.key, stat.S_IRUSR | stat.S_IWUSR)

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def args(self):
        # the same options upstream's push-to-car.ps1 uses: the unit's host key changes with every
        # flash, so it is never pinned
        return [self.ssh, '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=no',
                '-o', 'UserKnownHostsFile=' + NULL, '-o', 'GlobalKnownHostsFile=' + NULL,
                '-o', 'IdentitiesOnly=yes', '-o', 'ConnectTimeout=15', '-o', 'LogLevel=ERROR',
                '-o', 'ServerAliveInterval=15', '-o', 'ServerAliveCountMax=4',
                '-p', str(self.port), '-i', self.key, 'root@' + self.ip]

    def run(self, cmd, stdin_data=None, echo=True):
        """run a shell command on the unit, streaming its output to the log -> (exit code, text)"""
        p = subprocess.Popen(self.args() + ['export LC_ALL=C; ' + cmd],
                             stdin=subprocess.PIPE if stdin_data is not None else subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if stdin_data is not None:
            def feed():
                try:
                    p.stdin.write(stdin_data)
                except OSError:
                    pass
                finally:
                    try:
                        p.stdin.close()
                    except OSError:
                        pass
            threading.Thread(target=feed, daemon=True).start()
        lines = []
        for raw in iter(p.stdout.readline, b''):
            line = raw.decode('utf-8', 'replace').rstrip('\r\n')
            lines.append(line)
            if echo:
                self.log('  car> ' + line)
        p.stdout.close()
        p.wait()
        return p.returncode, '\n'.join(lines)

    def read(self, cmd):
        """bytes a command prints on the unit (b'' if it failed)"""
        p = subprocess.run(self.args() + ['export LC_ALL=C; ' + cmd], stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return p.stdout if p.returncode == 0 else b''


# ----------------------------------------------------------------------------- the steps

def test_connection(car, log):
    """Check we can log in to the head unit as root and it is an MGU with the app platform.

    The app platform lives under /var/opt/public/oap/oap_<MainApp-uid>. That uid is NOT always 12201 -
    other software levels / models use a different one (e.g. 13050; the Store's own unit_add_source.js
    scans for it the same way), so match any oap_<digits> folder rather than hard-coding one, or an
    early / base unit would be wrongly rejected as "not an MGU"."""
    log('Connecting to the head unit at %s ...' % car.ip)
    code, out = car.run('echo CONNECTED; id -u; '
                        'ls -d /var/opt/public/oap/oap_[0-9]* 2>/dev/null | grep -q . && echo MGU_OAP_OK; true',
                        echo=False)
    if 'CONNECTED' not in out:
        raise InstallerError('Could not log in to the head unit (%s).\n%s\n'
                             'Check: ignition on, the car is connected (Ethernet / Wi-Fi), the IP address, '
                             'the SSH key, and that SSH was enabled with the root tool.' % (car.ip, out.strip()))
    if '\n0\n' not in '\n' + out + '\n':
        raise InstallerError('Logged in, but not as root. The installer needs the root SSH key.')
    if 'MGU_OAP_OK' not in out:
        raise InstallerError('This does not look like an MGU (iDrive 7 / 8) head unit with the app platform '
                             '(no /var/opt/public/oap/oap_* folder).')
    log('Connected as root. MGU app platform found.')


def do_test_connection(ssh, ip, key, log=print):
    car = Car(ssh, ip, key, log=log)
    try:
        test_connection(car, log)
    finally:
        car.close()


# ------------------------------------------------------- stage A: root access (idrive7-8-ssh-root)

def have_cryptography():
    return subprocess.run([sys.executable, '-c', 'import cryptography'],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def ensure_cryptography(log, install=True):
    """The SSH-root tool needs the `cryptography` package. Install it into the user site if missing."""
    if not os.path.isfile(SSHROOT_PY):
        raise InstallerError('The root-access tool is missing (expected it in %s).' % SSHROOT_DIR)
    if have_cryptography():
        return
    if not install:
        raise InstallerError("The 'cryptography' Python package is needed for root access. "
                             "Install it with:  %s -m pip install --user cryptography" % os.path.basename(sys.executable))
    log("Installing the 'cryptography' package (one-time, for root access) ...")
    p = popen_noinput([sys.executable, '-m', 'pip', 'install', '--user', 'cryptography>=41.0'],
                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    for raw in iter(p.stdout.readline, b''):
        log('  pip> ' + raw.decode('utf-8', 'replace').rstrip('\r\n'))
    p.stdout.close()
    p.wait()
    if not have_cryptography():
        raise InstallerError("Could not install 'cryptography' automatically. Install it by hand:\n"
                             "  %s -m pip install --user cryptography" % os.path.basename(sys.executable))
    log("'cryptography' installed.")


def newest_enrolled_key(vin=None, strict=False):
    """Newest data/enrollments/<VIN>/id_rsa written by the SSH-root tool.

    With a VIN, returns THAT car's key. strict=True returns None if the VIN has no key (used when the key
    must belong to the car in front of us - never silently reuse a different car's key). strict=False keeps
    the old convenience fallback to the newest key of any car when the VIN has none."""
    best, best_mtime = None, -1
    if not os.path.isdir(SSHROOT_ENROLL):
        return None
    for d in os.listdir(SSHROOT_ENROLL):
        key = os.path.join(SSHROOT_ENROLL, d, 'id_rsa')
        if not os.path.isfile(key):
            continue
        if vin and d.upper() != vin.upper():
            continue
        m = os.path.getmtime(key)
        if m > best_mtime:
            best, best_mtime = key, m
    if best is None and vin and not strict:    # asked for a VIN with no key: fall back to any
        return newest_enrolled_key(None)
    return best


def run_ssh_root(action, log, vin=None, ip=None, gateway='auto', arch='id7', persist=False,
                 keep_debug=False, unique_key=False, verbose=False, force=False, restart_wait=None):
    """Run the bundled ssh_enable.py as a subprocess, streaming its output. -> exit code."""
    ensure_cryptography(log)
    argv = [sys.executable, SSHROOT_PY, action, '--yes']
    if vin:
        argv += ['--vin', vin]
    if ip:
        argv += ['--mgu-ip', ip]
    if gateway and gateway != 'auto':
        argv += ['--gateway', gateway]
    if arch and arch != 'id7':
        argv += ['--arch', arch]
    if force:                         # iDrive 7 Base only: skip the BTLD 00003F36 gate (brick risk)
        argv.append('--force')
    if restart_wait:
        argv += ['--restart-wait', str(int(restart_wait))]
    if persist:
        argv.append('--persist')
    if keep_debug:
        argv.append('--keep-debug')
    if unique_key:
        argv.append('--unique-key')
    if verbose:
        argv.append('--verbose')
    env = dict(os.environ)
    env['PYTHONIOENCODING'] = 'utf-8'
    env['PYTHONUNBUFFERED'] = '1'
    p = popen_noinput(argv, cwd=SSHROOT_DIR, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    for raw in iter(p.stdout.readline, b''):
        line = raw.decode('utf-8', 'replace').rstrip('\r\n')
        if 'DeprecationWarning' in line or 'utcnow()' in line:
            continue
        log('  root> ' + line)
    p.stdout.close()
    return p.wait()


FLASHING_ACTIONS = ('flash', 'fix-key')


def require_backup_confirmation(action, confirmed):
    """Flashing reprograms the head unit (it wipes the coding and the Digital Key pairings). The window asks
    for a backup confirmation before it enables the button; the command line must say the same thing
    explicitly, and this runs BEFORE anything is sent to the car."""
    if action in FLASHING_ACTIONS and not confirmed:
        raise InstallerError(
            'Refusing to flash: this reprograms the head unit and WIPES its coding and BMW Digital Key pairings.\n'
            'First save the coding (run "backup-coding", and take a BimmerCode / E-Sys backup), then repeat the '
            'command with --confirm-backup to say you have done it.')


def do_root(action, log, vin=None, ip=None, gateway='auto', arch=None, backup_confirmed=False):
    """Root-access actions. Returns the path of the SSH key when one was written, else None."""
    if IS_WIN:
        log('Note: on Windows, run this installer as Administrator so the ENET link-local address is used.')
    require_backup_confirmation(action, backup_confirmed)
    flashing = action in FLASHING_ACTIONS
    if flashing and not arch:
        raise InstallerError('Pick the head unit first: id7, id8-bdc3 or id8-bcp (in the app click "Detect head '
                             'unit"; on the command line pass --arch). This tool no longer assumes id7, because '
                             'flashing the wrong image can leave the unit stuck on the blue programming screen.')
    if flashing and not (vin and re.match(r'^[A-HJ-NPR-Z0-9]{17}$', vin.upper())):
        raise InstallerError('A valid 17-character VIN is needed to flash. Use "Detect VIN", or type it in.')
    if flashing:
        # refuse the two ways a flash bricks a car: a head-unit (id7<->id8) mismatch, and flashing a unit
        # that is already rooted (a second flash wipes the coding again - the "rooted twice" problem)
        assert_safe_to_flash(log, action, arch, ip=ip, gateway=gateway)
        log('WARNING: flashing reprograms the head unit and wipes its coding and BMW Digital Key pairings.')
        log('Back up the coding first (BimmerCode / E-Sys). This is a one-time step per car.')
    names = {'status': 'Reading the head unit state (read-only) ...',
             'flash': 'Flashing the debug image and enabling root SSH (this reboots the unit; a few minutes) ...',
             'enable': 'Re-opening SSH on an already-flashed unit (no flashing) ...',
             'fix-key': 'Re-flashing to install our root key (repair for refused logins) ...',
             'disable': 'Reverting persistence and stopping debug/SSH ...',
             'enter-prog': 'Putting the head unit into the programming session (no flash, no write) ...',
             'exit-prog': 'Leaving programming mode and rebooting to normal (recovery for a stuck blue screen) ...'}
    log(names.get(action, 'Running root-access action: %s' % action))
    code = run_ssh_root(action, log, vin=vin, ip=ip, gateway=gateway, arch=arch,
                        persist=(action in ('flash', 'enable', 'fix-key')))
    if code:
        raise InstallerError('The root-access step reported a problem (exit %d; see the log above).' % code)
    if action in ('flash', 'enable', 'fix-key'):
        key = newest_enrolled_key(vin)
        if key:
            log('Root SSH is enabled. The car SSH key is: %s' % key)
            return key
        log('Done, but no SSH key file was found under %s.' % SSHROOT_ENROLL)
    return None


def detect_vin(log, ip=None, gateway='auto', arch='id7'):
    """Read the VIN from the car over ENET via the SSH-root tool's status. -> VIN or None."""
    ensure_cryptography(log)
    lines = []
    def grab(m):
        lines.append(m)
        log(m)
    run_ssh_root('status', grab, ip=ip, gateway=gateway, arch=arch)
    return vin_from_output(lines)


# The root tool reports the VIN the car sends in its discovery reply as "... | VIN: <17 chars>" (or
# "VIN: not reported"). Only that marker counts: any other 17-character token in the output (a log
# file name, a hash, a certificate id) is not a VIN, and this value ends up in the field that a flash
# writes into the head unit.
_VIN_LINE = re.compile(r'\bVIN:\s*([A-HJ-NPR-Z0-9]{17})(?![A-Za-z0-9])')


def vin_from_output(lines):
    for m in lines:
        found = _VIN_LINE.search(m)
        if found:
            return found.group(1)
    return None


# The head unit's family is read from its BTLD software level: iDrive 7 units report 030.xxx (and the
# older 016/024.xxx base levels), iDrive 8 units report 036.xxx. The debug image differs by family, and
# flashing the wrong one partially writes the wrong regions and leaves the unit stuck on the blue
# programming screen - so the selected arch MUST match the unit. (id8 then splits into bdc3 / bcp by the
# car's body controller, which the software level does NOT reveal - see the Head-unit note in the GUI.)
_BTLD_LEVEL = re.compile(r'\bBTLD\s+[0-9A-Fa-f]{8}_(\d{3})\.(\d{3})\.(\d{3})\b')


def arch_family(arch):
    """'id8' for any id8-* variant, else 'id7'."""
    return 'id8' if (arch or '').startswith('id8') else 'id7'


def software_family(major):
    """Head-unit family from the BTLD software major: 036+ = id8, <=030 = id7, else None (unknown)."""
    if major >= 36:
        return 'id8'
    if major <= 30:
        return 'id7'
    return None


def read_unit_state(log, ip=None, gateway='auto'):
    """Read-only, ONE status read -> dict: family ('id7'|'id8'|None), level, vin, and whether the unit is
    already rooted. 'rooted' is true when SSH port 22 answers OR the debug DTC B7F8E5 is present - both
    mean the debug image is already flashed and SSH is live. A stock or a half-flashed/stuck unit shows
    neither. Never writes to the car."""
    ensure_cryptography(log)
    lines = []

    def grab(m):
        lines.append(m)
        log(m)
    run_ssh_root('status', grab, ip=ip, gateway=gateway)
    text = '\n'.join(lines)
    fam = level = None
    for m in lines:
        found = _BTLD_LEVEL.search(m)
        if found:
            fam, level = software_family(int(found.group(1))), '%s.%s.%s' % found.groups()
            break
    port22 = bool(re.search(r'SSH port 22 is open', text))
    debug = bool(re.search(r'B7F8E5[^\n]*PRESENT', text) or re.search(r'debug/SSH-open state is ON', text))
    return {'vin': vin_from_output(lines), 'family': fam, 'level': level,
            'port22': port22, 'debug_dtc': debug, 'rooted': port22 or debug}


def detect_head_unit(log, ip=None, gateway='auto'):
    """Read-only: the unit's software family + level. -> (family 'id7'|'id8'|None, level|None)."""
    st = read_unit_state(log, ip=ip, gateway=gateway)
    return st['family'], st['level']


def assert_safe_to_flash(log, action, arch, ip=None, gateway='auto'):
    """Before flashing, read the unit once and refuse the two ways a flash bricks a car:
    (1) the selected arch's family does not match the unit (id7<->id8) - wrong image, stuck on the blue
        screen; (2) 'flash' on a unit that is ALREADY ROOTED - a second flash wipes the coding again.
    'fix-key' is a deliberate re-flash of a rooted unit, so the already-rooted check is skipped for it.
    Read-only; raises InstallerError on either. An unreadable unit is a note, not a block."""
    st = read_unit_state(log, ip=ip, gateway=gateway)
    detected, level = st['family'], st['level']
    if detected and arch and detected != arch_family(arch):
        raise InstallerError(
            'HEAD-UNIT MISMATCH - not flashing.\n'
            'The unit reports software %s, which is %s, but "%s" (%s) is selected. Flashing the wrong image '
            'partially writes the wrong regions and leaves the unit stuck on the blue programming screen.\n'
            'Set the head unit to %s%s and try again.'
            % (level, detected, arch, arch_family(arch), detected.upper(),
               ' - id8-bdc3 for M2/M3/M4/X3M/X4M (S58), id8-bcp for X7 LCI / XM / U-chassis'
               if detected == 'id8' else ''))
    if action == 'flash' and st['rooted']:
        raise InstallerError(
            'ALREADY ROOTED - not flashing again.\n'
            'This head unit already has our root SSH live (%s), so it has been flashed before. Flashing a '
            'second time wipes the coding all over again and fixes nothing. If SSH stopped answering, use '
            '"Enable (repair)" (no flash). A half-flashed / stuck unit does NOT read as rooted, so this does '
            'not block a recovery re-flash.'
            % ('SSH port 22 is open' if st['port22'] else 'debug mode is on, DTC B7F8E5'))
    if not detected:
        log('Note: could not read the head unit software level to double-check the arch; continuing with "%s".'
            % (arch or '?'))
    return st


# ------------------------------------------------------- coding snapshot (before flashing)

CODING_BACKUP_DIR = os.path.join(REPO, 'coding-backups')
BASE_PROFILE_DIR = os.path.join(REPO, 'base-profiles')     # iDrive 7 Base: saved unit identity readouts


def do_base_identity(log, vin=None, ip=None, gateway='auto', out_dir=None):
    """iDrive 7 Base, READ-ONLY: read the unit's identity (SVK / BTLD / HWEL) and save a profile. The base
    units share the supported bootloader id (00003F36) with the verified cars; what differs is the MGU
    hardware (HWEL) and the software level. -> the saved profile path."""
    out_dir = out_dir or BASE_PROFILE_DIR
    log('Reading the unit identity over ENET (read-only - nothing is written to the car) ...')
    code, lines = _run_coding(['identity', '--out', out_dir], log, gateway=gateway, ip=ip)
    if code == 0:
        log('Verdict: VERIFIED iDrive 7 hardware. Root this car on the "Root access" tab (not here).')
    elif code == 3:
        log('Verdict: early / base MGU. The bootloader is supported, but this unit\'s hardware (HWEL) and '
            'software level differ from the verified cars - so root is NOT refused, but it may not take. '
            'Try the normal Root access flash and SEND the full log (and the saved profile): login refused '
            'after port 22 opens is a "Fix refusing key" case; a flash that fails needs a base capture.')
    elif code == 4:
        log('Verdict: this unit\'s bootloader id is not 00003F36 (or it is an NBT / iDrive 6 unit) - it is '
            'outside the root tool\'s catalog entirely. The saved profile is what is needed to look into it.')
    else:
        log('Could not read the unit. Is the ENET cable in, the ignition on, and the car awake?')
        raise InstallerError('The unit identity could not be read over ENET.')
    return next((l.split(': ', 1)[1].strip() for l in lines if l.startswith('Unit profile written to')), out_dir)
def _run_coding(args, log, gateway='auto', ip=None, arch='id7'):
    """Run coding_backup.py (a subprocess, like the root tool) and stream it. -> (exit code, lines)."""
    ensure_cryptography(log)
    if not os.path.isfile(CODING_BACKUP_PY):
        raise InstallerError('coding_backup.py is missing next to the installer.')
    argv = [sys.executable, CODING_BACKUP_PY] + list(args)
    if gateway and gateway != 'auto':
        argv += ['--gateway', gateway]
    if ip:
        argv += ['--mgu-ip', ip]
    if arch and arch != 'id7':
        argv += ['--arch', arch]
    env = dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONUNBUFFERED='1')
    p = popen_noinput(argv, cwd=SSHROOT_DIR, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    lines = []
    for raw in iter(p.stdout.readline, b''):
        line = raw.decode('utf-8', 'replace').rstrip('\r\n')
        if 'DeprecationWarning' in line or 'utcnow()' in line:
            continue
        lines.append(line)
        log('  coding> ' + line)
    p.stdout.close()
    return p.wait(), lines


def do_backup_coding(log, vin=None, ip=None, gateway='auto', arch='id7', out_dir=None, no_ncd=False):
    """Back up the car's coding over ENET: the proven snapshot (CAFD versions / VIN / IP / faults) and,
    where the unit hands it over, the coding data (NCD) itself. -> backup .txt path. Run before any flash."""
    out_dir = out_dir or CODING_BACKUP_DIR
    log('Reading the head unit over ENET for a coding backup ...')
    args = ['backup', '--out', out_dir]
    if vin:
        args += ['--vin', vin]
    if no_ncd:
        args.append('--no-ncd')
    code, lines = _run_coding(args, log, gateway=gateway, ip=ip, arch=arch)
    if code:
        raise InstallerError('The coding backup could not be read. Is the ENET cable in and the car awake?')
    saved = next((l.strip() for l in lines if l.strip().endswith('.txt')), None)
    log('Coding backup saved in: ' + out_dir)
    return saved or out_dir


def do_preflight_backup(log, vin=None, ip=None, gateway='auto', arch='id7', out_dir=None):
    """The root tool's READ-ONLY coding backup - a separate, independent option from "Back up coding".
    Scans the coding store over ENET, reads it twice and verifies, and writes coding_MGU.txt + RESTORE.txt
    (VO / code-by-FA re-coding). It never writes to the car. -> the folder it wrote into."""
    out_dir = out_dir or CODING_BACKUP_DIR
    log('Reading the head unit over ENET for the read-only coding backup ...')
    args = ['preflight', '--out', out_dir]
    if vin:
        args += ['--vin', vin]
    code, lines = _run_coding(args, log, gateway=gateway, ip=ip, arch=arch)
    if code:
        log('The read-only coding backup did not fully verify - keep a BimmerCode / E-Sys / Autel backup too.')
    folder = next((l.split(': ', 1)[1].strip() for l in lines if l.startswith('Read-only coding backup written to')), None)
    log('Read-only coding backup saved in: ' + (folder or out_dir))
    return folder or out_dir


def latest_coding_backup(out_dir=None, vin=None):
    """The newest coding-backup-*.json in the folder (optionally for a VIN), or None."""
    out_dir = out_dir or CODING_BACKUP_DIR
    if not os.path.isdir(out_dir):
        return None
    hits = [n for n in os.listdir(out_dir) if n.startswith('coding-backup-') and n.endswith('.json')
            and (not vin or vin.upper() in n)]
    if not hits:
        return None
    return os.path.join(out_dir, sorted(hits)[-1])


def do_verify_coding(log, backup_json, ip=None, gateway='auto', arch='id7'):
    """Read-only: compare the car's current coding to a backup. -> True if all blocks matched."""
    if not backup_json or not os.path.isfile(backup_json):
        raise InstallerError('Pick a coding backup (.json) to verify against.')
    log('Comparing the car\'s coding to %s ...' % os.path.basename(backup_json))
    code, _ = _run_coding(['verify', '--backup', backup_json], log, gateway=gateway, ip=ip, arch=arch)
    return code == 0


def coding_signer_configured():
    """True if a HU_MGU coding signer is configured (installer/mgu_coding_signer.py), so a coding WRITE
    (restore) can run from here with no Autel. SecurityAccess is a signature over the seed, so the write is
    delegated to the operator's signer; the installer holds no credential. False -> Autel / E-Sys from the .ncd."""
    try:
        import mgu_coding_signer as sg
        return bool(sg.is_available())
    except Exception:
        return False


def coding_tool_available(op):
    """True if an external coding tool is configured for `op` ('backup' or 'restore') - the full handoff
    (installer/coding_external.py), where the operator's own tool does the backup/write and one-click just
    orchestrates. Checked before the signer in the restore cascade: external tool -> signer -> saved .ncd."""
    try:
        import coding_external as ce
        return bool(ce.is_available(op))
    except Exception:
        return False


def coding_mode():
    """One short word for how coding WRITES happen on this machine, for the UI/CLI:
    'external' (an external tool restores), 'signer' (we write, a signer unlocks), or 'manual' (saved .ncd)."""
    if coding_tool_available('restore'):
        return 'external'
    if coding_signer_configured():
        return 'signer'
    return 'manual'


def coding_write_ready():
    """True if a coding WRITE can run from here with no Autel (an external tool or a signer is configured)."""
    return coding_mode() != 'manual'


def restore_button_label(short=False):
    """Label for a restore button, reflecting how the write will happen on this machine."""
    m = coding_mode()
    if m == 'external':
        return 'Restore coding (external tool)' if not short else 'Restore (external tool)'
    if m == 'signer':
        return 'Restore coding (signer)' if not short else 'Restore (signer)'
    return 'Restore coding (needs signer)' if not short else 'Restore (needs signer)'


def _backup_ncd_state(backup_json):
    """(ncd_captured, protocol) for a backup .json, or (False, None). protocol 'confirmed' = our verified
    0x22 read (restorable by the signer); 'external' = an external tool's .ncd (restorable by that tool)."""
    try:
        with open(backup_json, encoding='utf-8') as f:
            o = json.load(f)
        return bool(o.get('ncd_captured')), o.get('ncd_protocol')
    except (OSError, ValueError, TypeError):
        return False, None


def do_restore_coding_external(log, backup_json, ncd_path, vin=None, ip=None, gateway='auto'):
    """Hand the whole restore to the operator's external coding tool (it writes the saved .ncd back).
    Raises InstallerError on failure. ncd_path is the backup's .ncd folder (or file)."""
    import coding_external as ce
    try:
        ce.restore(ncd_path, vin=vin, ip=ip, gateway=gateway, backup_json=backup_json, log=log)
    except ce.CodingToolError as e:
        raise InstallerError('The external coding tool did not restore the coding: %s\nFinish it with that '
                             'tool or Autel / E-Sys from the saved .ncd before relying on the car.' % e)


def do_backup_coding_external(log, backup_json, vin=None, ip=None, gateway='auto'):
    """Fallback when the keyless 0x22 read got versions-only: have the external tool capture the real .ncd
    into the backup's .ncd folder and mark the record. -> the .ncd path. Raises InstallerError on failure."""
    import coding_external as ce
    ncd_dir = backup_json[:-5] + '.ncd'
    os.makedirs(ncd_dir, exist_ok=True)
    ncd_out = os.path.join(ncd_dir, 'coding-external-%s.ncd' % (vin or 'UNKNOWN'))
    try:
        ce.backup(vin=vin, ip=ip, ncd_out=ncd_out, gateway=gateway, log=log)
    except ce.CodingToolError as e:
        raise InstallerError('The external coding tool could not back up the coding: %s' % e)
    try:
        with open(backup_json, encoding='utf-8') as f:
            o = json.load(f)
        o['ncd_captured'] = True
        o['ncd_protocol'] = 'external'
        with open(backup_json, 'w', encoding='utf-8') as f:
            json.dump(o, f, indent=2)
    except (OSError, ValueError) as e:
        raise InstallerError('The external tool wrote the .ncd but the backup record could not be updated: %s' % e)
    return ncd_out


def do_restore_coding(log, backup_json, ip=None, gateway='auto', arch='id7', dry_run=False, confirm=False):
    """Write the saved coding back over the verified protocol. A dry run lists what would be written and
    needs nothing special; a real write needs a coding signer (SecurityAccess is a signature over the seed;
    configure installer/mgu-coding-signer.json). Without a signer the write is refused and you restore the
    saved .ncd with Autel / E-Sys instead. -> exit code."""
    if not backup_json or not os.path.isfile(backup_json):
        raise InstallerError('Pick a coding backup (.json) to restore from.')
    args = ['restore', '--backup', backup_json]
    if dry_run:
        args.append('--dry-run')
    if confirm:
        args.append('--confirm-restore')
    code, _ = _run_coding(args, log, gateway=gateway, ip=ip, arch=arch)
    if code == 2:
        raise InstallerError('Coding was not written: no coding signer is configured for the SecurityAccess the '
                             'write needs (see the log above). Point installer/mgu-coding-signer.json at your '
                             'signing service, or restore the saved .ncd with Autel / E-Sys.')
    if code == 3:
        # the coding VALUES were written, but the CAFD identifier (in the SVK) did not come back: the netto
        # write alone did not re-register it. This is NOT a clean restore - the car needs the CAFD set by FA
        # coding. Return 3 (not an exception) so the caller can hold the Store and guide to FA coding.
        log('NOTE: the coding values were written, but the CAFD identifier did not re-establish (see the log '
            'above). Code HU_MGU by FA (VO) in E-Sys / BimmerCode to set the CAFD, or use an external tool.')
        return 3
    if code:
        raise InstallerError('The coding restore did not complete cleanly (see the log above). Finish it with '
                             'E-Sys / Autel from the saved .ncd files before relying on the car.')
    return code


# -------------------------------------------------------------- restarting the head unit
# What the Store's own "Restart head unit" does: the Node State Manager's normal restart, the request the car's
# own restart sends (mgu-store, native/mgu-updater/README.md, "Restarting the head unit"). It is refused while a
# Store install runs, so a restart never cuts one short. nsm_control exits 0 whether or not it took the request;
# when it cannot, it prints why as "[Error. <why>]". The command has no quotes or backslashes: on Windows ssh
# passes the remote command through its own quoting.
RESTART_CMD = ('L=/var/opt/mgu-deploy/lock; if [ -e $L ]; then read P B < $L; '
               'if [ x$B = x$(cat /proc/sys/kernel/random/boot_id) ] && kill -0 $P 2>/dev/null; '
               'then echo INSTALL_RUNNING; exit 3; fi; fi; /usr/bin/nsm_control --requestRestart 7 --normal 2>&1')
RESTART_BY_HAND = ('Restart it from the car instead: the Store\'s Settings > Restart head unit, or switch the '
                   'ignition off, wait until the screens are dark, and on again - or, on most cars, hold the volume '
                   'knob for about 30 seconds until the screens restart.')


def restart_head_unit(car, log=print):
    """Ask the head unit to restart, as the Store's own button does. Returns once the request is made: the
    unit goes down a few seconds later (wait_for_restart waits for that and for it to come back)."""
    log('Asking the head unit to restart ...')
    code, out = car.run(RESTART_CMD, echo=False)
    text = out.strip()
    for line in text.splitlines():
        if line.strip():
            log('  car> ' + line.strip())
    if code == 3 or 'INSTALL_RUNNING' in text:
        raise InstallerError('An install is still running on the head unit, so it was not restarted. Wait for it '
                             'to finish (a minute or two) and restart again.')
    refused = re.search(r'\[Error\.\s*([^\]]*)\]', text)
    if refused:
        raise InstallerError('The head unit did not take the restart request (%s). %s' % (refused.group(1).strip(), RESTART_BY_HAND))
    if code == 127 or 'nsm_control: not found' in text or 'No such file' in text:
        raise InstallerError('This head unit has no restart command to call. ' + RESTART_BY_HAND)
    if code not in (0, 255):          # 255: ssh was cut off as the unit went down - that is the restart working
        raise InstallerError('The restart request failed (exit %d): %s' % (code, text[-200:]))
    log('Restart requested.')


def head_unit_answers(car):
    code, out = car.run('echo HU_UP', echo=False)
    return code == 0 and 'HU_UP' in out


def wait_for_restart(car, log=print, poll_s=5.0, down_s=180.0, up_s=420.0, sleep=time.sleep, clock=time.monotonic):
    """After restart_head_unit: wait for the unit to go down, then for it to answer on SSH again. A unit that
    never goes down, or never comes back, is an error that says what to try."""
    log('Waiting for the head unit to restart: it goes dark, then comes back (usually one to two minutes) ...')
    t0 = clock()
    went_down = False
    while clock() - t0 < down_s:
        if not head_unit_answers(car):
            went_down = True
            break
        sleep(poll_s)
    if not went_down:
        raise InstallerError('The head unit is still answering %d seconds after the restart request, so it did not '
                             'restart. %s' % (down_s, RESTART_BY_HAND))
    log('  the head unit is down ...')
    t1 = clock()
    last_note = t1
    while clock() - t1 < up_s:
        if head_unit_answers(car):
            log('  the head unit is back (%d s).' % (clock() - t0))
            return
        sleep(poll_s)
        if clock() - last_note >= 30:
            last_note = clock()
            log('  still starting ... %d s' % (clock() - t0))
    raise InstallerError('The head unit did not answer on SSH again within %d minutes. Give it a few more minutes; if '
                         'it is up on the car but SSH stays closed, use Root access > "Enable (repair)".' % (up_s // 60))


def do_restart_head_unit(ip, key, log=print, wait=True, **timing):
    """Restart the head unit at ip (root key) and, with wait, until it answers on SSH again."""
    if not key or not os.path.isfile(key):
        raise InstallerError('The car SSH key is needed. Do the root-access step first, or pick the key.')
    ssh = find_ssh()
    if not ssh:
        raise InstallerError('The OpenSSH client is missing. Windows: Settings > Apps > Optional features > '
                             'add "OpenSSH Client"')
    car = Car(ssh, ip or DEFAULT_IP, key, log=log)
    try:
        restart_head_unit(car, log)
        if wait:
            wait_for_restart(car, log, **timing)
    finally:
        car.close()


# -------------------------------------------------------------- stage C: the App Store (mgu-store)

# Reads the same coding state mgu-install.js's own check does (/dev/shm/rawcodingdata, 0x1030 bytes,
# status flags in byte 0x28: bit 0x08 header-valid, bits 0x02/0x04 default), plus whether the app
# manager (MainApp) and oapcontroller run, and prints one JSON line. It tells a REAL wiped-coding
# state apart from a base-unit false alarm (a coding store the check misreads). JS strings use
# backticks so the remote shell's single quotes pass them through, exactly like CODING_CHECK upstream.
CODING_PROBE = (
    "/usr/bin/node -e '"
    "var fs=require(`fs`),b=null;"
    "try{b=fs.readFileSync(`/dev/shm/rawcodingdata`)}catch(e){}"
    "var len=b?b.length:-1,f=(b&&b.length>0x28)?b[0x28]:-1,nul=String.fromCharCode(0);"
    "var main=false,oapc=false;"
    "try{fs.readdirSync(`/proc`).forEach(function(p){var a;"
    "try{a=fs.readFileSync(`/proc/`+p+`/cmdline`,`utf8`).split(nul)}catch(e){return}"
    # loose MainApp match: any node process running oap-mainapp*/src/main*.js, so a base unit's
    # MainApp (which may live under a different oap_<uid> dir than the verified units) still counts
    "if((a[0]===`node`||a[0].slice(-5)===`/node`)&&a.slice(1).some(function(s){"
    "return s.indexOf(`oap-mainapp`)>=0&&s.indexOf(`/src/main`)>=0&&s.slice(-3)===`.js`}))main=true;"
    "if(a.join(` `).indexOf(`oapcontroller`)>=0)oapc=true})}catch(e){}"
    "var why=(len===0x1030)?(!(f&8)?`invalid`:(f&6)?`default`:`ok`):`unreadable`;"
    "console.log(`CODINGPROBE `+JSON.stringify({len:len,flag:f,"
    "header_valid:f>=0?!!(f&8):null,default_bits:f>=0?!!(f&6):null,"
    "mainapp:main,oapcontroller:oapc,why:why}))'"
)


def diagnose_coding(ssh, ip, key, log=print):
    """SSH in and read the real coding state. -> dict (len, flag, header_valid, default_bits,
    mainapp, oapcontroller, why) or None if it could not be read. Logs a one-line readout."""
    car = Car(ssh, ip, key, log=log)
    try:
        _, out = car.run(CODING_PROBE, echo=False)
    finally:
        car.close()
    m = re.search(r'CODINGPROBE (\{.*\})', out)
    if not m:
        log('Could not read the coding state from the head unit:')
        log((out or '').strip())
        return None
    d = json.loads(m.group(1))
    log('Coding diagnostic: rawcodingdata=%s bytes, flag byte 0x28=%s (header_valid=%s, default=%s), '
        'MainApp running=%s, oapcontroller running=%s -> coding reads as "%s".'
        % (d['len'], d['flag'], d['header_valid'], d['default_bits'], d['mainapp'], d['oapcontroller'], d['why']))
    return d


def coding_verdict_message(d):
    """Turn a diagnose_coding() result into clear guidance for the exit-2 refusal."""
    force = 'use "Install anyway (coding already restored)"'
    if d is None:
        return ('The App Store install was refused by the coding check, and the coding state could not be read. '
                'Restore the coding (code by FA / .ncd), restart the head unit, then try again; or %s if the car '
                'works normally.' % force)
    why = d.get('why')
    if why == 'ok':
        return ('The coding now reads as valid, but the install still refused - restart the head unit and try '
                'again; if it persists, %s.' % force)
    if why == 'unreadable':
        return ('The head unit\'s coding store is not in the format the check expects (it is %s bytes, not the '
                'usual 0x1030) - typical of an older / base MGU. If the car screen shows its normal entertainment '
                'sources and widgets, the coding is fine and this is a false alarm: %s.' % (d.get('len'), force))
    # invalid / default
    if not d.get('mainapp'):
        return ('The coding reads as "%s" and the app manager (MainApp) is not running. The most likely cause is '
                'that the car was coded but the head unit was not FULLY restarted - the check reads an in-memory '
                'copy that only refreshes on a real power cycle. Do a full power cycle (ignition off and on, or '
                'hold the volume knob ~30s) - NOT just the soft "Restart head unit" button, which may not refresh '
                'it - then run the install again. If you have ALREADY power-cycled and the screen shows '
                'entertainment sources and widgets normally, this is a base-unit false alarm: %s.' % (why, force))
    return ('The coding reads as "%s" but MainApp is running, so this is most likely a false alarm: %s.'
            % (why, force))


def do_store_install(node, ip, key, no_renderer=False, no_uplink=False, log=print, from_dir=None,
                     restart=False, force_coding=False, ssh=None):
    """Install the on-car MGU App Store with the bundled mgu-install.js.

    from_dir: a folder `usb-repo` staged earlier (it holds mgu-repo/mgu-store): the Store package is
    taken from there instead of GitHub, so this machine needs no internet (the Pocket box).
    restart: then restart the head unit and wait for it - the Store only starts after a restart.
    force_coding: pass --force-coding, so the install proceeds even if the coding check does not pass
    (for a base unit whose coding is restored and working but whose coding store the check misreads).
    ssh: the OpenSSH client path; when given, a coding refusal is diagnosed over SSH for a clear verdict."""
    if not os.path.isfile(STORE_JS):
        raise InstallerError('The App Store installer is missing (expected it in %s).' % STORE_DIR)
    if not key or not os.path.isfile(key):
        raise InstallerError('The car SSH key is needed. Do the root-access step first, or pick the key.')
    if from_dir:
        log('Installing the MGU App Store on the head unit from the package staged in %s ...' % from_dir)
    else:
        log('Installing the MGU App Store on the head unit (downloads the Store package; needs internet here) ...')
    argv = [node, STORE_JS, 'first-install', '--identity', key, '--no-restart-prompt']
    if force_coding:
        argv.append('--force-coding')
    if from_dir:
        argv += ['--from', from_dir]
    if ip:
        argv += ['--host', ip]
    if no_renderer:
        argv.append('--no-renderer')
    if no_uplink:
        argv.append('--no-uplink')
    p = popen_noinput(argv, cwd=STORE_DIR, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    saw_coding_refusal = False
    for raw in iter(p.stdout.readline, b''):
        line = raw.decode('utf-8', 'replace').rstrip('\r\n')
        log('  store> ' + line)
        if 'coding is missing' in line:
            saw_coding_refusal = True
    p.stdout.close()
    code = p.wait()
    # Exit 2 is overloaded in mgu-install.js (coding refusal, but also a usage error or a too-old deploy
    # tool), so only treat it as coding when checkCoding actually printed its "coding is missing" line.
    if code == 2 and saw_coding_refusal and not force_coding:
        # Root already worked and the head unit answered - diagnose the real coding state so the user
        # knows restore-and-restart vs a base-unit false alarm, and can use "Install anyway" if it is false.
        log('The install was refused by the coding check. Reading the head unit\'s coding state ...')
        d = diagnose_coding(ssh, ip, key, log) if ssh else None
        raise InstallerError(coding_verdict_message(d))
    if code == 2 and saw_coding_refusal:
        # force_coding was on, so the coding gate was skipped: a 2 after that is the on-unit install step.
        raise InstallerError('The on-unit install step refused (exit 2) even with the coding check forced. '
                             'See the log above - the coding may genuinely be stopping the app manager.')
    if code == 2:
        raise InstallerError('The App Store installer refused the request or the usage was wrong (see above).')
    if code:
        raise InstallerError('The App Store install failed (exit %d; see above).' % code)
    if restart:
        log('App Store installed. Restarting the head unit so the Store can start ...')
        do_restart_head_unit(ip, key, log=log)
        log('The head unit is back. The Store\'s tile is under Apps; give it a minute to finish starting.')
    else:
        log('App Store installed. It starts after the head unit restarts: press "Restart head unit" here, or '
            'restart it from the car (Settings, or ignition off and on).')
    log('Afterwards the client installs and updates apps from the car screen - Apps > Store.')


# ---- BeeM-Flash wireless bridge: a root helper (tools/beem-flash, MIT, TunedByWali) that lets a phone /
# xHP reach the car THROUGH the MGU over Wi-Fi, so no ENET cable or paid Wi-Fi-ENET adapter is needed. It
# installs the same way the MGU's own renderer daemon does: files on /var/opt + a systemd unit. The bridge
# is OFF by default and consent-gated ON THE CAR; the installer only deploys the helper and runs its
# read-only probes for testing / development. See tools/beem-flash/docs/BRIDGE.md.
BEEM_REMOTE = '/var/opt/bimmhacks-beem'        # where the files are staged on the unit before install.sh
MGUCHECK_REMOTE = '/var/opt/bimmhacks-check'    # where mgu-check.js is staged on the unit before it runs
BRIDGE_DEFAULT_UID = '12261'                   # the BeeM-Flash app's default uid (car: SETUP > DIAG > P8)
BEEM_BRIDGE_FILES = ['beem-bridged.js', 'beem-bridged.service', 'install.sh']
# Read-only diagnostic for a helper that installed but does not answer. Busybox-safe (the unit's shell is
# not bash): the daemon's own log, whether its process is alive, which control sockets exist, and whether
# /run is writable at all - a read-only /run is why the /run socket can be missing while the daemon lives.
BEEM_LOG_CMD = (
    'echo "== bridge.log (last 120 lines) =="; tail -n 120 /var/opt/beem-bridge/bridge.log 2>/dev/null '
    '|| echo "(no /var/opt/beem-bridge/bridge.log)"; '
    'echo; echo "== recorded pid =="; cat /var/opt/beem-bridge/bridge.pid 2>/dev/null || echo "(none)"; '
    'echo "== beem-bridged processes =="; ps 2>/dev/null | grep beem-bridged | grep -v grep || echo "(not running)"; '
    'echo "== control sockets =="; ls -l /run/beem-bridge/ 2>&1; ls -l /dev/shm/beem-bridge/ 2>&1; '
    'echo "== is /run writable? =="; '
    '(touch /run/.beem-wtest 2>/dev/null && echo "/run is writable" && rm -f /run/.beem-wtest) '
    '|| echo "/run is NOT writable - the daemon cannot create its /run socket"; '
    'echo "== systemd unit =="; ls -l /etc/systemd/system/beem-bridged.service 2>&1')

# action -> (subdir under tools/beem-flash, files to copy, base command, intro line)
BEEM_JOBS = {
    'probe':     ('beem-bridge', BEEM_BRIDGE_FILES, 'sh install.sh --probe',
                  'Checking what this head unit can do for the bridge (read-only - changes nothing) ...'),
    'install':   ('beem-bridge', BEEM_BRIDGE_FILES, 'sh install.sh',
                  'Installing the BeeM-Flash bridge helper (root service; starts at boot, verifies it answers) ...'),
    'status':    ('beem-bridge', ['install.sh'], 'sh install.sh --status',
                  'Asking the running bridge helper for its state ...'),
    # read-only: the daemon's own log + whether it is alive and which sockets exist. This is what says
    # WHY a detached helper did not answer (install.sh only ever probes the /run socket).
    'log':       ('beem-bridge', [], BEEM_LOG_CMD,
                  'Reading the bridge helper log and runtime state (read-only) ...'),
    'uninstall': ('beem-bridge', ['uninstall.sh'], 'sh uninstall.sh',
                  'Removing the BeeM-Flash bridge helper and stopping its access point ...'),
    'car-probe': ('bridge-probes', ['probe-car.sh'], 'sh probe-car.sh',
                  'Running the read-only car-side bridge probe (network topology + phone->unit reachability) ...'),
}


def beem_wifi_ifaces(out):
    """The Wi-Fi interfaces the bridge probe recommends opening (from its "--open-iface a,b" line)."""
    m = re.search(r'--open-iface\s+([A-Za-z0-9_.,-]+)', out or '')
    return m.group(1) if m else ''


def _beem_install_args(app_uid=None, open_iface=None, channel=None, take_iface=False, no_systemd=False):
    """Validate and build the install.sh option string (these go into a remote shell command)."""
    args = ''
    if app_uid:
        if not re.match(r'^[0-9]+$', str(app_uid)):
            raise InstallerError('The app uid must be a number (car: SETUP > DIAG, line P8).')
        args += ' --app-uid %s' % app_uid
    if open_iface:
        if not re.match(r'^[A-Za-z0-9_.,-]+$', open_iface):
            raise InstallerError('open-iface takes interface names only (e.g. wlan_bridge).')
        args += ' --open-iface %s' % open_iface
    if channel:
        if not re.match(r'^[0-9]+$', str(channel)):
            raise InstallerError('The Wi-Fi channel must be a number.')
        args += ' --channel %s' % channel
    if take_iface:
        args += ' --take-iface'
    if no_systemd:
        args += ' --no-systemd'
    return args


def do_beem(action, ssh, ip, key, log=print, **opts):
    """Deploy a BeeM-Flash bridge script to the rooted head unit over SSH and run it. 'probe' / 'status' /
    'car-probe' are read-only; 'install' adds a root service; 'uninstall' removes it. Install options come
    through **opts (app_uid, open_iface, channel, take_iface, no_systemd). The bridge itself stays OFF
    until the owner turns it on from the app on the car. -> (exit code, output)."""
    if action not in BEEM_JOBS:
        raise InstallerError('Unknown bridge action: %s' % action)
    subdir, files, cmd, intro = BEEM_JOBS[action]
    if action == 'install':
        cmd += _beem_install_args(**opts)
    if not key or not os.path.isfile(key):
        raise InstallerError('The car SSH key is needed. Do the root-access step first, or pick the key.')
    src = os.path.join(BEEM_DIR, subdir)
    for f in files:
        if not os.path.isfile(os.path.join(src, f)):
            raise InstallerError('BeeM-Flash bridge files are missing (expected %s in %s).' % (f, src))
    car = Car(ssh, ip, key, log=log)
    try:
        test_connection(car, log)
        log(intro)
        remote = BEEM_REMOTE + '/' + subdir
        car.run('mkdir -p %s' % remote, echo=False)
        for f in files:
            with open(os.path.join(src, f), 'rb') as fh:
                data = fh.read()
            code, _ = car.run('cat > %s/%s' % (remote, f), stdin_data=data, echo=False)
            if code:
                raise InstallerError('Could not copy %s to the head unit (exit %d).' % (f, code))
        code, out = car.run('cd %s && %s' % (remote, cmd))
        if action == 'probe' and ('hostapd: MISSING' in out or 'AP mode supported:       NO' in out
                                  or 'iw: MISSING' in out):
            log('')
            log('NOTE: this head unit cannot host its OWN Wi-Fi network - hostapd / iw are missing (or the')
            log('radio has no AP mode). "WI-FI: OWN" will not come up on this car, however the helper is')
            log('installed. The bridge still works on a network the car is ALREADY on: install with the')
            log('"open car-Wi-Fi iface" field set to the car\'s Wi-Fi interface (wlan_bridge above), then')
            log('join that network from the phone - or join the car to your phone\'s hotspot instead.')
            log('Read the "firewall (read-only)" lines above: the head unit filters its Wi-Fi with an')
            log('allow-list, so if the bridge ports read BLOCKED, that open-iface install is what opens')
            log('them (from BeeM-Flash v2.30 this works on nftables units, where it used to do nothing).')
        if action == 'car-probe' and 'Phase B' in out and '>>> REACHED' not in out:
            log('')
            log('RESULT: the phone never reached the head unit - in EITHER phase. Phase B had a temporary')
            log('accept rule in place, so the firewall is NOT what is stopping it, and the test listener')
            log('bound fine (it would have said otherwise). That means the wireless path itself carries')
            log('nothing - client isolation on that Wi-Fi is the leading explanation.')
            log('Before settling on that, do the cheap check: install with "wifi" in the "open car-Wi-Fi')
            log('iface" field. From BeeM-Flash v2.31 the install reads the car\'s firewall properly and')
            log('says outright if the bridge ports are dropped - the earlier "accepted" reading was wrong.')
            log('If the tool still cannot connect after that, it is the wireless path. What does work')
            log('then: join the CAR to an ordinary Wi-Fi router / travel router with client')
            log('(AP) isolation turned OFF, put the tool on that same network, and point it at the car\'s')
            log('address on that interface. Re-run this probe there to confirm before trusting it.')
            log('Also check the phone stayed on that Wi-Fi - iOS drops to cellular when it says')
            log('"No Internet Connection", and then nothing reaches 172.x at all.')
        if action == 'car-probe' and re.search(r'6801\s+NOT listening', out):
            log('')
            log('NOTE: the car\'s BeeM-Flash APP is not listening on TCP 6801 (HSFZ/ENET) - that is the port')
            log('MHD, E-Sys and ISTA use, so they cannot connect even when the network path is fine (DoIP')
            log('13400 is up). Update the BeeM-Flash app ON THE CAR (Apps > Store) to v2.30.0 or newer and')
            log('turn BRIDGE: ON, then run this probe again. The helper here cannot provide that listener.')
        if action == 'install':
            why = []
            if 'firewall DROPS the bridge ports' in out:
                log('')
                log('NOTE: the car\'s own firewall is DROPPING the bridge ports on Wi-Fi - MHD / E-Sys /')
                log('ISTA cannot reach the car until that is opened. Put "wifi" in the "open car-Wi-Fi')
                log('iface" field and install again (that covers the car\'s Wi-Fi and a phone hotspot).')
            if 'no hostapd/iw' in out and not opts.get('open_iface'):
                log('')
                log('NOTE: this unit cannot host its own Wi-Fi AND you installed with an empty "open car-Wi-Fi')
                log('iface" field, so no firewall ports were opened - the helper is not doing anything here yet.')
                log('Run "Check unit (AP probe)" (it fills that field in for you), then install again.')
            if ('read-only /etc' in out or '/etc is read-only' in out
                    or 'NOT started at boot' in out):
                why.append('/etc is read-only on this unit, so no boot service could be written. The helper '
                           'runs now (transient or background) but will NOT start again after a head-unit '
                           'restart - re-run this install after one.')
            if 'NOT answering' in out:
                why.append('The helper started but did not answer on its control socket. Press "Bridge log" '
                           'to read its own log - that says why.')
            if code:
                raise InstallerError('The bridge helper install did not finish (exit %d).%s'
                                     % (code, ('\n- ' + '\n- '.join(why)) if why
                                        else ' See the log above.'))
            for w in why:
                log('NOTE: ' + w)
        return code, out
    finally:
        car.close()


def do_mgu_check(ssh, ip, key, log=print):
    """Run the read-only on-car cluster / MGU Styles check (mgu-check.js) over SSH and show its report.
    It only READS the head unit (its files, and the cluster renderer's status socket as a client that
    draws nothing); it writes nothing on the car. From the MGU Styles session; see tools/mgu-check/.
    -> (exit code, output)."""
    if not os.path.isfile(MGUCHECK_JS):
        raise InstallerError('The cluster check script is missing (expected %s).' % MGUCHECK_JS)
    if not key or not os.path.isfile(key):
        raise InstallerError('The car SSH key is needed. Do the root-access step first, or pick the key.')
    car = Car(ssh, ip, key, log=log)
    try:
        test_connection(car, log)
        log('Running the read-only cluster / MGU Styles check on the head unit (changes nothing) ...')
        car.run('mkdir -p %s' % MGUCHECK_REMOTE, echo=False)
        with open(MGUCHECK_JS, 'rb') as fh:
            data = fh.read()
        code, _ = car.run('cat > %s/mgu-check.js' % MGUCHECK_REMOTE, stdin_data=data, echo=False)
        if code:
            raise InstallerError('Could not copy the check to the head unit (exit %d).' % code)
        code, out = car.run('cd %s && /usr/bin/node mgu-check.js' % MGUCHECK_REMOTE)
        if code == 2:
            raise InstallerError('The cluster check rejected its arguments (exit 2) - this is a bug; send the log.')
        if code:
            raise InstallerError('The cluster check could not run on the head unit (exit %d; see above). '
                                 'It needs a rooted MGU with Node.' % code)
        return code, out
    finally:
        car.close()


def set_bridge_code(log=print):
    """Change the shared Wireless Bridge access code: prompt for a new code and rewrite BRIDGE_CODE_HASH
    in this file (only the SHA-256 is stored). The owner runs this, then rebuilds the client package so the
    chosen testers' builds carry the new code."""
    import getpass
    try:
        code = getpass.getpass('New Wireless Bridge access code: ')
        again = getpass.getpass('Repeat it: ')
    except (EOFError, KeyboardInterrupt):
        raise InstallerError('Cancelled; nothing changed.')
    code = code.strip()
    if not code or code != again.strip():
        raise InstallerError('The codes were empty or did not match; nothing changed.')
    h = hashlib.sha256(code.encode('utf-8')).hexdigest()
    src_path = os.path.abspath(__file__)
    with open(src_path, encoding='utf-8') as f:
        src = f.read()
    new, n = re.subn(r"^BRIDGE_CODE_HASH = '[0-9a-f]{64}'",
                     "BRIDGE_CODE_HASH = '%s'" % h, src, count=1, flags=re.M)
    if n != 1:
        raise InstallerError('Could not find the BRIDGE_CODE_HASH line to update in %s.' % src_path)
    with open(src_path, 'w', encoding='utf-8') as f:
        f.write(new)
    log('Wireless Bridge access code updated (stored as a SHA-256 hash).')
    log('Rebuild the package so your testers get it:  python3 installer/make_client_package.py --pc')
    log('Give the new code only to the testers you intend to let in.')


# ---- extra app sources installed through the Store (idrive-apps, and our own apps) --------------

# the Store's built-in sources ship with first-install; these two tabs are about these repos
IDRIVE_APPS_REPO = 'robertnisipeanu/idrive-apps'
CARAPPS_REPO = 'IterioDev/car-apps'          # iDrive 8 focused apps and tools (PolyForm Strict licence)
RIDETUBE_REPO = 'JustAnotherPU/ridetube'     # RideTube: an unofficial YouTube client (GPL-3), parked-only video
# our own apps: the repo that holds the Bimmhacks apps (defaults to this project's own repo)
BIMMHACKS_APPS_REPO = os.environ.get('BIMMHACKS_APPS_REPO', 'waliworld/Bimmhacks')
APP_GUIDE = os.path.join(REPO, 'docs', 'MAKE-YOUR-OWN-APP.md')


def do_usb_repo(node, dest, inputs, log=print):
    """Stage a repository (apps) onto a folder / USB stick with the Store's mgu-install.js usb-repo,
    so a car installs it from the USB page without the car needing internet. -> the mgu-repo folder."""
    if not os.path.isfile(STORE_JS):
        raise InstallerError('The App Store installer is missing (expected it in %s).' % STORE_DIR)
    if not dest:
        raise InstallerError('Pick a folder or USB stick to stage onto.')
    os.makedirs(dest, exist_ok=True)
    log('Staging %s onto %s (downloads the apps once; needs internet on this PC) ...'
        % (', '.join(inputs) if inputs else 'the default repository', dest))
    argv = [node, STORE_JS, 'usb-repo', dest] + list(inputs)
    p = popen_noinput(argv, cwd=STORE_DIR, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    for raw in iter(p.stdout.readline, b''):
        log('  store> ' + raw.decode('utf-8', 'replace').rstrip('\r\n'))
    p.stdout.close()
    code = p.wait()
    if code == 2:
        raise InstallerError('Staging was refused or the usage was wrong (see above).')
    if code:
        raise InstallerError('Staging the apps failed (exit %d; see above).' % code)
    repo = os.path.join(dest, 'mgu-repo')
    log('Staged. Put this stick in the car and open Apps > Store > USB to install.')
    return repo


# ---- adding a source to the on-car Store ---------------------------------------------------------
# The Store's updater takes a "source-add" request over its socket on the unit (mgu-store,
# native/mgu-updater/README.md "The socket"); unit_add_source.js does that, sent over ssh and run
# with the unit's own Node. These repos are the updater's default sources: nothing to add for them.
STORE_SOURCE_JS = os.path.join(HERE, 'unit_add_source.js')
DEPLOY_TOOL = '/var/opt/mgu-deploy/mgu-deploy.sh'      # the Store's deploy tool: present = Store installed
BUILTIN_SOURCES = {'cauliflowermossgrape/idrive7-apps': 'idrive7-apps', IDRIVE_APPS_REPO.lower(): 'idrive-apps',
                   CARAPPS_REPO.lower(): 'car-apps'}
SOURCE_RE = re.compile(r'^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$')
CHANNEL_RE = re.compile(r'^(releases|tags|branch(:\S+)?)$')


class StoreNotReady(InstallerError):
    """the Store is on the car but its updater is not running yet (it starts with the head unit): not a failure"""


def store_present(car):
    """is the on-car Store (its deploy tool) installed on this head unit?"""
    _code, out = car.run('test -f %s && echo STORE_PRESENT; true' % DEPLOY_TOOL, echo=False)
    return 'STORE_PRESENT' in out


def add_store_source(car, repo, channel='releases', log=print, wait_s=None):
    """Add a GitHub repo as a source of the car's Store. -> 'added' or 'already'; raises with the
    updater's reason otherwise. Read-only for the car apart from the Store's own sources.json.
    wait_s: how long to keep trying for the updater to be up (default about 24 s; after a head-unit
    restart it needs longer)."""
    if not SOURCE_RE.match(repo or ''):
        raise InstallerError('The source must be a GitHub owner/repo, e.g. JustAnotherPU/ridetube.')
    if not CHANNEL_RE.match(channel or ''):
        raise InstallerError('The channel must be releases, tags, branch or branch:<name>.')
    if not os.path.isfile(STORE_SOURCE_JS):
        raise InstallerError('unit_add_source.js is missing next to the installer.')
    with open(STORE_SOURCE_JS, 'rb') as f:
        script = f.read()
    log('Adding %s (%s) as a source of the car\'s Store ...' % (repo, channel))
    import shlex
    wait_arg = ' --wait=%d' % int(wait_s) if wait_s else ''
    code, out = car.run('/usr/bin/node - %s %s%s' % (shlex.quote(repo), shlex.quote(channel), wait_arg),
                        stdin_data=script, echo=False)
    verdict = ''
    for line in out.splitlines():
        if line.strip():
            log('  store> ' + line)
        if line.startswith(('ADDED ', 'ALREADY ', 'WAITING:', 'ERROR:')):
            verdict = line.strip()
    if code == 0 and verdict.startswith('ADDED '):
        return 'added'
    if code == 0 and verdict.startswith('ALREADY '):
        return 'already'
    if code == 3 and verdict.startswith('WAITING:'):
        raise StoreNotReady(verdict[len('WAITING:'):].strip())
    why = verdict[len('ERROR:'):].strip() if verdict.startswith('ERROR:') else (out.strip()[-300:] or 'no answer from the car')
    raise InstallerError('Could not add %s to the car\'s Store: %s' % (repo, why))


def do_install_apps_source(node, ip, key, repo, label, stage_dir=None, log=print, channel='releases', from_dir=None,
                           restart_store=False):
    """Make an extra app source available on the car. These apps install through the on-car Store:

      - stage_dir given  -> write the repo to a USB folder (works offline); the car installs it
                            from Apps > Store > USB. No car internet needed.
      - no stage_dir     -> make sure the Store is installed (installing it if not; from_dir: the
                            package staged on this machine), then ADD the repo to the Store's sources
                            over ssh - the Store shows its apps once it has read them (car internet).
                            A built-in source (idrive-apps, car-apps, idrive7-apps) is already there.
      - restart_store    -> a Store installed here, or one whose updater is not running yet, needs the head
                            unit restarted to start: do that (and wait for it) instead of asking the user to.
    -> 'staged' | 'builtin' | 'added' | 'already'
       | 'pending' (the Store's updater is not up and the unit was not restarted: restart it, then retry)
       | 'slow'    (restarted, but the updater is still not up: give it a few minutes, then retry)
    """
    if not SOURCE_RE.match(repo or ''):
        raise InstallerError('The source must be a GitHub owner/repo, e.g. robertnisipeanu/idrive-apps.')
    if stage_dir:
        log('Staging %s to %s for offline install on the car ...' % (label, stage_dir))
        do_usb_repo(node, stage_dir, ['github:' + repo], log=log)
        log('%s staged. Put the stick in the car and open Apps > Store > USB to install.' % label)
        return 'staged'
    if not key or not os.path.isfile(key):
        raise InstallerError('The car SSH key is needed (or stage to a USB folder instead).')
    ssh = find_ssh()
    if not ssh:
        raise InstallerError('The OpenSSH client is missing. Windows: Settings > Apps > Optional features > '
                             'add "OpenSSH Client"')
    car = Car(ssh, ip, key, log=log)
    restarted = False
    try:
        if not store_present(car):
            log('The on-car Store is not installed yet - installing it first ...')
            do_store_install(node, ip, key, log=log, from_dir=from_dir, restart=restart_store, ssh=ssh)
            restarted = restart_store
        if repo.lower() in BUILTIN_SOURCES:
            log('%s is a built-in Store source (%s): it is already in the car\'s Store. On the car open '
                'Apps > Store, find the apps and Install.' % (label, BUILTIN_SOURCES[repo.lower()]))
            return 'builtin'
        result = None
        for attempt in (1, 2):
            try:
                # after a restart the updater takes a while to come up: keep trying longer
                result = add_store_source(car, repo, channel, log=log, wait_s=150 if restarted else None)
                break
            except StoreNotReady as e:
                if restart_store and not restarted and attempt == 1:
                    log('The Store\'s updater is not running (%s): restarting the head unit so it starts ...' % e)
                    restart_head_unit(car, log)
                    wait_for_restart(car, log)
                    restarted = True
                    continue
                if restarted:
                    log('The head unit restarted, but the Store\'s updater is still not up (%s).' % e)
                    log('Give it a few more minutes, then add %s again.' % label)
                    return 'slow'
                log('The Store\'s updater is not running yet (%s).' % e)
                log('It starts with the head unit: restart the head unit (the "Restart head unit" button, or the '
                    'car\'s Settings), wait a minute, then add %s again.' % label)
                return 'pending'
        if result == 'already':
            log('%s was already a source of the car\'s Store.' % label)
        else:
            log('%s added as a source of the car\'s Store.' % label)
        log('On the car: Apps > Store - its apps appear once the Store has read the source (the car needs internet).')
        log('(A source with no published Release, catalog or mgu-repo.json lists nothing: '
            'docs/MAKE-YOUR-OWN-APP.md, section 5.)')
        return result
    finally:
        car.close()


def source_done_message(result, label):
    """what to tell the user once do_install_apps_source has finished"""
    return {
        'staged': '%s staged - put the stick in the car and open Apps > Store > USB to install.' % label,
        'builtin': '%s is a built-in source of the car\'s Store: open Apps > Store on the car and install.' % label,
        'added': '%s was added to the car\'s Store: open Apps > Store on the car and install (the car needs internet to read it).' % label,
        'already': '%s was already in the car\'s Store: open Apps > Store on the car.' % label,
        'pending': 'The Store is installed, but its updater only starts with the head unit. Restart the head unit, '
                   'wait a minute, then add %s again.' % label,
        'slow': 'The head unit restarted, but the Store has not finished starting. Give it a few more minutes, '
                'then add %s again.' % label,
    }.get(result, 'Done.')


# ------------------------------------------------------------ PIDs from a capture (installer/pid_capture.py)

def do_pid_capture(path, log=print, out_dir=None):
    """Which identifiers a logging tool read from the car: analyse a Wireshark capture of the ENET link (or a
    root-tool session log) and write the report + a custom_pids.json for Bimmhacks Tuner next to it."""
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import pid_capture as pc
    if not os.path.isfile(path):
        raise InstallerError('Capture not found: %s' % path)
    log('Reading %s ...' % path)
    try:
        if path.lower().endswith(('.pcap', '.pcapng', '.cap')):
            frames = pc.frames_from_capture(path)
        else:
            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                frames = pc.frames_from_journal(f.read())
    except (OSError, ValueError) as e:
        raise InstallerError('Could not read the capture: %s' % e)
    if not frames:
        raise InstallerError('No diagnostic frames in it. Capture the ENET link (HSFZ on TCP port 6801) while the tool logs.')
    report = pc.analyze(frames)
    sk = pc.skeleton(report)
    out_dir = out_dir or os.path.dirname(os.path.abspath(path))
    base = os.path.join(out_dir, os.path.splitext(os.path.basename(path))[0])
    with open(base + '.pids.json', 'w', encoding='utf-8') as f:
        json.dump(report, f, indent=2)
    with open(base + '.custom_pids.json', 'w', encoding='utf-8') as f:
        json.dump(sk, f, indent=2)
    for line in pc.summary_lines(report):
        log('  ' + line)
    log('Report: ' + base + '.pids.json')
    log('Custom PID file (%d entries): %s - copy it into the Tuner\'s data folder as custom_pids.json' % (len(sk['pids']), base + '.custom_pids.json'))
    return base + '.custom_pids.json'


# ----------------------------------------------------------------------------- window

# One light surface, one ink, one accent. No dark bars: the window reads like a well-made form.
BG = '#f3f4f6'            # window
PANEL = '#ffffff'         # cards, header, console
LINE = '#e2e5ea'          # hairlines
INK = '#1b1f27'           # text
MUTED = '#6b7280'         # secondary text
ACCENT = '#1c5fd6'        # the one accent (buttons, active tab, brand mark)
ACCENT_DK = '#154aa8'
ACCENT_SOFT = '#e9f0fd'
DANGER = '#b42318'
DANGER_SOFT = '#fdecea'
DANGER_LINE = '#f2c4bd'
GOOD = '#1f7a4d'
GOOD_SOFT = '#e6f4ec'
WARN = '#8a4b00'
WARN_SOFT = '#fff4e5'
CHIP_BG = '#eef0f3'

CREDITS = [
    ('Flashing app, installer & Bimmhacks apps', 'Developed by Mr. Wali'),
    ('MGU custom apps (idrive7-apps)', 'cauliflowermossgrape - MIT'),
    ('Root over ENET (idrive7-8-ssh-root)', 'cauliflowermossgrape - public domain'),
    ('MGU App Store (mgu-store)', 'Robert Nisipeanu & IterioDev - GPL-3.0'),
    ('idrive-apps (cluster / HUD maps)', 'Robert Nisipeanu & contributors - GPL-3.0'),
    ('car-apps (iDrive 8 apps & tools)', 'IterioDev - PolyForm Strict 1.0.0'),
    ('RideTube (unofficial YouTube client)', 'JustAnotherPU - GPL-3.0'),
    ('BeeM-Flash wireless bridge', 'TunedByWali - MIT'),
    ('Doom engine (doomgeneric) + Freedoom', 'id Software lineage / Freedoom - GPL-2.0'),
]


RESTART_NOTE = ('\n\nIf the Store is not on the car yet, or has not started, the head unit restarts once '
                '(about two minutes, the screens go dark) so it can. Park the car and keep the ignition on.')


# ------------------------------------------------------------- one-click: everything in one place

def backup_when(taken):
    """'20261128T191502Z' -> '26-11-28 19:15' (anything else is shown as it is)."""
    m = re.match(r'^\d{2}(\d{2})(\d{2})(\d{2})T(\d{2})(\d{2})', taken or '')
    return '%s-%s-%s %s:%s' % m.groups() if m else (taken or '')


def list_coding_backups(out_dir=None):
    """Every coding backup in the folder, newest first -> [{path, vin, taken, cafds, ncd, arch}]."""
    out_dir = out_dir or CODING_BACKUP_DIR
    rows = []
    if not os.path.isdir(out_dir):
        return rows
    for n in os.listdir(out_dir):
        if not (n.startswith('coding-backup-') and n.endswith('.json')):
            continue
        path = os.path.join(out_dir, n)
        try:
            with open(path, encoding='utf-8') as f:
                b = json.load(f)
        except (OSError, ValueError):
            continue
        captured = bool(b.get('ncd_captured'))
        confirmed = captured and b.get('ncd_protocol') == 'confirmed'   # the only restorable-here state
        rows.append({'path': path, 'vin': b.get('vin') or 'unknown', 'taken': b.get('taken') or '',
                     'cafds': len(b.get('cafd') or []), 'ncd': confirmed,
                     'data': 'full' if confirmed else 'unver' if captured else 'info',
                     'arch': b.get('arch') or ''})
    rows.sort(key=lambda r: (r['taken'], r['path']), reverse=True)
    return rows


def identify_car(log, gateway='auto'):
    """Read-only, ONE status read: -> (vin|None, family 'id7'|'id8'|None, level|None, suggested arch|None).
    id8 suggests id8-bdc3 (M2/M3/M4/X3M/X4M); X7 LCI / XM / U-chassis cars need id8-bcp instead."""
    ensure_cryptography(log)
    lines = []

    def grab(m):
        lines.append(m)
        log(m)
    run_ssh_root('status', grab, gateway=gateway)
    vin = vin_from_output(lines)
    fam = level = None
    for m in lines:
        found = _BTLD_LEVEL.search(m)
        if found:
            fam, level = software_family(int(found.group(1))), '%s.%s.%s' % found.groups()
            break
    return vin, fam, level, ({'id8': 'id8-bdc3', 'id7': 'id7'}.get(fam))


ONE_CLICK_STEPS = ('backup', 'flash', 'restore', 'store')
STEP_NAMES = {'backup': 'Back up coding', 'flash': 'Flash + enable SSH', 'restore': 'Restore coding',
              'store': 'Install App Store'}


def one_click_summary(results):
    """[(step, status, note)] -> the human summary the log and the dialog show."""
    marks = {'done': 'DONE  ', 'failed': 'FAILED', 'skipped': 'skip  ', 'manual': 'TO DO ', 'not run': '  -   '}
    return '\n'.join('%s  %s%s' % (marks.get(st, st), STEP_NAMES.get(k, k), (' - ' + note) if note else '')
                     for k, st, note in results)


def do_full_setup(log, vin, arch, steps, gateway='auto', node=None, ssh=None):
    """One-click: back up coding -> flash + enable SSH -> restore coding -> restart -> App Store, in order.
    steps: the subset of ONE_CLICK_STEPS to run (the backup always runs before a flash). Stops at the
    first failure and says exactly what is done and what is left. -> Done(summary).

    Safety is the same as the single buttons, because it CALLS them: the flash still goes through
    do_root (backup gate, head-unit mismatch guard, VIN check), and the restore only writes coding this
    tool read from this car (CAFD versions + VIN must match)."""
    steps = set(steps or ())
    if 'flash' in steps:
        steps.add('backup')
    if not steps:
        raise InstallerError('Tick at least one step.')
    if ('flash' in steps or 'restore' in steps) and not (vin and re.match(r'^[A-HJ-NPR-Z0-9]{17}$', vin.upper())):
        raise InstallerError('A valid 17-character VIN is needed. Click "Identify car" (or type it in).')
    if 'flash' in steps and not arch:
        raise InstallerError('Pick the head unit first: click "Identify car", or choose id7 / id8-bdc3 / id8-bcp.')
    results = [(k, 'not run', '') for k in ONE_CLICK_STEPS]
    state = {'backup_json': None, 'ncd': False, 'protocol': None, 'key': None, 'ip': None}

    def mark(k, st, note=''):
        results[ONE_CLICK_STEPS.index(k)] = (k, st, note)

    def stop(k, err):
        mark(k, 'failed', str(err).split('\n')[0][:160])
        for j, (kk, st, _) in enumerate(results):
            if st == 'not run' and kk not in steps:
                results[j] = (kk, 'skipped', '')
        text = one_click_summary(results)
        log('')
        log('ONE-CLICK STOPPED at "%s". Nothing after it was run.' % STEP_NAMES[k])
        for line in text.split('\n'):
            log('  ' + line)
        raise InstallerError('Stopped at "%s": %s\n\n%s' % (STEP_NAMES[k], err, text))

    for k in ONE_CLICK_STEPS:
        if k not in steps:
            mark(k, 'skipped')
    log('ONE-CLICK SETUP for %s (head unit %s): %s' % (vin or '?', arch or '?',
        ' -> '.join(STEP_NAMES[k] for k in ONE_CLICK_STEPS if k in steps)))

    if 'backup' in steps:
        log('')
        log('== 1/4  Back up coding')
        try:
            txt = do_backup_coding(log, vin=vin, gateway=gateway, arch=arch or 'id7')
        except InstallerError as e:
            stop('backup', e)
        bj = (txt[:-4] + '.json') if txt and txt.endswith('.txt') else latest_coding_backup(vin=vin)
        state['backup_json'] = bj if bj and os.path.isfile(bj) else None
        if state['backup_json']:
            cap, proto = _backup_ncd_state(state['backup_json'])
            state['ncd'] = cap and proto == 'confirmed'
            state['protocol'] = proto if cap else None
            # fallback: the keyless 0x22 read got versions-only, but the operator's external tool can
            # capture the real .ncd - use it so the coding is still restorable (by that tool)
            if not state['ncd'] and coding_tool_available('backup'):
                log('Coding was not handed over to the keyless read - asking the external coding tool for it ...')
                try:
                    do_backup_coding_external(log, state['backup_json'], vin=vin, ip=state.get('ip'), gateway=gateway)
                    state['protocol'] = 'external'
                except InstallerError as e:
                    log('The external coding tool could not capture it either: %s' % str(e).split('\n')[0])
        captured = state['ncd'] or state.get('protocol') == 'external'
        mark('backup', 'done', ('coding data captured' + (' (external tool)' if state.get('protocol') == 'external'
             else '') if captured else 'versions only - no coding data')
             + (' (%s)' % os.path.basename(state['backup_json']) if state['backup_json'] else ''))

    if 'flash' in steps:
        log('')
        log('== 2/4  Flash + enable SSH')
        try:
            state['key'] = do_root('flash', log, vin=vin, gateway=gateway, arch=arch, backup_confirmed=True)
        except InstallerError as e:
            stop('flash', e)
        state['ip'] = ip_from_key(state['key']) if state['key'] else None
        mark('flash', 'done', 'root SSH on' + (' at %s' % state['ip'] if state['ip'] else ''))

    if 'restore' in steps:
        log('')
        log('== 3/4  Restore coding')
        bj = state['backup_json'] or latest_coding_backup(vin=vin)
        cap, proto = _backup_ncd_state(bj) if bj else (False, None)
        ncd_confirmed = cap and proto == 'confirmed'     # our verified read -> the signer can write it
        ncd_any = cap and proto in ('confirmed', 'external')
        ncd_dir = (bj[:-5] + '.ncd') if bj else None
        if bj and ncd_any and coding_tool_available('restore'):
            # FULL HANDOFF: the operator's external tool writes the coding back; one-click just waits
            try:
                do_restore_coding_external(log, bj, ncd_dir, vin=vin, ip=state['ip'], gateway=gateway)
            except InstallerError as e:
                stop('restore', e)
            mark('restore', 'done', os.path.basename(bj) + ' (external tool)')
        elif bj and ncd_confirmed and coding_signer_configured():
            # a coding signer is configured -> we write the coding back for real (0x2E), no Autel
            rc = 0
            try:
                rc = do_restore_coding(log, bj, gateway=gateway, arch=arch or 'id7', confirm=True)
            except InstallerError as e:
                stop('restore', e)
            if rc == 3:
                # the signer wrote the coding VALUES, but the CAFD identifier did not come back: the car is
                # NOT fully coded. Mark partial so the Store is held (restore_done stays False) and guide to FA.
                mark('restore', 'manual', os.path.basename(bj) + ' - coding VALUES written, but the CAFD identifier '
                     'did not re-establish; code HU_MGU by FA (VO) to set the CAFD, then run the App Store step')
                log('The signer wrote the coding values, but the CAFD identifier (SVK) still reads default: the')
                log('netto write did not re-register it. Code HU_MGU BY FA (vehicle order) in E-Sys / BimmerCode')
                log('to set the CAFD, then fully power-cycle and run the App Store step. (An external coding tool')
                log('that does the FA/SVT step would also re-establish it from here.)')
            else:
                mark('restore', 'done', os.path.basename(bj) + ' (signer)')
        elif bj and ncd_any:
            mark('restore', 'manual', 'coding saved as a real .ncd (%s) - the flash wiped the CAFD, so code '
                 'HU_MGU by FA (VO) in E-Sys / BimmerCode, or configure a coding signer / external tool to '
                 'write it from here' % os.path.basename(ncd_dir))
            log('Your coding is saved as a real .ncd here (the exact pre-flash values, for reference/verify):')
            log('  ' + ncd_dir)
            log('It is not written back automatically: no coding signer or external tool is configured.')
            log('IMPORTANT: a flash wipes the CAFD identifier (it now reads FFFFFFFF), so a raw .ncd import')
            log('in Autel / E-Sys / BimmerUtility has no CAFD to map onto and will NOT apply. The reliable')
            log('manual path is to code HU_MGU BY FA (vehicle order / VO coding) in E-Sys or BimmerCode,')
            log('which rebuilds the CAFD and codes the car; then fully power-cycle it.')
            log('To avoid this step next time, set up a coding signer (installer/mgu-coding-signer.json) or')
            log('an external coding tool (installer/mgu-coding-tool.json) and re-run - then One-click writes')
            log('the coding back itself over the verified protocol.')
        else:
            mark('restore', 'manual', 'no coding data captured - code HU_MGU by FA in E-Sys / BimmerCode if needed')
            log('No coding data was captured. If the coding needs restoring, code HU_MGU by FA (vehicle order)')
            log('in E-Sys / BimmerCode, then fully power-cycle the car.')

    if 'store' in steps:
        log('')
        log('== 4/4  Install App Store')
        restore_done = 'restore' in steps and results[ONE_CLICK_STEPS.index('restore')][1] == 'done'
        flashed = 'flash' in steps and results[ONE_CLICK_STEPS.index('flash')][1] == 'done'
        # The App Store and its renderer MUST NOT install until the coding is fully restored. A flash wipes
        # the coding; if we did not write it back in this run, do not even attempt the Store - hold it as a
        # TO-DO with the exact next steps, instead of running an install that the on-car coding check will
        # refuse. (When no flash happened this run, the coding is whatever is already on the car, and the
        # installer's own on-car coding check is the backstop.)
        if flashed and not restore_done:
            mark('store', 'manual', 'coding not restored yet - restore the coding and FULLY power-cycle, then run '
                 'the App Store step (the Store / renderer will not install until coding is restored)')
            log('Skipping the App Store: the flash wiped the coding and it was not restored in this run.')
            log('The Store and its renderer will NOT install until the coding is fully restored. The flash')
            log('wiped the CAFD (FFFFFFFF), so the reliable manual path is to code HU_MGU BY FA (VO) in E-Sys')
            log('or BimmerCode (a raw .ncd import has no CAFD to map onto and will not apply). Or set up a')
            log('coding signer / external tool so One-click writes it back. Then do a FULL power cycle and')
            log('run the App Store step.')
        else:
            # use THIS car's key (from the flash just done, or its own enrollment) - never another car's
            key = state['key'] or newest_enrolled_key(vin, strict=True)
            ip = state['ip'] or (ip_from_key(key) if key else None) or DEFAULT_IP
            if not key:
                stop('store', InstallerError('No SSH key for VIN %s - root this car first (the key from another '
                                             'car will not work).' % (vin or '?')))
            try:
                if node is None:
                    node = find_node()
                if not node:
                    raise InstallerError('Node.js is not installed: get the LTS version from https://nodejs.org/')
                if restore_done:
                    # the Store's coding check reads an in-memory copy that only refreshes on a restart
                    log('Restarting the head unit so it picks up the restored coding ...')
                    do_restart_head_unit(ip, key, log=log)
                do_store_install(node, ip, key, log=log, restart=True, ssh=ssh or find_ssh())
            except InstallerError as e:
                stop('store', e)
            mark('store', 'done', 'open Apps > Store on the car')

    text = one_click_summary(results)
    log('')
    log('ONE-CLICK FINISHED:')
    for line in text.split('\n'):
        log('  ' + line)
    return Done('One-click finished.\n\n' + text)


def run_gui():
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox

    cfg = load_config()
    q = queue.Queue()
    busy = {'on': False}
    buttons = []
    F = 'Segoe UI' if IS_WIN else 'DejaVu Sans'
    MONO = 'Consolas' if IS_WIN else 'DejaVu Sans Mono'
    font = lambda size=10, weight='normal': (F, size, weight)

    root = tk.Tk()
    root.title('Bimmhacks MGU Tool  -  BMW iDrive 7 & 8')
    root.minsize(940, 800)
    root.configure(bg=BG)

    # ---- ttk: flat, bordered, light ---------------------------------------------------------------
    st = ttk.Style()
    try:
        st.theme_use('clam')
    except tk.TclError:
        pass
    st.configure('.', background=PANEL, foreground=INK, font=font(), borderwidth=0)
    st.configure('TFrame', background=PANEL)
    st.configure('TLabel', background=PANEL, foreground=INK)
    st.configure('Muted.TLabel', background=PANEL, foreground=MUTED)
    st.configure('Small.TLabel', background=PANEL, foreground=MUTED, font=font(9))
    st.configure('Title.TLabel', background=PANEL, foreground=INK, font=font(13, 'bold'))
    st.configure('Kicker.TLabel', background=PANEL, foreground=MUTED, font=font(8, 'bold'))
    st.configure('Warn.TLabel', background=WARN_SOFT, foreground=WARN)
    st.configure('TCheckbutton', background=PANEL, foreground=INK, focuscolor=PANEL)
    st.map('TCheckbutton', background=[('active', PANEL)])
    st.configure('TEntry', fieldbackground=PANEL, bordercolor=LINE, lightcolor=LINE, darkcolor=LINE, padding=4)
    st.map('TEntry', bordercolor=[('focus', ACCENT)], lightcolor=[('focus', ACCENT)], darkcolor=[('focus', ACCENT)])
    st.configure('TCombobox', fieldbackground=PANEL, bordercolor=LINE, lightcolor=LINE, darkcolor=LINE, arrowcolor=MUTED, padding=3)
    st.map('TCombobox', fieldbackground=[('readonly', PANEL)], bordercolor=[('focus', ACCENT)])
    root.option_add('*TCombobox*Listbox.font', font())
    st.configure('TButton', background=PANEL, foreground=INK, bordercolor=LINE, lightcolor=PANEL, darkcolor=PANEL,
                 borderwidth=1, focusthickness=0, padding=(12, 6), font=font())
    st.map('TButton', background=[('active', '#f6f7f9'), ('disabled', PANEL)], bordercolor=[('active', '#c9ced6')],
           foreground=[('disabled', '#b3b8c2')])
    st.configure('Accent.TButton', background=ACCENT, foreground='#ffffff', bordercolor=ACCENT, lightcolor=ACCENT,
                 darkcolor=ACCENT, padding=(14, 7), font=font(10, 'bold'))
    st.map('Accent.TButton', background=[('active', ACCENT_DK), ('disabled', '#a9c0ea')],
           bordercolor=[('active', ACCENT_DK), ('disabled', '#a9c0ea')], foreground=[('disabled', '#ffffff')])
    st.configure('Danger.TButton', background=DANGER_SOFT, foreground=DANGER, bordercolor=DANGER_LINE,
                 lightcolor=DANGER_SOFT, darkcolor=DANGER_SOFT, padding=(12, 6), font=font(10, 'bold'))
    st.map('Danger.TButton', background=[('active', '#f9dcd8'), ('disabled', '#f8f1f0')], foreground=[('disabled', '#d9a39c')])
    st.configure('TProgressbar', background=ACCENT, troughcolor=LINE, borderwidth=0, thickness=3)

    # ---- header: a white band with the brand mark, no dark bar -------------------------------------
    head = tk.Frame(root, bg=PANEL)
    head.pack(fill='x')
    hi = tk.Frame(head, bg=PANEL)
    hi.pack(fill='x', padx=22, pady=(14, 12))
    tk.Frame(hi, bg=ACCENT, width=10, height=10).pack(side='left', pady=(5, 0))
    tk.Label(hi, text='Bimmhacks', bg=PANEL, fg=INK, font=font(15, 'bold')).pack(side='left', padx=(10, 12))
    tk.Frame(hi, bg=LINE, width=1, height=20).pack(side='left', pady=(3, 0))
    tk.Label(hi, text='One-click  ·  Root access  ·  Backup & restore  ·  App Store  ·  BMW iDrive 7 and 8', bg=PANEL, fg=MUTED, font=font(10)).pack(side='left', padx=(12, 0), pady=(3, 0))
    tk.Label(hi, text='by Mr. Wali', bg=PANEL, fg=ACCENT, font=font(10, 'bold')).pack(side='right', pady=(3, 0))
    tk.Frame(root, bg=LINE, height=1).pack(fill='x')

    body = tk.Frame(root, bg=BG)
    body.pack(fill='both', expand=True)

    # ---- the pieces every section is built from ---------------------------------------------------
    def card(parent, fill='x', expand=False, pady=(0, 10), padx=22):
        c = tk.Frame(parent, bg=PANEL, highlightbackground=LINE, highlightthickness=1, bd=0)
        c.pack(fill=fill, expand=expand, padx=padx, pady=pady)
        return c

    def two_up(page, weights=(1, 1)):
        """Two columns of cards side by side (the pages that would otherwise be twice as tall); equal unless
        weights says otherwise."""
        cols = tk.Frame(page, bg=BG)
        cols.pack(fill='x', pady=(10, 0))
        left, right = tk.Frame(cols, bg=BG), tk.Frame(cols, bg=BG)
        left.grid(row=0, column=0, sticky='nsew')
        right.grid(row=0, column=1, sticky='nsew')
        cols.columnconfigure(0, weight=weights[0], uniform='two')
        cols.columnconfigure(1, weight=weights[1], uniform='two')
        return left, right

    def kicker(parent, text):
        ttk.Label(parent, text=text.upper(), style='Kicker.TLabel').pack(anchor='w', padx=18, pady=(12, 0))

    def title(parent, text):
        ttk.Label(parent, text=text, style='Title.TLabel').pack(anchor='w', padx=18, pady=(2, 2))

    def para(parent, text, muted=True, wrap=860):
        ttk.Label(parent, text=text, style='Muted.TLabel' if muted else 'TLabel', justify='left', wraplength=wrap).pack(anchor='w', padx=18, pady=(2, 2))

    def notice(parent, text, wrap=840):
        f = tk.Frame(parent, bg=WARN_SOFT)
        f.pack(fill='x', padx=18, pady=(8, 2))
        ttk.Label(f, text=text, style='Warn.TLabel', justify='left', wraplength=wrap).pack(anchor='w', padx=12, pady=8)

    def row(parent, pady=(8, 12)):
        f = tk.Frame(parent, bg=PANEL)
        f.pack(fill='x', padx=14, pady=pady)
        return f

    def button(parent, text, cmd, style=None, side='left'):
        b = ttk.Button(parent, text=text, command=cmd, style=style) if style else ttk.Button(parent, text=text, command=cmd)
        b.pack(side=side, padx=4)
        buttons.append(b)
        return b

    def field(parent, label, var, width=None, r=0, c=0, colspan=1, sticky='w'):
        ttk.Label(parent, text=label, style='Muted.TLabel').grid(row=r, column=c, sticky='w', padx=(18, 8), pady=5)
        e = ttk.Entry(parent, textvariable=var, width=width) if width else ttk.Entry(parent, textvariable=var)
        e.grid(row=r, column=c + 1, columnspan=colspan, sticky=sticky, padx=(0, 10), pady=5)
        return e

    # ---- thread-safe UI updates: the worker threads only ever put messages on the queue -----------
    def log(msg):
        q.put(('log', msg))

    def ui_set(var, value):
        q.put(('set', var, value))

    def set_chip(text, kind='neutral'):
        q.put(('chip', text, kind))

    # ---- car connection (shared by every section) -------------------------------------------------
    conn = card(body, pady=(16, 10))
    ch = tk.Frame(conn, bg=PANEL)
    ch.pack(fill='x', padx=18, pady=(12, 0))
    ttk.Label(ch, text='CAR', style='Kicker.TLabel').pack(side='left')
    chip = tk.Label(ch, text='Not checked', bg=CHIP_BG, fg=MUTED, font=font(9), padx=9, pady=2)
    chip.pack(side='right')
    grid = tk.Frame(conn, bg=PANEL)
    grid.pack(fill='x', pady=(4, 8))
    vin_var = tk.StringVar(value=cfg.get('vin', ''))
    key_var = tk.StringVar(value=cfg.get('key', ''))
    ip_var = tk.StringVar(value=cfg.get('ip', DEFAULT_IP))
    field(grid, 'VIN', vin_var, width=22, r=0, c=0)
    ttk.Label(grid, text='Head unit', style='Muted.TLabel').grid(row=0, column=2, sticky='w', padx=(18, 8))
    # Always start blank (no id7 default, and the last car's choice is not carried over): the head unit
    # must be chosen or detected for the car in front of you before a flash. The flash also refuses a
    # family mismatch, so a stale pick can never send the wrong image.
    arch_var = tk.StringVar(value='')
    arch_box = ttk.Combobox(grid, state='readonly', width=11, values=list(ARCHES), textvariable=arch_var)
    arch_box.grid(row=0, column=3, sticky='w')
    field(grid, 'Root SSH key', key_var, r=1, c=0, colspan=3, sticky='we')

    def browse():
        start_dir = SSHROOT_ENROLL if os.path.isdir(SSHROOT_ENROLL) else REPO
        p = filedialog.askopenfilename(title='The car SSH key (id_rsa)', initialdir=start_dir)
        if p:
            key_var.set(p)
            got = ip_from_key(p)
            if got:
                ip_var.set(got)
    bb = ttk.Button(grid, text='Browse', command=browse)
    bb.grid(row=1, column=4, sticky='w', padx=(0, 18))
    buttons.append(bb)
    field(grid, 'IP address', ip_var, width=22, r=2, c=0)

    def refresh_key_ip_for_vin(vin):
        """When the car changes, point the Root SSH key + IP at THAT car's enrollment - never leave the
        previous car's key in the field (the classic 'it installed to the last car' bug). If this car has
        no key yet (not rooted from this machine), clear the field so a stale key is never reused; the
        flash step fills it in when it enrolls the car."""
        k = newest_enrolled_key(vin, strict=True) if vin else None
        if k:
            ui_set(key_var, k)
            ui_set(ip_var, ip_from_key(k) or DEFAULT_IP)
        else:
            ui_set(key_var, '')
            ui_set(ip_var, DEFAULT_IP)
    ttk.Label(grid, text='ENET default 169.254.36.47  ·  root access fills this in', style='Small.TLabel').grid(
        row=2, column=2, columnspan=3, sticky='w', padx=(18, 0))
    grid.columnconfigure(1, weight=1)

    # ---- sections: a flat tab strip and one content frame ------------------------------------------
    strip = tk.Frame(body, bg=BG)
    strip.pack(fill='x', padx=(28, 22))
    content = tk.Frame(body, bg=BG)
    content.pack(fill='x')
    pages, tabs = [], []

    def show(i):
        # only the chosen page stays gridded, so the content is exactly as tall as that page and the
        # activity log below gets the rest of the window (a hidden tall page must not reserve the space)
        for k, (lab, line) in enumerate(tabs):
            lab.configure(fg=INK if k == i else MUTED)
            line.configure(bg=ACCENT if k == i else BG)
            if k == i:
                pages[k].grid()
            else:
                pages[k].grid_remove()

    def section(name):
        cell = tk.Frame(strip, bg=BG)
        cell.pack(side='left')
        lab = tk.Label(cell, text=name, bg=BG, fg=MUTED, font=font(10, 'bold'), padx=12, pady=8, cursor='hand2')
        lab.pack()
        line = tk.Frame(cell, bg=BG, height=2)
        line.pack(fill='x')
        i = len(tabs)
        lab.bind('<Button-1>', lambda e, i=i: show(i))
        tabs.append((lab, line))
        page = tk.Frame(content, bg=BG)
        page.grid(row=0, column=0, sticky='nsew')
        pages.append(page)
        return page
    content.rowconfigure(0, weight=1)
    content.columnconfigure(0, weight=1)

    def save():
        save_config(dict(load_config(),
                         vin=vin_var.get().strip().upper(), key=key_var.get().strip().strip('"'),
                         ip=ip_var.get().strip(), arch=arch_var.get()))

    def conn_values():
        vin = vin_var.get().strip().upper()
        key = key_var.get().strip().strip('"')
        ip = ip_var.get().strip()
        # Guard against the "installed to the last car" bug: if a VIN is set and the key still points at a
        # DIFFERENT car's enrollment folder (not a key the user Browsed to elsewhere), switch to this car's
        # own key + IP. A custom key path outside the enrollments folder is left untouched.
        if vin:
            own = newest_enrolled_key(vin, strict=True)
            in_enroll = os.path.abspath(key).startswith(os.path.abspath(SSHROOT_ENROLL) + os.sep) if key else False
            if own and (not key or (in_enroll and os.path.basename(os.path.dirname(key)).upper() != vin)):
                key = own
                ip = ip_from_key(own) or ip or DEFAULT_IP
                key_var.set(key)
                ip_var.set(ip)
        save()
        return (vin, key, ip, arch_var.get() or None)

    def need_ssh():
        s = find_ssh()
        if not s:
            raise InstallerError('The OpenSSH client is missing. Windows: Settings > Apps > Optional '
                                 'features > add "OpenSSH Client".')
        return s

    def need_node():
        n = find_node()
        if not n:
            raise InstallerError('Node.js is not installed: get the LTS version from https://nodejs.org/')
        return n

    def start(work_fn, done_msg):
        if busy['on']:
            return
        busy['on'] = True
        progress.pack(fill='x', padx=22, pady=(0, 6), before=act)
        progress.start(12)
        for b in buttons:
            b.state(['disabled'])

        def work():
            try:
                r = work_fn()
                q.put(('done', (True, str(r) if isinstance(r, Done) else done_msg)))
            except InstallerError as e:
                log('ERROR: ' + str(e))
                q.put(('done', (False, str(e))))
            except Exception as e:
                log('ERROR: %s: %s' % (type(e).__name__, e))
                q.put(('done', (False, 'Unexpected error: %s' % e)))
        threading.Thread(target=work, daemon=True).start()

    # ======================================================= 0. One-click: everything in one place
    p0 = section('One-click')
    l0, r0c = two_up(p0, (3, 2))
    c0 = card(l0, pady=(0, 10), padx=(22, 6))
    kicker(c0, 'Everything in one place')
    title(c0, 'One-click setup')
    para(c0, 'Wired ENET cable, ignition on, battery charger on. 1) Identify the car. 2) Tick what to do. '
             '3) Run all - it backs up the coding (a real .ncd), roots the head unit, writes the coding back '
             'and installs the App Store, in that order, and stops safely at the first problem telling you '
             'where. (Writing the coding back needs the coding signer configured; without it the .ncd is restored '
             'with Autel / E-Sys.)', wrap=470)
    oc_steps = {
        'flash': tk.BooleanVar(value=True),
        'restore': tk.BooleanVar(value=True),
        'store': tk.BooleanVar(value=True),
    }
    car_line = tk.StringVar(value='Car not identified yet.')
    ttk.Label(c0, textvariable=car_line, style='Small.TLabel', justify='left',
              wraplength=460).pack(anchor='w', padx=20, pady=(8, 0))

    def on_identify():
        def w():
            v, fam, level, pick = identify_car(log)
            if v:
                ui_set(vin_var, v)
                refresh_key_ip_for_vin(v)    # point the key + IP at THIS car, not the last one
            if pick:
                ui_set(arch_var, pick)
            if not (v or fam):
                raise InstallerError('Could not read the car. Check the ENET cable, the ignition, and that the car '
                                     'is awake, then try again.')
            desc = ('iDrive 8' if fam == 'id8' else 'iDrive 7' if fam == 'id7' else 'unknown head unit')
            ui_set(car_line, 'VIN %s  ·  %s (software %s)  ·  head unit set to %s'
                   % (v or '?', desc, level or '?', pick or '- choose it above'))
            log('Identified: VIN %s, %s, software %s -> head unit %s' % (v or '?', desc, level or '?', pick or '?'))
            if fam == 'id8':
                log('id8-bdc3 fits M2 / M3 / M4 / X3M / X4M (S58 cars). For an X7 LCI, XM or a U-chassis car '
                    '(2-series / X1 / X2) change the Head unit box to id8-bcp before Run all.')
        start(w, 'Car identified - check the VIN and Head unit boxes above.')

    ib = row(c0, pady=(8, 2))
    button(ib, 'Identify car (read-only)', on_identify, style='Accent.TButton')

    ttk.Checkbutton(c0, text='Back up coding  (always first - a flash never runs without it)',
                    state='disabled', variable=tk.BooleanVar(value=True)).pack(anchor='w', padx=20, pady=(10, 0))
    ttk.Checkbutton(c0, text='Flash + enable SSH  (skip if this car is already rooted)',
                    variable=oc_steps['flash']).pack(anchor='w', padx=20, pady=(4, 0))
    ttk.Checkbutton(c0, text='Restore coding after the flash  (writes the saved .ncd back)',
                    variable=oc_steps['restore']).pack(anchor='w', padx=20, pady=(4, 0))
    ttk.Checkbutton(c0, text='Install the App Store  (restarts the head unit; the car needs internet)',
                    variable=oc_steps['store']).pack(anchor='w', padx=20, pady=(4, 0))

    def on_run_all():
        vin, _, _, arch = conn_values()
        steps = ['backup'] + [k for k in ('flash', 'restore', 'store') if oc_steps[k].get()]
        if 'flash' in steps and not arch:
            messagebox.showwarning('One-click', 'Identify the car first (or pick the Head unit above). There is '
                                   'no default head unit - the wrong one can leave the unit on the blue screen.')
            return
        if not vin:
            messagebox.showwarning('One-click', 'Identify the car first (or type the VIN above).')
            return
        lines = ['Car: %s   Head unit: %s' % (vin, arch or '-'), '']
        lines += ['  %d. %s' % (i + 1, STEP_NAMES[k]) for i, k in enumerate(s for s in ONE_CLICK_STEPS if s in steps)]
        lines.append('')
        if 'flash' in steps:
            lines.append('The flash wipes the coding and the BMW Digital Key pairings (re-pair keys after).')
            if (arch or '').startswith('id8'):
                lines.append('id8: bdc3 = M2/M3/M4/X3M/X4M, bcp = X7 LCI / XM / U-chassis. Is %s right?' % arch)
        if 'restore' in steps:
            lines.append('Coding is backed up as a real .ncd and written back after the flash' +
                         (' (coding signer configured).' if coding_signer_configured() else
                          '. No coding signer configured yet, so restore the .ncd with Autel / E-Sys.'))
        lines.append('Wired ENET, ignition on, battery charger on. Run now?')
        if not messagebox.askokcancel('Run all', '\n'.join(lines)):
            return
        want_store = 'store' in steps

        def w():
            r = do_full_setup(log, vin, arch, steps, node=need_node() if want_store else None,
                              ssh=need_ssh() if want_store else None)
            ui_set(backups_tick, backups_tick.get() + 1)
            return r
        start(w, 'One-click finished - see the activity log.')

    rb = row(c0, pady=(12, 14))
    button(rb, 'Run all', on_run_all, style='Accent.TButton')

    # ---- right: every backup, every car, in one list ------------------------------------------------
    b0 = card(r0c, pady=(0, 10), padx=(6, 22))
    kicker(b0, 'Backups  ·  all cars')
    title(b0, 'Backup & restore')
    para(b0, 'Every coding backup this tool has taken, newest first. Pick one to verify it against the car, '
             'dry-run it, or write it back. Data: "full" = coding captured as a real .ncd; "info" = versions '
             'only (re-code by FA). Writing coding back needs the coding signer configured (mgu_coding_signer.py); '
             'without it, restore the .ncd with Autel / E-Sys / BimmerUtility.', wrap=330)
    bt = ttk.Treeview(b0, columns=('vin', 'taken', 'data'), show='headings', height=7, selectmode='browse')
    for col, head, wd in (('vin', 'VIN', 150), ('taken', 'Taken (UTC)', 116), ('data', 'Data', 52)):
        bt.heading(col, text=head, anchor='w')
        bt.column(col, width=wd, minwidth=wd, stretch=False, anchor='w')
    bt.pack(fill='x', padx=20, pady=(8, 4))
    backups_tick = tk.IntVar(value=0)
    bk_paths = {}

    def refresh_backups(*_):
        bt.delete(*bt.get_children())
        bk_paths.clear()
        for b in list_coding_backups():
            iid = bt.insert('', 'end', values=(b['vin'], backup_when(b['taken']), b['data']))
            bk_paths[iid] = b
    backups_tick.trace_add('write', refresh_backups)
    refresh_backups()

    def picked():
        sel = bt.selection()
        if not sel:
            messagebox.showinfo('Backups', 'Pick a backup in the list first.')
            return None
        return bk_paths.get(sel[0])

    def on_bk(mode):
        b = picked()
        if not b:
            return
        vin, _, _, arch = conn_values()
        if mode == 'restore':
            if vin and b['vin'] not in (vin, 'unknown'):
                messagebox.showerror('Restore coding', 'That backup is from %s, but the car is %s. A restore only '
                                     'ever goes back to the car it came from.' % (b['vin'], vin))
                return
            if not b['ncd']:
                messagebox.showinfo('Restore coding', 'That backup holds the coding VERSIONS only (no coding data), '
                                    'so there is nothing to write back. Code HU_MGU by FA in E-Sys / BimmerCode (the '
                                    'saved CAFD versions tell you which), or retake the backup on a unit that hands '
                                    'its coding over.')
                return
            keyed = coding_signer_configured()
            detail = ('A coding signer is configured, so this writes the coding back over the verified protocol.'
                      if keyed else
                      'No coding signer is configured, so this stops safely (writing nothing) at SecurityAccess - '
                      'restore the .ncd with Autel / E-Sys instead, or configure the coding signer '
                      '(installer/mgu-coding-signer.json).')
            if not messagebox.askyesno('Restore coding',
                                       'Write the coding from %s (taken %s) back to the car?\n\n%s\n\nIt checks the '
                                       'VIN and refuses a different unit; a wiped/default CAFD (the state after a '
                                       'flash) is expected and allowed. Continue?'
                                       % (b['vin'], b['taken'], detail)):
                return
        path = b['path']

        def w():
            if mode == 'verify':
                do_verify_coding(log, path, arch=arch or 'id7')
            else:
                do_restore_coding(log, path, arch=arch or 'id7', dry_run=(mode == 'dry'), confirm=(mode == 'restore'))
        start(w, {'verify': 'Coding compared - see the activity log.',
                  'dry': 'Dry run done - nothing was written. See the activity log.',
                  'restore': 'Coding restore finished - see the activity log; power-cycle the car after.'}[mode])

    bb1 = row(b0, pady=(6, 2))
    button(bb1, 'Verify', lambda: on_bk('verify'))
    button(bb1, 'Dry run', lambda: on_bk('dry'))
    bb2 = row(b0, pady=(0, 2))
    button(bb2, 'Refresh', refresh_backups)
    button(bb2, 'Open folder', lambda: (os.makedirs(CODING_BACKUP_DIR, exist_ok=True), _open_path(CODING_BACKUP_DIR)))
    bb3 = row(b0, pady=(0, 12))
    button(bb3, restore_button_label(short=True), lambda: on_bk('restore'), style='Danger.TButton')

    # ======================================================= 1. Root access (+ coding backup / restore)
    p1 = section('Root access')
    l1, r1c = two_up(p1, (3, 2))
    c1 = card(l1, pady=(0, 10), padx=(22, 6))
    kicker(c1, 'Step 1  ·  once per car')
    title(c1, 'Back up the coding, then root over ENET')
    para(c1, 'Wired ENET cable, ignition on. Already rooted and holding the key? Skip this and pick the key '
             'with Browse above - the tool reads the head unit\'s address from the car, and fills the IP in.', wrap=400)
    notice(c1, 'Flashing reprograms the head unit and wipes its coding and BMW Digital Key pairings. Flash + enable '
               'SSH takes a coding backup first (or you confirm you have one from another tool); re-pair keys after. '
               'Windows: run as Administrator.', wrap=500)
    para(c1, 'Set the "Head unit" above to match the car before flashing - click "Detect head unit" to read it. '
             'iDrive 7 = id7; iDrive 8 = id8-bdc3 (M2/M3/M4/X3M/X4M) or id8-bcp (X7 LCI / XM / U-chassis). '
             'The wrong image can leave the unit stuck on the blue screen, so the flash refuses a mismatch.', wrap=500)
    backup_done = tk.BooleanVar(value=False)
    gchk = row(c1, pady=(8, 0))
    ttk.Checkbutton(gchk, variable=backup_done,
                    text='I have a coding backup (this tool, BimmerCode / E-Sys or Autel)').pack(side='left', padx=4)
    restore_var = tk.StringVar(value=latest_coding_backup() or '')

    def on_backup():
        vin, _, _, arch = conn_values()
        def w():
            path = do_backup_coding(log, vin=vin or None, arch=arch)
            ui_set(backup_done, True)
            if path and path.endswith('.txt'):
                ui_set(restore_var, path[:-4] + '.json')
            log('Backup done. Keep it safe; also keep your BimmerCode / E-Sys / Autel backup.')
        start(w, 'Coding backup saved - see the activity log.')

    def on_preflight():
        vin, _, _, arch = conn_values()
        def w():
            do_preflight_backup(log, vin=vin or None, arch=arch)
            ui_set(backup_done, True)
            log('Read-only coding backup done. It never writes to the car; restore with E-Sys (code by FA).')
        start(w, 'Read-only coding backup saved - see the activity log.')

    def on_detect_vin():
        _, _, ip, _ = conn_values()
        def w():
            v = detect_vin(log, ip=ip or None)
            if v:
                ui_set(vin_var, v)
                refresh_key_ip_for_vin(v)    # point the key + IP at THIS car, not the last one
                log('Detected VIN: ' + v)
            else:
                log('VIN not detected. Is the ENET cable in and the car awake?')
        start(w, 'VIN read - see the activity log.')

    def on_detect_arch():
        _, _, ip, _ = conn_values()
        def w():
            fam, level = detect_head_unit(log, ip=ip or None)
            if not fam:
                raise InstallerError('Could not read the head unit (software level). Check the ENET cable, '
                                     'the ignition, and that the car is awake, then try again.')
            pick = 'id8-bdc3' if fam == 'id8' else 'id7'
            ui_set(arch_var, pick)
            if fam == 'id8':
                log('Detected iDrive 8 (software %s). Set the head unit to id8-bdc3.' % level)
                log('id8-bdc3 fits M2 / M3 / M4 / X3M / X4M (S58 cars). If this is an X7 LCI, XM, or a '
                    'U-chassis car (2-series / X1 / X2), change it to id8-bcp before flashing.')
            else:
                log('Detected iDrive 7 (software %s). Set the head unit to id7.' % level)
        start(w, 'Head unit detected - see the "Head unit" box above and the log.')

    def on_root(action, confirm=None, need_backup=False):
        vin, _, _, arch = conn_values()
        backup_first = False
        confirmed = backup_done.get()
        if need_backup and not confirmed:
            # force a coding backup, or make the client explicitly accept flashing without one
            ans = messagebox.askyesnocancel(
                'Coding backup required',
                'Flashing WIPES the head unit\'s coding and BMW Digital Key pairings.\n\n'
                'Back up the coding now, before flashing?\n\n'
                '  Yes  -  back it up now with this tool (recommended)\n'
                '  No   -  flash WITHOUT a Bimmhacks backup\n'
                '  Cancel  -  do not flash')
            if ans is None:
                return
            if ans:
                backup_first = True
                confirmed = True
            else:
                if not messagebox.askokcancel(
                        'Flash without a backup?',
                        'You are about to flash WITHOUT a coding backup from this tool.\n\n'
                        'You MUST already have a coding backup made with another tool - BimmerCode, E-Sys or '
                        'Autel. The flash wipes the coding and it CANNOT be restored without one; without it the '
                        'head unit can be left partly-coded.\n\nFlash anyway?', icon='warning'):
                    return
                confirmed = True
        if confirm and not messagebox.askyesno('Root access', confirm):
            return
        def w():
            if backup_first:
                log('Backing up the coding before the flash ...')
                path = do_backup_coding(log, vin=vin or None, arch=arch)
                ui_set(backup_done, True)
                if path and path.endswith('.txt'):
                    ui_set(restore_var, path[:-4] + '.json')
                log('Backup done. Proceeding to flash.')
            key = do_root(action, log, vin=vin or None, arch=arch, backup_confirmed=confirmed)
            if key:
                ui_set(key_var, key)
                got = ip_from_key(key)
                if got:
                    ui_set(ip_var, got)
                set_chip('Rooted  ·  key saved', 'good')
        start(w, 'Root-access step finished - see the activity log.')

    rr1 = row(c1, pady=(6, 4))
    button(rr1, 'Detect VIN', on_detect_vin)
    button(rr1, 'Detect head unit', on_detect_arch)
    button(rr1, 'Check state', lambda: on_root('status'))
    rrb = row(c1, pady=(0, 4))
    button(rrb, 'Back up coding', on_backup)
    button(rrb, 'Read-only backup', on_preflight)
    rr2 = row(c1, pady=(0, 14))
    button(rr2, 'Flash + enable SSH', lambda: on_root('flash',
           'Flash the debug image and enable root SSH?\n\nThis REPROGRAMS the head unit and WIPES its coding '
           'and Digital Key pairings. Do this only once per car.', need_backup=True), style='Accent.TButton')
    button(rr2, 'Enable (repair)', lambda: on_root('enable'))
    rr3 = row(c1, pady=(0, 14))
    button(rr3, 'Fix refusing key', lambda: on_root('fix-key',
           'Re-flash to install our root key? Use only if SSH opens but login is refused. It re-flashes '
           '(wipes coding again).', need_backup=True))
    button(rr3, 'Disable', lambda: on_root('disable', 'Revert persistence and stop debug/SSH on this car?'), style='Danger.TButton')
    rr4 = row(c1, pady=(0, 6))
    button(rr4, 'Fix blue screen', lambda: on_root('exit-prog',
           'Head unit stuck on the blue programming screen? Leave programming mode and reboot it to normal.\n\n'
           'No flash and no write - it just sends the end-of-programming routines and restarts the unit.'))

    # ---- right: coding restore --------------------------------------------------------------------
    c1b = card(r1c, pady=(0, 10), padx=(6, 22))
    kicker(c1b, 'Coding  ·  restore')
    title(c1b, 'Restore the coding after a flash')
    para(c1b, 'A flash wipes the head unit\'s coding. "Back up coding" saves a real .ncd - the actual coding '
              'bytes, in the Motorola S-record format E-Sys / BimmerUtility / Autel read - plus the CAFD versions '
              '+ VIN. "Restore" writes that coding back over the verified protocol; it checks the VIN and allows '
              'the wiped/default CAFD a flash leaves (that is exactly when restore is needed).', wrap=320)
    notice(c1b, 'A coding WRITE goes through your coding signer (installer/mgu-coding-signer.json) or, for a full '
                'handoff, your external coding tool (installer/mgu-coding-tool.json) - the installer holds no '
                'credential. With neither configured, Restore stops safely (writing nothing) and you restore the '
                '.ncd with Autel / E-Sys. "Verify" and "Dry run" never write.', wrap=300)
    bf = row(c1b, pady=(6, 2))
    ttk.Label(bf, text='Backup', style='Muted.TLabel').pack(side='left', padx=(4, 8))
    button(bf, 'Browse', lambda: _pick_backup(), side='right')
    ttk.Entry(bf, textvariable=restore_var, width=6).pack(side='left', fill='x', expand=True, padx=(0, 6))

    def _pick_backup():
        p = filedialog.askopenfilename(title='A coding backup (.json)', initialdir=CODING_BACKUP_DIR,
                                       filetypes=[('Coding backup', '*.json'), ('All files', '*.*')])
        if p:
            restore_var.set(p)

    def on_verify():
        _, _, _, arch = conn_values()
        bk = restore_var.get().strip()
        start(lambda: do_verify_coding(log, bk, arch=arch), 'Coding compared - see the activity log.')

    def on_restore(dry):
        _, _, _, arch = conn_values()
        bk = restore_var.get().strip()
        if not dry:
            keyed = coding_signer_configured()
            detail = ('A coding signer is configured, so this writes the coding back over the verified protocol, no '
                      'Autel needed.' if keyed else
                      'No coding signer is configured, so this stops safely (writing nothing) at SecurityAccess - '
                      'restore the .ncd with Autel / E-Sys, or configure the signer (installer/mgu-coding-signer.json).')
            if not messagebox.askyesno('Restore coding',
                                       'Write the saved coding back to the car?\n\n%s\n\nIt checks the VIN and refuses '
                                       'a different unit; a wiped/default CAFD (the state after a flash) is expected '
                                       'and allowed. Continue?' % detail):
                return
        def w():
            do_restore_coding(log, bk, arch=arch, dry_run=dry, confirm=not dry)
        start(w, 'Coding dry-run done - see the activity log.' if dry else
              'Coding restore finished - see the activity log. Verify the car, and finish with E-Sys / Autel if any DID failed.')

    vr = row(c1b, pady=(6, 2))
    button(vr, 'Verify coding', on_verify)
    button(vr, 'Dry run', lambda: on_restore(True))
    vr2 = row(c1b, pady=(0, 12))
    button(vr2, restore_button_label(short=False), lambda: on_restore(False), style='Danger.TButton')

    # ======================================================= 2. App Store
    p2 = section('App Store')
    l2, r2c = two_up(p2, (3, 2))
    c2 = card(l2, pady=(0, 10), padx=(22, 6))
    kicker(c2, 'Step 2  ·  on-car store')
    title(c2, 'Install the MGU App Store')
    para(c2, 'The car then browses, installs and updates apps from its own screen (Apps > Store). It needs '
             'internet for that, and the Store only starts after the head unit has restarted.', wrap=470)

    def option(parent, var, text, explain):
        ttk.Checkbutton(parent, text=text, variable=var).pack(anchor='w', padx=20, pady=(8, 0))
        ttk.Label(parent, text=explain, style='Small.TLabel', justify='left', wraplength=440).pack(anchor='w', padx=42)
    renderer_var = tk.BooleanVar(value=not cfg.get('no_renderer', False))
    uplink_var = tk.BooleanVar(value=not cfg.get('no_uplink', False))
    restart_var = tk.BooleanVar(value=cfg.get('store_restart', True))
    option(c2, renderer_var, 'Renderer',
           'Draws the Store and other apps with the head unit\'s graphics chip: smooth, with the on-screen '
           'keyboard. Without it the Store falls back to simpler screens.')
    option(c2, uplink_var, 'Internet uplink',
           'Gives the car internet through a USB Ethernet adapter, an LTE stick, phone tethering or Wi-Fi, so '
           'the Store can download apps. Untick only if you will install from a USB stick.')
    option(c2, restart_var, 'Restart the head unit when done',
           'About two minutes; the installer waits until the car is back.')

    def on_test():
        _, key, ip, _ = conn_values()
        def w():
            do_test_connection(need_ssh(), ip, key, log)
            set_chip('SSH OK  ·  ' + ip, 'good')
        start(w, 'Connection OK.')

    def on_store():
        _, key, ip, _ = conn_values()
        no_r, no_u, rs = not renderer_var.get(), not uplink_var.get(), restart_var.get()
        save_config(dict(load_config(), no_renderer=no_r, no_uplink=no_u, store_restart=rs))
        note = ('\n\nWhen it is done the head unit restarts (about two minutes, the screens go dark). Park the car '
                'and keep the ignition on.' if rs else '\n\nThe Store starts after the head unit restarts: use '
                '"Restart head unit" afterwards.')
        if not messagebox.askokcancel('Install App Store', 'Install the MGU App Store on the car at %s?\n\n'
                                      'The car needs internet for this.%s' % (ip, note)):
            return
        def w():
            do_store_install(need_node(), ip, key, no_renderer=no_r, no_uplink=no_u, log=log, restart=rs,
                             ssh=need_ssh())
        start(w, 'App Store installed and the head unit restarted - open Apps > Store on the car.' if rs else
              'App Store installed. Press "Restart head unit" (or restart the car) so the Store can start.')

    def on_diagnose():
        _, key, ip, _ = conn_values()
        start(lambda: diagnose_coding(need_ssh(), ip, key, log),
              'Coding read - see the diagnostic line in the log above.')

    def on_force_store():
        _, key, ip, _ = conn_values()
        no_r, no_u, rs = not renderer_var.get(), not uplink_var.get(), restart_var.get()
        if not messagebox.askokcancel('Install anyway (coding already restored)',
                                      'Only do this if you have ALREADY restored the car\'s coding (code by FA / '
                                      '.ncd) and RESTARTED the head unit, and the car screen shows its normal '
                                      'entertainment sources and widgets.\n\nThis skips the coding check, which an '
                                      'older / base MGU can misread. If the coding is really missing the Store will '
                                      'install but the app manager will not start.\n\nInstall the App Store now at '
                                      '%s?' % ip):
            return
        def w():
            do_store_install(need_node(), ip, key, no_renderer=no_r, no_uplink=no_u, log=log, restart=rs,
                             force_coding=True, ssh=need_ssh())
        start(w, 'App Store installed (coding check skipped). Press "Restart head unit" if it did not restart.')

    def on_restart():
        _, key, ip, _ = conn_values()
        if not messagebox.askokcancel('Restart head unit', 'Restart the head unit at %s now?\n\nThe screens go dark '
                                      'for about two minutes. Do not do this while an install is running, or while '
                                      'driving.' % ip):
            return
        start(lambda: do_restart_head_unit(ip, key, log=log), 'The head unit restarted.')

    def on_mgu_check():
        _, key, ip, _ = conn_values()
        start(lambda: do_mgu_check(need_ssh(), ip, key, log),
              'Cluster / MGU Styles check done - read the OK / NO verdict lines in the log above.')
    sr = row(c2, pady=(10, 4))
    button(sr, 'Test connection', on_test)
    button(sr, 'Install the App Store', on_store, style='Accent.TButton')
    sr2 = row(c2, pady=(0, 2))
    button(sr2, 'Restart head unit', on_restart)
    button(sr2, 'Diagnose coding', on_diagnose)
    para(c2, 'If the install is refused for coding: restore the coding (code by FA / .ncd) and restart the head '
             'unit, then install again. If it is already restored and the car works, "Diagnose coding" confirms '
             'it and "Install anyway" skips a check an older / base unit can misread.', wrap=470)
    sr3 = row(c2, pady=(2, 4))
    button(sr3, 'Install anyway (coding already restored)', on_force_store)
    para(c2, 'Cluster check (read-only): reports MGU Styles, the phone map on the cluster and the cluster '
             'renderer - for the first drives of a new release. Changes nothing on the car.', wrap=470)
    sr4 = row(c2, pady=(2, 12))
    button(sr4, 'Check cluster / MGU Styles', on_mgu_check)

    # ---- right: add sources to the car's Store ----------------------------------------------------
    c2b = card(r2c, pady=(0, 10), padx=(6, 22))
    kicker(c2b, 'Sources  ·  on the car')
    title(c2b, 'Add apps to the Store')
    para(c2b, 'idrive7-apps, the cluster / HUD maps and IterioDev\'s car-apps are built in - they appear in the '
              'car\'s Store as soon as it is installed. Add RideTube or your own GitHub repo here, or on the car '
              '(Apps > Store > Add source).', wrap=320)

    def add_source(repo, label, confirm):
        _, key, ip, _ = conn_values()
        if not re.match(r'^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$', repo or ''):
            messagebox.showwarning('Add source', 'Enter the source as owner/repo, e.g. JustAnotherPU/ridetube.')
            return
        if not messagebox.askokcancel('Add source', confirm % ip + RESTART_NOTE):
            return
        def w():
            r = do_install_apps_source(need_node(), ip, key, repo, label, log=log, restart_store=True)
            return Done(source_done_message(r, label))
        start(w, 'Source added - open Apps > Store on the car.')

    rt = row(c2b, pady=(4, 2))
    button(rt, 'Add RideTube (YouTube, unofficial)', lambda: add_source(
        RIDETUBE_REPO, 'RideTube (YouTube, unofficial)',
        'Make the RideTube YouTube client available on the car at %s?\n\nUnofficial, GPL-3; video is parked-only.'),
        style='Accent.TButton')
    our_repo = tk.StringVar(value=cfg.get('our_repo', BIMMHACKS_APPS_REPO))
    orr = row(c2b, pady=(8, 2))
    ttk.Label(orr, text='Your repo', style='Muted.TLabel').pack(side='left', padx=(4, 8))
    ttk.Entry(orr, textvariable=our_repo, width=6).pack(side='left', fill='x', expand=True, padx=(0, 6))

    def on_our():
        repo = our_repo.get().strip()
        save_config(dict(load_config(), our_repo=repo))
        add_source(repo, 'your apps (%s)' % repo, 'Make %s available on the car at ' % repo + '%s?')
    orr2 = row(c2b, pady=(0, 2))
    button(orr2, 'Add your repo to the Store', on_our)
    orr3 = row(c2b, pady=(0, 12))
    button(orr3, 'How to publish an app', lambda: _open_path(APP_GUIDE))

    # ======================================================= 3. Wireless bridge (BeeM-Flash)
    p4 = section('Wireless Bridge')
    # access gate (testing): the tab is locked until the tester enters the owner's access code
    gate = tk.Frame(p4, bg=BG)
    gate.pack(fill='x')
    bridge_body = tk.Frame(p4, bg=BG)          # the real content, shown only after unlock
    gcard = card(gate, pady=(10, 10))
    kicker(gcard, 'Experimental  ·  testers only')
    title(gcard, 'Access-controlled during testing')
    para(gcard, 'The wireless bridge is experimental and limited to the testers the owner has invited. Enter the '
                'access code you were given to open this section. It stays locked until testing is done.', wrap=560)
    code_var = tk.StringVar()
    grow = row(gcard, pady=(10, 10))
    ent = ttk.Entry(grow, textvariable=code_var, show='•', width=26)
    ent.pack(side='left', padx=4)

    def unlock(*_):
        if bridge_code_ok(code_var.get()):
            code_var.set('')
            gate.pack_forget()
            bridge_body.pack(fill='x')
        else:
            code_var.set('')
            messagebox.showerror('Wireless bridge', 'That access code is not correct.')
            ent.focus_set()
    button(grow, 'Unlock', unlock, style='Accent.TButton')
    ent.bind('<Return>', unlock)

    l4, r4c = two_up(bridge_body, (3, 2))
    c4 = card(l4, pady=(0, 10), padx=(22, 6))
    kicker(c4, 'Experimental  ·  v2.28  ·  needs root')
    title(c4, 'BeeM-Flash bridge helper')
    para(c4, 'A root helper so a phone or xHP can reach the car THROUGH the MGU over Wi-Fi - no ENET cable '
             'or paid Wi-Fi-ENET adapter. It gives the app\'s bridge its own Wi-Fi network on demand and installs '
             'like the head unit\'s renderer daemon: a service on /var/opt that starts at boot.', wrap=470)
    notice(c4, 'Experimental, for your own car. The helper never talks to the car - the app does, and every '
               'request is approved on the car\'s screen. The bridge is OFF until you turn it on from the app '
               '(CONNECT > WIRELESS BRIDGE > BRIDGE: ON, then WI-FI: OWN). Root access must be done first.', wrap=470)

    bridge_uid = tk.StringVar(value=cfg.get('bridge_uid', BRIDGE_DEFAULT_UID))
    bridge_take = tk.BooleanVar(value=False)
    bridge_openif = tk.StringVar(value='')
    bridge_chan = tk.StringVar(value='')
    uidrow = row(c4, pady=(10, 0))
    tk.Label(uidrow, text='App uid', bg=PANEL, fg=INK, font=font(10)).pack(side='left', padx=(4, 6))
    ttk.Entry(uidrow, textvariable=bridge_uid, width=10).pack(side='left')
    ttk.Label(uidrow, text='on the car: SETUP > DIAG, line P8  (default 12261)', style='Small.TLabel').pack(side='left', padx=8)

    def on_bridge(action, done, confirm=None):
        _, key, ip, _ = conn_values()
        if confirm and not messagebox.askokcancel('Wireless bridge', confirm % ip):
            return
        opts = {}
        if action == 'install':
            save_config(dict(load_config(), bridge_uid=bridge_uid.get().strip()))
            opts = dict(app_uid=bridge_uid.get().strip() or None, open_iface=bridge_openif.get().strip() or None,
                        channel=bridge_chan.get().strip() or None, take_iface=bridge_take.get())
        def w():
            code, out = do_beem(action, need_ssh(), ip, key, log=log, **opts)
            if action == 'probe':
                ifs = beem_wifi_ifaces(out)
                if ifs and not bridge_openif.get().strip():
                    ui_set(bridge_openif, 'wifi')
                    log('Filled "open car-Wi-Fi iface" with "wifi" (every Wi-Fi interface - here %s). '
                        'Install again to open the bridge ports there.' % ifs)
        start(w, done)

    br1 = row(c4, pady=(10, 4))
    button(br1, 'Check unit (AP probe)', lambda: on_bridge(
        'probe', 'AP probe done - see the activity log for what this unit can do.'))
    button(br1, 'Install bridge helper', lambda: on_bridge(
        'install', 'Bridge helper installed. On the car: BeeM-Flash > CONNECT > WIRELESS BRIDGE > BRIDGE: ON.',
        confirm='Install the BeeM-Flash bridge helper on the car at %s (app uid from the field above)?\n\nIt adds '
                'a root service that can give the app its own Wi-Fi network. The bridge stays OFF until you turn '
                'it on from the app. Experimental; your own vehicle.'), style='Accent.TButton')
    br2 = row(c4, pady=(0, 4))
    button(br2, 'Status', lambda: on_bridge('status', 'Bridge helper status - see the activity log.'))
    button(br2, 'Bridge log', lambda: on_bridge(
        'log', 'Bridge helper log read - see the activity log for why it did not answer.'))
    br2b = row(c4, pady=(0, 4))
    button(br2b, 'Remove bridge helper', lambda: on_bridge(
        'uninstall', 'Bridge helper removed and the access point stopped.',
        confirm='Remove the BeeM-Flash bridge helper from the car at %s and stop its access point?'),
        style='Danger.TButton')

    advrow = row(c4, pady=(8, 0))
    ttk.Checkbutton(advrow, text='Take over Wi-Fi radio (car Wi-Fi / CarPlay drop)', variable=bridge_take).pack(side='left', padx=4)
    adv2 = row(c4, pady=(2, 12))
    tk.Label(adv2, text='Advanced:', bg=PANEL, fg=MUTED, font=font(9)).pack(side='left', padx=(4, 6))
    tk.Label(adv2, text='open car-Wi-Fi iface', bg=PANEL, fg=MUTED, font=font(9)).pack(side='left')
    ttk.Entry(adv2, textvariable=bridge_openif, width=12).pack(side='left', padx=(4, 10))
    tk.Label(adv2, text='channel', bg=PANEL, fg=MUTED, font=font(9)).pack(side='left')
    ttk.Entry(adv2, textvariable=bridge_chan, width=5).pack(side='left', padx=4)

    # ---- right: developer probes -----------------------------------------------------------------
    c4b = card(r4c, pady=(0, 10), padx=(6, 22))
    kicker(c4b, 'Testing  ·  development')
    title(c4b, 'Probes & guides')
    para(c4b, 'Read-only probes for building the bridge out: they map the unit\'s network and test whether a '
              'phone on the hotspot can reach a listener on the head unit. They send nothing to the car.', wrap=320)
    br3 = row(c4b, pady=(10, 4))
    button(br3, 'Car probe (network + reach)', lambda: on_bridge(
        'car-probe', 'Car probe finished - see the activity log for the P2 / P3 results.',
        confirm='Run the read-only car-side bridge probe on %s?\n\nIt reports the unit\'s network and opens a '
                'short-lived listener (about a minute) for a phone-reachability test. It sends nothing to the car.'))
    br4 = row(c4b, pady=(0, 2))
    button(br4, 'Install guide', lambda: _open_path(os.path.join(BEEM_DIR, 'beem-bridge', 'INSTALL.md')))
    br5 = row(c4b, pady=(0, 12))
    button(br5, 'Bridge design & status', lambda: _open_path(os.path.join(BEEM_DIR, 'docs', 'BRIDGE.md')))

    # ======================================================= 4. Credits
    p3 = section('Credits')
    c3 = card(p3, pady=(10, 10))
    kicker(c3, 'Credits & licences')
    title(c3, 'Built on open-source work')
    tbl = tk.Frame(c3, bg=PANEL)
    tbl.pack(fill='x', padx=18, pady=(4, 6))
    for i, (what, who) in enumerate(CREDITS):
        ttk.Label(tbl, text=what).grid(row=i, column=0, sticky='w', pady=2)
        ttk.Label(tbl, text=who, style='Muted.TLabel').grid(row=i, column=1, sticky='w', padx=(24, 0), pady=2)
    para(c3, 'The apps and tools are free and open source. Charge for the install and support, credit the '
             'original authors, and tell clients the apps themselves are free. This tool installs the on-car '
             'Store and enables root; the apps come from the Store, from their authors\' own repositories.')
    cb = row(c3)
    button(cb, 'idrive7-apps', lambda: _open_url('https://github.com/cauliflowermossgrape/idrive7-apps'))
    button(cb, 'ssh-root tool', lambda: _open_url('https://github.com/cauliflowermossgrape/idrive7-8-ssh-root'))
    button(cb, 'mgu-store', lambda: _open_url('https://github.com/robertnisipeanu/mgu-store'))

    # ---- activity ---------------------------------------------------------------------------------
    progress = ttk.Progressbar(body, mode='indeterminate')
    act = card(body, fill='both', expand=True, pady=(6, 8))
    ah = tk.Frame(act, bg=PANEL)
    ah.pack(fill='x', padx=18, pady=(10, 4))
    ttk.Label(ah, text='ACTIVITY', style='Kicker.TLabel').pack(side='left')
    logbox = tk.Text(act, height=8, bg=PANEL, fg=INK, insertbackground=INK, relief='flat', bd=0, wrap='word',
                     font=(MONO, 9), padx=4, pady=2, highlightthickness=0)
    sb = ttk.Scrollbar(act, command=logbox.yview)
    logbox.configure(yscrollcommand=sb.set)
    logbox.tag_configure('err', foreground=DANGER)
    logbox.tag_configure('ok', foreground=GOOD)
    clr = ttk.Button(ah, text='Clear', command=lambda: logbox.delete('1.0', 'end'))
    clr.pack(side='right')
    sb.pack(side='right', fill='y', padx=(0, 6), pady=(0, 10))
    logbox.pack(fill='both', expand=True, padx=(18, 0), pady=(0, 10))
    foot = tk.Frame(body, bg=BG)
    foot.pack(fill='x', padx=22, pady=(0, 10))
    tk.Label(foot, text='Bimmhacks by Mr. Wali  ·  root tool & apps: cauliflowermossgrape  ·  Store by Robert Nisipeanu & IterioDev (GPL-3.0)',
             bg=BG, fg=MUTED, font=font(9)).pack(side='left')

    chip_colors = {'neutral': (CHIP_BG, MUTED), 'good': (GOOD_SOFT, GOOD), 'warn': (WARN_SOFT, WARN)}

    def pump():
        try:
            while True:
                m = q.get_nowait()
                kind = m[0]
                if kind == 'log':
                    text = m[1]
                    tag = 'err' if text.startswith('ERROR') else 'ok' if text.startswith(('Done', 'DONE', 'Root SSH is enabled', 'Connected')) else None
                    logbox.insert('end', text + '\n', tag)
                    logbox.see('end')
                elif kind == 'set':
                    m[1].set(m[2])
                elif kind == 'chip':
                    bg, fg = chip_colors.get(m[2], chip_colors['neutral'])
                    chip.configure(text=m[1], bg=bg, fg=fg)
                elif kind == 'done':
                    busy['on'] = False
                    progress.stop()
                    progress.pack_forget()
                    for b2 in buttons:
                        b2.state(['!disabled'])
                    ok, msg = m[1]
                    (messagebox.showinfo if ok else messagebox.showerror)('Bimmhacks', msg)
        except queue.Empty:
            pass
        root.after(100, pump)

    show(0)
    log('Bimmhacks MGU Tool  v%s  ·  root access, coding backup & the on-car App Store for BMW iDrive 7 / 8' % VERSION)
    log('Root access once per car (back up the coding first), then install the on-car Store; apps install from the Store.')
    root.after(100, pump)
    root.mainloop()


def _open_url(url):
    try:
        import webbrowser
        webbrowser.open(url)
    except Exception:
        pass


def _open_path(path):
    """Open a local file or folder with the OS default app (a missing path opens the app-making guide)."""
    try:
        if not os.path.exists(path):
            _open_url('https://github.com/' + BIMMHACKS_APPS_REPO + '/blob/main/docs/MAKE-YOUR-OWN-APP.md')
            return
        if IS_WIN:
            os.startfile(path)  # noqa
        elif sys.platform == 'darwin':
            subprocess.Popen(['open', path])
        else:
            subprocess.Popen(['xdg-open', path])
    except Exception:
        _open_url('file://' + path)


# ----------------------------------------------------------------------------- command line

ROOT_ACTIONS = {'root-status': 'status', 'root-flash': 'flash', 'root-enable': 'enable',
                'root-fix-key': 'fix-key', 'root-disable': 'disable',
                'root-enter-prog': 'enter-prog', 'root-exit-prog': 'exit-prog'}


def main(argv=None):
    ap = argparse.ArgumentParser(description='Bimmhacks MGU Tool - root access, coding backup, App Store (iDrive 7 & 8)')
    ap.add_argument('action', nargs='?', default='gui',
                    choices=['gui',
                             'root-status', 'root-flash', 'root-enable', 'root-fix-key', 'root-disable',
                             'root-enter-prog', 'root-exit-prog',
                             'detect-vin', 'base-identity',
                             'backup-coding', 'preflight-coding', 'verify-coding', 'restore-coding',
                             'test', 'store-install', 'restart-head-unit', 'mgu-check',
                             'bridge-probe', 'bridge-install', 'bridge-status', 'bridge-log', 'bridge-uninstall', 'bridge-car-probe',
                             'bridge-set-code',
                             'install-ridetube', 'install-idrive-apps', 'install-car-apps', 'install-our-apps',
                             'usb-repo', 'pid-capture', 'full-setup', 'list-backups'])
    ap.add_argument('--key', help='root SSH private key (id_rsa from the root-access step)')
    ap.add_argument('--ip', help='head unit address (default: from connect.txt next to the key, else %s)' % DEFAULT_IP)
    ap.add_argument('--vin', help='17-char VIN (required for root-flash / root-fix-key)')
    ap.add_argument('--arch', default=None, choices=ARCHES,
                    help='head-unit variant: id7 / id8-bdc3 / id8-bcp. REQUIRED for root-flash / root-fix-key '
                         '(036.xxx software = id8); optional for reads. There is no id7 default for flashing.')
    ap.add_argument('--gateway', default='auto', help="ENET gateway address, or 'auto' (default)")
    ap.add_argument('--out', help='backup-coding / pid-capture: folder to write into')
    ap.add_argument('--backup', help='verify-coding / restore-coding: the coding backup .json to use')
    ap.add_argument('--capture', help='pid-capture: a Wireshark .pcap/.pcapng of the ENET link, or a root-tool log')
    ap.add_argument('--confirm-backup', action='store_true',
                    help='root-flash / root-fix-key: I have saved the coding and accept that a flash wipes it')
    ap.add_argument('--no-ncd', action='store_true', help='backup-coding: snapshot only, do not read the coding data')
    ap.add_argument('--dry-run', action='store_true', help='restore-coding: show what would be written, write nothing')
    ap.add_argument('--confirm-restore', action='store_true',
                    help='restore-coding: I accept a coding write can leave the HMI partly-coded, E-Sys/Autel ready '
                         '(a real write needs a coding signer configured in installer/mgu-coding-signer.json)')
    ap.add_argument('--repo', help='install-our-apps / usb-repo: a GitHub owner/repo source')
    ap.add_argument('--stage', help='install-*-apps / usb-repo: stage the apps to this folder / USB for offline install')
    ap.add_argument('--no-renderer', action='store_true', help='store-install: leave out the renderer')
    ap.add_argument('--no-uplink', action='store_true', help='store-install: leave out the internet uplink')
    ap.add_argument('--force-coding', action='store_true',
                    help='store-install: install even if the coding check does not pass (only for a base unit '
                         'whose coding is restored and working but whose coding store the check misreads)')
    ap.add_argument('--restart', action='store_true',
                    help='store-install / install-*: restart the head unit when the Store needs it (and wait for it)')
    ap.add_argument('--no-wait', action='store_true', help='restart-head-unit: do not wait for the unit to come back')
    ap.add_argument('--no-flash', action='store_true', help='full-setup: skip the flash (the car is already rooted)')
    ap.add_argument('--no-restore', action='store_true', help='full-setup: do not write the coding back after the flash')
    ap.add_argument('--no-store', action='store_true', help='full-setup: do not install the App Store')
    ap.add_argument('--yes-flash', action='store_true',
                    help='full-setup: I accept that the flash wipes the coding and the Digital Key pairings')
    ap.add_argument('--app-uid', help='bridge-install: the BeeM-Flash app uid (car SETUP > DIAG, P8; default 12261)')
    ap.add_argument('--open-iface', help='bridge-install: also open the bridge ports on these interfaces (e.g. wlan_bridge)')
    ap.add_argument('--channel', help='bridge-install: fix the Wi-Fi channel (default: follow the car\'s Wi-Fi)')
    ap.add_argument('--take-iface', action='store_true', help='bridge-install: allow taking over the Wi-Fi radio (car Wi-Fi / CarPlay drop)')
    ap.add_argument('--no-systemd', action='store_true', help='bridge-install: start detached instead of as a systemd service')
    a = ap.parse_args(argv)

    def log(m):
        print(m, flush=True)

    if a.action == 'gui':
        import importlib.util
        if importlib.util.find_spec('tkinter') is None:
            sys.exit('No Tk (window toolkit) in this Python. Use the command line, e.g.:\n'
                     '  python bimmhacks_installer.py store-install --key path/to/id_rsa')
        return run_gui()

    try:
        # root access and the coding tools reach the car over ENET; they need neither Node nor an existing key
        if a.action in ROOT_ACTIONS:
            do_root(ROOT_ACTIONS[a.action], log, vin=a.vin, ip=a.ip, gateway=a.gateway, arch=a.arch,
                    backup_confirmed=a.confirm_backup)
            return
        if a.action == 'list-backups':
            rows = list_coding_backups()
            if not rows:
                log('No coding backups yet in %s.' % CODING_BACKUP_DIR)
            for b in rows:
                log('%-17s  %s  %-8s  %s' % (b['vin'], backup_when(b['taken']), b['data'], b['path']))
            return
        if a.action == 'full-setup':
            steps = ['backup'] + [k for k, off in (('flash', a.no_flash), ('restore', a.no_restore),
                                                   ('store', a.no_store)) if not off]
            if 'flash' in steps and not a.yes_flash:
                raise InstallerError('full-setup flashes the head unit, which WIPES its coding and the BMW Digital Key '
                                     'pairings. Add --yes-flash to go ahead (the coding is backed up first), or '
                                     '--no-flash if the car is already rooted.')
            vin, arch = a.vin, a.arch
            if not vin or (not arch and 'flash' in steps):
                v, fam, level, pick = identify_car(log, gateway=a.gateway)
                vin = vin or v
                if not arch and 'flash' in steps:
                    if fam == 'id8':
                        raise InstallerError('This is an iDrive 8 unit (software %s). Pass --arch id8-bdc3 (M2/M3/M4/'
                                             'X3M/X4M) or --arch id8-bcp (X7 LCI / XM / U-chassis) - the variant '
                                             'cannot be read from the car.' % level)
                    arch = pick
            r = do_full_setup(log, vin, arch, steps, gateway=a.gateway)
            log(str(r))
            return
        if a.action == 'detect-vin':
            vin = detect_vin(log, ip=a.ip, gateway=a.gateway, arch=a.arch)
            print('VIN: ' + vin if vin else 'VIN not detected (is the ENET cable in and the car awake?)')
            return
        if a.action == 'base-identity':
            do_base_identity(log, vin=a.vin, ip=a.ip, gateway=a.gateway, out_dir=a.out)
            return
        if a.action == 'backup-coding':
            do_backup_coding(log, vin=a.vin, ip=a.ip, gateway=a.gateway, arch=a.arch, out_dir=a.out, no_ncd=a.no_ncd)
            return
        if a.action == 'preflight-coding':
            do_preflight_backup(log, vin=a.vin, ip=a.ip, gateway=a.gateway, arch=a.arch, out_dir=a.out)
            return
        if a.action == 'verify-coding':
            bk = a.backup or latest_coding_backup(a.out, a.vin)
            ok = do_verify_coding(log, bk, ip=a.ip, gateway=a.gateway, arch=a.arch)
            sys.exit(0 if ok else 1)
        if a.action == 'restore-coding':
            bk = a.backup or latest_coding_backup(a.out, a.vin)
            do_restore_coding(log, bk, ip=a.ip, gateway=a.gateway, arch=a.arch,
                              dry_run=a.dry_run, confirm=a.confirm_restore)
            return
        if a.action == 'pid-capture':
            cap = a.capture or a.repo
            if not cap:
                ap.error('--capture <file> is needed')
            do_pid_capture(cap, log=log, out_dir=a.out)
            return
        if a.action == 'bridge-set-code':
            set_bridge_code(log=log)
            return

        if a.action == 'usb-repo':
            node = find_node()
            if not node:
                raise InstallerError('Node.js is not installed: get the LTS version from https://nodejs.org/')
            if not a.stage:
                ap.error('--stage <folder> is needed')
            do_usb_repo(node, a.stage, (['github:' + a.repo] if a.repo else []), log=log)
            return

        node, ssh = preflight(log, need_ssh=(a.action in ('test', 'store-install', 'restart-head-unit', 'mgu-check')))
        if a.action == 'test':
            if not a.key:
                ap.error('--key is needed')
            do_test_connection(ssh, a.ip or ip_from_key(a.key) or DEFAULT_IP, a.key, log=log)
            return
        if a.action == 'store-install':
            if not a.key:
                ap.error('--key is needed')
            do_store_install(node, a.ip or ip_from_key(a.key) or DEFAULT_IP, a.key,
                             no_renderer=a.no_renderer, no_uplink=a.no_uplink, log=log, restart=a.restart,
                             force_coding=a.force_coding, ssh=ssh)
            return
        if a.action == 'restart-head-unit':
            if not a.key:
                ap.error('--key is needed')
            do_restart_head_unit(a.ip or ip_from_key(a.key) or DEFAULT_IP, a.key, log=log, wait=not a.no_wait)
            log('The head unit restarted.' if not a.no_wait else 'Restart requested.')
            return
        if a.action == 'mgu-check':
            if not a.key:
                ap.error('--key is needed (do the root-access step first)')
            do_mgu_check(ssh, a.ip or ip_from_key(a.key) or DEFAULT_IP, a.key, log=log)
            return
        if a.action in ('bridge-probe', 'bridge-install', 'bridge-status', 'bridge-log', 'bridge-uninstall', 'bridge-car-probe'):
            if not a.key:
                ap.error('--key is needed (do the root-access step first)')
            beem_action = {'bridge-probe': 'probe', 'bridge-install': 'install', 'bridge-status': 'status', 'bridge-log': 'log',
                           'bridge-uninstall': 'uninstall', 'bridge-car-probe': 'car-probe'}[a.action]
            opts = dict(app_uid=a.app_uid, open_iface=a.open_iface, channel=a.channel,
                        take_iface=a.take_iface, no_systemd=a.no_systemd) if beem_action == 'install' else {}
            do_beem(beem_action, ssh, a.ip or ip_from_key(a.key) or DEFAULT_IP, a.key, log=log, **opts)
            return
        if a.action in ('install-idrive-apps', 'install-car-apps', 'install-ridetube', 'install-our-apps'):
            if not a.key and not a.stage:
                ap.error('--key is needed (or --stage <folder> for an offline USB)')
            ip2 = a.ip or (ip_from_key(a.key) if a.key else None) or DEFAULT_IP
            if a.action == 'install-idrive-apps':
                repo, label = IDRIVE_APPS_REPO, 'idrive-apps (robertnisipeanu)'
            elif a.action == 'install-car-apps':
                repo, label = CARAPPS_REPO, 'car-apps (IterioDev, iDrive 8)'
            elif a.action == 'install-ridetube':
                repo, label = RIDETUBE_REPO, 'RideTube (YouTube, unofficial)'
            else:
                repo, label = a.repo or BIMMHACKS_APPS_REPO, 'your apps'
                if not repo:
                    raise InstallerError('No "our apps" repository set. Pass --repo owner/repo.')
            result = do_install_apps_source(node, ip2, a.key, repo, label, stage_dir=a.stage, log=log,
                                            restart_store=a.restart)
            log(source_done_message(result, label))
            if result in ('pending', 'slow'):
                sys.exit(3)
            return
        ap.error('unknown action %s' % a.action)
    except InstallerError as e:
        print('ERROR: ' + str(e), file=sys.stderr)
        sys.exit(1)



if __name__ == '__main__':
    main()
