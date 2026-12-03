#version 450
#extension GL_GOOGLE_include_directive : require
// The picture as it is, each of its texels a sharp square (sharp bilinear): what the window shows of the retro look
// (port/include/port/retro.h) when no screen shader is on.
#include "screen.glsl"

void main() {
    out_color = vec4(picture_sharp(screen_uv()), 1.0);
}
