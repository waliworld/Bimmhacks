"""fake_enet.py - an in-memory BMW ENET gateway + head unit, for testing the root-access tooling
without a car.

It speaks just enough of the real wire protocol that the bundled idrive7-8-ssh-root code
(tools/idrive7-8-ssh-root/mgu7) talks to it exactly as it talks to a car:

  UDP 6811   discovery: any probe is answered with a datagram containing "BMWVIN" + the 17-char VIN
  TCP 6801   HSFZ diagnostics: 4-byte length, 2-byte type, source, destination, UDS payload

and answers the read-only requests the coding snapshot and `status` use:

  22 F1 01   software identification (SVK): HWEL / CAFD / BTLD / SWFL records
  22 17 2A   head unit IP configuration
  19 02 0C   fault memory (B7F8E5, the debug-mode DTC, while debug mode is on)
  22 F1 90   VIN
and, for the root tool's `enable` / `persist` flow (never a flash):
  31 01 A6 71      the enrollment challenge (64 hex characters)
  31 01 A0 FD ...  the certificate install: status 0x00 (debug mode activated), counted in .enrolled
  31 02 A0 FD      stop debug mode: B7F8E5 goes away (.debug_on = False)
  31 03 A0 FD      the routine's results
  10 xx / 3E 00    session control / tester present

and the VERIFIED HU_MGU coding protocol installer/coding_backup.py uses:
  22 30xx          read a coding DID (0x3000..) from the coding store
  27 01 / 27 02    SecurityAccess requestSeed / sendKey (any 32-byte key is accepted here, counted in
                   .security_ok) - a real car returns a signed seed and checks a signed key
  2E 30xx <data>   write a coding DID (gated by .coding_write and, like the car, by SecurityAccess)
  31 01 0F01       finalise/validate routine (positive)
  2E 37FE <vin>    short-VIN pairing (stored in .short_vin)
  11 01            ECUReset (positive); 14 ...  ClearDTC (positive)
With ssh_port set it also listens there (and accepts, then closes), so the tool's "is port 22
open" probe succeeds; the ssh command itself is faked by fake_ssh.sh on PATH.

Everything else gets a negative reply (7F <sid> 11). Every request received is kept in
FakeCar.requests as (destination address, payload bytes), so a test can assert what was - and,
more to the point, was NOT - sent to the "car".
"""
import socket
import struct
import threading

TESTER = 0xF4
MGU = 0x63
TYPE_DIAG = 1

DEFAULT_SVK = [          # (record type, version, trip a, b, c)   types: 1 HWEL, 5 CAFD, 6 BTLD, 8 SWFL, 13 SWFK
    (1, 0x00000001, 1, 2, 3),
    (6, 0x00003F36, 30, 16, 6),      # the MGU bootloader the tool requires
    (5, 0x000000AB, 12, 34, 56),
    (5, 0x000000AC, 12, 34, 57),
    (8, 0x000056E5, 30, 16, 2),
]


def svk_record(t, version, a, b, c):
    return struct.pack('>BIBBB', t, version, a, b, c)


