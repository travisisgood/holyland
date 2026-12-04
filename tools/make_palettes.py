#!/usr/bin/env python3
"""The retro look's built-in palettes (port/include/port/retro.h), written as port/platform/retro_palettes.h.

Two kinds, each at several sizes:
  - Holyland: the game's own colours, k-means in OKLab over pictures of its maps (--frames DIR, the PNGs under it;
    tools' runs of kf4 --dump-frames). Kept in tools/palettes/holyland_<n>.txt so the header can be written again
    without the pictures.
  - Ramps made in OKLCh: a few hues, each a ramp from near black to near white that shifts hue as it brightens
    (warm lights, cool shadows, as pixel artists do) and is most colourful in the middle. More of each ramp's steps
    go to the dark end: King's Field is a dark game.

    python3 tools/make_palettes.py [--frames DIR]
"""
import argparse
import glob
import math
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAVED = os.path.join(ROOT, "tools", "palettes")
HEADER = os.path.join(ROOT, "port", "platform", "retro_palettes.h")


# ---- OKLab (Björn Ottosson's, public domain) ----
def srgb_to_linear(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(c):
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.abs(c) ** (1 / 2.4) - 0.055)


def oklab(rgb):
    c = srgb_to_linear(rgb)
    l = np.cbrt(c @ np.array([[0.4122214708, 0.2119034982, 0.0883024619],
                              [0.5363325363, 0.6806995451, 0.2817188376],
                              [0.0514459929, 0.1073969566, 0.6299787005]]))
    return l @ np.array([[0.2104542553, 1.9779984951, 0.0259040371],
                         [0.7936177850, -2.4285922050, 0.7827717662],
                         [-0.0040720468, 0.4505937099, -0.8086757660]])


def from_oklab(lab):
    lms = lab @ np.array([[1.0, 1.0, 1.0],
                          [0.3963377774, -0.1055613458, -0.0894841775],
                          [0.2158037573, -0.0638541728, -1.2914855480]])
    lms = lms ** 3
    c = lms @ np.array([[4.0767416621, -1.2684380046, -0.0041960863],
                        [-3.3077115913, 2.6097574011, -0.7034186147],
                        [0.2309699292, -0.3413193965, 1.7076147010]])
    return linear_to_srgb(c)


def lch_colour(l, c, h_degrees):
    """The sRGB colour of OKLCh, its chroma lowered until it fits"""
    h = math.radians(h_degrees)
    for _ in range(40):
        rgb = from_oklab(np.array([l, c * math.cos(h), c * math.sin(h)]))
        if np.all(rgb >= -1e-4) and np.all(rgb <= 1 + 1e-4):
            break
        c *= 0.9
    return np.clip(rgb, 0, 1)


def ramp(steps, hue_dark, hue_light, chroma, l_low=0.10, l_high=0.96, bias=1.3, chroma_floor=0.0):
    """steps colours from dark to light along one hue-shifting ramp"""
    out = []
    for i in range(steps):
        t = i / max(steps - 1, 1)
        l = l_low + (l_high - l_low) * t ** bias
        # most colourful in the middle, greyer at the ends
        c = chroma_floor + (chroma - chroma_floor) * math.sin(math.pi * min(max((l - 0.02) / 0.98, 0), 1)) ** 0.9
        turn = (hue_light - hue_dark + 180) % 360 - 180  # (the short way round: 350 to 15 through red, not green)
        h = hue_dark + turn * t
        out.append(lch_colour(l, c, h))
    return out


def unique(colours, size):
    seen, out = set(), []
    for c in colours:
        key = tuple(int(round(v * 255)) for v in c)
        if key not in seen:
            seen.add(key)
            out.append(key)
    return out[:size]


