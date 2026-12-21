# Architecture

Rise from the Roots is a layer on top of [Return to the Roots](https://github.com/Return-To-The-Roots/s25client)
(RttR), not a fork that drifts away from it. This page explains the three parts, how a graphic gets from the recipe
into the game, the rules every change follows, and what is still unfinished.

## Three parts

| Part | Where | Language | What it does |
|---|---|---|---|
| **Game** | [`rttr/patches/`](rttr/patches/) on top of RttR at [`rttr/UPSTREAM`](rttr/UPSTREAM) | C++17, GLSL | Renderer extensions, HD graphics loader, shaders, interface theme, map views. Built like RttR ([BUILDING.md](BUILDING.md)). |
| **Core** | [`kern_rfr/`](kern_rfr/) | Python (standard library, numpy, Pillow) | Recognises the player's copy of *The Settlers II*, reads its archives, drives the image model, post-processes and checks every graphic, writes the HD package. Shared by the setup and the asset converter. |
| **Setup** | [`release/`](release/) | Python, HTML | Command line and browser interface around the core: system check, model licences, progress, import and export of finished sets. Player documentation in [release/README.md](release/README.md). |

The game never imports Python and the core never links against the game: they meet only in the files described under
*Contracts*. The core does not import the setup or any development tooling.

## Data flow

```
recipe (deploy/)            player's copy of The Settlers II (DATA, GFX)
      \                      /
       setup + core  ── image model, run locally (FLUX.2-klein)
            │                └─ quality check per graphic against the recipe's target values
            ▼
   HD package  spiel/hd/<set>/hd.json + PNG files
            ▼
   game  --hd  ── loads per graphic (archive, index), falls back to the original sprite
            ▼
   F5 new/original look (display only)
```

1. **Recipe.** For every graphic the recipe stores the model with a pinned revision, prompt (from the prompt database
   `deploy/promptdb/`), seed, post-processing and the target values of the quality metrics. It contains no pixels.
2. **Setup.** It verifies the player's game copy against a list of known hashes, extracts the sprites with its own
   archive reader, downloads the models after showing their licences, computes each graphic and checks it. A failed
   graphic is simply left out. The run can be interrupted and resumed. Winter variants, loading screens and ground
   textures are derived in the same run.
3. **HD package.** One folder per graphics set with `hd.json` and PNG layers (image, player colour mask, shadow) at a
   fixed factor of the original size.
4. **Game.** The loader replaces graphics one by one. Logical size and origin always come from the original sprite; the
   HD texture only adds pixels. Original and HD textures stay loaded together, so switching is instant.

## Invariants

- **Game logic untouched.** No change to game logic, synchronisation, savegame, replay or network format. The build
  is configured with the pinned upstream revision (`RTTR_REVISION`), so the client can join games with the unmodified
  RttR client of that version.
  Variants of a graphic are chosen by a hash of map position and graphic, never by the game's random generator.
- **Everything new behind switches.** Every feature has an entry in one switch register. Without the mod's packages
  every switch that would act on its own defaults to the original; the recommended look applies only when a package is
  loaded. All CMake options of the mod default to `OFF`.
- **Fallback per sprite and per feature.** A graphic without an HD version is drawn from the original texture. A
  shader feature that fails (missing GL capability, compile error, incomplete framebuffer) reports itself to the
  register and falls back to the original renderer for that feature and everything that depends on it.
- **One switch for players.** The main switch "New look" (options menu and F5) turns the whole new look on and off.
  Individual switches exist for development only (developer menu F6).

## Building blocks of the game code

The mod lives in `libs/s25main/graphicsMod/` plus a few files next to it (HD loader, texture packs, settings window).
Each file belongs to exactly one building block. A block may include only blocks above it in this table:

| Block | Modules (examples) | Task | Modules | Lines |
|---|---|---|---|---|
| core | `core/` (own CMake target, no RttR includes) | GL helpers and RAII, post-processing chain, shader loader, fallback, profiler, noise | 24 | 6,274 |
| register | `Register`, `*/switches.inc`, `ModKeys`, `NewLook` | switches, settings section, developer menu model, keys, main switch | 11 | 3,429 |
| frame | `FrameContext`, `Pass`, `GBuffer`, `MaskBatch` | frame context, ordered pass list, masks, G-buffer, game time | 11 | 4,416 |
| terrain | `TerrainSurface`, `GroundDecoration`, `SoftRoads`, `LavaSurface` | ground, roads, mountains, snow, lava, ground decoration | 38 | 16,949 |
| water | `WaterSurface`, `WaterWaves`, `ShoreDistance` | water surface, shores, waves, reflections | 10 | 6,097 |
| light | `CastShadow`, `ObjectShadow`, `WallLight`, `Fire` | light, shadows, fire and smoke, colour balance | 12 | 7,527 |
| sprites | `ForestWind`, `MillSails`, `OverlayFont`; `hd/`, `texturePacks/` | HD sprites, texture packs, wind and timing of sprites | 6 | 1,606 (+3,620 outside) |
| ui | `UiTheme`, `UiMenuTree`, `UiLoadingScreen`, `SmoothZoom` | interface theme, menus, loading screen, smooth zoom | 37 | 16,152 |
| farview | `FarViewRenderer`, `FarViewEconomy`, `FarViewMilitary`, `MapLook` | map look when zoomed out, map views with their windows | 37 | 15,767 |
| adapter | `TerrainHook`, `WorldViewHook`, `SpriteHook`, `ObjectHook` | entry points called by RttR, sets the frame context | 9 | 7,497 (+978 outside) |

"Outside" counts the mod's own files next to `graphicsMod/`. The control channel (`CaptureControl`, `CaptureMask`,
2,686 lines) sits beside the adapter and serves automated testing only.

