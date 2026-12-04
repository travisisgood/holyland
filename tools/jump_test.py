#!/usr/bin/env python3
"""Jumping around the game's maps, to find where a jump leaves the world or shoves the player.

    tools/jump_test.py --out DIR --base FILE [--exe PATH] [--disc ISO] [--maps 0,99,...] [--positions N]
                       [--headings N] [--jobs N] [--no-jump]

Each view is a made-up quick save (map_tour.py's: a map, a place on its floor, a heading) loaded in a
--headless run. Once it has faded in, the player walks forward for WALK vblanks and jumps every
JUMP_EVERY, turning a little now and then, so that he runs into walls, ledges and drops while in the air.
The game prints the player's place each frame (KF4_PLAYER_TRACE: Player_Move's trace line), and each
view is judged from that:

  out      fell for good: falling faster than OUT_SPEED (no floor caught him), or dying
  shove    moved sideways in one frame by more than his own speed and the floor's push allow
  pop      lifted more than POP in one frame by something other than a jump (a step up while in the air)

--no-jump walks the same way without jumping: the game's own share of shoves.
Writes DIR/report.txt and DIR/report.json; DIR/NNN/ holds each map's saves, pad and output.
"""
import argparse
import concurrent.futures
import json
import math
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import map_tour  # noqa: E402

SETTLE = 110       # vblanks from a view's load to the player in control
WALK = 480         # vblanks walking and jumping
STRIDE = SETTLE + WALK + 10
JUMP_EVERY = 28
TURN_EVERY = 120   # a turn of TURN_FOR vblanks each TURN_EVERY
TURN_FOR = 12
OUT_SPEED = 150.0  # falling faster than this: nothing below to land on (a jump falls at 40 at most)
POP = 45.0
TRACE = re.compile(r"^PT (\d+) (\S+) (\S+) (\S+) fs=(\S+) ws=(\S+) ss=(\S+) fp=(\S+),(\S+) b33=(\d) b34=(\d) "
                   r"st=(\S+) obj=(\d)")