def ramps_palette(size, spec, black=True):
    """size colours: black, then each ramp of spec (hue_dark, hue_light, chroma, share) its share of the rest"""
    colours = [np.zeros(3)] if black else []
    left = size - len(colours)
    total = sum(s[3] for s in spec)
    counts = [max(2, int(round(left * s[3] / total))) for s in spec]
    counts[-1] += left - sum(counts)
    for (hd, hl, c, _share, *more), n in zip(spec, counts):
        opts = more[0] if more else {}
        colours += ramp(n, hd, hl, c, **opts)
    pal = unique(colours, size)
    # (a step that rounded onto another: the ramps a little longer until the count is met)
    extra = 1
    while len(pal) < size and extra < 64:
        colours += ramp(extra + 2, spec[0][0], spec[0][1], spec[0][2] * 0.6)
        pal = unique(colours, size)
        extra += 1
    return pal


# The ramp families: (hue in shadow, hue in light, peak chroma, share of the colours[, ramp options])
FAMILIES = {
    # warm stone and torch fire, a cool slate shadow and a moss green
    "Torchlight": {
        16: [(30, 75, 0.10, 8), (250, 220, 0.04, 4), (120, 105, 0.06, 3)],
        32: [(30, 75, 0.11, 12), (15, 40, 0.15, 6), (250, 220, 0.04, 7), (130, 105, 0.07, 6)],
        64: [(30, 75, 0.11, 20), (15, 45, 0.16, 12), (250, 220, 0.045, 14), (130, 105, 0.07, 10), (60, 85, 0.03, 7)],
        128: [(30, 75, 0.11, 32), (15, 45, 0.16, 24), (250, 220, 0.045, 24), (130, 105, 0.07, 20), (60, 85, 0.03, 15),
              (200, 180, 0.06, 12)],
        256: [(30, 75, 0.11, 56), (15, 45, 0.16, 44), (250, 220, 0.045, 48), (130, 105, 0.07, 40), (60, 85, 0.03, 35),
              (200, 180, 0.06, 32)],
    },
    # night blues and teals, with a little warm light
    "Moonlight": {
        16: [(270, 210, 0.07, 10), (60, 80, 0.06, 5)],
        32: [(270, 210, 0.08, 14), (200, 170, 0.06, 9), (60, 80, 0.07, 8)],
        64: [(270, 210, 0.08, 22), (200, 170, 0.07, 16), (300, 260, 0.06, 12), (60, 80, 0.08, 13)],
        128: [(270, 210, 0.08, 36), (200, 170, 0.07, 30), (300, 260, 0.06, 24), (60, 80, 0.08, 20), (150, 120, 0.05, 17)],
        256: [(270, 210, 0.08, 64), (200, 170, 0.07, 56), (300, 260, 0.06, 48), (60, 80, 0.08, 46), (150, 120, 0.05, 41)],
    },
    # blood red to black, and bone
    "Ember": {
        16: [(20, 45, 0.17, 11), (70, 90, 0.025, 4)],
        32: [(20, 45, 0.18, 20), (350, 15, 0.12, 6), (70, 90, 0.025, 5)],
        64: [(20, 45, 0.18, 34), (350, 15, 0.13, 16), (70, 90, 0.03, 13)],
    },
    # one amber ramp, like a monochrome monitor
    "Amber": {
        8: [(55, 80, 0.13, 7, {"l_low": 0.14})],
        16: [(55, 80, 0.13, 15, {"l_low": 0.12})],
        32: [(55, 80, 0.13, 31, {"l_low": 0.10})],
    },
    # warm greys, faded paper and ink
    "Bone": {
        8: [(60, 85, 0.02, 7, {"l_low": 0.14})],
        16: [(60, 85, 0.025, 15, {"l_low": 0.12})],
        32: [(60, 85, 0.03, 23, {"l_low": 0.10}), (250, 230, 0.03, 8)],
        64: [(60, 85, 0.03, 40, {"l_low": 0.08}), (250, 230, 0.035, 14), (25, 40, 0.06, 9)],
    },
    # deep forest greens and earth
    "Verdant": {
        16: [(140, 110, 0.08, 8), (40, 70, 0.06, 7)],
        32: [(150, 110, 0.09, 13), (40, 70, 0.07, 10), (200, 180, 0.04, 8)],
        64: [(150, 110, 0.09, 22), (40, 70, 0.07, 18), (200, 180, 0.045, 12), (100, 90, 0.06, 11)],
    },
}

