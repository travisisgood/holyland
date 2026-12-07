/* state_log.c: the game's state in one line, for the PC port's per-frame log (--log; port/platform/
   kernel.c writes it at each vblank). PC-only: what a test reads to see where the game is. */
#include <stdio.h>

#include "common.h"
#include "core/game.h"
#include "map/map.h"
#include "player/player.h"
#include "port/overlay.h"

extern GameStatus game_status;
extern PlayerState player_state;
extern MapSlot map_slots[2];
extern int current_map_slot;
extern u32 frame_counter;
extern s8 main_menu_state;
extern int save_loaded;

void kf4_game_state(char *line, size_t size) {
    const MapSlot *slot = &map_slots[current_map_slot & 1];

    snprintf(line, size,
             "frame=%u menu=%d save=%d status=%08X map=%d:%02X%s pos=%.2f,%.2f,%.2f heading=%.3f hp=%d death=%u",
             (unsigned)frame_counter, main_menu_state, save_loaded, (unsigned)GAME_STATUS_FLAG_WORD(&game_status),
             current_map_slot, slot->tag, slot->loaded ? "" : "(empty)", player_state.position.x,
             player_state.position.y, player_state.position.z, player_state.rotation.y, player_state.hp_now,
             player_state.death_timer);
}

/* The live entities, for the same log when KF4_LOG_ENTITIES is set: each one's chr.prm row, place, hit points,
   AI state and distance to the player ("ents n: row@x,y,z hp s d; ..."). What a test reads to see an enemy act. */
#include "entity/entity.h"
extern Entity *active_entities_head;
extern char *entity_params;

void kf4_entity_state(char *line, size_t size) {
    size_t used = 0;
    int n = 0;
    const Entity *e;

    for (e = active_entities_head; e != NULL && n < 64; e = e->next) {
        n++;
    }
    used += (size_t)snprintf(line, size, "ents %d:", n);
    for (e = active_entities_head, n = 0; e != NULL && n < 64 && used + 64 < size; e = e->next, n++) {
        const f32 *pos = (const f32 *)((const char *)e->model + 0xC0);
        int row = e->params ? (int)(((const char *)e->params - entity_params) / (int)sizeof(EntityParams)) : -1;
        used += (size_t)snprintf(line + used, size - used, " %d@%.0f,%.0f,%.0f hp%u s%d d%.0f;", row, pos[0], pos[1],
                                 pos[2], (unsigned)e->hit_points, (int)e->state, e->distance_to_player);
    }
}

/* The same, as numbers, for the settings overlay's Debug page (port/overlay/overlay.cpp) */
void kf4_game_readout(PortGameReadout *out) {
    const MapSlot *slot = &map_slots[current_map_slot & 1];

    out->frame = (unsigned)frame_counter;
    out->menu = main_menu_state;
    out->status = (unsigned)GAME_STATUS_FLAG_WORD(&game_status);
    out->map_slot = current_map_slot;
    out->map_tag = slot->tag;
    out->map_loaded = slot->loaded != 0;
    out->x = player_state.position.x;
    out->y = player_state.position.y;
    out->z = player_state.position.z;
    out->heading = player_state.rotation.y;
    out->hp = player_state.hp_now;
    out->hp_max = player_state.hp_max;
    out->mp = player_state.mp_now;
    out->mp_max = player_state.mp_max;
    out->level = player_state.level;
    out->gold = player_state.gold;
}