class FakeCar:
    CHALLENGE = '00112233445566778899AABBCCDDEEFF' * 2

    # The coding store: real coding DIDs, read with 22 30xx and written with 2E 30xx - the VERIFIED
    # mechanism installer/coding_backup.py uses. read_coding() walks CONTIGUOUSLY from 0x3000, so the
    # default block is contiguous (a gap at 0x3006 ends the read). The root tool's read-only preflight
    # scans this same 0x3000-0x3FFF region plus identification 0xF100-0xF1FF.
    CODING_STORE = {0x3000: b'\x11\x22\x33', 0x3001: b'\xAA\xBB', 0x3002: b'\x01',
                    0x3003: b'\xDE\xAD\xBE\xEF', 0x3004: b'\x00', 0x3005: b'\x7F\x7F'}
    IDENT_STORE = {0xF100: b'\x01\x02', 0xF102: b'\x03'}
    SEED = bytes.fromhex('A1B2C3D4')              # 27 01 requestSeed response seed (fixed, for tests)

    def __init__(self, vin='WBA12345678901234', svk=None, dtcs=None, mgu_ip='169.254.36.47',
                 host='127.0.0.1', tcp_port=6801, udp_port=6811, ssh_port=None, debug_on=True,
                 coding_write=True, coding_store=None, rederive_cafd=None, verify_pubkey=None):
        self.vin = vin
        # If set to a public-key PEM, the car VERIFIES the 27 02 signature over the seed it issued (using
        # installer/signer/bench_key) and rejects an invalid one - so a bench signer's REAL signature can be
        # proven end to end. Default None keeps the old behaviour: any 27 02 key is accepted.
        self.verify_pubkey = verify_pubkey
        self.last_seed = None
        self.coding_store = dict(self.CODING_STORE if coding_store is None else coding_store)
        self.svk = DEFAULT_SVK if svk is None else svk
        # If set to an SVK list, the finalise routine (31 01 0F01) swaps self.svk to it - modelling a car
        # whose finalise RE-DERIVES the CAFD from the netto store. Default None: finalise does NOT touch the
        # SVK (the realistic separate-region behaviour), so a wiped CAFD stays wiped after a netto write.
        self.rederive_cafd = rederive_cafd
        self.dtcs = [('480A01', 0x09)] if dtcs is None else list(dtcs)
        self.debug_on = debug_on                  # the B7F8E5 DTC is reported while this is on
        self.coding_write = coding_write          # False: the unit refuses coding writes (NRC 0x33)
        self.security_ok = 0                      # count of accepted 27 02 sendKey
        self.short_vin = None                     # last 2E 37FE payload
        self.mgu_ip = mgu_ip
        self.host, self.tcp_port, self.udp_port, self.ssh_port = host, tcp_port, udp_port, ssh_port
        self.requests = []
        self.probes = 0
        self.enrolled = 0                        # A0 FD installs accepted
        self.ssh_connects = 0                    # connections to the fake port 22
        self._stop = threading.Event()
        self._threads = []
        self._socks = []

    # ---- lifecycle ----------------------------------------------------------------------------
    def start(self):
        tcp = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        tcp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        tcp.bind((self.host, self.tcp_port))
        tcp.listen(4)
        tcp.settimeout(0.2)
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        udp.bind((self.host, self.udp_port))
        udp.settimeout(0.2)
        self._socks = [tcp, udp]
        if self.ssh_port is not None:
            sshs = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sshs.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sshs.bind((self.host, self.ssh_port))
            sshs.listen(4)
            sshs.settimeout(0.2)
            self._socks.append(sshs)
            t = threading.Thread(target=self._serve_ssh_port, args=(sshs,), daemon=True)
            t.start()
            self._threads.append(t)
        for fn, s in ((self._serve_tcp, tcp), (self._serve_udp, udp)):
            t = threading.Thread(target=fn, args=(s,), daemon=True)
            t.start()
            self._threads.append(t)
        return self

    def stop(self):
        self._stop.set()
        for s in self._socks:
            try:
                s.close()
            except OSError:
                pass
        for t in self._threads:
            t.join(timeout=2)

    def __enter__(self):
        return self.start()

    def __exit__(self, *a):
        self.stop()

    # ---- what the car says --------------------------------------------------------------------
    def answer(self, dst, payload):
        """UDS reply bytes for a request, or None for no reply."""
        sid = payload[0]
        if payload[:3] == b'\x22\xF1\x01':
            body = b''.join(svk_record(*r) for r in self.svk)
            return b'\x62\xF1\x01' + body
        if payload[:3] == b'\x22\x17\x2A':
            octets = b''.join(bytes(int(x) for x in ip.split('.')) for ip in
                              (self.mgu_ip, '169.254.254.36', '169.254.0.1'))
            return b'\x62\x17\x2A\x00' + octets
        if payload[:3] == b'\x22\xF1\x90':
            return b'\x62\xF1\x90' + self.vin.encode('ascii')
        if payload[:3] == b'\x19\x02\x0C':
            dtcs = ([('B7F8E5', 0x08)] if self.debug_on else []) + self.dtcs
            recs = b''.join(bytes.fromhex(code) + bytes([status]) for code, status in dtcs)
            return b'\x59\x02\xFF' + recs
        if payload[:4] == b'\x31\x01\xA6\x71':                 # enrollment challenge
            return b'\x71\x01\xA6\x71' + self.CHALLENGE.encode('ascii')
        if payload[:4] == b'\x31\x01\xA0\xFD':                 # certificate install -> debug mode on
            self.enrolled += 1
            self.debug_on = True
            return b'\x71\x01\xA0\xFD\x00'
        if payload[:4] == b'\x31\x02\xA0\xFD':                 # stop debug mode
            self.debug_on = False
            return b'\x71\x02\xA0\xFD'
        if payload[:4] == b'\x31\x03\xA0\xFD':
            return b'\x71\x03\xA0\xFD' + (b'\x00' if self.debug_on else b'\x01')
        if payload[:2] == b'\x27\x01':                        # SecurityAccess requestSeed
            self.last_seed = self.SEED
            return b'\x67\x01' + self.SEED
        if payload[:2] == b'\x27\x02':                        # SecurityAccess sendKey
            if self.verify_pubkey is not None:                # bench mode: actually verify the signature
                import os as _os
                import sys as _sys
                _sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.dirname(
                    _os.path.abspath(__file__))), 'signer'))
                import bench_key
                if not bench_key.verify(self.last_seed or self.SEED, payload[2:], self.verify_pubkey):
                    return bytes((0x7F, 0x27, 0x35))          # invalidKey - the signature did not verify
            self.security_ok += 1
            return b'\x67\x02'
        if sid == 0x2E and len(payload) >= 3:                 # WriteDataByIdentifier
            did = payload[1] << 8 | payload[2]
            if did == 0x37FE:                                 # short-VIN pairing (not coding data)
                self.short_vin = bytes(payload[3:])
                return bytes((0x6E, payload[1], payload[2]))
            if 0x3000 <= did <= 0x3FFF:                       # a coding DID
                if not self.coding_write:
                    return bytes((0x7F, 0x2E, 0x33))          # securityAccessDenied
                if not self.security_ok:
                    return bytes((0x7F, 0x2E, 0x33))          # a real car gates the write on SecurityAccess
                if self.coding_write != 'lie':               # 'lie': reply OK but do not store (verify differs)
                    self.coding_store[did] = bytes(payload[3:])
                return bytes((0x6E, payload[1], payload[2]))
            return bytes((0x7F, 0x2E, 0x31))                  # requestOutOfRange
        if payload[:4] == b'\x31\x01\x0F\x01':                # finalise / validate coding
            if self.rederive_cafd is not None:                # a car whose finalise re-registers the CAFD
                self.svk = self.rederive_cafd
            return b'\x71\x01\x0F\x01'
        if sid == 0x11 and len(payload) >= 2:                 # ECUReset
            return bytes((0x51, payload[1]))
        if sid == 0x14:                                       # ClearDiagnosticInformation
            return b'\x54'
        if sid == 0x10 and len(payload) >= 2:
            return bytes((0x50, payload[1], 0x00, 0x32, 0x01, 0xF4))
        if sid == 0x22 and len(payload) == 3:                 # coding store / identification read
            did = payload[1] << 8 | payload[2]
            store = self.coding_store if 0x3000 <= did <= 0x3FFF else self.IDENT_STORE
            if did in store:
                return bytes((0x62, payload[1], payload[2])) + store[did]
            return bytes((0x7F, sid, 0x31))                   # DID out of range
        if sid == 0x3E:
            return b'\x7E\x00'
        return bytes((0x7F, sid, 0x11))                       # service not supported

    # ---- wire ---------------------------------------------------------------------------------
    def _serve_udp(self, sock):
        while not self._stop.is_set():
            try:
                _data, addr = sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                return
            self.probes += 1
            try:
                sock.sendto(b'\x00\x00\x00\x00BMWVIN' + self.vin.encode('ascii') + b'\x00', addr)
            except OSError:
                pass

    def _serve_ssh_port(self, srv):
        while not self._stop.is_set():
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            self.ssh_connects += 1
            try:
                conn.close()
            except OSError:
                pass

    def _serve_tcp(self, srv):
        while not self._stop.is_set():
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            t = threading.Thread(target=self._client, args=(conn,), daemon=True)
            t.start()
            self._threads.append(t)

    def _client(self, conn):
        try:
            self._client_loop(conn)
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def _client_loop(self, conn):
        conn.settimeout(0.2)
        buf = b''
        while not self._stop.is_set():
            try:
                chunk = conn.recv(65536)
                if not chunk:
                    return
                buf += chunk
            except socket.timeout:
                pass
            except OSError:
                return
            while len(buf) >= 6:
                length, ftype = struct.unpack('>IH', buf[:6])
                if len(buf) < 6 + length:
                    break
                body, buf = buf[6:6 + length], buf[6 + length:]
                if ftype != TYPE_DIAG or len(body) < 3:
                    continue
                src, dst, payload = body[0], body[1], body[2:]
                self.requests.append((dst, bytes(payload)))
                reply = self.answer(dst, payload)
                if reply is None:
                    continue
                out = bytes((dst, src)) + reply
                try:
                    conn.sendall(struct.pack('>IH', len(out), TYPE_DIAG) + out)
                except OSError:
                    return

    # ---- helpers for assertions ---------------------------------------------------------------
    def services(self):
        """The set of UDS service ids the tool sent (e.g. {0x22, 0x19})."""
        return {p[0] for _, p in self.requests if p}