HOLYLAND_SIZES = [16, 32, 64, 128, 256]
BALANCED_SIZES = [16, 32, 128, 256]  # (balanced_palette's: no longer built in)
CORE_DESCENT_SIZES = [96, 128, 256]

# Old games' palettes and a few general 64-colour ones, from Travis's Faultline set (textures/palettes/<file>.png: their
# opaque colours first come first kept, as the game reads a palette image), kept in tools/palettes/game_<file>.txt;
# --faultline DIR reads them again. In place of the one-hue moods (Torchlight, Moonlight, Ember, Amber, Bone, Verdant),
# 2026-12-03.
OLD_GAMES = [
    ("blood", "Blood"), ("chrono", "Chrono Trigger"), ("cnc", "Command & Conquer"), ("chaosengine", "The Chaos Engine"),
    ("diablo", "Diablo"), ("doom", "Doom"), ("duke3d", "Duke Nukem 3D"), ("dune2", "Dune II"), ("ega64", "EGA"),
    ("fallout", "Fallout"), ("ff6", "Final Fantasy VI"), ("halflife", "Half-Life"), ("hexen", "Hexen"),
    ("metalslug", "Metal Slug"), ("nes", "NES"), ("quake", "Quake"), ("rott", "Rise of the Triad"),
    ("starcraft", "StarCraft"), ("supermetroid", "Super Metroid"), ("sotn", "Symphony of the Night"),
    ("warcraft2", "Warcraft II"), ("wolf3d", "Wolfenstein 3D"), ("xcom", "X-COM"),
    ("aap64", "AAP"), ("dark64", "Dark"), ("earth64", "Earth"), ("muted64", "Muted"),
    # the standard ones, familiar to anyone who would sooner pick one than make their own
    ("vga256", "VGA"), ("websafe216", "Web-Safe"), ("atari2600", "Atari 2600"), ("plus4", "Commodore Plus/4"),
    ("grey64", "Greyscale"), ("splendor128", "Splendor"),
]


def read_palette_image(path):
    from PIL import Image
    seen, out = set(), []
    for px in Image.open(path).convert("RGBA").getdata():
        if px[3] < 128 or px[:3] in seen:
            continue
        seen.add(px[:3])
        out.append(px[:3])
        if len(out) == 256:
            break
    return out


def save_old_games(faultline_dir):
    os.makedirs(SAVED, exist_ok=True)
    for file, _name in OLD_GAMES:
        pal = read_palette_image(os.path.join(faultline_dir, file + ".png"))
        with open(os.path.join(SAVED, f"game_{file}.txt"), "w") as f:
            f.write("".join(f"{r:02x}{g:02x}{b:02x}\n" for r, g, b in pal))


