/* progress_bars.c: PC-only. Two bars at the bottom right of the HUD, framed as the HUD's own (gage.tx2's stone and gold
   edge round a dark inside, as the extended stats' enemy bar, game/stats_bar.c) and filled with the HUD bars' picture:
   - the experience bar (port_xp_bar): "Lv 23" and how much of the experience from this level to the next is gained;
   - the weapon level bar (port_weapon_bar): the weapon in hand's level and how far its uses have brought it toward
     the next (Player_CountWeaponUse: level 2 at 180 uses, level 3 at 480). Not drawn with the empty hand.
   The experience bar is the upper one when both show. Drawn as the HUD is (game/hud_packet.h), while the game shows
   its HUD, laid out against the right edge as the hands mod's cross in a right corner (PORT_WIDESCREEN_HUD_RIGHT), 16
   from the edges as the HUD's frame is, and lifted over the cross when that is at the bottom right.

   KF4_PROGRESS_BARS_TEST=1 logs the bars' fills once a second (to check them by number). */
#include <stdio.h>
#include <stdlib.h>

#include "common.h"
#include "item/item.h"
#include "map/map.h"
#include "player/player.h"
#include "port/hands.h"
#include "port/host.h"
#include "port/platform.h"
#include "hud_packet.h"

extern char game_options[0x10];
extern MapDrawState map_draw_state;
extern PlayerState player_state;
extern LevelRecord weapon_level_records[70];
extern const PlayerLevelStep player_level_steps[];
void Widescreen_Mark(int what);

/* ---- The layout, in HUD pixels ------------------------------------------------------------------------------------ */
#define BAR_W 176.0f
#define TEXT_SIZE 0.6f /* the font's glyphs at 6 x 12 */
#define BAR_H (2.0f * HUD_GAGE_EDGE + HUD_GLYPH_H * TEXT_SIZE) /* the edge round an inside as tall as the words */
#define BAR_GAP 3.0f
#define TEXT_PAD 4.0f  /* the words from the inside's ends */
#define CROSS_GAP 8.0f /* above the hands mod's cross */

/* the hands mod's cross (game/hands_cross.c): its cards' heights and the middle card's drop, at full size */
#define CROSS_CARD_TALL 80.0f
#define CROSS_CARD_SQUARE 70.0f
#define CROSS_DROP 24.0f

/* ---- The colours (the GS's: 0x80 is full) -------------------------------------------------------------------------- */
#define INSIDE_ALPHA 0x68 /* as the enemy bar and the hands mod's cards */
#define XP_FILL 0x80, 0x64, 0x1C     /* gold */
#define WEAPON_FILL 0x60, 0x6C, 0x7C /* steel */
#define TEXT_COLOUR 0x80, 0x78, 0x68

/* Player_CountWeaponUse: the uses at which a weapon's level goes up */
#define WEAPON_USES_LEVEL_2 180
#define WEAPON_USES_LEVEL_3 480

#define TEXT_CHARS 24
#define BAR_QUADWORDS                                                                                               \
    (HUD_QUADWORDS_USE + HUD_QUADWORDS_RECT + HUD_QUADWORDS_GAGE_EDGE + HUD_QUADWORDS_USE + HUD_QUADWORDS_TEXELS +  \
     HUD_QUADWORDS_USE + 2 * HUD_QUADWORDS_TEXT(TEXT_CHARS))

typedef struct {
    float fill;           /* 0 to 1 */
    char left[TEXT_CHARS]; /* at the inside's left: what it is */
    char right[TEXT_CHARS]; /* at its right: how far, or MAX */
} ProgressBar;

static float clamp01(float f) {
    return f < 0.0f ? 0.0f : f > 1.0f ? 1.0f : f;
}

static void put_percent(char *out, size_t size, float fill, int at_max) {
    if (at_max) {
        snprintf(out, size, "MAX");
    } else {
        snprintf(out, size, "%d%%", (int)(fill * 100.0f));
    }
}

/* Player_AddExperience: level L is reached at player_level_steps[L].experience; 99 is the last */
static void experience_bar(ProgressBar *bar) {
    int level = player_state.level;
    int at_max = level < 0 || level + 1 >= 100;

    if (at_max) {
        bar->fill = 1.0f;
    } else {
        int from = player_level_steps[level].experience;
        int to = player_level_steps[level + 1].experience;

        bar->fill = to > from ? clamp01((float)(player_state.experience - from) / (float)(to - from)) : 1.0f;
    }
    snprintf(bar->left, sizeof(bar->left), "Lv %d", level);
    put_percent(bar->right, sizeof(bar->right), bar->fill, at_max);
}

/* Player_CountWeaponUse: level_index 0 to 2 (shown 1 to 3), raised at 180 and 480 uses; 0 with the empty hand */
static int weapon_bar(ProgressBar *bar) {
    int weapon = player_state.weapon;
    const LevelRecord *record;
    int uses, level, at_max;

    if (weapon <= 0 || weapon >= 70) {
        return 0;
    }
    record = &weapon_level_records[weapon];
    uses = *(const u16 *)&record->use_count; /* (read as unsigned, as Player_CountWeaponUse does) */
    level = record->level_index;
    at_max = level >= 2 || uses >= WEAPON_USES_LEVEL_3;
    if (at_max) {
        bar->fill = 1.0f;
    } else if (level == 0) {
        bar->fill = clamp01((float)uses / (float)WEAPON_USES_LEVEL_2);
    } else {
        bar->fill = clamp01((float)(uses - WEAPON_USES_LEVEL_2) / (float)(WEAPON_USES_LEVEL_3 - WEAPON_USES_LEVEL_2));
    }
    snprintf(bar->left, sizeof(bar->left), "Weapon Lv %d", (at_max ? 2 : level) + 1);
    put_percent(bar->right, sizeof(bar->right), bar->fill, at_max);
    return 1;
}

