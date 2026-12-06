"""King's Field IV's disc for the map tools: KF4.DAT's members by name, read straight from the ISO (no game data is
written anywhere). Only what the tools need: an ISO 9660 path lookup and KF4.DAT's table (port/platform/disc.c reads
the same table: a member's name in its row's first 0x34 bytes, its size at 0x34, its byte offset in KF4.DAT at 0x3C)."""
import struct

SECTOR = 2048


class Disc:
    def __init__(self, iso_path):
        self.f = open(iso_path, 'rb')
        lsn, _ = self._find('\\DATA\\KF4.DAT')
        self.dat_base = lsn * SECTOR
        toc = self._read(lsn, 0x20000)
        self.members = {}
        for i in range(struct.unpack_from('<I', toc, 4)[0]):
            row = toc[0x40 + i * 0x40:0x80 + i * 0x40]
            name = row[:0x34].split(b'\0')[0].decode('latin1')
            self.members[name] = (struct.unpack_from('<I', row, 0x3C)[0], struct.unpack_from('<I', row, 0x34)[0])

    def _read(self, lsn, size):
        self.f.seek(lsn * SECTOR)
        return self.f.read(size)

    def _find(self, path):
        pvd = self._read(16, SECTOR)
        lsn, size = struct.unpack_from('<I', pvd, 156 + 2)[0], struct.unpack_from('<I', pvd, 156 + 10)[0]
        for part in path.strip('\\').split('\\'):
            data, off, found = self._read(lsn, size), 0, None
            while off < len(data):
                length = data[off]
                if length == 0:
                    off = (off // SECTOR + 1) * SECTOR
                    continue
                name = data[off + 33:off + 33 + data[off + 32]].decode('latin1').split(';')[0]
                if name.upper() == part.upper():
                    found = (struct.unpack_from('<I', data, off + 2)[0], struct.unpack_from('<I', data, off + 10)[0])
                    break
                off += length
            if found is None:
                raise FileNotFoundError(path)
            lsn, size = found
        return lsn, size

    def member(self, name):
        off, size = self.members[name]
        self.f.seek(self.dat_base + off)
        return self.f.read(size)
