#!/usr/bin/env python3
"""Exports a King's Field IV map from the disc to glTF (one .glb) plus its entities as JSON: the StreetSweeper
prototype's first step (docs/plans/streetsweeper-kf4.md). Read only: the disc is read, nothing of the game's is
changed. The output holds the game's data, so --out must be outside the repository.

    python tools/kf4map/export.py --disc "King's Field IV.iso" --map 104 --out DIR

The pieces are nodes with the game's own transforms (a piece's, then each part's), converted to glTF's y-up by
turning half a turn about x (the game's y points down). Vertex colours are the painted ones, as COLOR_0 at
colour / 128 clamped to 1 (the GS's modulate takes 0x80 as 1.0; brighter than that is lost here). Textures are
read out of Holyland's GS memory model after the map's six texture packets are replayed into it."""
import argparse, io, json, os, struct, sys
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kf4disc import Disc
from kf4map import Map, Character, trs
from gsvram import Vram, field

Y_UP = np.diag([1.0, -1.0, -1.0, 1.0])


class Glb:
    def __init__(self):
        self.bin = bytearray()
        self.j = {'asset': {'version': '2.0', 'generator': 'holyland tools/kf4map'}, 'scene': 0,
                  'scenes': [{'nodes': []}], 'nodes': [], 'meshes': [], 'materials': [], 'textures': [],
                  'images': [], 'samplers': [{'magFilter': 9728, 'minFilter': 9728, 'wrapS': 10497, 'wrapT': 10497}],
                  'accessors': [], 'bufferViews': [], 'buffers': []}

    def view(self, data, target=None):
        while len(self.bin) % 4:
            self.bin.append(0)
        v = {'buffer': 0, 'byteOffset': len(self.bin), 'byteLength': len(data)}
        if target:
            v['target'] = target
        self.bin += data
        self.j['bufferViews'].append(v)
        return len(self.j['bufferViews']) - 1

    def accessor(self, arr, ctype, typ, target, minmax=False):
        a = {'bufferView': self.view(arr.tobytes(), target), 'componentType': ctype, 'count': len(arr), 'type': typ}
        if minmax:
            a['min'], a['max'] = arr.min(0).tolist(), arr.max(0).tolist()
        self.j['accessors'].append(a)
        return len(self.j['accessors']) - 1

    def image(self, w, h, rgba):
        png = io.BytesIO()
        Image.frombytes('RGBA', (w, h), rgba).save(png, 'PNG')
        self.j['images'].append({'bufferView': self.view(png.getvalue()), 'mimeType': 'image/png'})
        self.j['textures'].append({'sampler': 0, 'source': len(self.j['images']) - 1})
        return len(self.j['textures']) - 1

    def node(self, name, matrix=None, mesh=None, extras=None, parent=None):
        n = {'name': name}
        if matrix is not None:
            n['matrix'] = np.asarray(matrix).T.reshape(-1).tolist()  # column-major
        if mesh is not None:
            n['mesh'] = mesh
        if extras:
            n['extras'] = extras
        self.j['nodes'].append(n)
        i = len(self.j['nodes']) - 1
        if parent is None:
            self.j['scenes'][0]['nodes'].append(i)
        else:
            self.j['nodes'][parent].setdefault('children', []).append(i)
        return i

    def write(self, path):
        while len(self.bin) % 4:
            self.bin.append(0)
        self.j['buffers'] = [{'byteLength': len(self.bin)}]
        js = json.dumps(self.j, separators=(',', ':')).encode()
        js += b' ' * (-len(js) % 4)
        with open(path, 'wb') as f:
            f.write(struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(self.bin)))
            f.write(struct.pack('<II', len(js), 0x4E4F534A) + js)
            f.write(struct.pack('<II', len(self.bin), 0x004E4942) + self.bin)


