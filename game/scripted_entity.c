/* scripted_entity.c: PC-only. A behaviour type whose AI is a map script, and the script commands such a script
   needs, for KFTB's converted Quake monsters (QuakeC -> QLS -> the game's script words).

   Entity type 95 (EntityParams.entity_type, the last row of entity_type_handlers, unused by the disc): its set-up
   installs no think, no move and no reactions, and starts the script its spawn names as its death script
   (EntitySpawnInfo.death_script_id) with the entity's spawn id as the thread's argument. The script then runs the
   entity: it places and turns it, poses its model, and reads its hit points. A hit lowers the hit points as for any
   entity (Attack_HitEntity) and nothing else; at 0 the entity stays where it is, for the script to play its death.

   Commands (script_entity_command_handlers, numbers the disc leaves unused):
     260 EntityWalkMove(id, heading, distance, out moved)   a step along the heading (the game's radians) with the
         entity's map collision, all or nothing as Quake's walkmove: 1 when it is where the step put it (the floor
         followed), else it is put back and 0
     261 EntityCanSeePlayer(id, eye, player_eye, out seen)  1 when no map piece lies between the entity's point
         `eye` above its feet and the player's point `player_eye` above his
     262 GetEntityHp(id, out hp)
     263 SetEntityFrame(id, animation, frame)            poses the model at that frame (a float) of the animation and
         holds it
     264 EntityFlyMove(id, dx, dy, dz, out on_ground)     moves by the vector with the map collision and lets the floor
         stop a fall: 1 when it stands on the floor after
     265 SetScriptFast(on)    this thread's commands that finish at once no longer end its frame (see Script_UpdateAll):
         a script can do a whole think in one frame, as QuakeC does
     266 GetScriptArgument(out value)    what the thread was started with (the entity's spawn id for type 95)
     267 Floor(x, out r)  268 IntToFloat(i, out x)  269 FloatToInt(x, out i) (towards 0): the game's script words
         take a value's bits as they are, so converting needs a command
     270 TraceLine(x1, y1, z1, x2, y2, z2, out fraction)   how far (0-1) along the line the first map piece is, 1: none
     271 PrintFloat(tag, x)   writes "script N: tag x" to the log (--log): for testing scripts */
#include <math.h>

#include "common.h"
#include "entity/entity.h"
#include "player/player.h"
#include "script/script.h"
#include "collision/collision.h"
#include "map/map.h"
#include "port/platform.h"

extern PlayerState player_state;
extern f32 identity_matrix[];
extern void (*entity_type_handlers[][2])(Entity *);
int port_script_current_thread_index(void); /* script/script.c (PC) */
int port_script_current_thread_argument(void);
void port_script_mark_not_event(int script_id);

Entity *Entity_GetBySpawnId(int entity_id);
int Script_StoreResult(ScriptArg *target, int value);
int Script_StoreFloatResult(ScriptArg *target, f32 value);
int Script_Start(int script_id, int argument);
void EntityAi_SetUpdate(Entity *entity, void (*update)(Entity *));
void EntityAi_Animate(void);
int Motion_Start(Entity *entity, int animation, int frame, u32 blend_frames, int force);
s32 Motion_StepModel(void *model, s32 step, s32 backwards);
void EntityCollision_WalkAgainstMap(Entity *entity);
void EntityCollision_WalkAgainstObjects(Entity *entity);
s32 EntityCollision_RayProps(f32 *origin, f32 *direction, void *out_point, f32 length);
void sceVu0RotMatrixY(float *, float *, float);
void sceVu0ApplyMatrix(float *, float *, float *);

#define SCRIPTED_WORK_AREA_SIZE 0xA0
#define SPAWN_FLAGS(spawn_info) ((EntitySpawnFlags *)&(spawn_info)->spawn_flags)
#define SCRIPT_THREADS 24

static unsigned char thread_fast[SCRIPT_THREADS];