def balanced_palette(k, seed=7):
    """k colours spread evenly through every colour sRGB can show, in OKLab: a centroidal Voronoi tessellation (k-means
    over an even grid of the gamut in OKLab), so each colour is about as far from its neighbours as any other; then the
    centres nearest black and white made black and white"""
    step = 0.012
    L, A, B = np.meshgrid(np.arange(0.0, 1.0 + 1e-9, step), np.arange(-0.33, 0.33, step), np.arange(-0.33, 0.33, step),
                          indexing="ij")
    lab = np.stack([L.ravel(), A.ravel(), B.ravel()], axis=1)
    rgb = from_oklab(lab)
    inside = np.all((rgb >= -1e-6) & (rgb <= 1 + 1e-6), axis=1)
    grid = lab[inside]
    rng = np.random.default_rng(seed)
    centres = grid[rng.choice(len(grid), size=k, replace=False)]
    for _ in range(60):
        labels = np.empty(len(grid), dtype=np.int32)
        for s in range(0, len(grid), 20000):
            chunk = grid[s:s + 20000]
            labels[s:s + 20000] = np.argmin(((chunk[:, None, :] - centres[None, :, :]) ** 2).sum(axis=2), axis=1)
        for j in range(k):
            members = grid[labels == j]
            if len(members):
                centres[j] = members.mean(axis=0)
    centres[np.argmin(np.sum((centres - [0, 0, 0]) ** 2, axis=1))] = [0.0, 0.0, 0.0]
    centres[np.argmin(np.sum((centres - [1, 0, 0]) ** 2, axis=1))] = [1.0, 0.0, 0.0]
    order = np.lexsort((np.arctan2(centres[:, 2], centres[:, 1]), np.round(centres[:, 0] * 8)))
    return unique(np.clip(from_oklab(centres[order]), 0, 1), k)


def kmeans_palette(samples_lab, k, rng, iterations=40):
    """k centres in OKLab, k-means++ seeded; black kept as one of them"""
    n = len(samples_lab)
    centres = [samples_lab[rng.integers(n)]]
    d2 = np.sum((samples_lab - centres[0]) ** 2, axis=1)
    for _ in range(1, k):
        p = d2 / d2.sum()
        centres.append(samples_lab[rng.choice(n, p=p)])
        d2 = np.minimum(d2, np.sum((samples_lab - centres[-1]) ** 2, axis=1))
    centres = np.array(centres)
    for _ in range(iterations):
        dist = ((samples_lab[:, None, :] - centres[None, :, :]) ** 2).sum(axis=2) if k <= 64 else None
        if dist is None:  # (in chunks: 256 centres over many samples is too big at once)
            labels = np.empty(n, dtype=np.int32)
            for s in range(0, n, 20000):
                chunk = samples_lab[s:s + 20000]
                labels[s:s + 20000] = np.argmin(((chunk[:, None, :] - centres[None, :, :]) ** 2).sum(axis=2), axis=1)
        else:
            labels = np.argmin(dist, axis=1)
        for j in range(k):
            members = samples_lab[labels == j]
            if len(members):
                centres[j] = members.mean(axis=0)
            else:
                centres[j] = samples_lab[rng.integers(n)]
    # the darkest centre made black, so shadows can go fully dark
    centres[np.argmin(centres[:, 0])] = [0.0, 0.0, 0.0]
    order = np.lexsort((np.arctan2(centres[:, 2], centres[:, 1]), centres[:, 0]))
    rgb = np.clip(from_oklab(centres[order]), 0, 1)
    return unique(rgb, k)


def holyland_palettes(frames_dir):
    from PIL import Image
    files = sorted(glob.glob(os.path.join(frames_dir, "**", "*.png"), recursive=True))
    if not files:
        sys.exit(f"no pictures under {frames_dir}")
    rng = np.random.default_rng(4)
    picks = []
    for f in files:
        im = np.asarray(Image.open(f).convert("RGB"), dtype=np.float64) / 255.0
        flat = im.reshape(-1, 3)
        picks.append(flat[rng.choice(len(flat), size=min(len(flat), 12000), replace=False)])
    samples = np.concatenate(picks)
    lab = oklab(samples)
    print(f"{len(files)} pictures, {len(samples)} samples")
    out = {}
    for k in HOLYLAND_SIZES:
        out[k] = kmeans_palette(lab, k, rng)
        print(f"Holyland {k}: {len(out[k])} colours")
    return out


def save_holyland(pals):
    os.makedirs(SAVED, exist_ok=True)
    for k, pal in pals.items():
        with open(os.path.join(SAVED, f"holyland_{k}.txt"), "w") as f:
            f.write("".join(f"{r:02x}{g:02x}{b:02x}\n" for r, g, b in pal))


