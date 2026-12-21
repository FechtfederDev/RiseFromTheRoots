# Third-party components and licences

Rise from the Roots builds on Return to the Roots and uses the third-party components listed here. Nothing in this
repository or in the release package is derived from the original game data of *The Settlers II*; the setup produces
the HD graphics on the player's own computer from the player's own copy of the game. Model weights and generated images
are never distributed.

## In the game

| Component | Version and source | Licence | Use |
|---|---|---|---|
| Return to the Roots | [github.com/Return-To-The-Roots/s25client](https://github.com/Return-To-The-Roots/s25client), commit pinned in `rttr/UPSTREAM` | GPL-2.0-or-later | The game this project extends (patch series `rttr/patches/`) |
| stb_truetype.h (Sean Barrett) | v1.26, [github.com/nothings/stb](https://github.com/nothings/stb), commit f58f558c120e9b32c217290b80bad1a0729fbb2c | MIT or Public Domain (Unlicense), used under MIT | Rasterises the fonts of the new user interface into glyph atlases (vendored as `external/stb/` in the fork) |
| Libertinus Serif Display Regular (The Libertinus Project Authors) | 7.051, [github.com/alerque/libertinus](https://github.com/alerque/libertinus) | SIL Open Font License 1.1, shipped unmodified, licence text `data/RTTR/fonts/OFL.txt` in the fork | Titles of the new user interface |
| Inter Regular (The Inter Project Authors) | 4.001, [github.com/rsms/inter](https://github.com/rsms/inter) | SIL Open Font License 1.1, shipped unmodified | Body text of the new user interface |
| Source Sans 3 Regular (Adobe) | [github.com/adobe-fonts/source-sans](https://github.com/adobe-fonts/source-sans), branch release | SIL Open Font License 1.1, licence text [release/licenses/OFL-SourceSans3.txt](../release/licenses/OFL-SourceSans3.txt) | Pre-rendered glyph atlas for the texts above buildings |
| Noto Sans Regular (Google, Noto Project) | [notofonts.github.io](https://notofonts.github.io), repository [github.com/notofonts/notofonts.github.io](https://github.com/notofonts/notofonts.github.io) | SIL Open Font License 1.1 | Alternative font for the glyph atlas above buildings (generated locally, not shipped) |
| Logo "Return to the Roots" (Settlers Freaks) | `data/RTTR/assets/base/logo.bmp` of the upstream repository | GPL-2.0-or-later (upstream `.reuse/dep5`, Copyright 2005–2021 Settlers Freaks) | Word mark on the start screen of the new user interface, crediting the free remake |
| Paw print "Attila" | `data/RTTR/dedication/paw.png` in the fork | GPL-2.0-or-later, Copyright The authors of Rise from the Roots | Dedication on the start screen |
| Maps of the bundled savegames | Map repository of Return to the Roots (`data/RTTR/MAPS`) | GPL-3.0 | Five savegames of AI matches shipped with the release |

## Libraries in the release

The release contains these libraries next to the game or linked into it. All are free and may be used in a game under the
GPL-2.0-or-later. The complete licence text of each one is in the package, in the folder of its name; `game/licenses/LICENSES.txt`
lists the files and the address of the source code. Libraries under the LGPL (glibc and libquadmath in the Linux release) are
shared libraries and can be replaced by your own build. `iconv.dll` of the Windows release is win-iconv, not GNU libiconv.

<!-- libraries -->
**Windows release, `game/licenses/`**

| Library | Version | Licence | Origin of the licence texts |
|---|---|---|---|
| Return to the Roots with the changes of Rise from the Roots | 0.1 | GPL-2.0-or-later; parts under BSL-1.0 (MD5 code, LocaleInfo, kaguya), CC0-1.0 (glad, music) and MIT (Khronos header); maps and chronicles GPL-3.0-or-later; fonts OFL-1.1 (RTTR/fonts/OFL.txt) | source tree of the game, LICENSE (GPL-2.0.txt); source tree of the game, LICENSES (LICENSES); source tree of the game, external/kaguya/LICENSE_1_0.txt (kaguya-LICENSE_1_0.txt); licence comment of external/glad/OpenGL2.0/include/KHR/khrplatform.h (khrplatform-LICENSE.txt) |
| stb_truetype | 1.26 | MIT or public domain, used under MIT | end of external/stb/stb_truetype.h (LICENSE.txt) |
| SDL2 (sdl2-compat) | 2.32.72 | Zlib; bundled headers MIT and Apache-2.0 | package mingw64-sdl2-compat 2.32.72 of Fedora 44 (LICENSE.txt); source tree of the game, LICENSES/Apache-2.0.txt (Apache-2.0.txt); copyright comments of the third-party parts, https://github.com/libsdl-org/sdl2-compat/tree/release-2.32.72 (NOTICES.txt) |
| SDL3 | 3.4.16 | Zlib; bundled parts BSD-3-Clause (hidapi, yuv2rgb), MIT, Apache-2.0 (Khronos headers) and public domain | package mingw64-SDL3 3.4.16 of Fedora 44 (LICENSE.txt); source tree of the game, LICENSES/Apache-2.0.txt (Apache-2.0.txt); copyright comments of the third-party parts, https://github.com/libsdl-org/SDL/tree/release-3.4.16 (NOTICES.txt); https://github.com/libsdl-org/SDL/tree/release-3.4.16/src/hidapi/LICENSE.txt (hidapi-LICENSE.txt); https://github.com/libsdl-org/SDL/tree/release-3.4.16/src/hidapi/LICENSE-bsd.txt (hidapi-LICENSE-bsd.txt); https://github.com/libsdl-org/SDL/tree/release-3.4.16/src/hidapi/LICENSE-orig.txt (hidapi-LICENSE-orig.txt); https://github.com/libsdl-org/SDL/tree/release-3.4.16/src/video/yuv2rgb/LICENSE (yuv2rgb-LICENSE.txt) |
| SDL2_mixer | 2.8.1 | Zlib; built-in decoders: dr_flac (public domain or MIT-0), minimp3 (CC0-1.0), stb_vorbis (MIT or public domain), TiMidity (GPL, LGPL or Artistic License, see timidity-README.txt) | package mingw64-SDL2_mixer 2.8.1 of Fedora 44 (LICENSE.txt); https://github.com/libsdl-org/SDL_mixer/tree/release-2.8.1/src/codecs/dr_libs/LICENSE (dr_libs-LICENSE.txt); https://github.com/libsdl-org/SDL_mixer/tree/release-2.8.1/src/codecs/minimp3/LICENSE (minimp3-LICENSE.txt); https://github.com/libsdl-org/SDL_mixer/tree/release-2.8.1/src/codecs/timidity/COPYING (timidity-COPYING.txt); https://github.com/libsdl-org/SDL_mixer/tree/release-2.8.1/src/codecs/timidity/README (timidity-README.txt); end of https://github.com/libsdl-org/SDL_mixer/tree/release-2.8.1/src/codecs/stb_vorbis/stb_vorbis.h (stb_vorbis-LICENSE.txt) |
| Boost | 1.78.0 | BSL-1.0 | https://github.com/boostorg/boost/blob/boost-1.78.0/LICENSE_1_0.txt (LICENSE_1_0.txt) |
| ICU | 77.1 | Unicode-3.0; bundled parts BSD-2-Clause, BSD-3-Clause and others, all in the text | package mingw64-icu 77.1 of Fedora 44 (LICENSE.txt) |
| GCC runtime libraries | 16.2.1 | GPL-3.0-or-later with GCC Runtime Library Exception 3.1 | package mingw64-libgcc 16.2.1 of Fedora 44 (COPYING.txt, COPYING.LIB.txt, COPYING.RUNTIME.txt, COPYING3.txt, COPYING3.LIB.txt) |
| mingw-w64 runtime and winpthreads | 13.0.0 | ZPL-2.1, MIT, BSD-3-Clause and public domain (the runtime start code is part of every program and DLL) | package mingw64-winpthreads 13.0.0 of Fedora 44 (COPYING.txt, DISCLAIMER.txt, DISCLAIMER.PD.txt); https://github.com/mingw-w64/mingw-w64/blob/v13.0.0/COPYING.MinGW-w64-runtime/COPYING.MinGW-w64-runtime.txt (COPYING.MinGW-w64-runtime.txt); https://github.com/mingw-w64/mingw-w64/blob/v13.0.0/mingw-w64-libraries/winpthreads/COPYING (winpthreads-COPYING.txt) |
| libogg | 1.3.3 | BSD-3-Clause | package mingw64-libogg 1.3.3 of Fedora 44 (COPYING.txt) |
| libvorbis | 1.3.7 | BSD-3-Clause | package mingw64-libvorbis 1.3.7 of Fedora 44 (COPYING.txt) |
| FLAC | 1.4.3 | BSD-3-Clause | package mingw64-flac 1.4.3 of Fedora 44 (COPYING.Xiph.txt) |
| Opus | 1.6 | BSD-3-Clause and BSD-2-Clause | package mingw64-opus 1.6 of Fedora 44 (COPYING.txt) |
| opusfile | 0.12 | BSD-3-Clause | package mingw64-opusfile 0.12 of Fedora 44 (COPYING.txt) |
| Lua | 5.2.1 | MIT | end of src/lua.h in https://www.lua.org/ftp/lua-5.2.1.tar.gz (LICENSE.txt) |
| zlib | 1.3.2 | Zlib | https://github.com/madler/zlib/blob/v1.3.2/LICENSE (LICENSE.txt) |
| bzip2 | 1.0.8 | bzip2-1.0.6 (BSD-style) | file LICENSE of https://sourceware.org/git/bzip2.git, tag bzip2-1.0.8 (LICENSE.txt) |
| win-iconv | 0.0.10 | public domain | https://github.com/win-iconv/win-iconv/blob/v0.0.10/readme.txt (readme.txt) |
| libsamplerate | 0.2.2 | BSD-2-Clause | https://github.com/libsndfile/libsamplerate/blob/15c392d47e71b9395a759544b3818a1235fe1a1d/COPYING (COPYING.txt) |
| miniupnpc | 2.2.8 | BSD-3-Clause | https://github.com/miniupnp/miniupnp/blob/miniupnpc_2_2_8/miniupnpc/LICENSE (LICENSE.txt) |

**Linux release, `game/licenses/`**

| Library | Version | Licence | Origin of the licence texts |
|---|---|---|---|
| Return to the Roots with the changes of Rise from the Roots | 0.1 | GPL-2.0-or-later; parts under BSL-1.0 (MD5 code, LocaleInfo, kaguya), CC0-1.0 (glad, music) and MIT (Khronos header); maps and chronicles GPL-3.0-or-later; fonts OFL-1.1 (RTTR/fonts/OFL.txt) | source tree of the game, LICENSE (GPL-2.0.txt); source tree of the game, LICENSES (LICENSES); source tree of the game, external/kaguya/LICENSE_1_0.txt (kaguya-LICENSE_1_0.txt); licence comment of external/glad/OpenGL2.0/include/KHR/khrplatform.h (khrplatform-LICENSE.txt) |
| s25edit (map editor of Return to the Roots) with SGE, commit | 0b50cd3e4d68 | GPL-3.0-or-later; SGE library LGPL-2.1-or-later | source tree of the game, external/s25edit/LICENSES/GPL-3.0-or-later.txt (GPL-3.0-or-later.txt); source tree of the game, external/s25edit/SGE/LICENSE (SGE-LGPL-2.1.txt) |
| stb_truetype | 1.26 | MIT or public domain, used under MIT | end of external/stb/stb_truetype.h (LICENSE.txt) |
| SDL2 (sdl2-compat) | 2.32.74 | Zlib; bundled headers MIT and Apache-2.0 | package sdl2-compat 2.32.74 of Fedora 44 (LICENSE.txt); source tree of the game, LICENSES/Apache-2.0.txt (Apache-2.0.txt); copyright comments of the third-party parts, https://github.com/libsdl-org/sdl2-compat/tree/release-2.32.74 (NOTICES.txt) |
| SDL3 | 3.4.20 | Zlib; bundled parts BSD-3-Clause (hidapi, yuv2rgb), MIT, Apache-2.0 (Khronos headers) and public domain | package SDL3 3.4.20 of Fedora 44 (LICENSE.txt); source tree of the game, LICENSES/Apache-2.0.txt (Apache-2.0.txt); copyright comments of the third-party parts, https://github.com/libsdl-org/SDL/tree/release-3.4.20 (NOTICES.txt); https://github.com/libsdl-org/SDL/tree/release-3.4.20/src/hidapi/LICENSE.txt (hidapi-LICENSE.txt); https://github.com/libsdl-org/SDL/tree/release-3.4.20/src/hidapi/LICENSE-bsd.txt (hidapi-LICENSE-bsd.txt); https://github.com/libsdl-org/SDL/tree/release-3.4.20/src/hidapi/LICENSE-orig.txt (hidapi-LICENSE-orig.txt); https://github.com/libsdl-org/SDL/tree/release-3.4.20/src/video/yuv2rgb/LICENSE (yuv2rgb-LICENSE.txt) |
| SDL2_mixer | 2.8.2 | Zlib; built-in decoders: dr_flac (public domain or MIT-0), minimp3 (CC0-1.0), stb_vorbis (MIT or public domain), TiMidity (GPL, LGPL or Artistic License, see timidity-README.txt) | package SDL2_mixer 2.8.2 of Fedora 44 (LICENSE.txt); https://github.com/libsdl-org/SDL_mixer/tree/release-2.8.2/src/codecs/dr_libs/LICENSE (dr_libs-LICENSE.txt); https://github.com/libsdl-org/SDL_mixer/tree/release-2.8.2/src/codecs/minimp3/LICENSE (minimp3-LICENSE.txt); https://github.com/libsdl-org/SDL_mixer/tree/release-2.8.2/src/codecs/timidity/COPYING (timidity-COPYING.txt); https://github.com/libsdl-org/SDL_mixer/tree/release-2.8.2/src/codecs/timidity/README (timidity-README.txt); end of https://github.com/libsdl-org/SDL_mixer/tree/release-2.8.2/src/codecs/stb_vorbis/stb_vorbis.h (stb_vorbis-LICENSE.txt) |
| Boost | 1.90.0 | BSL-1.0 | package boost-atomic 1.90.0 of Fedora 44 (LICENSE_1_0.txt) |
| ICU | 77.1 | Unicode-3.0; bundled parts BSD-2-Clause, BSD-3-Clause and others, all in the text | package libicu 77.1 of Fedora 44 (LICENSE.txt) |
| GCC runtime libraries | 16.2.1 | GPL-3.0-or-later with GCC Runtime Library Exception 3.1 | package libgcc 16.2.1 of Fedora 44 (COPYING.txt, COPYING.LIB.txt, COPYING.RUNTIME.txt, COPYING3.txt, COPYING3.LIB.txt) |
| libquadmath | 16.2.1 | LGPL-2.1-or-later | package libquadmath 16.2.1 of Fedora 44 (COPYING.LIB.txt) |
| glibc | 2.43 | LGPL-2.1-or-later; other parts see glibc/LICENSES.txt | package glibc 2.43 of Fedora 44 (LICENSES.txt, COPYING.LESSERv2.txt, COPYINGv2.txt, COPYINGv3.txt) |
| liblzma (XZ Utils) | 5.8.2 | 0BSD | package xz-libs 5.8.2 of Fedora 44 (COPYING.txt) |
| zstd | 1.5.7 | BSD-3-Clause (or GPL-2.0-only), used under BSD-3-Clause | package libzstd 1.5.7 of Fedora 44 (LICENSE.txt, COPYING.txt) |
| zlib-ng | 2.3.3 | Zlib | https://github.com/zlib-ng/zlib-ng/blob/2.3.3/LICENSE.md (LICENSE.md) |
| Lua | 5.1.5 | MIT | file COPYRIGHT of https://www.lua.org/ftp/lua-5.1.5.tar.gz (COPYRIGHT.txt) |
| bzip2 | 1.0.8 | bzip2-1.0.6 (BSD-style) | package bzip2-libs 1.0.8 of Fedora 44 (LICENSE.txt) |
| libsamplerate | 0.2.2 | BSD-2-Clause | package libsamplerate 0.2.2 of Fedora 44 (COPYING.txt) |
| miniupnpc | 2.3.3 | BSD-3-Clause | package miniupnpc 2.3.3 of Fedora 44 (LICENSE.txt) |

**Embedded Python of the Windows release, `python/licenses/`**

| Library | Version | Licence | Origin of the licence texts |
|---|---|---|---|
| Python (embedded distribution) | 3.14.11 | PSF-2.0; bundled parts: OpenSSL and libffi, bzip2, Zstandard (LICENSE.txt), expat, mpdecimal, mimalloc (license.rst), HACL* (MIT), zlib-ng (Zlib), libtommath, liblzma and SQLite (public domain), Microsoft Visual C++ runtime (LICENSE.txt) | https://github.com/python/cpython/blob/v3.14.11/Doc/license.rst (license.rst); beginning of https://github.com/python/cpython/blob/v3.14.11/Modules/_hacl/Hacl_Hash_SHA3.c (HACL-LICENSE.txt); https://github.com/zlib-ng/zlib-ng/blob/2.2.5/LICENSE.md (zlib-ng-LICENSE.md); https://github.com/tcltk/tcl/blob/core-9-0-5/libtommath/LICENSE (libtommath-LICENSE.txt); https://github.com/tukaani-project/xz/blob/v5.2.5/COPYING (xz-COPYING.txt); shipped by the project itself (python/LICENSE.txt) |
| numpy | 2.4.4 | BSD-3-Clause; bundled parts (OpenBLAS, LAPACK, GCC runtime and others) in the texts | shipped by the project itself (python/Lib/site-packages/numpy-2.4.4.dist-info/licenses/LICENSE.txt) |
| pillow | 12.1.1 | MIT-CMU; bundled parts in the texts (its own list lacks libaom, dav1d and Raqm) | https://aomedia.googlesource.com/aom/+/refs/tags/v3.12.1/LICENSE (aom-LICENSE.txt); https://aomedia.googlesource.com/aom/+/refs/tags/v3.12.1/PATENTS (aom-PATENTS.txt); https://code.videolan.org/videolan/dav1d/-/blob/1.5.1/COPYING (dav1d-COPYING.txt); https://github.com/python-pillow/Pillow/blob/12.1.1/src/thirdparty/raqm/COPYING (raqm-COPYING.txt); shipped by the project itself (python/Lib/site-packages/pillow-12.1.1.dist-info/licenses/LICENSE) |
<!-- /libraries -->

## Setup and converter

The setup (`release/`, `kern_rfr/`) downloads the following components on the player's computer, without a login. None
of them is part of this repository or the game. The setup shows the licence of every model before the download and
asks for confirmation.

| Component | Version and source | Licence | Use |
|---|---|---|---|
| Python | 3.10 or newer; Windows: embedded distribution 3.14.11 shipped with the release, full distribution 3.13.17 downloaded by the setup, both from [python.org](https://www.python.org) | PSF-2.0 (bundled parts: OpenSSL Apache-2.0, libffi MIT, SQLite public domain, bzip2, liblzma 0BSD, zlib, zstd BSD-3-Clause, mpdecimal BSD-2-Clause, expat MIT, Microsoft Visual C++ runtime redistributable) | Runs setup and converter |
| numpy | 2.4.4 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 (bundles OpenBLAS/LAPACK BSD-3-Clause) | Image processing in the core |
| Pillow | 12.1.1 | MIT-CMU (bundles libjpeg-turbo, libpng, zlib, libtiff, libwebp, OpenJPEG, Little CMS, FreeType, HarfBuzz and others under their free licences) | Image input and output |
| ComfyUI | v0.43.0, [github.com/comfyanonymous/ComfyUI](https://github.com/comfyanonymous/ComfyUI) | GPL-3.0 | Runs the image model as a separate process |
| ComfyUI-GGUF | [github.com/molbal/ComfyUI-GGUF](https://github.com/molbal/ComfyUI-GGUF), commit da5f435cd9a9e54ad27eed417ed72b1f2543ef41 | Apache-2.0 | Loads GGUF-quantised models in ComfyUI |
| PyTorch, torchvision | 2.11.0 and 0.26.0, official wheels from download.pytorch.org (ROCm 7.2, CUDA 12.8 or CPU) | BSD-3-Clause. The CUDA wheel brings NVIDIA runtime libraries under the CUDA Toolkit licence (free of charge, not open source); the ROCm wheel bundles ROCm libraries under MIT, NCSA and Apache-2.0 | Runs the image model on the player's GPU |
| PyTorch, torchvision and ROCm for AMD cards on Windows | 2.13.0, 0.28.0 and 10.0.0, AMD's packages from [stable.repo.amd.com](https://stable.repo.amd.com/rocm/whl-next/) | PyTorch: BSD-3-Clause with parts under Apache-2.0, BSD-2-Clause, BSL-1.0 and MIT; torchvision: BSD-3-Clause; ROCm: per component MIT, BSD-2-Clause and Apache-2.0 with LLVM exception ([list by AMD](https://rocm.docs.amd.com/en/latest/about/license.html)), OpenBLAS BSD-3-Clause | Runs the image model on the player's Radeon on Windows |
| FLUX.2-klein-4B, GGUF Q8_0 (Black Forest Labs, quantised by unsloth) | [huggingface.co/unsloth/FLUX.2-klein-4B-GGUF](https://huggingface.co/unsloth/FLUX.2-klein-4B-GGUF), original [black-forest-labs/FLUX.2-klein-4B](https://huggingface.co/black-forest-labs/FLUX.2-klein-4B); SHA-256 in `kern_rfr/modelle.json` | Apache-2.0 | Image model of the default graphics set |
| Qwen3-4B, GGUF Q8_0 (Alibaba Qwen, quantised by unsloth) | [huggingface.co/unsloth/Qwen3-4B-GGUF](https://huggingface.co/unsloth/Qwen3-4B-GGUF), original [Qwen/Qwen3-4B](https://huggingface.co/Qwen/Qwen3-4B) | Apache-2.0 | Text encoder of FLUX.2-klein-4B |
| FLUX.2 VAE | [huggingface.co/Comfy-Org/Flux-2-Klein-4B](https://huggingface.co/Comfy-Org/Flux-2-Klein-4B) (split_files/vae), source black-forest-labs/FLUX.2-klein-4B | Apache-2.0 | VAE of FLUX.2-klein-4B |
| Ground textures from ambientCG: Grass003, Grass004, Grass005, Grass006, Grass007, Ground036, Ground037, Ground039, Ground054, Ground080, Ground082S, Gravel043, Ice001, Ice004, Moss001, Moss002, Rock030, Snow004 | [ambientcg.com](https://ambientcg.com), downloaded as 2K JPG by the setup (`kern_rfr/boden.py`) | CC0 1.0 | Source material of the HD ground textures |

## Self-made graphics

| Component | Source | Licence | Use |
|---|---|---|---|
| ambientCG Leaf001 | [ambientcg.com](https://ambientcg.com) | CC0 1.0 | Leaf texture of the self-made 3D trees |
| ambientCG Wood051, Wood066, RoofingTiles012A | [ambientcg.com](https://ambientcg.com) | CC0 1.0 | Roof materials of the self-made border stones |

## Babylonian soldiers and scout

| Component | Source | Licence | Use |
|---|---|---|---|
| Walking soldiers of the Babylonians (five ranks), early attack drafts of ranks 0-2 (`BabSoldiers_Old`), lynx of the scout | Artwork by Spikeone, given to this project by the artist; shipped in `deploy/babylonier/quelle/`, areas identical to sprites of The Settlers II are cut out and restored from the player's copy during setup; the sword of the private (rank 0) is removed from his walking images by the Rise from the Roots project, the setup recolours the sword of ranks 1-2 to bronze | No formal licence; used in Rise from the Roots with the artist's permission, all rights remain with the artist (`release/licenses/BABYLONIANS.txt`) | Walking soldiers, attack images of ranks 0-2, lynx |
| Attack animations of officers and generals (ranks 3-4, two-handed longsword) and defence animations of all five ranks (three per rank) | Own work of the Rise from the Roots project; the sword techniques are drawn from motion-capture recordings of historical fencing, the shield defences of ranks 0-1 are designed by hand; heads, torsos and round shields taken from Spikeone's soldiers. Ranks 1-4 are shipped as finished images in `deploy/babylonier/quelle/fertig/` (areas identical to sprites of The Settlers II cut out as above), the defence of rank 0 is drawn by the setup (`kern_rfr/babylonier/abwehr.py`) | Copyright The authors of Rise from the Roots; the head, torso and shield parts remain Spikeone's artwork, used with the artist's permission (see above) | Attack images of ranks 3-4, defence images of ranks 0-4 |
| Scout facing east and north-east (`SingleGraphics/BabScout`) | Artwork by Spikeone, [github.com/Spikeone/rttr_babylonian](https://github.com/Spikeone/rttr_babylonian) | No licence file in the repository; used with the artist's permission | Scout (west and north-west are mirrored) |
| Fight image ids and `mapping.links` of the Babylonians | Return to the Roots (`MilitaryConsts.cpp`, `nations/Babylonians/jobs.bob/mapping.links`), numbers in `deploy/babylonier/tabellen.json` | GPL-2.0-or-later | Where the images go |

The body of the private (rank 0) in his defence, the hit images of all ranks, three directions of the scout and the restored areas are computed by the setup from the Roman poses in the player's own copy of The Settlers II (`kern_rfr/babylonier/`) and checked against checksums; they are not distributed.
