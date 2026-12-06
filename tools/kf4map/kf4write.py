"""A King's Field IV map file taken apart into what an editor changes and put back together (the StreetSweeper
prototype, docs/plans/streetsweeper-kf4.md). Map_ParseFile (game/map/map.c) gives the layout:

    0x0000  header (MapSlotUnk08; counts at 0x3C-0x44, section offsets at 0x04-0x28 and 0x4C)
    0x0080  32 fog blocks, 0x0480 32 light blocks, 0x1480 scroll copies, 0x1540 scroll draws
    0x17C0  the pieces (0x80 each), flag blocks (0x40 each), 32 origins (0x200), map objects (0x80 each),
            spawns (0x60 each), items (0x40 each), the 32 item kinds (0x40), the item roll thresholds (0x10)
    then the sections, back to back in this order (an empty one has offset 0): piece models, piece collision,
            object models, skinned object models, object collision, object motions, item models, script,
            texture packets, sound bank; the file ends with the last (header 0x00 is the file's size)

A record keeps all of its bytes; the fields an editor changes are written over them, so bytes nobody has named yet
go back as they came. The sound bank holds two offsets from the file's start (Map_ParseFile makes them addresses):
they follow the bank when it moves. Everything else in the sections is relative to its own section."""
import struct

TABLES_AT = 0x17C0
SECTIONS = [  # (name, header offset of its offset), in the file's order
    ('piece_models', 0x04), ('piece_collision', 0x08), ('object_models', 0x0C), ('skinned_object_models', 0x10),
    ('object_collision', 0x14), ('object_motions', 0x18), ('item_models', 0x20), ('script', 0x4C),
    ('texture_packets', 0x24), ('sound_bank', 0x28),
]
TABLES = [  # (name, header offset of its count or None for a fixed count, record size, fixed count)
    ('pieces', 0x3C, 0x80, None), ('flag_blocks', 0x3E, 0x40, None), ('origins', None, 0x200, 1),
    ('objects', 0x40, 0x80, None), ('spawns', 0x42, 0x60, None), ('items', 0x44, 0x40, None),
    ('item_kinds', None, 0x40, 1), ('item_thresholds', None, 0x10, 1),
]
# the fields an editor changes, by table: name -> (offset in the record, struct format)
FIELDS = {
    'spawns': {'position': (0x00, '<3f'), 'rotation': (0x10, '<3f'), 'scale': (0x20, '<3f'), 'type_id': (0x30, '<H'),
               'death_script': (0x36, '<H'), 'spawn_mode': (0x40, '<B'), 'variant': (0x41, '<B'),
               'wander_radius': (0x4C, '<H'), 'talk_script': (0x4E, '<H'), 'respawn_distance': (0x50, '<H'),
               'respawn_chance': (0x52, '<B'), 'wake_distance': (0x54, '<H'), 'wander_height_range': (0x56, '<H'),
               'item_script': (0x58, '<H'), 'despawn_range': (0x5A, '<H')},
    'items': {'position': (0x00, '<3f'), 'rotation': (0x10, '<3f'), 'scale': (0x20, '<3f'), 'item': (0x30, '<H'),
              'pickup_script': (0x34, '<H'), 'required_flag': (0x36, '<B'), 'chance': (0x37, '<B'),
              'group': (0x38, '<B'), 'slot_id': (0x3F, '<B')},
    'objects': {'position': (0x00, '<3f'), 'rotation': (0x10, '<3f'), 'scale': (0x20, '<3f'),
                'def_index': (0x30, '<H'), 'use_script': (0x40, '<H'), 'break_script': (0x42, '<H'),
                'item_use_script': (0x58, '<H')},
    'pieces': {'position': (0x00, '<3f'), 'rotation': (0x10, '<3f'), 'scale': (0x20, '<3f')},
}


class MapFile:
    def __init__(self, data):
        self.original = bytes(data)
        b = data
        self.head = bytearray(b[:TABLES_AT])
        self.tables, cur = {}, TABLES_AT
        for name, count_at, size, fixed in TABLES:
            n = fixed if count_at is None else struct.unpack_from('<H', b, count_at)[0]
            self.tables[name] = [bytearray(b[cur + i * size:cur + (i + 1) * size]) for i in range(n)]
            cur += n * size
        self.tables_end = cur
        offsets = {name: struct.unpack_from('<i', b, at)[0] for name, at in SECTIONS}
        present = [(name, off) for name, off in offsets.items() if off]
        order = [name for name, _ in SECTIONS if offsets[name]]
        if [n for n, _ in sorted(present, key=lambda p: p[1])] != order:
            raise ValueError(f'sections out of the usual order: {sorted(present, key=lambda p: p[1])}')
        if present and min(off for _, off in present) != cur:
            raise ValueError(f'the first section starts at {min(o for _, o in present):#x}, the tables end at {cur:#x}')
        size = struct.unpack_from('<i', b, 0)[0]
        if size != len(b):
            raise ValueError(f'header size {size:#x}, file {len(b):#x}')
        self.sections, self.section_was = {}, {}
        for i, name in enumerate(order):
            end = offsets[order[i + 1]] if i + 1 < len(order) else size
            self.sections[name] = bytes(b[offsets[name]:end])
            self.section_was[name] = offsets[name]

    def get(self, table, index, field):
        off, fmt = FIELDS[table][field]
        v = struct.unpack_from(fmt, self.tables[table][index], off)
        return list(v) if len(v) > 1 else v[0]

    def set(self, table, index, field, value):
        off, fmt = FIELDS[table][field]
        struct.pack_into(fmt, self.tables[table][index], off, *(value if isinstance(value, (list, tuple)) else [value]))

    def write(self):
        head = bytearray(self.head)
        for name, count_at, size, fixed in TABLES:
            if count_at is not None:
                struct.pack_into('<H', head, count_at, len(self.tables[name]))
        out = head + b''.join(bytes(r) for name, *_ in TABLES for r in self.tables[name])
        for name, at in SECTIONS:
            if name not in self.sections:
                struct.pack_into('<i', out, at, 0)
                continue
            struct.pack_into('<i', out, at, len(out))
            data = bytearray(self.sections[name])
            if name == 'sound_bank':  # its words 1 and 3 are offsets from the file's start
                delta = len(out) - self.section_was[name]
                for w in (1, 3):
                    v = struct.unpack_from('<I', data, w * 4)[0]
                    struct.pack_into('<I', data, w * 4, v + delta)
            out += data
        struct.pack_into('<i', out, 0, len(out))
        return bytes(out)
