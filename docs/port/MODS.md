# Mods

The port reads replacement game files and text from a **mods folder** at start, and the game reads them in place
of the disc's. Nothing on the disc changes, and taking a mod's folder away puts the game back as it was.

## Where

`<data folder>/mods/` (on Windows `%APPDATA%\holyland\mods\`, on Linux `~/.local/share/holyland/mods/`),
or the folder given with `--mods DIR`. `--mods none` turns mods off for a run. A scripted run
(`--headless` or `--input`) has no mods unless `--mods DIR` names a folder, the way it reads no `settings.json`, so
tests and picture comparisons play the disc as it is; `KF4_READ_SETTINGS=1` (or `KF4_OVERLAY_SHOT`) reads the data
folder's mods too.

Each folder inside is one mod. They are applied in name order, so where two mods change the same thing the later
one wins. Holyland notes each overlap (`port_mods_overlaps`, kept per game file, message and name): the log says
`[mods]   msg/m0034.tm2 replaces the copy from better-signs, which is not used` (and `3 messages or names replace
those from ...`), both mods show **On, overlaps** in the Mods tab (as do mods that hook the same game function), and
each one's page says which mod's changes are used. Tests: `mods_test`. A folder whose name starts with `.` or `_` is skipped: rename `kf4-retranslation` to
`_kf4-retranslation` to turn it off.

## Installing and removing

The player menu's **Mods** tab (F1) starts with **Open Mod Library**, the mods site
(`https://verdite.org/mods/holyland/`, or a test's `KF4_MODS_URL`) in the system's browser, then lists the mods in the
mods folder, each with how it stands: On, Off, or what
changes at the next start (On after restart, Off after restart, Updates on restart, Removed on restart). Enter on a
mod opens its page: Enabled, its settings, its keys with what they are bound to (once it is applied; Enter shows that
key in Key Bindings), Remove (Undo Remove once marked), Back. Back (Esc, B or a right click) also goes back to the
list. `port/ui/mods_rows.cpp`.

A `.hlmod` (or `.zip`) dropped on the window opens the menu on it (there is no file chooser: the mods site's Install
links and dropping a file are the ways in). A page shows what the package is (its mod.json: name, version, author,
description, whether it contains code, its size) with Install, or Update when a mod of that id is there, and Cancel.
**Open the Mods Folder** opens it in the system's file manager.

A `.hlmod` file is a zip of one mod: its folder's contents at the top, or one folder holding them (`hello/mod.json`,
`hello/files/...`). It needs a `mod.json`, a `files/` folder or a `text.json` at that top. The mod's id, its folder's
name in `mods/`, is that one folder's name, else the file's name without `.hlmod`. A package with a path that would
leave the mod's folder (`../`, `/`, `C:`, `\`) or an `api` newer than this Holyland's is refused whole. macOS's
`__MACOSX/` and `.DS_Store` entries are left out. Make one with any zip tool:
`cd mods && zip -r hello.hlmod hello`.

Nothing in use changes while Holyland runs (a plugin stays loaded, sign pictures are read as they are needed), so
(`port/platform/mods_install.cpp`, `port/include/port/mods_install.h`):

- a new mod is unpacked to `mods/<id>/` at once (through `mods/.installing-<id>/`), on, and applied from the next start;
- an update waits as `mods/.update-<id>/` and takes the old folder's place at the next start;
- Remove writes `mods/<id>/.remove`, and the folder is deleted at the next start (Undo Remove takes the mark away).
  Its settings stay in `settings.json`, should it come back.

**Restart Holyland?** When the menu closes (F1, Esc, Start, or Back on the list) while changes to mods wait for the next
start (a mod turned on or off, installed, updated or removed), the Mods tab asks first: Restart Now or Later. Later,
or Back, closes the menu, and it is not asked again until the changes are others. Restart Now saves the settings and
restarts (`port/include/port/game_restart.h`): under the launcher (`KF4_LAUNCHER=1`) the game exits with
`PORT_EXIT_RESTART` (71) and the launcher starts it again; run any other way it starts itself again (on Linux by
exec). Play since the last save is not kept, and the page says so.

`port_mods_tidy` does the waiting changes at start, before the folder is read, and logs them (`[mods] hello updated`,
`[mods] hello removed`). Tests: `mods_install_test` (tests/mods_install_test.cpp).

## Installing from the mods site

A mod's page on verdite.org has **Install**, a link to `holyland://install/<id>`. The system hands the link to the
launcher, which hands it to the game; the game's Mods tab does the rest:

1. The launcher puts the link in `<data folder>/mod-link.txt` (`port/include/port/mod_link_request.hpp`). If a game is
   running (it holds a lock on `<data folder>/game.running` while it runs) the launcher exits; otherwise it starts the
   game as it always does. A link waiting longer than ten minutes is dropped.
2. The player menu looks for the file once a second, whether it is open or not (`port_player_ui_vblank`, from
   `port_overlay_vblank`), once play has begun and the first-start setup is not showing (`port/ui/player_ui.cpp`,
   `take_mod_link`), and opens the menu on the Mods tab with the link (`port/ui/mods_rows.cpp`):
   **Getting hello from verdite.org**, with its progress under Cancel.
