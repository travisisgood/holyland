/* The retro look: the picture in blocks of the game's pixels, each snapped to a palette's colour (the nearest in OKLab)
   and dithered between the two nearest, or with no palette to even levels a channel. Drawn by the Vulkan presenter
   before any screen shader (port/platform/present_vk_screen.cpp, shaders/screen_retro.frag); the palettes are images
   in <data>/palettes/ (port/platform/retro.c), the way Faultline's r_palette reads them. */
#ifndef PORT_RETRO_H
#define PORT_RETRO_H

#ifdef __cplusplus
extern "C" {
#endif

#define PORT_RETRO_PATTERNS 18 /* screen_retro.frag's dither_pattern01 */
#define PORT_RETRO_COLOURS 256
#define PORT_RETRO_PIXEL_MOST 9 /* Pixel Size: 1 the window's own pixels, 2 the PS2's, 3 to 9 two to eight of them */

/* The dither patterns' names for the player menu, by number */
static inline const char *port_retro_pattern_label(int pattern) {
    static const char *const labels[PORT_RETRO_PATTERNS] = {
        "Bayer 16x16",  "White Noise",   "Bayer 4x4",           "Diamonds",      "Rings",   "Diagonal Lines",
        "Woven",        "Bayer 2x2",     "Bayer 8x8",           "Clustered Dots", "Bayer 8x8 Turned",
        "Interleaved Gradient",          "Dispersed 8x8",       "Squares",       "Circles", "Stars",
        "Crosses",      "Sweep",
    };
    return pattern >= 0 && pattern < PORT_RETRO_PATTERNS ? labels[pattern] : "";
}

/* A palette: its colours as display values 0..1 and in OKLab (from linear light), the shader's uniform buffer */
typedef struct {
    float rgb[PORT_RETRO_COLOURS][4];
    float lab[PORT_RETRO_COLOURS][4];
    int count;    /* 1 to 256 */
    float spread; /* the median of each colour's OKLab distance to its nearest: a step of the dither */
} PortRetroPalette;

/* <data>/palettes/<name>.png's opaque colours, first come first kept, up to 256 (transparent pixels are notes, not
   colours). 0 when it cannot be read or has none. */
int port_retro_palette_load(const char *name, PortRetroPalette *out);

/* The palettes in <data>/palettes/, their names without .png, sorted: up to max of them into names; the count found */
int port_retro_palette_list(char (*names)[64], int max);

/* (the [ and ] keys) The retro look's palette the one before (-1) or after (1) it in port_retro_palette_list's order,
   round, saved with the settings; the notice to show ("Palette: Holyland 32") */
const char *port_retro_palette_step(int direction);

#ifdef __cplusplus
}
#endif

#endif
