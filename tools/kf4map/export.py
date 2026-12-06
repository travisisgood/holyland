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
from kf4map import Map, trs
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
        if key in self.meshes:
            return self.meshes[key]
        prims = []
        for blk in part.blocks:
            tris = blk.triangles()
            if not tris:
                continue
            v = blk.vertices
            pos = np.array([p for p, n, uv, c, f in v], np.float32)
            nrm = np.array([n for p, n, uv, c, f in v], np.float32)
            nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-6)
            uv = np.array([t for p, n, t, c, f in v], np.float32)
            col = np.clip(np.array([c for p, n, uv, c, f in v], np.float32) / 128.0, 0, 1)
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
    transfers = sum(vram.replay_gif(m.data, off, qwc) for off, qwc in m.texture_packets() if qwc)

    glb = Glb()
    ex = Exporter(vram, glb)
    pieces = glb.node('pieces', Y_UP)
    for pc in m.pieces:
        if pc['model'] < len(m.record_models):
            ex.model(f"piece {pc['index']}", m.record_models[pc['model']], pc['matrix'], f"model{pc['model']}",
                     {k: v for k, v in pc.items() if k != 'matrix'}, pieces)
    objects = glb.node('map objects', Y_UP)
    skipped_objects = 0
    for ob in m.objects:
        if ob['model'] < len(m.plain_object_models):
            mat = trs(np.array(ob['position']), np.array(ob['rotation']), np.array(ob['scale']), 'zyx')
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
    glb.write(os.path.join(a.out, f'map{a.map:03d}.glb'))
    with open(os.path.join(a.out, f'map{a.map:03d}.json'), 'w') as f:
        json.dump({'map': a.map, 'header': m.header, 'light_blocks': m.light_blocks,
                   'pieces': [{k: v for k, v in p.items() if k != 'matrix'} for p in m.pieces],
                   'objects': m.objects, 'spawns': m.spawns, 'items': m.items}, f, indent=1)
    print(f'map {a.map:03d}: {len(m.pieces)} pieces, {len(m.record_models)} piece models, {len(m.objects)} objects '
          f'({skipped_objects} not drawn yet), {len(m.spawns)} spawns, {len(m.items)} items; {transfers} texture '
          f'uploads, {len(ex.materials)} textures, {len(glb.j["meshes"])} meshes')
    for p in ex.problems:
        print('  ', p)


if __name__ == '__main__':
    main()
