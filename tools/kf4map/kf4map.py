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
    def __init__(self, b, d, stride_extra=1):
        self.length = u16(b, d)
        self.stride = (self.length + stride_extra) * 16  # posed models (length + 1) * 16, skinned length * 16
        self.tex0 = struct.unpack_from('<Q', b, d + 0x40)[0]
        n = s32(b, d + 0x70) & 0x7FFF
        self.vertices = []
        if 0x90 + n * 0x20 <= max(self.stride, (self.length + 1) * 16):
            for v in range(n):
                q = d + 0x90 + v * 0x20
                x, y, z, between, nx, ny, nz, flags, tu, tv, w14, w16 = struct.unpack_from('<4h3hHhhhH', b, q)
                r, g, bl, a = struct.unpack_from('<4h', b, q + 0x18)
                # w16: ST's w; on a skinned model's vertex it picks the matrix (program 0x280: 0 the part's, else
                # its parent's)
                self.vertices.append(((x, y, z), (nx / 4096, ny / 4096, nz / 4096), (tu / 4096, tv / 4096),
                                      (r, g, bl, a), flags, w16))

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


class SkinnedBlock(Block):
    """a skinned model's block (what Model_DrawSkinned hands VU1 program 0x280): an A+D packet with TEX0 at 0x30,
    the strip's GIF tag at 0x90 (NLOOP vertices; a second-pass tag after it), then from 0xB0 each vertex as four
    float qwords (vu1_hle_280.c): position; normal, its w's low 16 bits ORed into XYZF2 (0x8000: ADC); S, T, Q and
    w, whose low 16 bits pick the matrix (0: the part's, else its parent's); colour"""
    def __init__(self, b, d):
        self.length = u16(b, d)
        # the first qword is a DMA tag (QWC = length); the next block starts after its qwords (the length * 16 of
        # Model_SetUpSkinned's walk is dead code: nothing reads where it ends)
        self.stride = (self.length + 1) * 16
        self.tex0 = struct.unpack_from('<Q', b, d + 0x30)[0]
        n = s32(b, d + 0x90) & 0x7FFF
        self.vertices = []
        if 0xB0 + n * 0x40 > self.stride:
            raise ValueError(f'skinned block at {d:#x}: {n} vertices do not fit in {self.stride:#x} bytes')
        for v in range(n):
            q = d + 0xB0 + v * 0x40
            x, y, z, _ = struct.unpack_from('<4f', b, q)
            nx, ny, nz = struct.unpack_from('<3f', b, q + 0x10)
            flags = struct.unpack_from('<I', b, q + 0x1C)[0] & 0xFFFF
            st, tt = struct.unpack_from('<2f', b, q + 0x20)
            sel = struct.unpack_from('<I', b, q + 0x2C)[0] & 0xFFFF
            r, g, bl, a = struct.unpack_from('<4f', b, q + 0x30)
            self.vertices.append(((x, y, z), (nx, ny, nz), (st, tt), (r, g, bl, a), flags, sel))


class SkinnedModel:
    """a ModelFile (Model_SetUpSkinned): parts with a parent each and no pose of their own (a motion poses them);
    a vertex moves with its part or with the part's parent (two-matrix rigid skinning, program 0x280)"""
    def __init__(self, b, base):
        self.size = s32(b, base)
        self.parts = []
        for p in range(u16(b, base + 4)):
            pp = base + 0x210 + p * 0x10
            doff, count, slot, parent = s32(b, pp), u16(b, pp + 4), b[pp + 6], struct.unpack_from('<b', b, pp + 7)[0]
            blocks, d = [], base + doff
            for _ in range(count):
                blk = SkinnedBlock(b, d)
                blocks.append(blk)
                d += blk.stride
            self.parts.append({'parent': parent if 0 <= parent < 0x7F else -1, 'slot': slot, 'blocks': blocks})

    def pose(self, motion):
        """each part's matrix in the model's space at the motion's first keys (Motion_MixFirstKeys, then
        ModelMatrix_BuildPartLocal with the root's offset and turn left out, as Entity_UpdatePartMatrices does,
        then each child times its parent)"""
        # the bones: Model_MultiplyChildMatrices, part by part, multiplies a part's child and the child's siblings by
        # the part's matrix (the motion's child and sibling links); the model file's parent is only the skinning's
        bone_parent = [-1] * len(self.parts)
        if motion is not None:
            for p, (child, _) in enumerate(motion.links):
                c, seen = child, 0
                while c and c < len(self.parts) and seen < 64:
                    bone_parent[c] = p
                    c = motion.links[c][1] if c < len(motion.links) else 0
                    seen += 1
        world = [None] * len(self.parts)
        for i, part in enumerate(self.parts):
            pos, ang, scl = np.zeros(3), np.zeros(3), np.ones(3)
            if motion is not None and i < len(motion.first_keys) and motion.first_keys[i] is not None:
                pos, ang, scl = motion.first_keys[i]
            if i == 0:
                pos, ang = np.zeros(3), np.zeros(3)
            world[i] = trs(pos, ang, scl, 'yzx')
        for i in range(len(self.parts)):  # in part order, as the game does: a parent's matrix is final first
            for c in range(len(self.parts)):
                if bone_parent[c] == i:
                    world[c] = world[i] @ world[c]
        return world

    def posed_vertices(self, motion):
        """(block, [vertex positions in model space]) for every block, at the motion's first keys"""
        world = self.pose(motion)
        out = []
        for i, part in enumerate(self.parts):
            own, parent = world[i], world[part['parent']] if part['parent'] >= 0 else world[i]
            for blk in part['blocks']:
                pts = [((parent if v[5] else own) @ np.array([*v[0], 1.0]))[:3] for v in blk.vertices]
                out.append((blk, pts))
        return out


