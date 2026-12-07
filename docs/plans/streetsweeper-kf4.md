# Authoring King's Field IV maps in StreetSweeper

Design notes and the measurements behind them (talked through with Travis, 2026-12-05). Nothing is built yet.

## The idea

A fork of StreetSweeper (Travis's TrenchBroom-based editor, `D:\Q-Maker\toolsrc\qmakersrc\TrenchBroom-master`)
whose engine is Holyland instead of FaultLine: author in brushes, export as meshes, link everything to FGD definitions,
and play the result in Holyland as a mod. A fork rather than a game profile, because the export path (brushes to KF4
pieces), the lighting and the play loop all differ from FaultLine's.

StreetSweeper already has the brush-to-mesh step: **Meshify** (`D:\Q-Maker\docs\meshify_parity_2026-09-22.md`), which
keeps vertices on the brush planes and texture coordinates texel-exact.

## Decisions so far

- **Existing maps first**, then new areas.
- **Tier 1 is placement**: move, add, remove and retune enemies, items and map objects in the game's own maps.
- **Lighting: a simple baker plus vertex painting.** Nothing from FaultLine (no qmlight): the point is a King's Field
  tool. The compile stage gets new steps of its own (below).

- **StreetSweeper reads and writes the map files itself** (Travis, 2026-12-05), into a Holyland mod's `files/`
  folder. So the fork holds a C++ reader and writer of the whole format (pieces, PS2 model packets, textures,
  collision), and Holyland is the runtime that proves a written map loads. The cost, accepted: a mod made from an
  original map ships the whole map file (disc content), and two such mods of one map don't combine.
- **Opening a map shows real models from the first version** (Travis, 2026-12-05), enemies and items included, not
  stand-in boxes. Enemies and NPCs: `chr/cNNNN.chr` (146 files), the number from the type's `EntityParams.model_number`
  (chr.prm rows of 0x450, `EntityPool_LoadQueued`); rigged, so a second decoder (`Model_SetUpSkinned`) and a pose
  from their motions. Map objects: in the map file, same format as the pieces. Items in the world: not traced yet
  (`map_item_model_kinds`; the menus' `menu/select*/iNNNN.mod` are the inventory's).
- Textures come as six prebuilt GS upload packets per map (`Map_QueueSlotPacket`): the editor simulates GS memory
  (uploads, the PSMCT32/PSMT8/PSMT4 layouts, palettes). Holyland's renderer is the reference to check against.
- A map opens read-only with a warning unless it round-trips (read, write unchanged) byte for byte.
- First a Python prototype that exports a map to glTF, to prove the decoding; its results become the C++ fork's tests.

## The map file (`NNN.map` in KF4.DAT, read by `Map_ParseFile`, game/map/map.c)

One self-contained file per map: header (`MapSlotUnk08`, map/map.h), 32 fog blocks (+0x80), 32 light blocks
(+0x480), scrolling textures, the pieces (+0x17C0, 0x80 bytes each, `MapRecordBounds` in collision/collision.h), flag
blocks (0x40 each), 32 origins (where neighbouring maps join), map object placements (0x80 each, `MapObjectUnk08`),
enemy/NPC spawns (0x60 each, `EntitySpawnInfo`), item placements (0x40 each, `MapItemDef`), the event script, the sound
bank, six texture packets, and the piece models (`PosedModelFile`, back to back from `record_models_offset`).

- Spawns, items and map objects are nearly all named: ready to become FGD entities.
- **Enemies load from a shared pool by type** (`EntityPool_QueueLoad`): any enemy can be placed in any map.
- **Map objects use models stored in the map's own file**: a kind of object the map doesn't have needs its model copied
  in from another map.
- 18 maps have setup code of their own (`MapSetup_RunForMap`, game/map/map_setup.c) that can move or spawn things.
- A piece is placed by `Map_PlaceRecordModels`: scale, then rotate x, y, z, then translate; a part by
  `ModelMatrix_BuildPartLocal` (scale, rotate x, z, y, translate). The record's bounds at +0x60/+0x70 are not the
  model's extent (half the vertices fall outside them).
- 23% of pieces (919 of 3,977) share their model, and so its vertex colours, with another piece; up to 22 copies in
  one map (014).

## How the world is lit (measured 2026-12-05, all 64 maps, offline from the ISO)

The draw (VU1 program 0x000, `lit_colour` in port/gs/pc/shaders): each vertex's colour is

    stored vertex colour x (ambient + 3 directional lights . normal) + up to 4 point lights

- The **light block** (3 directional lights and an ambient) comes from the map's light blocks; nearly every map's
  pieces all use block 0. 2,980 pieces get real directional light, 994 ambient only. Scripts can change it
  (`ScriptCmd_SetMapLight`).
- The **point lights** are dynamic: the map's light objects (map object kind 9, `MapObject_StartLight`), with colour,
  range and flicker.
- The **stored vertex colours** vary a lot (median spread within a piece 121 of 255), are mostly grey (r = g = b on the
  median map), and are not explained by the normal (4%, median).

### What the stored colours are: painted, not baked

| Candidate (R2 of vertex brightness, maps 104 / 000 / 006) | Explains |
|---|---|
| The map's light objects, any radius, with or without facing | 1-24% |
| Up to 20 freely placed point lights | 25-51% |
| Occlusion (rough solid-angle stand-in, not ray traced) | 0-12% |
| One brightness per texture | 6-34% |

On all 64 maps: where two pieces share a vertex, their colours match exactly at 64% of 129,700 seam points (median
difference 0), so they were made across the whole map and then cut; a smooth gradient plus a per-piece light explains
61% (median); what is left is barely shared between neighbours 2-100 units apart (correlation 0.18). That is
hand-painted vertex colour (broad shading plus vertex-to-vertex grit), the usual workflow of the time, with the runtime
light block on top. There was probably no baker to copy.

Not settled: a properly ray-traced occlusion was not tried; 36% of seams don't match (shared models account for some).

## The compile stage (new steps)

1. Group brushes into pieces (one brush group, one piece).
2. Meshify each piece; split faces finely enough to hold vertex lighting.
3. Bake: point lights with falloff, optional occlusion, written as greyscale vertex brightness.
4. Optional "King's Field grit": per-vertex variation tuned to the measured statistics.
5. Vertex painting by hand on top (StreetSweeper's paint tools paint textures today, not vertex colours).
6. Collision from the brush hulls (clip brushes: collision only).
7. Write the pieces with their light block; the editor previews with the game's own formula.

## Progress

**2026-12-05, prototype step 1** (`tools/kf4map/`): map 104 exports to glTF: 18 pieces, 59 of 90 map objects (the other
31 have no model: their definition's model_index is 0xFFFF), 23 textures, 60 meshes, with its spawns, items, objects and light blocks as
JSON. Checked:
- Textures: every map uploads to the same addresses (0x2E40, 0x3540, 0x3C40, 0x3D40 on 102-106), so a frame's
  starting VRAM holds a mix. Replaying a GS capture (map tour at map 104) to the moment the game uploads 104's
  packets, its VRAM equals the export's in all four regions, and the 10 piece textures decode to the same 1,114,112
  pixels (100%). Both sides use the same palette rules (Holyland's renderer's), so this proves data and addresses.
- A map object's model is followed by its own texture data (a DMA tag and VIF DIRECT around GIF packets, uploaded when
  it is drawn): each is read through its own copy of VRAM.
- Rendered from the map tour's view (7000, 710, -3100, heading 0) it shows the game's wall, corner and barrel; the
  game's colour cast is the light block and fog, not applied yet.
- A barrel (object model 4) is a body, a flat shadow disc and 18 fragments at scale 0 until it breaks.

**Step 2, rigged models**: map 104 now exports all 59 objects with a model (8 of them rigged: 7 doors and a switch) and
its 3 spawns as their characters (two skeletons, `chr/c0050.chr`, and an armoured knight, `c0121`), 32 textures:
- Rigged or not is the object definition's flag (`obj.prm` word 0x100; 0x200: it has motions), not the model number.
- A skinned block (what program 0x280 is given): A+D with TEX0 at 0x30, the strip's GIF tag at 0x90, vertices from 0xB0
  as four float qwords (position; normal, w's low 16 bits the ADC; S T Q and w, whose low 16 bits pick the part's
  matrix (0) or its parent's; colour, 0x80 = 1.0). The first qword is a DMA tag: the next block is (QWC + 1) * 16 on.
- The bones come from the motion, not the model: each part's motion record has its first child and next sibling,
  and `Model_MultiplyChildMatrices` multiplies them by the part's matrix in part order. The pose is the first
  motion's first keys (rotation, position, scale vectors), the root's offset and turn left out.
- A spawn's type names its character file through `param/chr.prm` (rows of 0x450, `model_number` first); it is placed
  as `ModelMatrix_Build` places an entity (scale, then z, x, y, then the position).
- A model's texture data is a table of textures, each an image upload and a palette upload: all are replayed
  (the first version replayed one, and three of the knight's four textures came out black).
- Not checked against the game's memory: the characters' and objects' own textures (their uploads happen when they
  are drawn; the map tour's view at 104 shows none of them). They decode coherent, none flat.

**Step 3, items, and every map** (2026-12-06): all 64 maps export with no failures (3,008 textures).
- Items lying in the world (`MapItem_InitMap`): the map's 32 item kinds follow its item records (model file
  numbers, -1 ends them); from `item_models_offset` (header 0x20) a posed model then its texture data per kind. An
  item's `item_nam.prm` row (0x40 bytes, `model_file_number` at 0x30) names its kind. Its blocks' TEX0 and its texture
  table are moved to 0x3B40 (palette 0x3EC0) and its vertex colours set to white; it is placed as an entity is.
- A texture table (game/gfx/texture_table.c): size and entry count, 16-byte entries with each chunk's offset; a chunk
  is a DMA tag and VIF codes, an A+D packet at +0x20 (TEXFLUSH, BITBLTBUF at +0x40, TRXPOS, TRXREG, TRXDIR), the
  IMAGE at +0x80; unless that tag ends the packet, the palette's A+D packet follows the image data the same way.
- The map's packets are sent at different moments (`Map_DrawRecords`: 0, 1, 5 before the pieces and map objects;
  `Map_DrawLateRecords`: 2, 5 before the pieces with flag bit 0; an enemy or skinned object: its own textures, then 3
  and 5), and they overlap (map 002: packet 2 inside packet 1's area). Each kind is read through its own state, with
  what earlier frames left in place (2, 3, 4 first, then 0, 1, 5).
- 82 textures are one flat colour, and they are meant to be: white glows and light shafts (palettes of 0xFFFFFFFF,
  32-bit regions of 0x80FFFFFF, coloured by their vertices), a black inner texture (image and palette of zeros), and
  untextured blocks' 1x1. A sky dome renders white in the export (its vertex colours over a white texture, without
  the game's fog).

**Step 4, the round trip and the first edits Holyland plays** (`kf4write.py`, `edit.py`):
- The layout after the tables: 16 bytes of item roll thresholds, then the sections back to back, always in this
  order: piece models, piece collision, object models, skinned object models, object collision, object motions, item
  models, script, texture packets, sound bank (an empty one has offset 0; header 0x00 is the file's size). All 64 maps
  follow it.
- Only the sound bank holds offsets from the file's start (its words 1 and 3); the script's labels are from the
  script's top, the rest is relative to its own section. The writer moves those two words with the bank.
- All 64 maps (255 MB) come back byte for byte. Moving spawn 1 changes only its position bytes; adding a spawn and
  removing an object shifts every section by exactly the difference, each section's bytes the same.
- Holyland, headless at map 104's start (the map tour's quick save): moving the barrel the view faces (objects 12
  and 24) 300 units changes only the barrel's pixels; skeleton spawn 1 moved in front of the player walks into view
  by frame 400 and kills the idle player (the state log's hp 50 -> 0 at about game frame 200; without the mod hp stays
  50); a new spawn (a copy of spawn 1, the file 0x60 bytes longer) does the same. Spawn id 0 is shared (no id).
- `edit.py` applies a JSON of edits and writes `mods/<mod>/files/NNN.map`; its output plays the same.

**Step 5, the enemies' and objects' textures against the game** (2026-12-06): a GS capture at frame 400 of the
added-skeleton run, replayed to the moment each uploads its own textures: the skeleton's (chr 50) and the barrel's
(object model 4) own uploads (133,120 bytes each) equal the game's VRAM, and their textures decode to the same
131,072 pixels (100%).

**The lighting the preview must do** (`ModelMatrix_BuildDrawMatrices`, program 0x000's `lit_colour`): a piece is drawn
with light block `record[0x37]` (flag 0x10: the map's current one) and fog block `record[0x36]`. The block's first
0x40 bytes (rows divided by the model's scale) are the normal matrix: row r holds the r-th component of the three
lights' directions, so light k's dot is `max(0, row0[k]*n.x + row1[k]*n.y + row2[k]*n.z)`; its last 0x40 bytes are
the three lights' colours and the ambient: `lit = sum(colour_k * dot_k) + ambient`, the vertex's colour times `lit`
(capped at 255), then up to 4 point lights added. A model with flag 0x400 (unlit) has no directions and ambient =
its colour * alpha / 255^2.

The SDK's goal (Travis, 2026-12-06): **KFTB** (King's Field TrenchBroom), a StreetSweeper fork that opens the original
maps, edits them and compiles the changes back into the game as if they were there on day one; authors new maps and
connections (a new cave); and defines new entities for unofficial expansions.

## KFTB (2026-12-06, overnight)

The SDK is **KFTB** (King's Field TrenchBroom): D:\KFTB, private GitHub travisisgood/KFTB. Its README says how to set
up and work; this note keeps the findings.

- The fork: StreetSweeper's editor and the trees its build reaches, from MVQ's committed tree; kftb.exe with settings of
  its own, King's Field IV the default game, no file associations. Its SDK (sdk/kf4) is this prototype grown up.
- The workflow: kftb_import.py makes a workspace from the disc (one editor map per game map, every map object, enemy
  type and item as an FGD class with its model and the game's name, the map's textures as materials, templates);
  kftb_compile.py writes an edited map back over the disc's into Holyland's mods folder (mod `kftb`); "and play"
  starts Holyland at the map with a made-up quick save.
- Proved in Holyland, headless: all 64 maps compile unchanged to the disc's bytes; moved and added enemies (even a type
  the map never had) spawn and fight; an item whose model only another map has shows where placed (its model and
  texture data copied in); a hidden piece leaves the draw lists (11 fewer draws); new geometry from brushes is drawn
  in the map's texture and holds the player (y 650 on a new platform, 710 without).
- New geometry, what it took: a posed model re-encodes byte for byte (header: triangles, vertices; each block 2n + 9
  qwords, NLOOP n, unpack 4n; a DMA end tag after the blocks); faces as triangle strips, ADC only where a strip starts
  inside a block; S/T kept within the 4.12 range by whole repeats; a collision mesh (walls, floors; strip header
  01 00 48 00 0c 00); a piece record copied from the piece it lies in, for its room (byte 0x38: a piece is drawn when
  its room's bit is set in the visibility block of the room the player stands in) and its light and fog. Traps:
  vertices nearer the camera than its near clip are dropped (a test block 110 units away was invisible), and a quick
  load drops the player onto the floor below the saved spot.
- Map changes are data: the map's 32 origins (MapLoadRequest: x, y, z, the map) and a piece's bytes 0x3A (which origin
  standing on it asks for) and 0x39 (the neighbour must be loaded). KFTB has them as keys.

Later the same night:
- Rooms: a room's number is both the flag block chosen while the player stands in it and its bit in every block, so a
  new room is a new block (its bits the rooms it sees) plus its bit in the blocks of the rooms that see it. Proved: a
  new room that sees only room 0 hides the old walls (207,037 pixels) and keeps what it was told it sees.
- Light for new geometry: faces cut to 160-unit cells, each vertex inheriting the nearest original painted colours
  (the new pillar's mean (19, 25, 24) beside walls of (18, 22, 20); plain shading gave (23, 30, 29)); kf4_light
  entities add pools ((24, 29, 25) with an orange one in front).
- Enemy definitions: chr.prm's 269 rows, 95 free (no model, placed by no map); a new kind is a free row copied from a
  type, then fields. A plain copy of the skeleton in row 26 plays exactly as the skeleton; triple hit points too;
  at 160% scale it did not show at the spot tested (between a barrel and a wall): open.
- The editor draws no vertex colours (TrenchBroom's model vertex is position and UV, shared by every loader), so the
  importer tints each block's texture by its mean painted colour.

Next: new maps (Holyland's mods can only replace KF4.DAT members: a disc-layer change, then the game's tables by map
number), definitions for map objects and items, custom textures (free VRAM for them), painting by hand, the
editor's vertex colours and light block, scripts.

2026-12-06, the rest of the night (KFTB 46ccec1 to 3752213):
- New maps: done earlier (port_disc_add_member, 29c71ca8).
- Scripts: kf4script turns a map's event scripts into text and back, all 64 maps byte for byte, commands by their
  names here (script_tables.c; numbered 0-99, 100-199, 200-299) and game variables by block and type
  (g.story_flags.u8[14]). KFTB writes mNNN.kfs and assembles it back when edited: AddPlayerHp(-37) added to map 104's
  start script left hp 13 of 50. QLS compiles to it (kftb_qls, with QLS's own parser): a script with a while,
  continue, repeat and a float compare left hp 18 as computed. A script's SET works left to right in the type of its
  target (Script_EvalSet), so the compiler keeps floats and whole numbers apart.
- Light painting: the Paint editor's .qpt (its baked atlas) laid over new geometry's vertex colours.
- Custom textures: nothing in GS memory is free for good (two frame buffers at 0 and fbp 140, the Z buffer, then the
  maps' textures from 0x2E40), but each map's packets 0 and 1 upload pages its models never read (10 to 30 of 8 KB).
  KFTB puts a PNG (256 colours, PSMT8) there through packet 5, which Map_DrawRecords sends just before each map's
  pieces (and before its late ones). Trap: each packet's first qword is VIF DIRECT n, and n must grow with it. A
  64x64 checker on a new wall drew as 101157 magenta and 103467 green pixels.
- Map object kinds: obj.prm's 164 free rows (unplaced, no model, no name); a barrel given a copied kind renders pixel
  for pixel as before, and with no model it is gone (38755 pixels).
- Items: item_nam.prm and the range tables (item_cmn 0x20, item_wpn 0x90, item_pct 0x40): 89 unnamed rows; names are
  0x0800 + (c - 0x20). Loaded from a mod; their use in the game is not proved.
- Enemies (settled later on 2026-12-06): the "300-400 units below the platform" enemy had been put at z -2600, 100
  units past the platform's edge, and fell. Put on the platform a Skeleton Soldier stands at its floor (y 710); on
  the barrels there it stands on them (525) until it walks off; model_scale_percent works (130 against 200).
  KFTB's compile now warns about walking enemies with no floor under them (kftb_floors.py, KFTB 0747409).
- Editor view (2026-12-06, KFTB ef1a03d): the pieces' painted vertex colours drawn (model vertex P3UV2C4, glTF COLOR_0
  at colour / 255 scaled by 255/128 as the GS's modulate), and KF4 models drawn from both sides: the game's strips
  wind either way (30-45% of triangles face against their normals; the GS never culls), and culling had left holes.
- Editor light and fog (KFTB 134fc71): the light and fog blocks as worldspawn keys (editable, compiled back) and
  each entity's blocks; the model shader lights as vu1_000's lit_colour with the mesh's own normals (VU1 never turns
  them) and fogs as the GS. The draw state's ambient is the file's times 1.3 but in maps 0, 2, 4, 13, 21, 27, 30, 42,
  98, 99 (func_00112BD0; measured exactly on 104 and 105). A GS capture's native draws (light_dir, light_col, fog,
  points per draw; parsed by KF4GS_ND_DRAWS) proved map 104's 21 piece draws use exactly the blocks KFTB assigns.
  Missing: effects' point lights (fires add warm light to nearby pieces).

**New models of their own: Quake's shotgun, shells and dog** (2026-12-06, KFTB 7fe732d, fd1dd64, 879fa31; the
round trip of new items and enemies, sdk/examples/quake_items, the player's Quake read into the workspace only):
- Items lying in the world: an OBJ and an 8-bit PNG become a posed model and texture data at the items' GS places
  (0x3B40, palette 0x3EC0; the writer gives the Bolt's own texture data back byte for byte). Shells (item 148, a
  Bolt copy) and a Shotgun (213, a Crossbow copy) draw in their textures beside map 104's start; the Shells are
  picked up (the bag 0 -> 1). A new record had kept its template's 90 degrees about x (a crossbow's), standing
  the gun on end: a new record now turns only as its keys say.
- In the hands: item_arm/iNNNN.arm is a skinned model on the weapon's skeleton (the arms copy its pose part by
  part), its motions and texture. KFTB keeps copy_of's skeleton and motions and puts the OBJ on its body part,
  placed at the draw_ready_frame pose (motion keys at a frame); points 0 and 1 are the shot's base and tip. The
  held offset (item_wpn 0x87-0x89) moves the arms too, 20 units is a lot that near the eye. The shotgun fires
  Shells (ammo_item_index 0x62; 3 shots, 10 -> 7).
- Enemies: chr/cNNNN.chr keeps copy_of's skeleton, motions and behaviour; the mesh is bound by shape (each vertex
  the bone of copy_of's nearest vertex after both bounding boxes are made one). Quake's dog on the Critter (chr 12)
  walks on four legs; on the Salamander (chr 16) it reared, its motions climb. A Critter's spawn starts dormant in
  the ground until the player is within wake_distance.
- The launcher's installed build (2026-12-03) drops files the disc lacks ("not a file of KF4.DAT; left out"): new
  maps, item_arm and chr files need a build with port_disc_add_member (out/win/kf4.exe of 2026-12-06 has it);
  quick-loading straight into new map 050 crashed for that reason.
- Not done: the menus' models (menu/select2 and menu/equip iNNNN.mod, a LinkFile; a missing one shows i0000), the
  editor's preview of the new models, a dog skeleton of its own.

**Music** (2026-12-06, KFTB dbe79d2): a map's music is its header byte 0x70 (MapSlotUnk08.sound_bank_file_index ->
SoundLoadQueue.bgm_id; ScriptCmd_RequestSoundLoad changes it). snd/bgmNNN.sq/.hd/.bd are Sony's chunked formats
(modmidi.c, modhsyn.c say how they play); kftb_music writes all 22 songs and banks back byte for byte, and a song goes
to MIDI and back unchanged. KF4's songs use one Midi block, no compression table and no NRPN loops: fsiopsnd restarts
a song at its end. Buffers: 0x5000 .sq, 0x1400 .hd, 0x4B000 .bd. New songs (bgm022+) load through port_disc_add_member.
Proved with --audio-dump (pitch by FFT per quarter second): KFTB's own instrument (a WAV, PS-ADPCM by KFTB, 45-51 dB
against the game's own samples re-encoded) plays 441/524/661/882 Hz as written, looping; bgm003's program 4 plays
the same MIDI an octave lower. Traps: a quick load at (0,0,0) of map 104 lands in neighbour 102 (music 11); a
program sounds only on its splits' keys (bgm003's program 0 is drums on 60-62), silence otherwise.

**The DLC night** (2026-12-06/07, KFTB 1e3a0e4 to 74a32c5; Holyland fe43bdbd). Framing (Travis): commissioned to make
the PC port and a DLC for it. KFTB's docs/DLC.md has what goes where and the free numbers; findings:
- Saves keep per-map state (map_script_flags, entry flags and counters, pickups, dropped items, object marks) only
  for maps 0-44 and 90-116 (Game_WriteSaveImage's two copies of each array): a DLC map whose state lasts is 90-94.
- Characters: entity type 15, chr.prm row 100 + g uses entity_group_state[g] and Recollection page g (messages
  3000 + 50g: descriptions 0-2, lines 3-48, name 49). Free: rows 139, 141, 144-149. Game_MarkMessageHeard has no
  bounds check: ShowMessageBox of an id outside 2951-5499 writes outside recollection_flags; the game does it once
  (map 000, message 60: group 42's byte 0x31 and page 42's heard byte 6). IsEntityFacing asks that the character
  faces the player.
- Shops: trade values live in the executable (game/data/data.c trade_values_1-6); Holyland's mods now set them
  from trade.json. Stocks are trade_stock_1-5 (saved); OpenTrade(N) uses values N and stock N + 1; an item whose
  menu state has bit 1 is never listed. Proved: 40 gold Shells, 5000 -> 4960.
- Magic: magic.prm 256 rows x 0x110; the player's 30 spells are rows 1-90, fixed in the save; rows with nothing past
  the name are 114, 117, 118, 163. A shooting weapon's shot is its second_magic_id row (damage the weapon's).
- Effect lights (kinds 91, 92: LinkedPoint radius 100 x scale_z, colour keys) are all made at run time; no map
  object's animation starts one.
- Map_BuildModels' retail bug: the object-model walk advances only past models some object uses, so a map with an
  unused object model misreads (or crashes on) the ones after it. The disc's maps use every model; KFTB takes unused
  ones out. A map object's model is its record's (0x32), not its kind's.
- KF4.DAT's table has room for 46 added files (port_disc_add_member), and the game reads it into a fixed buffer.
- Proposed, not done: a save appendix in the port for more DLC maps' state and DLC shops of their own.