3. On its own thread (`port/include/port/mod_link.hpp`) it fetches `https://verdite.org/mods/holyland/<id>/entry.json`
   and `entry.json.sig`, checks the signature against the mod list key built in (`port/include/port/mod_list_key.h`:
   Ed25519 over the entry's exact bytes, 128 hex digits and a line end, made by the site's `tools/mod-sync/sign.ts`),
   checks the entry is a Holyland mod's (`game`, `id`, an `https://` download, its SHA-256 and size), downloads the
   package to `<data folder>/mod-<id>.download` (`port/include/port/https.hpp`: libcurl on Linux, WinHTTP on
   Windows), and checks its size, SHA-256, contents and that its one folder is the entry's `folder`.
4. The package's page then shows as for a dropped `.hlmod`, with "From verdite.org, checked against its list of mods."
   Install puts it in the mods folder; it is used from the next start. If anything fails the page says why, with
   Try Again, Open the Mod's Page and Back. The download is removed once the page is left.

The link is registered for the player at each start of a release (`launcher/platform.h`, `register_mod_links`):
on Windows `HKEY_CURRENT_USER\Software\Classes\holyland` (the installer writes the same keys and removes them on
uninstall: `packaging/windows/installer.iss`); on Linux `~/.local/share/applications/holyland-link.desktop`, pointing
at the AppImage, made the handler with `xdg-mime`. The AppImage's own desktop entry names the link too, for tools that
integrate AppImages. A developer's build registers nothing.

**Testing an install link** without the site: a folder as the site (`<site>/<id>/entry.json` and `.sig`), signed with a
key of your own, and the game pointed at it:

```sh
KF4_MODS_URL=file:///path/to/site KF4_MODS_KEY=<the key's public half, 64 hex digits> out/linux-clang/kf4 ...
KF4_DATA_DIR=<the same data folder> out/launcher-linux/holyland holyland://install/hello   # or write mod-link.txt
```

The entry's `download.url` must then be a `file://` address. `KF4_OVERLAY_SHOT=shown@1500` pictures the page the
link opened. Tests: `mod_link_test` (links, signed entries good and bad, the handover file, the lock).

## Scripted entities and the script commands they use

