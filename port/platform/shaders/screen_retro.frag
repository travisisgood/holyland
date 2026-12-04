#version 450
// The retro look's second stage (port/include/port/retro.h): each of the first stage's pixels (screen_pixelate.frag:
// `picture` here, at this pass's own size) snapped to a palette's nearest colour in OKLab, dithered (or with no
// palette to even levels a channel). A decision a whole pixel: the dither's cells are Dither Size pixels a side, on
// the screen, or in Surface-Stable mode on the surfaces (their keys, sized to the same on each of the texture's axes),
// the sky and the held arm on the screen. Faultline's palette and patterns (travisisgood/MVQ), written again here.
layout(set = 0, binding = 0) uniform sampler2D picture;
layout(set = 0, binding = 1) uniform Palette {
    vec4 rgb[256]; // display values
    vec4 lab[256]; // OKLab, from linear light
} palette;
// The surface keys (pcr_prim.h's o_key: a cell about a picture pixel a side, pinned to the texture, its x and y mod 256;
// b 0 where none: no texture, the sky, the held arm): the dither pinned to the surfaces where retro.keyed
layout(set = 0, binding = 2) uniform sampler2D surface_key;
layout(push_constant) uniform RetroConstants {
    vec2 block;    // (the first stage's) the picture's texels a pixel, across and down
    float count;   // the palette's colours; 0: none
    float dither;  // how much of each gap is dithered, 0..1
    float gap;     // OKLab gaps under this stay hard (the dither widens to full by twice it)
    float pattern; // dither_pattern01's
    float cell;    // a dither cell's size in pixels
    float levels;  // with no palette: levels a channel, 2.., or 0 for all
    float keyed;   // 1: Surface-Stable, surface_key the picture's (2: the keys shown, KF4_RETRO_KEYS)
    float spread;  // the palette's usual gap between a colour and its nearest (OKLab): a step of the dither
    float screen_block; // (Surface-Stable: the stages at the picture's pixels) the sky's and arm's pixels' size, down
    float screen_block_w; // ... and across (square in the window)
} retro;

layout(location = 0) out vec4 out_color;

vec3 to_linear(vec3 v) {
    return mix(v / 12.92, pow((v + 0.055) / 1.055, vec3(2.4)), greaterThan(v, vec3(0.04045)));
}
vec3 to_display(vec3 c) {
    c = clamp(c, 0.0, 1.0);
    return mix(c * 12.92, 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, greaterThan(c, vec3(0.0031308)));
}

// Björn Ottosson's OKLab (public domain)
vec3 oklab(vec3 c) {
    float l = pow(max(0.4122214708 * c.r + 0.5363325363 * c.g + 0.0514459929 * c.b, 0.0), 1.0 / 3.0);
    float m = pow(max(0.2119034982 * c.r + 0.6806995451 * c.g + 0.1073969566 * c.b, 0.0), 1.0 / 3.0);
    float s = pow(max(0.0883024619 * c.r + 0.2817188376 * c.g + 0.6299787005 * c.b, 0.0), 1.0 / 3.0);
    return vec3(0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
                1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
                0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s);
}

// ---- the dither patterns: each a threshold 0..1 for an integer cell, stable on the screen ----

// An ordered (Bayer) matrix of 2^bits cells a side: the bits of x^y and y interleaved, the lowest first and x^y's
// above y's in each pair ([[0, 2], [3, 1]] at 2 x 2). (The other way round put every odd row's thresholds above every
// even row's: a mid tone dithered into horizontal lines.)
float bayer01(ivec2 c, int bits) {
    int rank = 0;
    for (int i = 0; i < bits; i++) {
        rank = (rank << 2) | ((((c.x ^ c.y) >> i) & 1) << 1) | ((c.y >> i) & 1);
    }
    return (float(rank) + 0.5) / float(1 << (2 * bits));
}

// An integer hash (Chris Wellons' lowbias32, public domain) of the cell: white noise
float noise01(ivec2 c) {
    uint x = uint(c.x) * 0x9E3779B9u ^ uint(c.y) * 0x85EBCA6Bu;
    x ^= x >> 16;
    x *= 0x7FEB352Du;
    x ^= x >> 15;
    x *= 0x846CA68Bu;
    x ^= x >> 16;
    return (float(x >> 8) + 0.5) / 16777216.0;
}

