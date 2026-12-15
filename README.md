# HoMM3Studio4Majesty

A standalone Python 3.12–3.14 (tested on 3.13) + PySide6 modding studio and Quest Pack builder for **Majesty Gold HD (Northern Expansion / MX)** that brings Heroes of Might & Magic III sprites, artifacts, heroes, monsters, spells, and custom Photoshop/After Effects animations into Majesty through quests.

It's currently quite barebones, but it will be updated with more features and hopefully some nice playable quests in not too long. Will also look into compatibility with openregent and mod managers etc. Until then, enjoy! 

## Copyright & Game Assets Notice

**No game archives or extracted game assets are distributed** in this repository.
End users supply their own local installations of:
- **Majesty Gold HD** (with the official `SDK\Gplbcc.exe`)
- **Heroes of Might & Magic III Complete** (`.lod` / `.def`) and/or **HoMM3 HD Edition** (`.pak`)

Project definitions (`*.project.json`) store only asset names, stats, and quest recipes — never extracted game assets. Built-in art-leak checks refuse to package `.cam`, `.lod`, `.def`, `.pak`, `.bcd`, `.q`, or `settings.local.json`.

> Not affiliated with or endorsed by Ubisoft, Paradox Interactive, or the rights holders of *Heroes of Might & Magic III* and *Majesty*. All trademarks belong to their respective owners.

## Features

- **Unified Asset Browser:** Preview HoMM3 `.lod`/`.def`, HD `.pak`, and Majesty `.cam` sprites with timeline scrubbing, 8-direction turntable, draggable anchor/footprint, and 256-color `SPLT` palette inspection.
- **PS / AE Animation Round-Trip:** Export and re-import PNG frame sequences, Sprite Sheet + JSON, and Layered PSD (`Overlay`, `Picture`, `Shadow`, `Guides`) with automatic 247-color quantization.
- **Content Editors:** Custom buildable buildings, guilds/embassies, lairs, monsters, bosses, recruitable heroes, special/shop items (`TransferScript`), overlays/projectiles, hero/monster `Actions`, and sovereign spell overrides.
- **Quest Editor & Builder:** Map `.q` template selection + `RGSeditor.exe` launcher, building restrictions, timed/repeating enemy waves, victory objectives, localized strings, `Gplbcc.exe` compilation, safe installation to `Documents\My Games\MajestyHD\Quests\`, and clean public-release `.zip` packaging.

## Included Quests

- **`projects/HoMM3BladeQuest.project.json` — *HoMM3 Quest: The Blade of Armageddon***
  - 4 playable embassies (Castle, Rampart, Tower, Conflux) and 5 hostile faction strongholds (Inferno, Necropolis, Dungeon, Stronghold, Fortress).
  - 6 HoMM3 spells (*Death Ripple*, *Lightning Bolt*, *Bless*, *Cure*, *Fireball*, *Frost Ring*), 7 HoMM3 artifacts, hero & enemy gravestones, and a 3-act finale against Xeron for Armageddon's Blade.
- **`projects/HoMM3AllFactions.project.json` — *HoMM3 All Factions: Clash of Erathia***
  - All 9 Heroes III towns and 18 hero classes in an open sandbox template.

Build & install **The Blade of Armageddon** in one command (requires your local Majesty Gold HD and HoMM3 installations configured):
```powershell
.\.venv\Scripts\python.exe -m homm3studio4majesty build projects\HoMM3BladeQuest.project.json --install
```

## Screenshots

### 1. Unified Asset Browser
Browse HoMM3 `.lod`/`.def`, HoMM3 HD `.pak`, and Majesty `.cam` sprites with timeline scrubbing, 8-direction turntable, draggable anchor/footprint, and 256-color `SPLT` palette inspection.

![Unified Asset Browser](Screenshots/AssetBrowser.png)

### 2. Photoshop / After Effects Round-Trip
Export and re-import PNG frame sequences, Sprite Sheets + JSON, and Layered PSDs (`Overlay`, `Picture`, `Shadow`, `Guides`) with automatic 247-color quantization.

![PS / AE Round-Trip Export](Screenshots/Import1.png)
![PS / AE Round-Trip Import](Screenshots/Import2.png)

### 3. Buildings & Lairs Editor
Author custom buildable player buildings, guilds/embassies, and monster lairs with footprint fitting and damage/build stages.

![Buildings & Lairs Editor](Screenshots/Buildings_Lairs.png)

### 4. Units & Heroes Editor
Configure custom enemies, bosses, and recruitable heroes using HoMM3 map-hero sprites or custom 8-direction sheets.

![Units & Heroes Editor](Screenshots/UnitsHeroes.png)

### 5. Special Items Editor
Create inventory artifacts with `TransferScript` attribute bonuses, spell grants, and HoMM3 artifact icons/map sprites.

![Special Items Editor](Screenshots/SpecialItems.png)

### 6. Spells & Effects Editor
Convert HoMM3 spell animations or custom sequences into Majesty overlays, projectiles, `Actions.xml` spells, and sovereign spell overrides.

![Spells & Effects Editor](Screenshots/SpellsEffects.png)

### 7. Build, Install & Public Release Packager
Validate against SDK rules, inspect generated XML/GPL, compile with `Gplbcc.exe`, install safely to Majesty, and package art-free `.zip` releases.

![Build & Package](Screenshots/BuildPackage.png)

## Easy Installer (No Terminal Required)

- **Portable `.exe` (no Python needed):** Download `HoMM3QuestInstaller_Windows.zip` from GitHub Releases, unzip it anywhere, and double-click **`HoMM3QuestInstaller.exe`**. Confirm your **Majesty Gold HD**, **HoMM3 Complete**, and **Majesty Quests** folders (all auto-detected for common Windows/Steam/GOG/OneDrive paths) and click **Install Quest to Majesty** — or click **Open Full Studio** to launch the full modding studio without Python.
- **From source:** Double-click **`Install_Armageddons_Blade.bat`** or **`LaunchStudio.bat`** (requires Python 3.12–3.14) to set up `.venv` automatically on first run.
- To build the portable installer `.exe` yourself, run `.\BuildInstallerExe.bat`.

Then launch **Majesty Gold HD → The Northern Expansion → Single Player → Downloadable Quests**.

## Quick Start (Full Studio & CLI)

1. Create a Python 3.12–3.14 virtual environment (e.g., Python 3.13) and install dependencies:
   ```powershell
   py -3.13 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install --upgrade pip
   .\.venv\Scripts\python.exe -m pip install -e ".[dev]"
   ```
2. Launch the Studio UI:
   - Double-click `LaunchStudio.bat`, or run:
     ```powershell
     .\.venv\Scripts\python.exe -m homm3studio4majesty gui
     ```
3. Configure your local Majesty and HoMM3 paths via **File -> Local Paths & Settings...** (saved locally in `settings.local.json`, which is gitignored).
4. CLI usage:
   - Build & install a project: `.\.venv\Scripts\python.exe -m homm3studio4majesty build projects\<quest>.project.json --install`
   - Package a clean release zip: `.\.venv\Scripts\python.exe -m homm3studio4majesty package projects\<quest>.project.json --out release.zip`
   - Or, inside a packaged release zip, run `Install.bat`.

## Building the Standalone `.exe`

To build a portable Windows executable (no Python required for end users):
```powershell
.\BuildExe.bat
```
This outputs `dist\HoMM3Studio4Majesty\HoMM3Studio4Majesty.exe` (100% art-free; `settings.local.json`, `local_builds\`, and `exports\` are stored next to the `.exe` when launched).

