"""A King's Field IV map file (NNN.map in KF4.DAT) read the way the game reads it (game/map/map.c Map_ParseFile,
Map_BuildModels, Map_PlaceRecordModels; the layouts in map/map.h, model/model.h, collision/collision.h,
entity/entity.h). For the StreetSweeper prototype (docs/plans/streetsweeper-kf4.md): nothing here writes a map yet."""
import math, struct
import numpy as np


def u16(b, o): return struct.unpack_from('<H', b, o)[0]
def s32(b, o): return struct.unpack_from('<i', b, o)[0]
def f3(b, o): return np.array(struct.unpack_from('<3f', b, o), float)


def rot(axis, a):
    c, s = math.cos(a), math.sin(a)
    m = np.eye(4)
    i, j = {'x': (1, 2), 'y': (2, 0), 'z': (0, 1)}[axis]
    m[i, i], m[i, j], m[j, i], m[j, j] = c, -s, s, c
    return m


def trs(pos, angles, scale, order):
    """translate, then the rotations in `order` (the last applied first to the vertex), then scale"""
    m = np.eye(4)
    m[:3, 3] = pos
    for axis in order:
        m = m @ rot(axis, angles['xyz'.index(axis)])
    return m @ np.diag([scale[0], scale[1], scale[2], 1.0])


class Block:
    """one ModelPartData block: a GS setup (its TEX0 names the texture) and a triangle strip's vertices"""
    def __init__(self, b, d):
        self.length = u16(b, d)
        self.tex0 = struct.unpack_from('<Q', b, d + 0x40)[0]
        n = s32(b, d + 0x70) & 0x7FFF
        self.vertices = []
        if 0x90 + n * 0x20 <= (self.length + 1) * 16:
            for v in range(n):
                q = d + 0x90 + v * 0x20
                x, y, z, between, nx, ny, nz, flags, tu, tv = struct.unpack_from('<4h3hHhh', b, q)
                r, g, bl, a = struct.unpack_from('<4h', b, q + 0x18)
                self.vertices.append(((x, y, z), (nx / 4096, ny / 4096, nz / 4096), (tu / 4096, tv / 4096),
                                      (r, g, bl, a), flags))

    def triangles(self):
        """the strip's triangles, each as the GS draws it: a vertex with ADC (0x8000) set does not draw the triangle
        it ends; winding alternates along the strip"""
        out = []
        for i in range(2, len(self.vertices)):
            if self.vertices[i][4] & 0x8000:
                continue
            out.append((i - 2, i - 1, i) if i % 2 == 0 else (i - 1, i - 2, i))
        return out


class Part:
    def __init__(self, b, base, pp):
        self.position = f3(b, pp)
        self.rotation = f3(b, pp + 0x0C)
        self.scale = f3(b, pp + 0x18)
        doff, count = s32(b, pp + 0x24), u16(b, pp + 0x28)
        self.blocks, d = [], base + doff
        for _ in range(count):
            blk = Block(b, d)
            self.blocks.append(blk)
            d += (blk.length + 1) * 16
        # ModelMatrix_BuildPartLocal: scale, then x, z, y, then the offset
        self.matrix = trs(self.position, self.rotation, self.scale, 'yzx')


class PosedModel:
    """a PosedModelFile (Model_SetUpPosed): parts, each with its rest pose and its blocks"""
    def __init__(self, b, base):
        self.size = s32(b, base)
        self.parts = [Part(b, base, base + 0x10 + p * 0x30) for p in range(u16(b, base + 4))]


def model_run(b, offset, count, textured=False):
    """models back to back; a map object's model is followed by its own texture data (Map_BuildModels:
    ModelInstance.texture_data, uploaded when it is drawn), whose offset is kept in model.texture_data"""
    out, cur = [], offset
    for _ in range(count):
        m = PosedModel(b, cur)
        out.append(m)
        cur += m.size
        m.texture_data = None
        if textured:
            m.texture_data = cur
            cur += s32(b, cur)
    return out