const int CLUSTER4[16] = int[16](12, 5, 6, 13, 4, 0, 1, 7, 11, 3, 2, 8, 15, 10, 9, 14);
const int DISPERSED8[64] = int[64](
    0, 41, 9, 33, 3, 42, 8, 34, 38, 56, 46, 50, 25, 57, 47, 51,
    13, 43, 4, 35, 12, 44, 7, 36, 40, 54, 32, 62, 23, 55, 31, 60,
    2, 45, 15, 37, 1, 18, 14, 26, 22, 58, 30, 52, 21, 59, 29, 53,
    11, 17, 6, 39, 10, 16, 5, 24, 20, 48, 28, 61, 19, 49, 27, 63);

// A shape grown from the centre of a 16-cell tile: the threshold is the share of the tile it covers at that size, so
// the tone stays even as it grows
float shape01(ivec2 c, int pattern) {
    vec2 q = abs(vec2(c & 15) - vec2(7.5)) / 7.5;
    if (pattern == 3) { // diamonds
        float r = q.x + q.y;
        return r <= 1.0 ? 0.5 * r * r : 1.0 - 0.5 * (2.0 - r) * (2.0 - r);
    }
    if (pattern == 13) { // squares
        float r = max(q.x, q.y);
        return r * r;
    }
    if (pattern == 14) { // circles
        float r = length(q);
        if (r <= 1.0) {
            return 0.78539816 * r * r;
        }
        return clamp(sqrt(r * r - 1.0) + r * r * (0.78539816 - acos(1.0 / r)), 0.0, 1.0);
    }
    if (pattern == 15) { // stars (astroids)
        float s = sqrt(q.x) + sqrt(q.y);
        if (s <= 1.0) {
            return s * s * s * s / 6.0;
        }
        float x0 = (s - 1.0) * (s - 1.0);
        float f1 = s * s - 1.33333333 * s + 0.5;
        float f0 = s * s * x0 - 1.33333333 * s * x0 * sqrt(x0) + 0.5 * x0 * x0;
        return clamp(x0 + f1 - f0, 0.0, 1.0);
    }
    if (pattern == 16) { // crosses
        float r = min(q.x, q.y);
        return r * (2.0 - r);
    }
    vec2 p = vec2(c & 15) - vec2(7.5); // sweep
    return (atan(p.y, p.x) + 3.14159265) / 6.28318531;
}

float dither_pattern01(ivec2 c, int pattern) {
    switch (pattern) {
    case 1: return noise01(c);
    case 2: return bayer01(c, 2);
    case 4: return fract(length(vec2(c & 15) - vec2(7.5)) * 0.625 + 0.125); // rings
    case 5: return (float((c.x + c.y * 3) & 15) + 0.5) / 16.0;             // diagonal lines
    case 6: { // woven: the diagonals turned in each 4-cell square of a checkerboard
        int lane = ((c.x >> 2) ^ (c.y >> 2)) & 1;
        int rank = lane != 0 ? ((c.x + c.y * 3) & 15) : ((c.x * 3 + c.y) & 15);
        return (float(rank) + 0.5) / 16.0;
    }
    case 7: return bayer01(c, 1);
    case 8: return bayer01(c, 3);
    case 9: return (float(CLUSTER4[((c.y & 3) << 2) | (c.x & 3)]) + 0.5) / 16.0;
    case 10: return bayer01(ivec2(c.x + c.y, c.y - c.x), 3);
    case 11: return fract(52.9829189 * fract(dot(vec2(c), vec2(0.06711056, 0.00583715)))); // (Jorge Jimenez's)
    case 12: return (float(DISPERSED8[((c.y & 7) << 3) | (c.x & 7)]) + 0.5) / 64.0;
    case 3:
    case 13:
    case 14:
    case 15:
    case 16:
    case 17: return shape01(c, pattern);
    default: return bayer01(c, 4);
    }
}

