#version 450
// The retro look's first stage (port/include/port/retro.h): the picture in pixels of Pixel Size, each the average of
// the picture's texels under it in linear light (up to 4 x 4 of them), into an image a texel a pixel. Colour only: the
// palette and the dither are the next stage's (screen_retro.frag), so each is its own and they layer, as Faultline's
// pixelate pass and its palette pass are.
layout(set = 0, binding = 0) uniform sampler2D picture;
// (Surface-Stable: the stages at the picture's own pixels) the surface keys: where one is (b), the renderer drew the
// models' surfaces in their own pixels already; elsewhere (the sky, the held arm) pixels of retro.screen_block here
layout(set = 0, binding = 2) uniform sampler2D surface_key;
layout(push_constant) uniform RetroConstants {
    vec2 block;    // the picture's texels a block, across and down
    float count;   // the palette's colours; 0: none
    float dither;  // how much of each gap is dithered, 0..1
    float gap;     // OKLab gaps under this stay hard (the dither widens to full by twice it)
    float pattern; // dither_pattern01's
    float cell;    // a dither cell's size in blocks
    float levels;  // with no palette: levels a channel, 2.., or 0 for all
    float keyed;   // 1: surface_key is the picture's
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

// The block's colour: its picture texels averaged in linear light (up to 4 x 4 of them, spread over it)
// The average of the picture's texels in the rectangle at origin, size across and down, in linear light (up to 4 x 4 of
// them, spread over it)
vec3 average(vec2 origin, vec2 size) {
    ivec2 bounds = textureSize(picture, 0);
    ivec2 taps = ivec2(clamp(ceil(size), vec2(1.0), vec2(4.0)));
    vec2 step = size / vec2(taps);
    vec3 sum = vec3(0.0);
    for (int y = 0; y < taps.y; y++) {
        for (int x = 0; x < taps.x; x++) {
            ivec2 t = ivec2(floor(origin + (vec2(x, y) + 0.5) * step));
            sum += to_linear(texelFetch(picture, clamp(t, ivec2(0), bounds - 1), 0).rgb);
        }
    }
    return sum / float(taps.x * taps.y);
}

void main() {
    ivec2 b = ivec2(gl_FragCoord.xy);
    if (retro.keyed > 0.5) {
        if (texelFetch(surface_key, b, 0).b > 0.5) {
            out_color = vec4(texelFetch(picture, b, 0).rgb, 1.0);
            return;
        }
        vec2 size = max(vec2(retro.screen_block_w, retro.screen_block), vec2(1.0));
        out_color = vec4(to_display(average(floor(vec2(b) / size) * size, size)), 1.0);
        return;
    }
    out_color = vec4(to_display(average(vec2(b) * retro.block, retro.block)), 1.0);
}