For monsters whose AI is a map script, as KFTB's converted QuakeC (`kftb_qc.py`): an enemy kind of **entity type 95**
(chr.prm byte 2; the type table's last row, unused by the disc) has no AI of its own (`game/scripted_entity.c`). Its
set-up starts the script its spawn names as **death script**, with the spawn id as the thread's argument; a hit lowers
its hit points and nothing more; at 0 it stays, for the script to play its death.

Script commands 260-271 (numbers the disc leaves unused): `EntityWalkMove(id, heading, distance, >moved)` (a step with
the map collision, all or nothing), `EntityCanSeePlayer(id, eye, player_eye, >seen)`, `GetEntityHp(id, >hp)`,
`SetEntityFrame(id, animation, frame)` (poses and holds), `EntityFlyMove(id, dx, dy, dz, >on_ground)`,
`SetScriptFast(on)`, `GetScriptArgument(>value)`, `Floor(x, >r)`, `IntToFloat(i, >x)`, `FloatToInt(x, >i)`,
`TraceLine(x1, y1, z1, x2, y2, z2, >fraction)`, `PrintFloat(tag, x)` (to `--log`). A **fast** thread
(`SetScriptFast(1)`) goes on in the same frame while its commands finish as they start; a `Wait` ends its frame. Each
thread's variables go on past the game's 0x200 bytes to 0xA00 (a PC area: the disc's scripts never reach past 0x1FC).
Such a thread is no event, so quick saves need not wait for it. `KF4_LOG_ENTITIES=1` adds every live entity's row,
place, hit points, AI state and distance to the player to `--log` each vblank.

## What a mod can hold

```
mods/
  my-mod/
    files/              whole files of DATA\KF4.DAT, by their names in the archive
      font.txc
      param/item_nam.prm
      msg/m0010.tm2
    text.json           text in place of the game's own
    trade.json          what items are worth at the trade screens
```

**`files/`**: any member of `KF4.DAT`, at its path in the archive (the names are listed in the log, or by the
decomp's `tools/extract_gamedata.py` as `files.txt`). It replaces the member whole, at any size. A file that
is not in the archive is added to it (`port_disc_add_member`: a row after the table's own, the count raised as the
game reads the table), which is how a new map comes in: `files/090.map`, a number the disc has not. The game has
room for 128 maps, but its save keeps a map's state (script flags, dead enemies, picked-up items) only for maps 0-44
and 90-116 (Game_WriteSaveImage), and the disc's maps are 0-44 and 95-116: a new map whose state should last is one
of 90-94. The table holds 2047 rows and the disc has 2001, so 46 can be added; past that a file
is reported and left out. KFTB (King's Field TrenchBroom) makes such maps.

**`trade.json`**: the trade screens' value tables (game/data/data.c's `trade_values_1`-`6`; `OpenTrade(N)` uses
table N, and tables 0-3 sell from `trade_stock_1`-`4`, which scripts can change):

```json
{ "tables": { "0": { "148": { "take": 40, "give": 10 }, "213": { "take": 900, "give": 300 } } } }
```

`take` is the gold it costs to take one from the stock list (0: it is not offered), `give` the gold one is worth
given from what the player owns (0: not taken). Later mods win. An item whose menu state (item_nam.prm) has bit 1
set is never traded. The tables are the game's memory, set when the mods are read: a save state keeps them as they
were when it was made.

**`text.json`**:

```json
{
  "messages": { "10": "Nothing happens", "3103": "Well now, someone made it all the way down here.\nThis is..." },
  "items":    { "7": "Healing Medicine" },
  "spells":   { "1": "Fireball" }
}
```

- `messages`: `font.txc`, by message id (the id the game passes to `Message_OpenBox` and `Message_ShowNotice`;
  docs/GAME_DATA.md in the decomp says which is which). Ids left out keep the game's own text.
- `items`: the names in `param/item_nam.prm`, by item number (at most 22 characters).
- `spells`: the names in `param/magic.prm`, by record number (at most 23 characters).

Text is UTF-8 and drawn with the US font: printable ASCII. `\n` starts a new line; the game breaks lines only
there (the menus word-wrap item and spell descriptions themselves), so a mod wraps its own text. `{num3}` is the
game's number argument (a 3-digit amount, as in "{num3} gold obtained"); `{numN}`, `{nN}` and `{cN}` are the
other codes of `Message_Format`. Typographic quotes, dashes and the ellipsis become their ASCII look-alikes;
anything else the font lacks is drawn as `?` (the log counts them).

The rebuilt `font.txc` must fit the game's room for it, 0x5FC00 bytes (from 0x1A0400 to the end of the 2 MB menu
heap); the US file takes 0x29994. The log says when it does not, and the messages are then left out.

## How it works

`port/platform/mods.c` reads the mods after `port_disc_open`. `files/` entries go straight to
`port_disc_replace_member`; text is applied to the member as it then stands (so a `files/font.txc` and a
`text.json` combine), rebuilt in memory and replaced the same way.

`port_disc_replace_member` (`port/platform/disc.c`) keeps the new contents in memory at sectors past the
disc's end. When anything reads KF4.DAT's table (the game's `File_LoadArchiveToc`, or the port's own readers),
the replaced rows' size and offset are changed in the copy read, so the game's `KF_File_Open` finds the new
contents there and `File_Read` reads them through `sceCdRead` like any other file. The game code is unchanged.

The log shows what was applied:

```
[mods] kf4-retranslation
[mods]   text.json: 1150 messages, 291 item names, 110 spell names
[mods] font.txc rebuilt: 167080 bytes (was 170388)
```

The game reads `font.txc` and the name tables into memory, so a save state keeps the text it was made with;
quick saves and the game's saves hold no text and don't depend on mods.

Tests: `mods_test` (tests/mods_test.c).

**The disc's own slips.** After the mods, `fix_disc_text` (port/platform/mods.c) puts right the US disc's
misspellings and grammar slips in `font.txc` (item, spell and gravestone text: "better then nothing", "Exceptional
crafted", "projectil", ...) and five item names in `param/item_nam.prm` ("Crystaline Blade", "Scared Plate",
"Lucky Pendent", ...). Each wrong text is matched as the game's codes, so a mod that replaces the message has its
own words and is left as it is. The log says how many: `[mods] the disc's text put right: 28 slips in the
messages, 5 item names`.

## Finer sign pictures

The signs, gravestones and inscriptions the player examines are pictures, `msg/mNNNN.tm2` (512 x 256, 4 or
8 bits a texel; `ui/splash.c`). A mod replaces one as any member (`files/msg/m0034.tm2`), and can give a finer
one beside it: `signs/m0034.png`, the same picture 2 to 8 times as wide and as tall (4: 2048 x 1024), 8 bits a
channel, not interlaced. The scene renderer draws the finer one in its place; the GS and the PC renderer draw the
game's, so a mod with a finer picture should give the 512 x 256 one too (made from it).

A finer picture goes with the picture it was made from: a mod's `signs/m0034.png` is used with that mod's own
`files/msg/m0034.tm2`, or with the disc's when the mod has none (`port_mods_find_with`). So a mod of finer pictures
for the disc's signs (kf4-signs) and a translation with its own signs and finer ones (kf4-retranslation) can both be
on: each sign shows the translation's when the translation replaces it, and the disc's sharpened otherwise, whatever
the mods' order.

How (`port/include/port/signs.h`, `port/platform/signs.c`): when the game reads a picture (`Splash_StateLoadImage`,
patched) the port keeps its number and a fingerprint of its texels; the scene renderer, making a 512 x 256 palette
texture for the GPU (`sampled_texture`), looks the fingerprint up and, when the mod whose picture is in use has a
`signs/mNNNN.png`, uses it, `finer` times as fine, as it does the sharper font's sheets. The PNG is read once (inflated
by the miniz libchdr brings). The log says so: `[signs] .../signs/m0034.png: 2048x1024, 4 times as fine`.