// The dither's threshold for pixel b (of this pass's): in Surface-Stable mode the surface's cell at the pixel's centre
// where there is one (pcr_prim.h's key: cells pinned to the texture, about a picture pixel a side on each of its axes,
// grouped here a power of two to a cell so a cell is one to two dither cells a side), else the screen's cell
float threshold_at(ivec2 b) {
    int cell = max(int(retro.cell), 1);
    if (retro.keyed > 0.5) {
        // (Surface-Stable: this pass at the picture's own pixels. A model's surface: its cell, the pixel the renderer
        // drew there (pcr_prim.h's surface pixels), Dither Size of them to a step of the pattern; elsewhere the
        // screen's pixels of retro.screen_block)
        vec2 key_size = vec2(textureSize(surface_key, 0)), size = vec2(textureSize(picture, 0));
        ivec2 at_key = clamp(ivec2((vec2(b) + 0.5) * key_size / size), ivec2(0), ivec2(key_size) - 1);
        vec4 k = texelFetch(surface_key, at_key, 0);
        if (k.b > 0.5) {
            return dither_pattern01(ivec2(round(k.rg * 255.0)) / cell, int(retro.pattern));
        }
        return dither_pattern01(ivec2(floor(vec2(b) / max(vec2(retro.screen_block_w, retro.screen_block), vec2(1.0)))) / cell,
                                int(retro.pattern));
    }
    return dither_pattern01(b / cell, int(retro.pattern));
}

// The palette's colour nearest lab (OKLab)
int nearest(vec3 lab, int count) {
    int near = 0;
    float d_near = 1e9;
    for (int i = 0; i < count; i++) {
        vec3 v = palette.lab[i].xyz - lab;
        float d = dot(v, v);
        if (d < d_near) {
            near = i;
            d_near = d;
        }
    }
    return near;
}

void main() {
    ivec2 b = ivec2(gl_FragCoord.xy);
    if (retro.keyed > 1.5 && retro.keyed < 2.5) { // (developers', KF4_RETRO_KEYS=1: the surface keys shown as they are)
        vec2 key_size = vec2(textureSize(surface_key, 0)), size = vec2(textureSize(picture, 0));
        out_color = vec4(texelFetch(surface_key, clamp(ivec2((vec2(b) + 0.5) * key_size / size), ivec2(0),
                                                       ivec2(key_size) - 1), 0).rgb, 1.0);
        return;
    }
    if (retro.keyed > 2.5) { // (developers', KF4_RETRO_KEYS=2: the dither's thresholds, the cells as they lie)
        out_color = vec4(vec3(threshold_at(b)), 1.0);
        return;
    }
    vec3 linear = to_linear(texelFetch(picture, b, 0).rgb);
    float threshold = threshold_at(b);
    int count = int(retro.count);
    if (count > 0) {
        // Ordered dither on the palette: the picture's lightness moved up or down by the pattern's threshold, about a
        // step of the palette's (its colours' usual gap to their nearest, retro.spread) at full Dither, then the
        // nearest colour to that. Each band between two neighbouring colours dithered, never a far colour. Where
        // Keep Small Steps Hard is on, a step to a colour nearer the undithered one than retro.gap stays hard.
        vec3 lab = oklab(linear);
        int near = nearest(lab, count);
        int chosen = near;
        if (retro.dither > 0.0) {
            vec3 moved = lab + vec3((threshold - 0.5) * retro.spread * retro.dither, 0.0, 0.0);
            chosen = nearest(moved, count);
            if (retro.gap > 0.0 && distance(palette.lab[chosen].xyz, palette.lab[near].xyz) < retro.gap) {
                chosen = near;
            }
        }
        out_color = vec4(palette.rgb[chosen].rgb, 1.0);
        return;
    }
    vec3 display = to_display(linear);
    if (retro.levels >= 2.0) {
        float steps = retro.levels - 1.0;
        display = floor(display * steps + 0.5 + (threshold - 0.5) * retro.dither) / steps;
    }
    out_color = vec4(clamp(display, 0.0, 1.0), 1.0);
}