/* ---- the type ---------------------------------------------------------------------------------------------- */

/* A hit: Attack_HitEntity has lowered the hit points already; only the hit's bits are cleared, so the update does
   not call this again for the same hit. The script sees the hit points fall. */
static void ScriptedEntity_OnHit(Entity *entity) {
    ENTITY_FLAG_BITS(entity)->bits36 = 0;
}

/* At 0 hit points: nothing; the entity stays, marked dying (so the update stops starting this), for the script. */
static void ScriptedEntity_Death(Entity *entity) {
    entity->busy_flags |= ENTITY_BUSY_DEATH;
}

static void ScriptedEntity_Think(Entity *entity, s32 unused) {
    (void)entity;
    (void)unused;
}

void ScriptedEntity_Init(Entity *entity) {
    EntityAiState *ai_state = &entity->ai_state;
    int i;

    for (i = 0; i < SCRIPTED_WORK_AREA_SIZE; i++) {
        ((u8 *)&entity->ai_state)[i] = 0;
    }
    EntityAi_SetUpdate(entity, entity_type_handlers[entity->params->entity_type][1]);
    ai_state->think = (void (*)(Entity *, s32))ScriptedEntity_Think;
    ai_state->animate = EntityAi_Animate;
    ai_state->on_hit = (void (*)(void))ScriptedEntity_OnHit;
    ai_state->move = NULL;
    ai_state->dormant = NULL;
    ai_state->death = (void (*)(void))ScriptedEntity_Death;
    entity->model_alpha = (entity->params->flags & ENTITY_PARAMS_FLAG_HALF_MODEL_ALPHA) ? 0x40 : 0x80;
    entity->model->alpha = entity->model_alpha;
    entity->handler = NULL;
    Motion_Start(entity, 0, 0, 0, 1);
    MODEL_CHANNEL(ENTITY_MODEL(entity))->frame_step = 0;
    Motion_StepModel(entity->model, 0, 0);
    if (entity->spawn_info->death_script_id != 0) {
        Script_Start(entity->spawn_info->death_script_id, SPAWN_FLAGS(entity->spawn_info)->bytes[4]);
        port_script_mark_not_event(entity->spawn_info->death_script_id);
    }
}

/* ---- fast threads (script/script.c's Script_UpdateAll and Script_Start ask these) ------------------------------ */

void port_script_thread_started(int index) {
    if (index >= 0 && index < SCRIPT_THREADS) {
        thread_fast[index] = 0;
    }
}

int port_script_thread_fast(int index) {
    return index >= 0 && index < SCRIPT_THREADS && thread_fast[index];
}

/* ---- the commands ------------------------------------------------------------------------------------------ */

typedef struct {
    int active;
    ScriptArg id;
    ScriptFloatArg a, b, c;
    ScriptArg result;
} ScriptedFloatsCommand;

/* the unit vector the game's heading points along: (0, 0, -1) turned as EntityAi_Move turns its moves */
static void heading_vector(f32 heading, f32 *out) {
    f32 matrix[16];
    f32 v[4] = {0.0f, 0.0f, -1.0f, 0.0f};

    sceVu0RotMatrixY(matrix, identity_matrix, heading);
    sceVu0ApplyMatrix(out, matrix, v);
}

extern MapSlot map_slots[2];

/* Whether (x, z) lies within the box of a piece of a loaded map that things collide with. A move that would leave
   the entity outside every one has left the world (a gap in a map's walls, or no map there): Quake's world is
   solid, so such a move is refused (the Quake dog that missed a leap fell out of map 104 without it). */
static int over_world(const f32 *p) {
    int map, i;

    for (map = 0; map < 2; map++) {
        MapSlot *slot = &map_slots[map];
        MapRecordBounds *record;

        if (slot->loaded == 0) {
            continue;
        }
        record = (MapRecordBounds *)slot->records;
        for (i = 0; i < slot->header->record_count; i++, record++) {
            if ((record->record_flags & 0x40000000) || record->collision_mesh_index == 0xFFFF) {
                continue;
            }
            if (record->lowest[0] <= p[0] && p[0] <= record->highest[0] && record->lowest[2] <= p[2] &&
                p[2] <= record->highest[2]) {
                return 1;
            }
        }
    }
    return 0;
}