class Motion:
    """one MotionData: per part its keys (MotionKey, 0x12 bytes) into the motion's vectors"""
    def __init__(self, b, base):
        self.size = s32(b, base)
        vectors = base + s32(b, base + 4)
        self.frame_count, part_count = u16(b, base + 0x0C), b[base + 0x0E]
        self.first_keys, self.links = [], []
        for p in range(part_count):
            pl = base + 0x10 + p * 0x10
            count, keys = b[pl], struct.unpack_from('<I', b, pl + 8)[0]
            self.links.append((b[pl + 3], b[pl + 4]))  # the part's first child and its next sibling, 0: none
            if count == 0 or keys == 0:
                self.first_keys.append(None)
                continue
            k = base + keys
            vec = lambda i: np.array(struct.unpack_from('<3f', b, vectors + i * 12), float)
            self.first_keys.append((vec(u16(b, k + 4)), vec(u16(b, k + 0x0A)), vec(u16(b, k + 0x10))))


def motion_file(b, base):
    """a MotionFile (ModelMotion_LoadFile): its motions, and where the file ends"""
    count = struct.unpack_from('<I', b, base + 4)[0]
    cur, motions = base + 0x10 + count * 0x10, []
    for _ in range(count):
        m = Motion(b, cur)
        motions.append(m)
        cur += m.size
    return motions, cur


class Character:
    """a chr/cNNNN.chr type file (EntityPoolData): the skinned model, its motions and its own texture data"""
    def __init__(self, b):
        self.data = b
        self.model = SkinnedModel(b, s32(b, 4))
        self.motions, _ = motion_file(b, s32(b, 8))
        self.texture_data = s32(b, 0x0C)


class Map:
    def __init__(self, data, number):
        b = self.data = data
        self.number = number
        h = self.header = {
            'record_models_offset': s32(b, 0x04), 'record_collision_offset': s32(b, 0x08),
            'object_model_offset': s32(b, 0x0C), 'skinned_object_model_offset': s32(b, 0x10), 'object_motion_offset': s32(b, 0x18),
            'packet_table_offset': s32(b, 0x24), 'record_model_count': u16(b, 0x2C),
            'plain_object_model_count': u16(b, 0x30), 'skinned_object_model_count': u16(b, 0x32),
            'object_motion_count': u16(b, 0x36),
            'record_count': u16(b, 0x3C), 'flag_block_count': u16(b, 0x3E), 'object_count': u16(b, 0x40),
            'spawn_count': u16(b, 0x42), 'item_count': u16(b, 0x44), 'script_offset': s32(b, 0x4C),
            'fog_colour': list(b[0x50:0x53]), 'player_start': list(struct.unpack_from('<4f', b, 0x60)),
        }
        self.record_models = model_run(b, h['record_models_offset'], h['record_model_count'])
        self.plain_object_models = model_run(b, h['object_model_offset'], h['plain_object_model_count'], True)
        self.skinned_object_models, cur = [], h['skinned_object_model_offset']
        for _ in range(h['skinned_object_model_count']):
            mdl = SkinnedModel(b, cur)
            cur += mdl.size
            mdl.texture_data = cur
            cur += s32(b, cur)
            self.skinned_object_models.append(mdl)
        self.object_motions, cur = [], h['object_motion_offset']
        for _ in range(h['object_motion_count']):
            motions, cur = motion_file(b, cur)
            self.object_motions.append(motions)

        self.pieces = []
        for r in range(h['record_count']):
            o = 0x17C0 + r * 0x80
            pos, angles, scale = f3(b, o), f3(b, o + 0x10), f3(b, o + 0x20)
            self.pieces.append({
                'index': r, 'model': u16(b, o + 0x30), 'collision_mesh': u16(b, o + 0x32),
                'position': pos.tolist(), 'rotation': angles.tolist(), 'scale': scale.tolist(),
                # 0x38: the piece's room (the bit of the visibility blocks it is drawn by); 0x3C: its draw flags (1 late,
                # 2 mirror, 0x200 water, 0x100 wobble, 0x40000000 hidden, the top bit sky: the draw-list pass)
                'room': b[o + 0x38], 'flags': struct.unpack_from('<I', b, o + 0x3C)[0],
                'draw_block': b[o + 0x36], 'light_block': b[o + 0x37],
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
        items_at = cur
        self.items = []
        for i in range(h['item_count']):
            o = cur + i * 0x40
            self.items.append({
                'index': i, 'position': f3(b, o).tolist(), 'rotation': f3(b, o + 0x10).tolist(),
                'scale': f3(b, o + 0x20).tolist(), 'item': u16(b, o + 0x30), 'pickup_script': u16(b, o + 0x34),
                'required_flag': b[o + 0x36], 'chance': b[o + 0x37], 'group': b[o + 0x38], 'slot_id': b[o + 0x3F],
            })
        # the items' models (MapItem_InitMap): the 32 kinds after the item records (model file numbers, -1 ends
        # them), and from item_models_offset a posed model then its texture data for each kind
        kinds_at = items_at + h['item_count'] * 0x40
        self.item_models, cur = {}, s32(b, 0x20)
        for i in range(32):
            kind = struct.unpack_from('<h', b, kinds_at + i * 2)[0]
            if kind < 0:
                break
            mdl = PosedModel(b, cur)
            cur += mdl.size
            mdl.texture_data = cur
            cur += s32(b, cur)
            self.item_models[kind] = mdl

    def texture_packets(self):
        """the six prebuilt GIF packets (Map_ParseFile): (offset of the GIF data, qwords)"""
        out, p = [], self.header['packet_table_offset']
        for _ in range(6):
            qwc = struct.unpack_from('<I', self.data, p)[0]
            out.append((p + 0x10, qwc))
            p += (qwc + 1) * 16
        return out
