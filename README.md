<p align="center">
  <img width="700" alt="Holyland logo" src="port/ui/art/holyland.png" />
</p>

***

[![Release](https://img.shields.io/github/v/release/Voicedrew11/holyland?include_prereleases)](https://github.com/Voicedrew11/holyland/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/Voicedrew11/holyland/total)](https://github.com/Voicedrew11/holyland/releases)
[![Discord](https://img.shields.io/discord/1553561882843947149?label=Discord&logo=discord&logoColor=white&color=5865F2)](https://discord.gg/R4EKCs8RWH)

<a href="https://recomplauncher.com/game/holyland"><picture><source media="(prefers-color-scheme: dark)" srcset="https://recomplauncher.com/assets/press/launcher/badge-light.svg"><img alt="Get it on RecompLauncher" src="https://recomplauncher.com/assets/press/launcher/badge-dark.svg" height="48"></picture></a>

Holyland is a native PC port of King's Field: The Ancient City (*King's Field IV*), built from the [kfiv-decomp](https://github.com/Voicedrew11/kfiv-decomp) decompilation of the PlayStation 2 game.

## About this fork

This is a personal fork of [Voicedrew11/holyland](https://github.com/Voicedrew11/holyland) for tinkering. It has no releases of its own; get the game from the upstream project. On top of upstream, it makes the game itself feel less like a PS2 game on a PC:

- **Keyboard first:** every game action can be bound, two keys each, and the game's own Key Config is a keyboard screen when no controller is plugged in. Clashing keys are marked. The menus' button hints show your keys. Options and keys are kept with your settings, not with each save.
- **Title and quitting:** no PRESS START screen. There is a Quit line on the title, and System > Quit can go to the title or the desktop. The brightness screen only shows before your first game. The ending and staff roll can be skipped.
- **Saves:** five save slots instead of three, and the messages speak of the save folder instead of the memory card.
- **Settings:** no Sound (stereo/mono) line, and Vibration only with a controller.
- **Depth:** the exact depth (Graphics > Depth > High) is unlocked and the default. It clears most of the z-fighting the PS2's coarse depth shows at high resolutions, for well under a millisecond a frame on a desktop GPU. Some fights remain, and the PS2 renderer shows them too.
- **Gameplay Changes:** one switch, in the game's Settings and the player menu, that turns every change to how the game plays back to the original game's at once: Move Speed, Run Stamina Cost and Stamina Recovery (new here), the combat tuning, the conveniences, the Quick Slots and the cheats.

## Features

- Widescreen support (16:9, 16:10, 21:9, 32:9, or the shape of your screen)
- Internal resolution up to 8x
- Anti-aliasing (FXAA, SMAA, SMAA T2x)
- Anisotropic filtering
- 60+ fps, up to unlocked
- Adjustable field of view and draw distance
- Sharp font
- Quick save and quick load anywhere
- Automap and minimap
- Extended stats (durability, ailment timers, hit log, enemy health bars)
- Hands and hotkeys for weapons, spells and items
- Keyboard and mouse support
- Modern Twin-stick FPS controls
- Adjustable game speed
- Launcher with update notices
- Dozens of other little features

## Status

Game can be played from start to finish.

There are known issues with z-fighting. The reason we haven't addressed it is because all solutions we have came up with are extremely computationally expensive. We will figure something proper out in the future.

## Requirements

A dump of the North American PlayStation 2 release (`SLUS-20318`) in `.iso` or `.chd` format.