static void collide(Entity *entity) {
    EntityCollision_WalkAgainstMap(entity);
    EntityCollision_WalkAgainstObjects(entity);
}

/* 260 */
void ScriptCmd_EntityWalkMove(ScriptThreadCommand *raw) {
    ScriptedFloatsCommand *command = (ScriptedFloatsCommand *)raw;
    Entity *entity = Entity_GetBySpawnId(command->id.value);
    int moved = 0;

    if (entity != NULL) {
        f32 *pos = entity->model->position;
        f32 old[4], dir[4], want[3], dx, dz;

        old[0] = pos[0], old[1] = pos[1], old[2] = pos[2], old[3] = pos[3];
        heading_vector(command->a.value, dir);
        want[0] = pos[0] + dir[0] * command->b.value;
        want[1] = pos[1];
        want[2] = pos[2] + dir[2] * command->b.value;
        entity->prev_position[0] = old[0], entity->prev_position[1] = old[1], entity->prev_position[2] = old[2];
        pos[0] = want[0];
        pos[2] = want[2];
        collide(entity);
        dx = pos[0] - want[0];
        dz = pos[2] - want[2];
        /* all or nothing: pushed back off the line by more than a hundredth of the step, or stopped at a ledge */
        if (dx * dx + dz * dz > 0.0001f * command->b.value * command->b.value + 0.01f || ENTITY_FLAG_BITS(entity)->bit52 ||
            !over_world(pos)) {
            pos[0] = old[0], pos[1] = old[1], pos[2] = old[2];
        } else {
            moved = 1;
        }
    }
    Script_StoreResult(&raw->args[3], moved); /* its fourth argument */
    raw->active = 0;
}

/* 261 */
void ScriptCmd_EntityCanSeePlayer(ScriptThreadCommand *raw) {
    ScriptedFloatsCommand *command = (ScriptedFloatsCommand *)raw;
    Entity *entity = Entity_GetBySpawnId(command->id.value);
    int seen = 0;

    if (entity != NULL) {
        f32 from[4], to[4], dir[4], point[4], length;

        from[0] = entity->model->position[0];
        from[1] = entity->model->position[1] - command->a.value; /* y grows downwards */
        from[2] = entity->model->position[2];
        from[3] = 1.0f;
        to[0] = player_state.position.x;
        to[1] = player_state.position.y - command->b.value;
        to[2] = player_state.position.z;
        dir[0] = to[0] - from[0], dir[1] = to[1] - from[1], dir[2] = to[2] - from[2], dir[3] = 0.0f;
        length = sqrtf(dir[0] * dir[0] + dir[1] * dir[1] + dir[2] * dir[2]);
        if (length < 1.0f) {
            seen = 1;
        } else {
            dir[0] /= length, dir[1] /= length, dir[2] /= length;
            seen = EntityCollision_RayProps(from, dir, point, length) == 0;
        }
    }
    Script_StoreResult(&raw->args[3], seen); /* its fourth argument */
    raw->active = 0;
}

/* 262 */
void ScriptCmd_GetEntityHp(ScriptThreadCommand *raw) {
    Entity *entity = Entity_GetBySpawnId(raw->args[0].value);

    Script_StoreResult(&raw->args[1], entity != NULL ? entity->hit_points : 0);
    raw->active = 0;
}

/* 263 */
void ScriptCmd_SetEntityFrame(ScriptThreadCommand *raw) {
    Entity *entity = Entity_GetBySpawnId(raw->args[0].value);

    if (entity != NULL) {
        Motion_Start(entity, raw->args[1].value, (int)((ScriptFloatArg *)&raw->args[2])->value, 0, 1);
        MODEL_CHANNEL(ENTITY_MODEL(entity))->frame_step = 0;
        Motion_StepModel(entity->model, 0, 0);
    }
    raw->active = 0;
}