The four families (terrain, water, light, sprites) never include each other. When a lower block needs something from
a higher one, it declares a small `…Hooks` struct of function pointers that the adapter fills at link time. RttR calls
the mod only through narrow hooks with a fallback to the original code path: the terrain renderer calls only
`TerrainHook`, the world view only `worldViewHook`, bitmap drawing `spriteHook`, windows and controls
`uiTheme::draw*` (returning `false` lets RttR draw the original).

## Contracts

| Contract | File | Written by | Read by |
|---|---|---|---|
| Recipe | `deploy/pakete/<set>/`, `deploy/promptdb/` | development tooling | setup and core |
| HD package | `hd.json` + PNG layers, version 1 | core | game (`hd/HdAssets`) |
| Switch register | [`rttr/register.json`](rttr/register.json), exported by `s25client --list-switches` | game | development tooling, reviews of a patch series |
| Settings | section `[graphics_mod]` in RttR's `CONFIG.INI`, ignored by the original client | game | game |
| Control channel | `--control <socket>`: get and set any registered switch, screenshots and masks | game, only built with `RTTR_CAPTURE_MODE` | automated tests |

The control channel exists for automated, reproducible testing (fixed scenes, camera paths, image metrics). It is not
compiled into builds without `RTTR_CAPTURE_MODE` and does nothing unless the game is started with `--control`.

## Measured figures

Measured on 2026-12-19 on the code of v0.1 (upstream `ae98f3f48`) with the project's architecture analysis:

- **Upstream footprint:** 95 RttR files changed, +2,284 / −323 lines; 44 of them call into the mod (235 lines).
- **Mod code:** 389 files with 85,714 lines in `graphicsMod/`, plus 34 own files with 10,482 lines next to it.
- **Include cycles:** 0. **Violations of the block order:** 0. **C++20 constructs** (upstream uses C++17): 0.
- **Switch register:** 326 entries: 274 accepted, 47 prototypes, 5 diagnostic.
- **Tests:** 136 new test files with 37,772 lines (Boost.Test, about 1,170 test cases), counted on the applied patch
  series.

## Known debts

We prefer to list these openly:

- **Patch series.** The series in `rttr/patches/` grew in many small steps and still carries iteration history. It is
  being condensed into one patch per building block or feature.
- **Large files and singletons.** A few files exceed 1,000 lines (largest: `hd/HdAssets.cpp` with 2,265), and 51
  function-local singletons hold feature state. Both are bounded by ratchets and are reduced step by step.
- **Folders.** 124 files still sit flat in `graphicsMod/` instead of a folder per block; the `light/` and `sprites/`
  folders hold only shaders and switch tables so far.
- **Prototype switches.** 47 switches are prototypes that wait for a decision: keep and harden, or remove.
- **RttR headers outside the adapter.** Only `core/` is free of RttR headers by construction (separate CMake target);
  for `terrain/` a check keeps it that way. The interface and the map views still read RttR types directly.
- **Python code.** `kern_rfr/` and `release/` use German identifiers and comments and have no SPDX headers yet.
- **Smaller graphics cards.** Version 0.1 converts with FLUX only (8 GB VRAM or more). A set for smaller cards is
  planned for a later version as a module of its own on top of `kern_rfr/`.
- **Development tooling.** Recipes, quality metrics, reference scenes and the release package are produced by internal
  development tooling (build and test automation, image metrics, asset pipeline). It is not part of this repository
  and will be published later as a separate, cleaned-up project.
