#!/usr/bin/env python3
"""Applies edits to a King's Field IV map and writes the map into a Holyland mod (the StreetSweeper prototype's save:
docs/plans/streetsweeper-kf4.md). The disc is read, never changed; the mod's files/NNN.map replaces the map when
Holyland starts with the mod on (docs/port/MODS.md).

    python tools/kf4map/edit.py --disc ISO --map 104 --edits edits.json --mods DIR [--mod NAME]

edits.json, every part optional; indices are the map's own (as export.py's JSON numbers them), applied in this
order: changes, then removals (highest index first), then additions:

    {
      "spawns":  [{"index": 1, "position": [7000, 700, -2990], "rotation": [0, 3.14, 0], "type_id": 167}],
      "objects": [{"index": 12, "position": [7300, 700, -2900]}],
      "items":   [{"index": 0, "item": 12, "chance": 100}],
      "pieces":  [{"index": 3, "position": [0, 0, 0]}],
      "remove":  {"spawns": [2], "objects": [80], "items": []},
      "add":     {"spawns": [{"copy": 1, "position": [7000, 700, -2990]}],
                  "items":  [{"copy": 0, "position": [100, 0, 100]}]}
    }

A field is any of kf4write.FIELDS' for its table. An added record starts as a copy of the given one (its unnamed
bytes too). A copied spawn with an id (byte 4 of its flags, which the game finds entities by: entity_by_spawn_id) gets
the next free id; a copied item gets the next free slot id (fixed_item_by_id; saves remember items by it).
Removing records that scripts or other records name by index or id can break them: the tool says what it removed
and checks nothing of that yet."""
import argparse, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kf4disc import Disc
from kf4write import MapFile, FIELDS

SPAWN_ID = 0x3C  # spawn flags (0x38) byte 4
ITEM_SLOT = 0x3F


def apply(m, edits, say=print):
    for table in ('spawns', 'objects', 'items', 'pieces'):
        for e in edits.get(table, []):
            i = e['index']
            for field, value in e.items():
                if field == 'index':
                    continue
                if field not in FIELDS[table]:
                    raise SystemExit(f'{table}[{i}]: no field {field!r} (known: {", ".join(FIELDS[table])})')
                m.set(table, i, field, value)
            say(f'changed {table}[{i}]: {", ".join(k for k in e if k != "index")}')
    for table, indices in edits.get('remove', {}).items():
        for i in sorted(indices, reverse=True):
            del m.tables[table][i]
            say(f'removed {table}[{i}]')
    for table, adds in edits.get('add', {}).items():
        for e in adds:
            record = bytearray(m.tables[table][e['copy']])
            if table == 'spawns' and record[SPAWN_ID]:
                record[SPAWN_ID] = max(r[SPAWN_ID] for r in m.tables['spawns']) + 1
            if table == 'items':
                record[ITEM_SLOT] = max(r[ITEM_SLOT] for r in m.tables['items']) + 1
            m.tables[table].append(record)
            i = len(m.tables[table]) - 1
            for field, value in e.items():
                if field != 'copy':
                    m.set(table, i, field, value)
            say(f'added {table}[{i}] (a copy of {table}[{e["copy"]}])')
    return m


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--disc', required=True)
    ap.add_argument('--map', type=int, required=True)
    ap.add_argument('--edits', required=True)
    ap.add_argument('--mods', required=True, help='the mods folder (Holyland --mods DIR, or the data folder\'s mods)')
    ap.add_argument('--mod', default='kf4map-edits', help='the mod\'s folder name (default kf4map-edits)')
    a = ap.parse_args()
    disc = Disc(a.disc)
    name = f'{a.map:03d}.map'
    original = disc.member(name)
    m = apply(MapFile(original), json.load(open(a.edits)))
    data = m.write()
    check = MapFile(data)  # what was written reads back, and writes again the same
    if check.write() != data:
        raise SystemExit('the written map does not read back the same: not saved')
    out = os.path.join(a.mods, a.mod, 'files')
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, name), 'wb') as f:
        f.write(data)
    print(f'{os.path.join(out, name)}: {len(original)} -> {len(data)} bytes')


if __name__ == '__main__':
    main()