def pad_script(views, jump):
    """Per vblank the buttons held, as runs: '<vblank> <buttons> <count>'; and the jump events."""
    held = {}
    events = []
    for v in views:
        start = v["load_at"] + SETTLE
        for t in range(start, start + WALK):
            b = ["UP"]
            if (t - start) % TURN_EVERY >= TURN_EVERY - TURN_FOR:
                b.append("RIGHT" if (t - start) // TURN_EVERY % 2 else "LEFT")
            held[t] = "+".join(b)
            if jump and (t - start) % JUMP_EVERY == 5:
                events.append(t)
    lines = ["100 CROSS 4"]
    ts = sorted(held)
    i = 0
    while i < len(ts):
        j = i
        while j + 1 < len(ts) and ts[j + 1] == ts[j] + 1 and held[ts[j + 1]] == held[ts[i]]:
            j += 1
        lines.append("%d %s %d" % (ts[i], held[ts[i]], j - i + 1))
        i = j + 1
    lines += ["%d event jump" % t for t in events]
    return "\n".join(lines) + "\n"


def judge(frames):
    """What went wrong in one view's frames (PT tuples in order)."""
    found = []
    for a, b in zip(frames, frames[1:]):
        if b["v"] - a["v"] > 4:
            continue
        if b["fs"] > OUT_SPEED:
            found.append(("out", b))
            break
        dx, dz = b["x"] - a["x"], b["z"] - a["z"]
        moved = math.hypot(dx, dz)
        allowed = math.hypot(b["ws"], b["ss"]) + math.hypot(b["fpx"], b["fpz"]) + 12.0
        if moved > allowed and not b["obj"] and not a["obj"]:
            found.append(("shove", b, round(moved, 1), round(allowed, 1)))
        lift = a["y"] - b["y"]  # y grows downward
        if lift > POP and not (a["b34"] == 0 and b["fs"] < 0):  # (not the jump's own first frame)
            if not (b["fs"] < 0 and lift <= -b["fs"] + 7.0):     # (nor its rise)
                found.append(("pop", b, round(lift, 1)))
    return found


def run_map(args, base, number, places, folder):
    os.makedirs(folder, exist_ok=True)
    if args.vanilla:  # the game as it was: Gameplay Changes off
        os.makedirs(os.path.join(folder, "data"), exist_ok=True)
        with open(os.path.join(folder, "data", "settings.json"), "w") as f:
            json.dump({"version": 3, "mods": {"gameplay_changes": False}}, f)
    views = []
    for p, place in enumerate(places):
        for k in range(args.headings):
            heading = place[3] + 2 * math.pi * k / args.headings
            heading = math.atan2(math.sin(heading), math.cos(heading))
            i = len(views)
            save = os.path.join(folder, "view%02d.kf4quick" % i)
            map_tour.write_made_up(base, save, number, place[0], place[1], place[2], heading)
            views.append({"place": "p%d" % p, "where": place[4], "heading": round(heading, 2), "save": save,
                          "load_at": map_tour.FIRST_LOAD + i * STRIDE})
    last = views[-1]["load_at"] + STRIDE
    pad = os.path.join(folder, "jump.pad")
    with open(pad, "w") as f:
        f.write(pad_script(views, not args.no_jump))
    loads = ",".join("%d:%s" % (v["load_at"], v["save"]) for v in views)
    cmd = [args.exe, "--disc", args.disc, "--no-audio", "--fast", "--headless", "--frames", str(last), "--clock",
           map_tour.CLOCK, "--saves", "none", "--input", pad, "--quick-load", loads]
    env = dict(os.environ, KF4_DATA_DIR=os.path.join(folder, "data"), KF4_PLAYER_TRACE="1")
    if args.vanilla:
        env["KF4_READ_SETTINGS"] = "1"  # (a pad script's run reads settings.json only when asked)
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
                            env=env)
    with open(os.path.join(folder, "output.txt"), "w") as f:
        f.write(result.stdout)
    frames = []
    for line in result.stdout.splitlines():
        m = TRACE.match(line)
        if m:
            g = m.groups()
            frames.append({"v": int(g[0]), "x": float(g[1]), "y": float(g[2]), "z": float(g[3]),
                           "fs": float(g[4]), "ws": float(g[5]), "ss": float(g[6]), "fpx": float(g[7]),
                           "fpz": float(g[8]), "b33": int(g[9]), "b34": int(g[10]), "obj": int(g[12])})
    out = []
    for v in views:
        lo, hi = v["load_at"] + SETTLE, v["load_at"] + STRIDE
        mine = [f for f in frames if lo <= f["v"] < hi]
        problems = judge(mine)
        jumps = sum(1 for a, b in zip(mine, mine[1:]) if a["b34"] == 0 and b["fs"] < -20)
        out.append({"map": number, "view": os.path.basename(v["save"]), "where": v["where"],
                    "heading": v["heading"], "frames": len(mine), "jumps": jumps,
                    "problems": [[p[0], p[1]["v"], round(p[1]["x"]), round(p[1]["y"]), round(p[1]["z"])] +
                                 list(p[2:]) for p in problems]})
    return {"map": number, "exit": result.returncode, "views": out}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", required=True)
    parser.add_argument("--base", required=True, help="a real quick save to make the views from")
    parser.add_argument("--exe", default=os.path.join(map_tour.ROOT, "out", "win", "kf4.exe"))
    parser.add_argument("--disc", default=r"G:\emulators\ps2\isos\King's Field IV.iso")
    parser.add_argument("--maps")
    parser.add_argument("--positions", type=int, default=4)
    parser.add_argument("--headings", type=int, default=2)
    parser.add_argument("--jobs", type=int, default=6)
    parser.add_argument("--no-jump", action="store_true")
    parser.add_argument("--vanilla", action="store_true", help="with Gameplay Changes off")
    args = parser.parse_args()
    os.makedirs(args.out, exist_ok=True)
    base = map_tour.read_base(args.base)
    disc = map_tour.Disc(args.disc)
    maps = ([int(m) for m in args.maps.split(",")] if args.maps else
            sorted(int(n[:3]) for n in disc.files if re.fullmatch(r"\d{3}\.map", n)))
    todo = []
    for n in maps:
        try:
            places = map_tour.map_places(disc.read("%03d.map" % n), args.positions)
        except Exception as e:  # (a map number with no file)
            print("map %d: %s" % (n, e))
            continue
        todo.append((n, places))
    results = []
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        futures = [pool.submit(run_map, args, base, n, places, os.path.join(args.out, "%03d" % n))
                   for n, places in todo]
        for f in concurrent.futures.as_completed(futures):
            r = f.result()
            results.append(r)
            bad = sum(1 for v in r["views"] if v["problems"])
            print("map %3d: exit %d, %d views, %d with problems" % (r["map"], r["exit"], len(r["views"]), bad),
                  flush=True)
    results.sort(key=lambda r: r["map"])
    with open(os.path.join(args.out, "report.json"), "w") as f:
        json.dump(results, f, indent=1)
    counts = {}
    lines = []
    for r in results:
        for v in r["views"]:
            for p in v["problems"]:
                counts[p[0]] = counts.get(p[0], 0) + 1
            if v["problems"]:
                lines.append("%03d %s (%s, heading %s, %d jumps): %s" % (
                    r["map"], v["view"], v["where"], v["heading"], v["jumps"],
                    "; ".join(" ".join(str(x) for x in p) for p in v["problems"][:6])))
    views = sum(len(r["views"]) for r in results)
    head = "%d views: %s" % (views, ", ".join("%s %d" % kv for kv in sorted(counts.items())) or "no problems")
    with open(os.path.join(args.out, "report.txt"), "w") as f:
        f.write(head + "\n" + "\n".join(lines) + "\n")
    print(head)


if __name__ == "__main__":
    main()