def load_holyland():
    out = {}
    for k in HOLYLAND_SIZES:
        path = os.path.join(SAVED, f"holyland_{k}.txt")
        if os.path.exists(path):
            out[k] = [tuple(int(line[i:i + 2], 16) for i in (0, 2, 4)) for line in open(path) if line.strip()]
    return out


def write_header(palettes):
    lines = [
        "// Generated by tools/make_palettes.py: do not edit. The retro look's built-in palettes",
        "// (port/include/port/retro.h): names and colours, 0xRRGGBB.",
        "#pragma once",
        "#include <stdint.h>",
        "",
        "typedef struct {",
        "    const char *name;",
        "    int count;",
        "    const uint32_t *colours;",
        "} RetroBuiltinPalette;",
        "",
    ]
    for i, (name, pal) in enumerate(palettes):
        body = ", ".join(f"0x{r:02x}{g:02x}{b:02x}" for r, g, b in pal)
        lines.append(f"static const uint32_t retro_palette_{i}[{len(pal)}] = {{{body}}};")
    lines.append("")
    lines.append(f"static const RetroBuiltinPalette retro_builtin_palettes[{len(palettes)}] = {{")
    for i, (name, pal) in enumerate(palettes):
        lines.append(f'    {{"{name}", {len(pal)}, retro_palette_{i}}},')
    lines.append("};")
    with open(HEADER, "w", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    print(f"wrote {os.path.relpath(HEADER, ROOT)}: {len(palettes)} palettes")


def swatch(palettes, path):
    from PIL import Image, ImageDraw
    rows = len(palettes)
    img = Image.new("RGB", (16 * 32 + 160, rows * 18), (20, 20, 20))
    draw = ImageDraw.Draw(img)
    for row, (name, pal) in enumerate(palettes):
        draw.text((4, row * 18 + 3), name, fill=(220, 220, 220))
        n = len(pal)
        w = 512 / n
        for i, c in enumerate(pal):
            draw.rectangle([160 + i * w, row * 18 + 1, 160 + (i + 1) * w - (1 if w > 3 else 0), row * 18 + 16], fill=c)
    img.save(path)
    print(f"wrote {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--frames", help="pictures of the game to make the Holyland palettes from")
    parser.add_argument("--swatch", help="also write a picture of every palette here")
    parser.add_argument("--faultline", help="Faultline's textures/palettes folder: the old games' palettes read again")
    args = parser.parse_args()
    if args.frames:
        save_holyland(holyland_palettes(args.frames))
    if args.faultline:
        save_old_games(args.faultline)
    holy = load_holyland()
    palettes = [(f"Holyland {k}", holy[k]) for k in HOLYLAND_SIZES if k in holy]
    # Travis's Core Descent palettes from Faultline (its textures/palettes/coredescent*.png, their opaque colours
    # first come first kept, as the game reads a palette image), kept in tools/palettes/ (2026-12-03: in place of
    # Balanced, an even spread of every colour, which suited the game poorly)
    for k in CORE_DESCENT_SIZES:
        path = os.path.join(SAVED, f"coredescent_{k}.txt")
        if os.path.exists(path):
            palettes.append((f"Core Descent {k}",
                             [tuple(int(line[i:i + 2], 16) for i in (0, 2, 4)) for line in open(path) if line.strip()]))
    # (the one-hue moods, FAMILIES, are no longer built in: ramps_palette is kept for a palette made that way)
    for file, name in OLD_GAMES:
        path = os.path.join(SAVED, f"game_{file}.txt")
        if os.path.exists(path):
            pal = [tuple(int(line[i:i + 2], 16) for i in (0, 2, 4)) for line in open(path) if line.strip()]
            palettes.append((f"{name} {len(pal)}", pal))
    write_header(palettes)
    if args.swatch:
        swatch(palettes, args.swatch)


if __name__ == "__main__":
    main()
