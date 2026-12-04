/* The retro look's palettes (port/include/port/retro.h): the built-in ones (retro_palettes.h, written by
   tools/make_palettes.py), then images in <data>/palettes/, read with stb_image. */
#include <dirent.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "port/retro.h"
#include "port/settings.h"
#include "retro_palettes.h"

#define STB_IMAGE_IMPLEMENTATION
#define STBI_ONLY_PNG
#define STBI_ONLY_BMP
#define STBI_ONLY_TGA
#define STBI_NO_HDR
#define STBI_NO_LINEAR
#define STBI_FAILURE_USERMSG
#include "stb_image.h"

static float to_linear(float v) {
    return v <= 0.04045f ? v / 12.92f : powf((v + 0.055f) / 1.055f, 2.4f);
}

/* Björn Ottosson's OKLab (public domain), from a display value's sRGB */
static void oklab(const float rgb[3], float out[4]) {
    float r = to_linear(rgb[0]), g = to_linear(rgb[1]), b = to_linear(rgb[2]);
    float l = cbrtf(0.4122214708f * r + 0.5363325363f * g + 0.0514459929f * b);
    float m = cbrtf(0.2119034982f * r + 0.6806995451f * g + 0.1073969566f * b);
    float s = cbrtf(0.0883024619f * r + 0.2817188376f * g + 0.6299787005f * b);
    out[0] = 0.2104542553f * l + 0.7936177850f * m - 0.0040720468f * s;
    out[1] = 1.9779984951f * l - 2.4285922050f * m + 0.4505937099f * s;
    out[2] = 0.0259040371f * l + 0.7827717662f * m - 0.8086757660f * s;
    out[3] = 0.0f;
}

static int compare_floats(const void *a, const void *b) {
    float x = *(const float *)a, y = *(const float *)b;
    return (x > y) - (x < y);
}

/* out->spread: the median of each colour's distance to its nearest, in OKLab */
static void measure_spread(PortRetroPalette *out) {
    float nearest[PORT_RETRO_COLOURS];
    int n = out->count;
    for (int i = 0; i < n; i++) {
        float best = 1e9f;
        for (int j = 0; j < n; j++) {
            if (j != i) {
                float dl = out->lab[i][0] - out->lab[j][0], da = out->lab[i][1] - out->lab[j][1],
                      db = out->lab[i][2] - out->lab[j][2];
                float d = sqrtf(dl * dl + da * da + db * db);
                best = d < best ? d : best;
            }
        }
        nearest[i] = best;
    }
    if (n < 2) {
        out->spread = 0.0f;
        return;
    }
    qsort(nearest, (size_t)n, sizeof(float), compare_floats);
    out->spread = nearest[n / 2];
}

static int load_palette(const char *name, PortRetroPalette *out);

int port_retro_palette_load(const char *name, PortRetroPalette *out) {
    int n = load_palette(name, out);
    if (n > 0) {
        measure_spread(out);
    }
    return n;
}