/* 264 */
void ScriptCmd_EntityFlyMove(ScriptThreadCommand *raw) {
    ScriptedFloatsCommand *command = (ScriptedFloatsCommand *)raw;
    Entity *entity = Entity_GetBySpawnId(command->id.value);
    int on_ground = 0;

    if (entity != NULL) {
        f32 *pos = entity->model->position;

        entity->prev_position[0] = pos[0], entity->prev_position[1] = pos[1], entity->prev_position[2] = pos[2];
        pos[0] += command->a.value;
        pos[1] += command->b.value;
        pos[2] += command->c.value;
        collide(entity);
        if (!over_world(pos)) { /* out of the world: held at its edge, it falls back onto the floor it left */
            pos[0] = entity->prev_position[0];
            pos[2] = entity->prev_position[2];
            collide(entity);
        }
        on_ground = command->b.value >= 0.0f && ENTITY_FLAG_BITS(entity)->bit44;
    }
    Script_StoreResult(&command->result, on_ground);
    raw->active = 0;
}

/* 265 */
void ScriptCmd_SetScriptFast(ScriptThreadCommand *raw) {
    int index = port_script_current_thread_index();

    if (index >= 0 && index < SCRIPT_THREADS) {
        thread_fast[index] = raw->args[0].value != 0;
    }
    raw->active = 0;
}

/* 266 */
void ScriptCmd_GetScriptArgument(ScriptThreadCommand *raw) {
    Script_StoreResult(&raw->args[0], port_script_current_thread_argument());
    raw->active = 0;
}

/* 267 */
void ScriptCmd_Floor(ScriptThreadCommand *raw) {
    Script_StoreFloatResult(&raw->args[1], floorf(((ScriptFloatArg *)&raw->args[0])->value));
    raw->active = 0;
}

/* 268 */
void ScriptCmd_IntToFloat(ScriptThreadCommand *raw) {
    Script_StoreFloatResult(&raw->args[1], (f32)raw->args[0].value);
    raw->active = 0;
}

/* 269 */
void ScriptCmd_FloatToInt(ScriptThreadCommand *raw) {
    Script_StoreResult(&raw->args[1], (int)((ScriptFloatArg *)&raw->args[0])->value);
    raw->active = 0;
}

/* 270 */
void ScriptCmd_TraceLine(ScriptThreadCommand *raw) {
    f32 from[4], dir[4], point[4], length, fraction = 1.0f;
    int i;

    for (i = 0; i < 3; i++) {
        from[i] = ((ScriptFloatArg *)&raw->args[i])->value;
        dir[i] = ((ScriptFloatArg *)&raw->args[3 + i])->value - from[i];
    }
    from[3] = 1.0f;
    dir[3] = 0.0f;
    length = sqrtf(dir[0] * dir[0] + dir[1] * dir[1] + dir[2] * dir[2]);
    if (length >= 1.0f) {
        dir[0] /= length, dir[1] /= length, dir[2] /= length;
        if (EntityCollision_RayProps(from, dir, point, length) != 0) {
            f32 dx = point[0] - from[0], dy = point[1] - from[1], dz = point[2] - from[2];

            fraction = sqrtf(dx * dx + dy * dy + dz * dz) / length;
            if (fraction > 1.0f) {
                fraction = 1.0f;
            }
        }
    }
    Script_StoreFloatResult(&raw->args[6], fraction);
    raw->active = 0;
}

/* 271 */
void ScriptCmd_PrintFloat(ScriptThreadCommand *raw) {
    port_event("script: %d %g", raw->args[0].value, (double)((ScriptFloatArg *)&raw->args[1])->value);
    raw->active = 0;
}
