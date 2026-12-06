"""The GS's 4 MB of local memory for the map tools, with Holyland's own memory model (port/gs/shared/gsn_vram.c,
built once into a small library in the cache folder): a map's texture packets are replayed into it, and a model
block's TEX0 is read back out of it as an RGBA picture."""
import ctypes, os, struct, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SOURCE = os.path.join(REPO, 'port', 'gs', 'shared', 'gsn_vram.c')
TOOLCHAIN = os.environ.get('KF4_TOOLCHAIN', 'G:/Games/Holyland/content/toolchain')
VRAM_BYTES = 4 << 20


def _library(cache):
    name = 'gsn_vram.dll' if os.name == 'nt' else 'gsn_vram.so'
    path = os.path.join(cache, name)
    if not os.path.exists(path) or os.path.getmtime(path) < os.path.getmtime(SOURCE):
        os.makedirs(cache, exist_ok=True)
        cc = os.path.join(TOOLCHAIN, 'llvm-mingw', 'bin', 'x86_64-w64-mingw32-clang') if os.name == 'nt' else 'cc'
        subprocess.check_call([cc, '-O2', '-shared', '-fPIC', '-o', path, SOURCE] +
                              (['-Wl,--export-all-symbols'] if os.name == 'nt' else []))
    lib = ctypes.CDLL(path)
    u32, u64 = ctypes.c_uint32, ctypes.c_uint64
    lib.gsn_vram_read_row.argtypes = [ctypes.c_void_p, u32, u32, u32, u32, u32, u32, ctypes.c_void_p]
    lib.gsn_upload_begin.argtypes = [ctypes.c_void_p, u64, u64, u64]
    lib.gsn_upload_data.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                    ctypes.c_void_p, ctypes.c_void_p]
    return lib


class GsnUpload(ctypes.Structure):
    _fields_ = [('psm', ctypes.c_uint32), ('bp', ctypes.c_uint32), ('bw', ctypes.c_uint32),
                ('x0', ctypes.c_uint32), ('y0', ctypes.c_uint32), ('w', ctypes.c_uint32), ('h', ctypes.c_uint32),
                ('x', ctypes.c_uint32), ('y', ctypes.c_uint32), ('pending', ctypes.c_uint64),
                ('pending_bits', ctypes.c_uint32), ('active', ctypes.c_int)]


def field(v, shift, bits):
    return (v >> shift) & ((1 << bits) - 1)