/* one bar with its top left at y, in the packet's units (HUD pixels from the bars' top left) */
static void draw_bar(HudPacket *p, const ProgressBar *bar, float y, int r, int g, int b) {
    HudBox box = {0, y, BAR_W, y + BAR_H};
    HudBox inside = {box.x0 + HUD_GAGE_EDGE, box.y0 + HUD_GAGE_EDGE, box.x1 - HUD_GAGE_EDGE, box.y1 - HUD_GAGE_EDGE};
    float width = inside.x1 - inside.x0;
    u64 text = hud_rgba(TEXT_COLOUR, 0x80);

    HudPacket_UseGage(p);
    HudPacket_Rect(p, inside, hud_rgba(0x08, 0x07, 0x06, INSIDE_ALPHA));
    HudPacket_GageEdge(p, box, hud_rgba(HUD_GAGE_GREY, HUD_GAGE_GREY, HUD_GAGE_GREY, 0x80));
    if (bar->fill > 0.0f) {
        HudPacket_UseBarFill(p);
        HudPacket_Texels(p, 0, 0, HUD_BAR_TEXELS_W * bar->fill, HUD_BAR_TEXELS_H,
                         (HudBox){inside.x0, inside.y0, inside.x0 + width * bar->fill, inside.y1}, hud_rgba(r, g, b, 0x80));
    }
    HudPacket_UseFont(p);
    HudPacket_Text(p, bar->left, inside.x0 + TEXT_PAD, inside.y0, TEXT_SIZE, text);
    HudPacket_Text(p, bar->right, inside.x1 - TEXT_PAD - hud_text_width(bar->right, TEXT_SIZE), inside.y0, TEXT_SIZE,
                   text);
}

/* how far up the hands mod's cross reaches from the bottom, 0 when it is not at the bottom right */
static float cross_height(void) {
    float card;

    if (!port_hands_on() || port_hands.corner != PORT_HANDS_BOTTOM_RIGHT) {
        return 0.0f;
    }
    card = port_hands.cards == PORT_HANDS_CARDS_SQUARE ? CROSS_CARD_SQUARE : CROSS_CARD_TALL;
    return port_hands.scale * (card + (port_hands.layout == PORT_HANDS_LAYOUT_CROSS ? CROSS_DROP : 0.0f));
}

static void log_test(const ProgressBar *xp, int xp_shown, const ProgressBar *wp, int wp_shown) {
    static int read, on;
    static unsigned long long last;

    if (!read) {
        const char *test = getenv("KF4_PROGRESS_BARS_TEST");

        read = 1;
        on = test != NULL && test[0] == '1';
    }
    if (!on || port_vblank_count() < last + 60) {
        return;
    }
    last = port_vblank_count();
    fprintf(stderr, "[progress_bars] xp %s level %d exp %d fill %.3f (%s) | weapon %s %d uses %d level_index %d fill %.3f (%s)\n",
            xp_shown ? "shown" : "off", player_state.level, player_state.experience, xp->fill, xp->right,
            wp_shown ? "shown" : "off", player_state.weapon,
            player_state.weapon < 70 ? *(const u16 *)&weapon_level_records[player_state.weapon].use_count : 0,
            player_state.weapon < 70 ? weapon_level_records[player_state.weapon].level_index : 0, wp->fill, wp->right);
}

/* (GameLoop_DrawFrame, after Hud_Draw and before the hands mod's cross, whose pictures go over gage.tx2) */
void ProgressBars_Draw(void) {
    ProgressBar xp = {0}, wp = {0};
    int xp_shown, wp_shown, count;
    float height, x, y;
    HudPacket p;

    if (game_options[9] == 0 || map_draw_state.hud_shown == 0) {
        return;
    }
    xp_shown = port_xp_bar();
    if (xp_shown) {
        experience_bar(&xp);
    }
    wp_shown = port_weapon_bar() && weapon_bar(&wp);
    log_test(&xp, xp_shown, &wp, wp_shown);
    count = xp_shown + wp_shown;
    if (count == 0 || !HudPacket_Fits(count * BAR_QUADWORDS)) {
        return;
    }
    height = count * BAR_H + (count - 1) * BAR_GAP;
    x = HUD_WIDTH - HUD_MARGIN - BAR_W;
    y = HUD_HEIGHT - HUD_MARGIN - height;
    if (cross_height() > 0.0f) {
        y -= cross_height() + CROSS_GAP;
    }
    Widescreen_Mark(PORT_WIDESCREEN_HUD_RIGHT);
    HudPacket_QueueFont();
    HudPacket_Begin(&p, count * BAR_QUADWORDS, (HudPlace){x, y, 1.0f});
    if (xp_shown) {
        draw_bar(&p, &xp, 0.0f, XP_FILL);
    }
    if (wp_shown) {
        draw_bar(&p, &wp, xp_shown ? BAR_H + BAR_GAP : 0.0f, WEAPON_FILL);
    }
    HudPacket_End(&p);
    Widescreen_Mark(PORT_WIDESCREEN_3D);
}
