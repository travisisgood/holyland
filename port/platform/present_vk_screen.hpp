// The screen shaders (port/include/port/screen_shader.h) drawn with Vulkan: the PC renderer's picture, at its own size,
// drawn by a CRT shader into its letterbox in the Vulkan presenter's render pass (port/platform/present_vk.cpp), in place
// of the scaled copy. Its own pipelines, descriptor sets and, for a two-pass shader (Hyllian's), an image per frame slot
// for the first pass's lines; on the presenter's device, on the game's thread, as the presenter.
#pragma once

#define VK_NO_PROTOTYPES
#include <vulkan/vulkan.h>

#include <cstdint>

#include "port/retro.h"
#include "port/screen_shader.h"

struct ScreenVkSetup {
    PFN_vkGetInstanceProcAddr get_instance_proc_addr;
    VkInstance instance;
    VkPhysicalDevice gpu;
    VkDevice device;
    VkRenderPass pass; // the presenter's: one colour attachment, loaded and stored
    uint32_t frames;   // command buffers in flight: each has its own sets and lines image
};

// The retro look's part of a draw (port/include/port/retro.h)
struct ScreenVkRetro {
    bool on;
    int blocks_w, blocks_h;          // the blocks across and down: the image the retro pass draws
    float block_w, block_h;          // the picture's texels a block
    const PortRetroPalette *palette; // its colours (count 0: none, the levels instead)
    VkImageView key;                 // the picture's surface keys (GsnScanout's key_view; the dither pinned to them), or
                                     // null: the screen's dither
    uint32_t palette_serial;         // changes when the palette does (never 0)
    float dither, gap, pattern, cell, levels; // screen_retro.frag's RetroConstants
    float screen_block; // (with key: Surface-Stable, the stages at the picture's own pixels) the sky's and arm's blocks,
                        // down (screen_block_w across: square in the window)
    float screen_block_w;
};

// One picture's draw
struct ScreenVkDraw {
    int shader;            // PORT_SCREEN_: PORT_SCREEN_OFF only with retro on
    VkImageView picture;   // the picture at its own size, in the GENERAL layout, written before the command buffer
    PortScreenGrid grid;   // port_screen_grid's for the picture and the letterbox
    int x, y, w, h;        // the letterbox in the window's pixels
    int mask;              // PORT_CRT_MASK_ (Hyllian's)
    bool curvature;        // Hyllian's curved tube
    float scanlines;       // Hyllian's scanline strength, 0..1
    float brightness;      // Hyllian's brightness boost, 1..2
    ScreenVkRetro retro;   // the retro look, drawn first
};

// Makes the pipelines and what they need; false (logged) when it cannot, and the picture is then copied as before
bool screen_vk_open(const ScreenVkSetup &setup);
// After vkQueueWaitIdle: everything let go
void screen_vk_close();
// Whether screen_vk_open succeeded
bool screen_vk_up();
// Outside the render pass, in frame slot's command buffer once its fence has passed: a two-pass shader's first pass
// (each beam filtered along its line into the slot's lines image). False (logged once) when the draw cannot be made:
// the caller copies the picture instead and does not call screen_vk_draw.
bool screen_vk_prepare(VkCommandBuffer cmd, uint32_t slot, const ScreenVkDraw &draw);
// Inside the presenter's render pass, after screen_vk_prepare returned true for the same draw: the shader into the
// letterbox (the part of it inside the window, width x height pixels)
void screen_vk_draw(VkCommandBuffer cmd, uint32_t slot, const ScreenVkDraw &draw, uint32_t width, uint32_t height);