class Vram:
    def __init__(self, cache):
        self.lib = _library(cache)
        self.mem = (ctypes.c_uint8 * VRAM_BYTES)()

    def replay_gif(self, data, start, qwords):
        """Plays GIF packets (PACKED A+D register writes and IMAGE data) as the GS takes them: the image
        transfers write VRAM; other registers are ignored. Returns how many transfers ran."""
        regs = {}
        upload = GsnUpload()
        q, end, transfers = start, start + qwords * 16, 0
        while q < end:
            lo, hi = struct.unpack_from('<QQ', data, q)
            nloop, flg, nreg = field(lo, 0, 15), field(lo, 58, 2), field(lo, 60, 4) or 16
            q += 16
            if flg == 0:  # PACKED
                for i in range(nloop * nreg):
                    desc = field(hi, (i % nreg) * 4, 4)
                    d, a = struct.unpack_from('<QQ', data, q)
                    q += 16
                    if desc == 0xE:  # A+D
                        regs[a & 0xFF] = d
                        if a & 0xFF == 0x53 and field(d, 0, 2) == 0:  # TRXDIR: host to local
                            self.lib.gsn_upload_begin(ctypes.byref(upload), regs.get(0x50, 0), regs.get(0x51, 0),
                                                      regs.get(0x52, 0))
                            transfers += 1
            elif flg == 2:  # IMAGE
                buf = (ctypes.c_uint8 * (nloop * 16)).from_buffer_copy(data[q:q + nloop * 16])
                self.lib.gsn_upload_data(ctypes.byref(upload), self.mem, buf, nloop * 16, None, None)
                q += nloop * 16
            else:  # REGLIST: not used by the map packets
                q += (nloop * nreg * 8 + 15) // 16 * 16
        return transfers

    def copy(self):
        other = Vram.__new__(Vram)
        other.lib = self.lib
        other.mem = (ctypes.c_uint8 * VRAM_BYTES).from_buffer_copy(self.mem)
        return other

    def replay_texture_data(self, data, start, texture_base=None, clut_base=None):
        """a model's own texture data (ModelInstance.texture_data): a texture table (game/gfx/texture_table.c:
        its size and entry count, then 16-byte entries whose first word is a chunk's offset). A chunk is a DMA tag and
        VIF codes, then GIF: an A+D packet at +0x20 (TEXFLUSH, BITBLTBUF at +0x40, TRXPOS, TRXREG, TRXDIR), the
        image's IMAGE tag at +0x80 and its data; unless that tag ends the packet, the palette's A+D packet follows
        the image data the same way.
        Every upload is replayed, the image's moved to texture_base and the palette's to clut_base when given (as
        TextureTable_SetBasePointers does for the items' textures). Returns how many uploads ran."""
        count = 0
        entries = struct.unpack_from('<I', data, start + 4)[0]
        for e in range(entries):
            chunk = start + struct.unpack_from('<I', data, start + 0x10 + e * 0x10)[0]
            # the image's A+D packet: its tag at +0x20 (TEXFLUSH, then BITBLTBUF at +0x40, ...)
            ran, end, last = self._replay_upload(data, chunk + 0x20, texture_base)
            count += ran
            if not last:  # a palette upload follows: its A+D tag where the image ends (TEXFLUSH, then BITBLTBUF)
                count += self._replay_upload(data, end, clut_base)[0]
        if count == 0:
            raise ValueError(f'no upload in the texture data at {start:#x}')
        return count

    def _replay_upload(self, data, tag, base):
        """one upload: an A+D packet (one of its registers BITBLTBUF, moved to base when given) and the IMAGE packet
        after it. Returns (uploads run, where the image data ends, whether the IMAGE tag ends the packet)"""
        lo = struct.unpack_from('<Q', data, tag)[0]
        regs = field(lo, 0, 15)
        if not (field(lo, 58, 2) == 0 and field(lo, 60, 4) == 1 and 1 <= regs <= 8):
            raise ValueError(f'no A+D packet at {tag:#x}')
        image = tag + 16 + regs * 16
        ilo = struct.unpack_from('<Q', data, image)[0]
        if field(ilo, 58, 2) != 2:
            raise ValueError(f'no IMAGE packet at {image:#x}')
        end = image + 16 + field(ilo, 0, 15) * 16
        span = bytearray(data[tag:end])
        if base is not None:
            for i in range(regs):
                if struct.unpack_from('<Q', span, 16 + i * 16 + 8)[0] == 0x50:
                    v = struct.unpack_from('<Q', span, 16 + i * 16)[0]
                    struct.pack_into('<Q', span, 16 + i * 16, (v & ~(0x3FFF << 32)) | ((base & 0x3FFF) << 32))
        return self.replay_gif(bytes(span), 0, len(span) // 16), end, bool(field(ilo, 15, 1))

    def _row(self, psm, bp, bw, x, y, count):
        out = (ctypes.c_uint32 * count)()
        self.lib.gsn_vram_read_row(self.mem, psm, bp, bw, x, y, count, out)
        return out

    def clut(self, tex0):
        """The palette a TEX0 with CLD loading it would give (CSM1, the layout Holyland's renderer reads:
        port/gs/shared/pcr_textures.cpp read_clut_entries), as RGBA words. CT16 palettes are not read yet."""
        psm, cbp, cpsm, csm = field(tex0, 20, 6), field(tex0, 37, 14), field(tex0, 51, 4), field(tex0, 55, 1)
        eight = psm in (0x13, 0x1B)
        if cpsm != 0 or csm != 0:
            raise NotImplementedError(f'CLUT CPSM {cpsm} CSM {csm}')
        w, h = (16, 16) if eight else (8, 2)
        grid = [v for y in range(h) for v in self._row(0x00, cbp, 1, 0, y, w)]
        if not eight:
            return grid
        return [grid[(i & 0xE7) | ((i & 0x08) << 1) | ((i & 0x10) >> 1)] for i in range(256)]

    def texture(self, tex0):
        """The picture a TEX0 names, as (width, height, RGBA bytes); the GS's alpha (0x80 = 1.0) doubled to 0-255."""
        tbp, tbw, psm = field(tex0, 0, 14), field(tex0, 14, 6), field(tex0, 20, 6)
        w, h = 1 << field(tex0, 26, 4), 1 << field(tex0, 30, 4)
        tcc = field(tex0, 34, 1)
        pal = self.clut(tex0) if psm in (0x13, 0x14, 0x1B, 0x24, 0x2C) else None
        out = bytearray(w * h * 4)
        for y in range(h):
            row = self._row(psm, tbp, tbw, 0, y, w)
            for x, v in enumerate(row):
                c = pal[v] if pal is not None else v
                a = min(255, ((c >> 24) & 0xFF) * 2) if tcc else 255
                o = (y * w + x) * 4
                out[o:o + 4] = bytes((c & 0xFF, (c >> 8) & 0xFF, (c >> 16) & 0xFF, a))
        return w, h, bytes(out)
