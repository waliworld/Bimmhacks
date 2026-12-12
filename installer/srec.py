#!/usr/bin/env python3
"""srec.py - the real BMW NCD (Net Coding Data) file format: Motorola S-record (SREC) ASCII.

Verified from a real BimmerUtility backup + a live ENET coding capture of a 2022 BMW M3 (G8x, iDrive 7,
HU_MGU): the `.ncd` file is uppercase-hex SREC text with CRLF line endings, and its bytes are byte-identical
to the UDS 2E WriteDataByIdentifier payloads on the wire. Layout:

  - one S0  : CAFD id (4 bytes) + version (3 bytes); address field 0000
  - many S2 : 3-byte address = (DID << 8) | byte-offset-within-DID, then <=32 data bytes
  - one S5  : 16-bit count of S2 records
  No S7/S8/S9. Checksum (every record) = 0xFF - (low byte of the sum of the byte-count, address and data
  bytes) - the standard SREC one's-complement checksum.

So reading coding = read each DID (0x22) and serialize to SREC; applying = parse SREC, group by DID, write
each via 2E. The filename is CAFD_<8hex-id>_<v1>_<v2>_<v3>.ncd (versions zero-padded to 3 digits).
"""
import re


class SrecError(Exception):
    pass


def _cksum(body):
    """body = the record bytes AFTER the type field (byte-count + address + data). -> checksum byte."""
    return 0xFF - (sum(body) & 0xFF)


def _record(rtype, count_field, addr_bytes, data):
    body = bytes([count_field]) + addr_bytes + bytes(data)
    return ('S%d' % rtype) + body.hex().upper() + '%02X' % _cksum(body)


def cafd_id_hex(cafd_id):
    """Normalise a CAFD id to 8 uppercase hex digits. Accepts an int or a hex string."""
    n = cafd_id if isinstance(cafd_id, int) else int(str(cafd_id).replace('CAFD_', ''), 16)
    return '%08X' % n


def version_tuple(version):
    """Accept (v1,v2,v3), 'v1.v2.v3', or 'v1_v2_v3' -> (int, int, int)."""
    if isinstance(version, (list, tuple)):
        return tuple(int(x) for x in version)
    parts = re.split(r'[._]', str(version).strip())
    return tuple(int(x) for x in parts[:3])


def ncd_filename(cafd_id, version):
    v = version_tuple(version)
    return 'CAFD_%s_%03d_%03d_%03d.ncd' % (cafd_id_hex(cafd_id), v[0], v[1], v[2])


MAX_DATA = 32                      # <=32 data bytes per S2 record (verified)


def write_ncd(cafd_id, version, did_data):
    """Serialise coding to NCD (SREC) text. cafd_id: int or 8-hex. version: (v1,v2,v3). did_data: an
    ordered mapping DID(int) -> bytes. -> the .ncd file text (CRLF, uppercase). Byte-identical to a
    BimmerUtility backup for the same bytes."""
    cid = cafd_id_hex(cafd_id)
    v = version_tuple(version)
    lines = [_record(0, 0x0A, b'\x00\x00', bytes.fromhex(cid) + bytes(v))]
    n_s2 = 0
    for did, data in did_data.items():
        data = bytes(data)
        if not 0 <= did <= 0xFFFF or len(data) > 0x100:
            raise SrecError('DID 0x%X or its %d bytes do not fit the 3-byte NCD address' % (did, len(data)))
        off = 0
        while off < len(data):
            chunk = data[off:off + MAX_DATA]
            addr = bytes((did >> 8 & 0xFF, did & 0xFF, off & 0xFF))
            lines.append(_record(2, 3 + len(chunk) + 1, addr, chunk))
            n_s2 += 1
            off += len(chunk)
    if n_s2 > 0xFFFF:
        raise SrecError('Too many data records for an NCD file')
    lines.append(_record(5, 0x03, n_s2.to_bytes(2, 'big'), b''))
    return '\r\n'.join(lines) + '\r\n'


_LINE = re.compile(r'^S([0-9])([0-9A-Fa-f]{2})([0-9A-Fa-f]*)$')


def parse_ncd(text):
    """Parse NCD text into its CAFD ID, version triplet and coding blocks.

    Validate record checksums and report whether the file includes a verified S5 count.
    Raise SrecError for malformed records.
    """
    cafd_id = version = None
    chunks = {}                    # DID -> {offset: bytes}
    n_s2, declared = 0, None
    for raw in text.replace('\r\n', '\n').split('\n'):
        line = raw.strip()
        if not line:
            continue
        m = _LINE.match(line)
        if not m:
            raise SrecError('not an S-record line: %r' % line[:20])
        rtype, count = int(m.group(1)), int(m.group(2), 16)
        raw_bytes = m.group(3)
        if not count or len(raw_bytes) != count * 2:
            raise SrecError('Invalid byte count on an S%d record' % rtype)
        rest = bytes.fromhex(raw_bytes)
        body, cks = rest[:-1], rest[-1]
        if _cksum(bytes([count]) + body) != cks:
            raise SrecError('bad checksum on an S%d record' % rtype)
        if rtype == 0:
            payload = body[2:]     # drop the 2-byte address
            if cafd_id is not None or len(payload) < 7:
                raise SrecError('Missing CAFD data or duplicate S0 header')
            cafd_id = payload[:4].hex().upper()
            version = tuple(payload[4:7])
        elif rtype == 2:
            if len(body) < 4 or declared is not None:
                raise SrecError('Invalid or misplaced S2 data record')
            addr = body[:3]
            did = addr[0] << 8 | addr[1]
            parts = chunks.setdefault(did, {})
            if addr[2] in parts:
                raise SrecError('Repeated offset in DID 0x%04X' % did)
            parts[addr[2]] = body[3:]
            n_s2 += 1
        elif rtype == 5:
            if len(body) != 2 or declared is not None:
                raise SrecError('Invalid or duplicate S5 count record')
            declared = body[0] << 8 | body[1]
        elif rtype in (7, 8, 9):
            continue               # not used by BMW NCD; ignore if present
        else:
            raise SrecError('Unsupported S%d record in an NCD' % rtype)
    if cafd_id is None:
        raise SrecError('no S0 record (CAFD id / version missing)')
    if declared is not None and declared != n_s2:
        raise SrecError('S5 count %d != %d S2 records' % (declared, n_s2))
    did_data = {}
    for did, parts in chunks.items():
        data = bytearray()
        for offset, part in sorted(parts.items()):
            if offset != len(data) or offset + len(part) > 0x100:
                raise SrecError('Gap, overlap or overflow in DID 0x%04X' % did)
            data.extend(part)
        did_data[did] = bytes(data)
    return {'cafd_id': cafd_id, 'version': version, 'did_data': did_data, 'record_count_verified': declared is not None}