class Exporter:
    def __init__(self, vram, glb):
        self.vram, self.glb = vram, glb
        self.materials, self.meshes, self.problems = {}, {}, []
        self.vram_now, self.meshes_done = vram, set()
        self.after_own = None  # what a skinned model's draw sends after its own textures (the map's packets 3, 5)

    def material(self, tex0):
        key = (tex0 & ((1 << 61) - 1), id(self.vram_now))  # CLD aside; an object's own textures are its own
        if key not in self.materials:
            m = {'name': f'tex0_{key[0]:016x}', 'doubleSided': True,
                 'pbrMetallicRoughness': {'metallicFactor': 0.0, 'roughnessFactor': 1.0}}
            try:
                w, h, rgba = self.vram_now.texture(tex0)
                m['pbrMetallicRoughness']['baseColorTexture'] = {'index': self.glb.image(w, h, rgba)}
            except NotImplementedError as e:
                self.problems.append(f'texture {key[0]:016x}: {e}')
            self.glb.j['materials'].append(m)
            self.materials[key] = len(self.glb.j['materials']) - 1
        return self.materials[key]

    def part_mesh(self, key, part):
        return self.blocks_mesh(key, [(blk, None) for blk in part.blocks])

    def blocks_mesh(self, key, blocks):
        """a mesh of blocks, each with its vertices' positions (None: the block's own)"""
        if key in self.meshes:
            return self.meshes[key]
        prims = []
        for blk, posed in blocks:
            tris = blk.triangles()
            if not tris:
                continue
            v = blk.vertices
            pos = np.array(posed if posed is not None else [x[0] for x in v], np.float32)
            nrm = np.array([x[1] for x in v], np.float32)
            nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-6)
            uv = np.array([x[2] for x in v], np.float32)
            col = np.clip(np.array([x[3] for x in v], np.float32) / 128.0, 0, 1)
            idx = np.array(tris, np.uint32).reshape(-1)
            g = self.glb
            prims.append({'attributes': {
                'POSITION': g.accessor(pos, 5126, 'VEC3', 34962, True),
                'NORMAL': g.accessor(nrm, 5126, 'VEC3', 34962),
                'TEXCOORD_0': g.accessor(uv, 5126, 'VEC2', 34962),
                'COLOR_0': g.accessor(col, 5126, 'VEC4', 34962)},
                'indices': g.accessor(idx, 5125, 'SCALAR', 34963), 'material': self.material(blk.tex0)})
        if not prims:
            self.meshes[key] = None
            return None
        self.glb.j['meshes'].append({'name': key, 'primitives': prims})
        self.meshes[key] = len(self.glb.j['meshes']) - 1
        return self.meshes[key]

    def skinned(self, name, model, motion, matrix, key, extras, parent, texture_source):
        """a skinned model posed at its motion's first keys, as one mesh in the model's space; its own texture data
        (texture_source: the file and offset) replayed over the map's VRAM first"""
        if key not in self.meshes:
            self.vram_now = self.vram.copy()
            self.vram_now.replay_texture_data(*texture_source)
            if self.after_own:
                self.after_own(self.vram_now)
            self.blocks_mesh(key, model.posed_vertices(motion))
            self.vram_now = self.vram
        mesh = self.meshes[key]
        return self.glb.node(name, matrix, mesh, extras=extras, parent=parent)

    def model(self, name, model, matrix, key, extras, parent):
        n = self.glb.node(name, Y_UP @ matrix if parent is None else matrix, extras=extras, parent=parent)
        for p, part in enumerate(model.parts):
            mesh = self.part_mesh(f'{key}_part{p}', part)
            if mesh is not None:
                self.glb.node(f'{name} part {p}', part.matrix, mesh, parent=n)
        return n


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--disc', required=True)
    ap.add_argument('--map', type=int, required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--cache', help='where the memory model library is built (default: OUT/.cache)')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    disc = Disc(a.disc)
    m = Map(disc.member(f'{a.map:03d}.map'), a.map)
    vram = Vram(a.cache or os.path.join(a.out, '.cache'))
    # the map's packets are sent at different moments of a frame (Map_DrawRecords: 0, 1 and 5 before the pieces and
    # the map objects; Map_DrawLateRecords: 2 and 5 before the pieces with flag bit 0; ModelTexture_SendForModel:
    # an enemy's or a skinned object's own textures, then 3 and 5), and they overlap: each kind is read through its
    # own state. VRAM keeps what the last frame left where nothing overwrites it, so the pieces' state is the late
    # packets (and 3, 4) first, then 0, 1 and 5
    packets = m.texture_packets()
    def send(v, *which):
        return sum(v.replay_gif(m.data, *packets[i]) for i in which if packets[i][1])
    transfers = send(vram, 2, 3, 4, 0, 1, 5)
    vram_late = vram.copy()
    transfers += send(vram_late, 2, 5)

    glb = Glb()
    ex = Exporter(vram, glb)
    pieces = glb.node('pieces', Y_UP)
    ex.after_own = lambda v: send(v, 3, 5)
    for pc in m.pieces:
        if pc['model'] < len(m.record_models):
            ex.vram_now = vram_late if pc['flags'] & 1 else vram
            ex.model(f"piece {pc['index']}", m.record_models[pc['model']], pc['matrix'], f"model{pc['model']}{'_late' if pc['flags'] & 1 else ''}",
                     {k: v for k, v in pc.items() if k != 'matrix'}, pieces)
            ex.vram_now = vram
    objects = glb.node('map objects', Y_UP)
    skipped_objects = 0
    obj_prm = disc.member('param/obj.prm')
    for ob in m.objects:
        # the object's definition (param/obj.prm, MapObjectUnk04): its first word's 0x100 says skinned, 0x200 that it
        # has motions; its model_index 0xFFFF: no model (Map_BuildModels)
        word = struct.unpack_from('<I', obj_prm, ob['def_index'] * 0x80)[0]
        has_model = struct.unpack_from('<H', obj_prm, ob['def_index'] * 0x80 + 4)[0] != 0xFFFF
        ob['definition'] = {'kind': word & 0xFF, 'skinned': bool(word & 0x100), 'motions': bool(word & 0x200)}
        mat = trs(np.array(ob['position']), np.array(ob['rotation']), np.array(ob['scale']), 'zyx')
        if not has_model:
            skipped_objects += 1
        elif word & 0x100 and ob['model'] < len(m.skinned_object_models):
            model = m.skinned_object_models[ob['model']]
            motion = m.object_motions[ob['motion']][0] if word & 0x200 and ob['motion'] < len(m.object_motions)                 and m.object_motions[ob['motion']] else None
            ex.skinned(f"object {ob['index']}", model, motion, mat, f"skinned_object_model{ob['model']}_{ob['motion']}",
                       ob, objects, (m.data, model.texture_data))
        elif not word & 0x100 and ob['model'] < len(m.plain_object_models):
            model = m.plain_object_models[ob['model']]
            key = f"object_model{ob['model']}"
            if key not in ex.meshes_done:
                ex.vram_now = vram.copy()
                ex.vram_now.replay_texture_data(m.data, model.texture_data)
            ex.model(f"object {ob['index']}", model, mat, key, ob, objects)
            ex.meshes_done.add(key)
            ex.vram_now = vram
        else:
            skipped_objects += 1
    # the enemies and people: each spawn's type (param/chr.prm rows of 0x450, model_number first) names its
    # chr/cNNNN.chr; placed as ModelMatrix_Build places an entity (scale, then z, x, y, then the position), posed at
    # its first motion's first keys
    spawns = glb.node('spawns', Y_UP)
    chr_prm, characters, missing = disc.member('param/chr.prm'), {}, 0
    for sp in m.spawns:
        number = struct.unpack_from('<H', chr_prm, sp['type_id'] * 0x450)[0]
        sp['chr'] = number
        name = f'chr/c{number:04d}.chr'
        if number == 0xFFFF or name not in disc.members:
            missing += 1
            glb.node(f"spawn {sp['index']} (no model)", trs(np.array(sp['position']), np.zeros(3), np.ones(3), 'yxz'),
                     extras=sp, parent=spawns)
            continue
        if number not in characters:
            characters[number] = Character(disc.member(name))
        ch = characters[number]
        scale = np.array(sp['scale']) if any(sp['scale']) else np.ones(3)
        mat = trs(np.array(sp['position']), np.array(sp['rotation']), scale, 'yxz')
        ex.skinned(f"spawn {sp['index']} (chr {number})", ch.model, ch.motions[0] if ch.motions else None, mat,
                   f'chr{number}', sp, spawns, (ch.data, ch.texture_data))
    # the items lying in the map (MapItem_InitMap, MapItem_DrawAll): an item's definition (param/item_nam.prm, rows
    # of 0x40, model_file_number at 0x30) names its model among the map's item models; its blocks' TEX0 and its
    # texture table are moved to 0x3B40 (palette 0x3EC0) and its vertex colours set to white (0xFF); placed as an
    # entity is
    items = glb.node('items', Y_UP)
    item_nam, items_drawn = disc.member('param/item_nam.prm'), 0
    for it in m.items:
        number = struct.unpack_from('<H', item_nam, it['item'] * 0x40 + 0x30)[0]
        it['model_file_number'] = number
        mat = trs(np.array(it['position']), np.array(it['rotation']),
                  np.array(it['scale']) if any(it['scale']) else np.ones(3), 'yxz')
        model = m.item_models.get(number)
        if model is None:
            glb.node(f"item {it['index']} (no model)", mat, extras=it, parent=items)
            continue
        key = f'item_model{number}'
        if key not in ex.meshes_done:
            for part in model.parts:
                for blk in part.blocks:
                    blk.tex0 = (blk.tex0 & ~0x3FFF & ~(0x3FFF << 37)) | 0x3B40 | (0x3EC0 << 37)
                    blk.vertices = [(p, n, uv, (255, 255, 255, c[3]), *rest) for p, n, uv, c, *rest in blk.vertices]
            ex.vram_now = vram.copy()
            ex.vram_now.replay_texture_data(m.data, model.texture_data, 0x3B40, 0x3EC0)
        ex.model(f"item {it['index']}", model, mat, key, it, items)
        ex.meshes_done.add(key)
        ex.vram_now = vram
        items_drawn += 1
    glb.write(os.path.join(a.out, f'map{a.map:03d}.glb'))
    with open(os.path.join(a.out, f'map{a.map:03d}.json'), 'w') as f:
        json.dump({'map': a.map, 'header': m.header, 'light_blocks': m.light_blocks,
                   'pieces': [{k: v for k, v in p.items() if k != 'matrix'} for p in m.pieces],
                   'objects': m.objects, 'spawns': m.spawns, 'items': m.items}, f, indent=1)
    print(f'map {a.map:03d}: {len(m.pieces)} pieces, {len(m.record_models)} piece models, {len(m.objects)} objects '
          f'({skipped_objects} without a model), {len(m.spawns)} spawns ({len(characters)} characters, {missing} '
          f'without a model), {len(m.items)} items ({items_drawn} drawn); {transfers} texture '
          f'uploads, {len(ex.materials)} textures, {len(glb.j["meshes"])} meshes')
    for p in ex.problems:
        print('  ', p)


if __name__ == '__main__':
    main()