static int load_palette(const char *name, PortRetroPalette *out) {
    static const char *const kinds[] = {".png", ".bmp", ".tga"};
    char path[1024];
    unsigned char *pixels = NULL;
    int w = 0, h = 0;

    memset(out, 0, sizeof(*out));
    if (name == NULL || name[0] == '\0') {
        return 0;
    }
    for (size_t b = 0; b < sizeof(retro_builtin_palettes) / sizeof(retro_builtin_palettes[0]); b++) {
        const RetroBuiltinPalette *p = &retro_builtin_palettes[b];
        if (strcmp(p->name, name) != 0) {
            continue;
        }
        for (int i = 0; i < p->count && i < PORT_RETRO_COLOURS; i++) {
            out->rgb[i][0] = (float)((p->colours[i] >> 16) & 255) / 255.0f;
            out->rgb[i][1] = (float)((p->colours[i] >> 8) & 255) / 255.0f;
            out->rgb[i][2] = (float)(p->colours[i] & 255) / 255.0f;
            out->rgb[i][3] = 1.0f;
            oklab(out->rgb[i], out->lab[i]);
            out->count = i + 1;
        }
        return out->count;
    }
    for (size_t k = 0; k < sizeof(kinds) / sizeof(kinds[0]) && pixels == NULL; k++) {
        int channels;
        snprintf(path, sizeof(path), "%s/palettes/%s%s", port_data_dir(), name, kinds[k]);
        pixels = stbi_load(path, &w, &h, &channels, 4);
    }
    if (pixels == NULL) {
        fprintf(stderr, "[retro] no palette %s in %s/palettes (a .png, .bmp or .tga)\n", name, port_data_dir());
        return 0;
    }
    uint32_t seen[PORT_RETRO_COLOURS];
    int count = 0;
    for (long i = 0; i < (long)w * h && count < PORT_RETRO_COLOURS; i++) {
        const unsigned char *px = pixels + i * 4;
        if (px[3] < 128) {
            continue; /* (transparent: a note on the swatch, not a colour) */
        }
        uint32_t c = (uint32_t)px[0] | (uint32_t)px[1] << 8 | (uint32_t)px[2] << 16;
        int known = 0;
        for (int j = 0; j < count && !known; j++) {
            known = seen[j] == c;
        }
        if (known) {
            continue;
        }
        seen[count] = c;
        out->rgb[count][0] = px[0] / 255.0f;
        out->rgb[count][1] = px[1] / 255.0f;
        out->rgb[count][2] = px[2] / 255.0f;
        out->rgb[count][3] = 1.0f;
        oklab(out->rgb[count], out->lab[count]);
        count++;
    }
    stbi_image_free(pixels);
    out->count = count;
    if (count == 0) {
        fprintf(stderr, "[retro] the palette %s has no opaque colours\n", name);
    }
    return count;
}

const char *port_retro_palette_step(int direction) {
    static char names[1024][64];
    static char message[96];
    int n = port_retro_palette_list(names, 1024);
    if (n == 0) {
        return "No palettes";
    }
    int at = -1;
    for (int i = 0; i < n && at < 0; i++) {
        if (strcmp(names[i], port_settings.retro_palette) == 0) {
            at = i;
        }
    }
    at = at < 0 ? (direction > 0 ? 0 : n - 1) : ((at + direction) % n + n) % n;
    snprintf(port_settings.retro_palette, sizeof(port_settings.retro_palette), "%s", names[at]);
    port_settings_changed();
    snprintf(message, sizeof(message), port_settings.retro ? "Palette: %s" : "Palette: %s (the Retro Look is off)",
             names[at]);
    return message;
}

static int compare_names(const void *a, const void *b) {
    return strcmp((const char *)a, (const char *)b);
}

int port_retro_palette_list(char (*names)[64], int max) {
    char folder[1024];
    int n = 0;
    for (size_t b = 0; b < sizeof(retro_builtin_palettes) / sizeof(retro_builtin_palettes[0]) && n < max; b++) {
        snprintf(names[n++], 64, "%s", retro_builtin_palettes[b].name);
    }
    const int builtin = n;
    snprintf(folder, sizeof(folder), "%s/palettes", port_data_dir());
    DIR *dir = opendir(folder);
    if (dir == NULL) {
        return n;
    }
    struct dirent *entry;
    while ((entry = readdir(dir)) != NULL && n < max) {
        const char *dot = strrchr(entry->d_name, '.');
        size_t length = dot != NULL ? (size_t)(dot - entry->d_name) : 0;
        if (dot == NULL || length == 0 || length >= 64 ||
            (strcmp(dot, ".png") != 0 && strcmp(dot, ".bmp") != 0 && strcmp(dot, ".tga") != 0)) {
            continue;
        }
        memcpy(names[n], entry->d_name, length);
        names[n][length] = '\0';
        int duplicate = 0;
        for (int j = 0; j < n && !duplicate; j++) {
            duplicate = strcmp(names[j], names[n]) == 0;
        }
        n += !duplicate;
    }
    closedir(dir);
    /* (the built-in ones first, in their order; the folder's after them, sorted) */
    qsort(names + builtin, (size_t)(n - builtin), sizeof(names[0]), compare_names);
    return n;
}