class Map:
    def __init__(self, data, number):
        b = self.data = data
        self.number = number
        h = self.header = {
            'record_models_offset': s32(b, 0x04), 'record_collision_offset': s32(b, 0x08),
            'object_model_offset': s32(b, 0x0C), 'skinned_object_model_offset': s32(b, 0x10),
            'packet_table_offset': s32(b, 0x24), 'record_model_count': u16(b, 0x2C),
            'plain_object_model_count': u16(b, 0x30), 'skinned_object_model_count': u16(b, 0x32),
            'record_count': u16(b, 0x3C), 'flag_block_count': u16(b, 0x3E), 'object_count': u16(b, 0x40),
            'spawn_count': u16(b, 0x42), 'item_count': u16(b, 0x44), 'script_offset': s32(b, 0x4C),
            'fog_colour': list(b[0x50:0x53]), 'player_start': list(struct.unpack_from('<4f', b, 0x60)),
        }
        self.record_models = model_run(b, h['record_models_offset'], h['record_model_count'])
        self.plain_object_models = model_run(b, h['object_model_offset'], h['plain_object_model_count'], True)

        self.pieces = []
        for r in range(h['record_count']):
            o = 0x17C0 + r * 0x80
            pos, angles, scale = f3(b, o), f3(b, o + 0x10), f3(b, o + 0x20)
            self.pieces.append({
                'index': r, 'model': u16(b, o + 0x30), 'collision_mesh': u16(b, o + 0x32),
                'position': pos.tolist(), 'rotation': angles.tolist(), 'scale': scale.tolist(),
                'flags': struct.unpack_from('<Q', b, o + 0x38)[0], 'draw_block': b[o + 0x36], 'light_block': b[o + 0x37],
                'prop_id': b[o + 0x4E],
                # Map_PlaceRecordModels: scale, then x, y, z, then the position
                'matrix': trs(pos, angles, scale, 'zyx'),
            })
        self.light_blocks = []
        for i in range(32):
            v = struct.unpack_from('<32f', b, 0x480 + i * 0x80)
            self.light_blocks.append({'directions': [v[k * 4:k * 4 + 3] for k in range(4)],
                                      'colours': [v[16 + k * 4:16 + k * 4 + 3] for k in range(4)]})

        cur = 0x17C0 + h['record_count'] * 0x80 + h['flag_block_count'] * 0x40 + 0x200
        self.objects = []
        for i in range(h['object_count']):
            o = cur + i * 0x80
            self.objects.append({
                'index': i, 'position': f3(b, o).tolist(), 'rotation': f3(b, o + 0x10).tolist(),
                'scale': f3(b, o + 0x20).tolist(), 'def_index': u16(b, o + 0x30), 'model': u16(b, o + 0x32),
                'collision_mesh': u16(b, o + 0x34), 'motion': u16(b, o + 0x36),
                'use_script': u16(b, o + 0x40), 'break_script': u16(b, o + 0x42),
                'kind_params': list(struct.unpack_from('<hBxBxh', b, o + 0x44)),
                'item_use_script': u16(b, o + 0x58),
            })
        cur += h['object_count'] * 0x80
        self.spawns = []
        for i in range(h['spawn_count']):
            o = cur + i * 0x60
            self.spawns.append({
                'index': i, 'position': f3(b, o).tolist(), 'rotation': f3(b, o + 0x10).tolist(),
                'scale': f3(b, o + 0x20).tolist(), 'type_id': u16(b, o + 0x30), 'barrier_level': b[o + 0x35],
                'death_script': u16(b, o + 0x36), 'spawn_mode': b[o + 0x40], 'variant': b[o + 0x41],
                'map_objects': [b[o + 0x42], b[o + 0x43]], 'wander_radius': u16(b, o + 0x4C),
                'talk_script': u16(b, o + 0x4E), 'respawn_distance': u16(b, o + 0x50), 'respawn_chance': b[o + 0x52],
                'wake_distance': u16(b, o + 0x54), 'wander_height_range': u16(b, o + 0x56),
                'item_script': u16(b, o + 0x58), 'despawn_range': u16(b, o + 0x5A),
            })
        cur += h['spawn_count'] * 0x60
        self.items = []
        for i in range(h['item_count']):
            o = cur + i * 0x40
            self.items.append({
                'index': i, 'position': f3(b, o).tolist(), 'rotation': f3(b, o + 0x10).tolist(),
                'scale': f3(b, o + 0x20).tolist(), 'item': u16(b, o + 0x30), 'pickup_script': u16(b, o + 0x34),
                'required_flag': b[o + 0x36], 'chance': b[o + 0x37], 'group': b[o + 0x38], 'slot_id': b[o + 0x3F],
            })

    def texture_packets(self):
        """the six prebuilt GIF packets (Map_ParseFile): (offset of the GIF data, qwords)"""
        out, p = [], self.header['packet_table_offset']
        for _ in range(6):
            qwc = struct.unpack_from('<I', self.data, p)[0]
            out.append((p + 0x10, qwc))
            p += (qwc + 1) * 16
        return out
