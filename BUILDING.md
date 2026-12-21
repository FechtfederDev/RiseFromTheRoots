# Building from source

The game of Rise from the Roots is Return to the Roots (RttR) with the patch series from this repository applied. You
build it exactly like RttR, with a few extra CMake options. Players do not need this: the release package contains a
ready-built game ([release/README.md](release/README.md)).

## 1. Get the sources

The series applies to one pinned upstream commit, stored in [`rttr/UPSTREAM`](rttr/UPSTREAM). Use exactly that commit:
the network protocol compares revisions, and the patches are not guaranteed to apply anywhere else.

```bash
# next to your checkout of this repository (here: RiseFromTheRoots/)
git clone https://github.com/Return-To-The-Roots/s25client.git
cd s25client
git checkout "$(sed -n 's/^commit=//p' ../RiseFromTheRoots/rttr/UPSTREAM)"
git submodule update --init --recursive

# apply the series; git am needs an identity, any name will do
git -c user.name=builder -c user.email=builder@localhost am ../RiseFromTheRoots/rttr/patches/*.patch
```

`git am` stops at the first patch that does not apply. That only happens on a different upstream commit; check the
`git checkout` step.

## 2. Dependencies

The same as for RttR (see its README): a C++17 compiler (GCC or Clang), CMake, Boost (at least 1.71; 1.75 for the
capture mode), SDL2, SDL2_mixer, libcurl, bzip2, Lua 5.2, gettext, miniupnpc, libsamplerate and OpenGL headers. The mod
additionally needs zlib for the HD graphics loader. Fonts and `stb_truetype` come with the patch series.

On Fedora:

```bash
sudo dnf install gcc-c++ cmake ninja-build git boost-devel SDL2-devel SDL2_mixer-devel libcurl-devel bzip2-devel \
    gettext compat-lua-devel miniupnpc-devel libsamplerate-devel zlib-devel mesa-libGL-devel
```

## 3. Configure and build

```bash
mkdir build && cd build
cmake .. -G Ninja \
    -DCMAKE_BUILD_TYPE=Release \
    -DRTTR_REVISION="$(sed -n 's/^commit=//p' ../../RiseFromTheRoots/rttr/UPSTREAM)" \
    -DRTTR_BUILD_UPDATER=OFF -DBUILD_TESTING=OFF \
    -DRTTR_HD_ASSETS=ON -DRTTR_WORLD_LOOK=ON \
    -DRTTR_WATER_SHADER=ON -DRTTR_TERRAIN_SHADER=ON -DRTTR_LAVA_SHADER=ON \
    -DRTTR_GROUND_DECORATION=ON -DRTTR_SOFT_ROADS=ON
ninja -j3
```

The result is `build/bin/s25client`. Like RttR it needs the `DATA` and `GFX` folders of *The Settlers II* Gold Edition
in `build/share/s25rttr/S2/` (next to the file `put your S2-Installation in here`). The HD graphics come from the
setup ([release/README.md](release/README.md)); the game loads a package folder with `--hd <folder>`.

`-j3` keeps the build within 6 GB of memory; raise it if you have more RAM.

### CMake options of the mod

All options default to `OFF`, so a plain `cmake ..` builds RttR without the new look.

| Option | Release | Effect |
|---|---|---|
| `RTTR_HD_ASSETS` | ON | HD graphics packages (`--hd <folder>`), loads PNG with zlib |
| `RTTR_WORLD_LOOK` | ON | GLSL post-processing of the world; the shader features below are shown with it |
| `RTTR_WATER_SHADER` | ON | water surface as a shader |
| `RTTR_TERRAIN_SHADER` | ON | terrain surface as a shader (variation, soft transitions) |
| `RTTR_LAVA_SHADER` | ON | lava surface as a shader |
| `RTTR_GROUND_DECORATION` | ON | procedural grass, flowers, pebbles on the ground |
| `RTTR_SOFT_ROADS` | ON | rounded, soft-edged roads |
| `RTTR_CAPTURE_MODE` | OFF | control channel for automated tests (`--control <socket>`); needs zlib and Boost.JSON |

Other settings that matter:

| Setting | Why |
|---|---|
| `RTTR_REVISION=<commit from rttr/UPSTREAM>` | **Required for online play.** Without it CMake takes the git HEAD of your checkout (the last patch), and RttR servers and clients of the upstream version will reject you. |
| `RTTR_GRAPHICS_MOD_BUILD=<number>` | Build number shown in the menu footer. Default: the number of commits from `RTTR_REVISION` to `HEAD`. |
| `RTTR_ENABLE_WERROR=OFF` | Needed with GCC 16, which reports a false positive in `Loader.cpp`. |
| `BUILD_TESTING=ON` | Builds the tests (RttR's and the mod's, Boost.Test). Run them with `ctest`; some need a display (`xvfb-run`) and the `USER` variable set. |

## 4. Windows (cross-build)

The Windows package is cross-compiled on Linux with MinGW-w64 (Fedora packages `mingw64-gcc-c++`, `mingw64-boost`,
`mingw64-boost-static`, `mingw64-sdl2-compat`, `mingw64-SDL2_mixer`, `mingw64-zlib`, `mingw64-bzip2` and their
`-static` variants; libsamplerate and miniupnpc built statically from source). Same sources, same mod options as
above, plus:

```bash
cmake .. -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_TOOLCHAIN_FILE=/usr/share/mingw/toolchain-mingw64.cmake \
    -DRTTR_INCLUDE_DEVTOOLS=ON -DRTTR_USE_STATIC_BOOST=ON \
    -DCMAKE_CXX_FLAGS="-include cstdint -DMINIUPNP_STATICLIB" \
    -DCMAKE_CXX_STANDARD_LIBRARIES="-liphlpapi -lws2_32 -lole32 -luuid -lshell32" \
    -DRTTR_REVISION=... <mod options as above>
```

`-include cstdint` works around a missing include in an upstream submodule with GCC 16. Building natively with Visual
Studio as described in the RttR README should work too but is not tested.

The Windows package starts the setup and the game through two small launchers, `RiseFromTheRootsSetup.exe` and
`RiseFromTheRootsClient.exe`. Both come from one C file, [`release/windows/starter.c`](release/windows/starter.c),
built with MinGW-w64 (`-DRFR_SETUP` for the setup, `-DRFR_SPIEL` for the game) and linked only against Windows system
DLLs. The exact commands are in the header of that file.

## Checked

These steps were run on 2026-12-19 in a clean Fedora 44 container (GCC 16.2): fresh upstream clone, `git am` of the
whole series, configure and build with the release options above, `-j3`, 6 GB memory limit. `s25client --version`
reports the upstream revision, and `s25client --list-switches` of that build matches
[`rttr/register.json`](rttr/register.json).
