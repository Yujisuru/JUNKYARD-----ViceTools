# Credits

JUNKYARD (called VRC2GTAVI up to 0.19) reads and writes formats others worked out. Code that follows them says where in its comments.

- **JUNKYARD + ViceTools Features and Development by 3ˣ‿ˣSTYLE**
- **Base UI inspiration by Boyley1996's LeonidaLabsSE** (https://github.com/Boyley1996): the sidebar, the stage in the middle and the bar at the bottom follow its idea. None of its
  code or pictures are used.
- The logos, the palms, the washing and ViceTools' room of "What's new" are drawn for these two apps in tools/make_art.py. They show no game's characters, logos or footage.
- **s4pi / s4pe (Sims4Tools)**: Peter Jones, Rick, ChaosMageX, andrewtavera, granthes, snaitf, Kuree,
  CmarNYC, pbox, Buzzler and others. GPL-3.0. https://github.com/s4ptacle/Sims4Tools. Used for the DBPF
  package and its compression, DST, RLE2/RLES, LRLE and GEOM.
- **TS4SimRipper**: CmarNYC. GPL-3.0. https://github.com/CmarNYC-Tools/TS4SimRipper. Used for the CAS part
  layout up to version 52, the end of a mesh (bones, pictures), where a partial normal map goes, and the adult skeleton: the joint
  places in junkyard/data/sims_adult_rig.json were measured from its rig (tools/make_sims_rig.py). None of its meshes are included.
- **WolvenKit** and its contributors: GPL-3.0. https://github.com/WolvenKit/WolvenKit. Its source is where Cyberpunk 2077's archives, file format, meshes,
  textures and layered masks are described; junkyard/red.py is written anew in numpy after it. The **Cyberpunk Blender add-on** (GPL-3.0,
  https://github.com/WolvenKit/Cyberpunk-Blender-add-on) helped with materials, and the **Cyberpunk 2077 modding wiki** (https://wiki.redmodding.org) with
  names, appearances and ArchiveXL's dynamic materials. How items get their names and icons is described there too, and in the wikis of **ArchiveXL** and **TweakXL** by psiberx. Files attached to that wiki and the archives of **Appearance Menu Mod** (MaximiliumM) checked the
  reader. None of these files, and nothing from Cyberpunk 2077, is included.
- **oozextract**: MIT. https://github.com/lvlvllvlvllvlvl/oozextract, a Rust port of **ooz** by Powzix (GPL-3.0-or-later, https://github.com/powzix/ooz).
  Unpacks those archives, in a small library of ours (tools/unpack, junkyard/native/unpack-LICENSE.md).
- **Sims 4 Toolkit (S4TK) models**: MIT. https://github.com/sims4toolkit/models. Its test packages and
  images check the reader.
- **SixNG**: GPL-3.0. https://github.com/holdmysocks/SixNG. Used for the GTA VI clothing shader and material
  library (presets, sub-materials, pattern layer) and the model.glb / model.json export. The window can run the player's own copy
  of it (junkyard/six.py) to show characters with their real face, skin and hair. None of its code is included.
- **vicerpf**: Ethan Aldrich (0x000NULL). MIT. https://github.com/0x000NULL/vicerpf. Used for the mod folder
  layout, the texture store key (name64), the PSO XML, patch files, the mod manifest, the model glb that
  `convert` writes and `mod pack` puts back (src/model.rs, src/modeledit.rs), and how a character's file lists its outfits
  (src/catalog.rs).
- **Save Garage**: NotHGM. GPL-3.0 with additional terms (NOTICE-SaveGarage.txt).
  Based on Save Garage by NotHGM (https://github.com/NotHGM/save-garage)
  The window's wardrobe (junkyard/web/wardrobe.json and wardrobe-others.json: garments, names, colours, item codes,
  slots) is made from its tables by tools/make_wardrobe.py, and the window's colours, type and spacing are its design
  values (junkyard/web/tokens.css, unchanged). This is a modified version, not the official one. None of its pictures,
  3D models, logo or icons are used. Support the original: https://savegarage.dev/support
  The characters and what they wear (junkyard/web/characters.json) are its tables too (engine/charlooksnpc.py, charlooksworn.py,
  charlooksdata.py, npcpiecedata.py), put together by tools/make_characters.py.
- **Astra XO**: JazzBuzz. GPL-3.0 with additional terms (its NOTICE.md).
  Astra XO by JazzBuzz (https://github.com/jazzbuzz/astraxo-gta6-save-editor) - Discord: https://discord.gg/vmpcVMerAN
  From it, in junkyard/web/characters.json: which character each numbered look is (ui/look-builder-data.js), the ready-made
  outfits of the story, modded looks and costumes (engine/neon/story_looks.json, itself made from Save Garage 1.64.0) and 26
  more characters (engine/new_looks_data.py). They are changed here: put into another form with Save Garage's tables. This is
  not an official Astra XO, and none of its pictures, name or logo are used as this app's own.
- **XENO Custom Build**: Xeno. The numbers of the ready-made looks are its numbers. Astra XO has them with his permission, and they
  are used here with permission as well. None of its code, models or pictures are used.
- **VIce Studio**: Loomirr. GPL-3.0. https://github.com/Loomirr/VIceStudio, an unofficial modified version of Save Garage. The pieces of
  the 26 characters above are from its assets/native-story-npcs.json, by way of Astra XO.
- **Kerosene**: ACDevkit and the Kerosene contributors. MIT. https://github.com/ACDevkit/Kerosene. "Update JUNKYARD" follows
  the way its update.bat works (what it says and asks, the backup, never an older version). None of the updater's code is used.
  Which mods folder each launcher uses comes from its installer's guide and from **ViceHook**'s
  (0x000NULL, https://github.com/0x000NULL/vicehook). None of their code is used.
- **vicerpf-modloader**: Ethan Aldrich (0x000NULL). MIT. https://github.com/0x000NULL/vicerpf-modloader. `tools/windows/files/files.c`, the
  helper for launchers that start their mods late, has the bytes of the game's signature check, and the way to switch it off, from it (its
  license is beside it). When **larp-more-better** (GPL-3.0, https://github.com/larp-more-better/larp-more-better) starts its mods, and how
  it opens the game's files, was read in its source; none of its code is used.
- JUNKYARD in the game runs on **ViceHook** (MIT, not included: Kerosene comes with it), which puts the garments on, and its page is
  in the menu of **Kerosene**, through Kerosene's addon API by NaVAWU. `tools/windows/alert/kerosene_addon.h` is Kerosene's own file,
  unchanged (MIT, its license is beside it). How the game keeps a lead's wardrobe, its names for the places a piece is worn in and how a
  piece's key is made were found by the Kerosene contributors; the plugin's code is our own.
- **Penumbra** (Ottermandias, Adam and contributors, https://github.com/xivdev/Penumbra) and **TexTools** (the TexTools
  group, https://github.com/TexTools/FFXIV_TexTools_UI) for Final Fantasy XIV: the ideas of collections, priorities, options,
  changed items, conflicts, effective changes, dyes and packs, and those behind the fitting: gear made for one body carried to another
  (racial deformers, race conversion) and skin hidden under gear (EQP, attributes). None of their code is used.
  ViceTools beside JUNKYARD is the same idea as TexTools beside Penumbra. Their makers have no part in it.
- **Robust Skin Weights Transfer via Weight Inpainting** (Abdrashitov, Raichstat, Monsen, Hill; SIGGRAPH Asia 2023) and its Blender addon by
  sentfromspacevr (https://github.com/sentfromspacevr/robust-weight-transfer): the idea of taking weights only from skin that is near,
  and filling in the rest smoothly. None of their code is used.
- How garments hide the skin under them (regions on the skin, a list on each garment) was read in the notes of **VicePeds** and in the source of
  **SixNG** (Holdmysocks). None of their code is used.
- **VicePeds**: FrosttysBots. MIT. https://github.com/FrosttysBots/VicePeds. Its notes (tools/zdd/NOTES.md,
  wardrobe.py) are where the way to show a new mesh with its own picture on a garment comes from: the template garment,
  the spare pair of pictures, the kit fields. The code here is written anew.
- **meshoptimizer**: Arseny Kapoulkine. MIT (junkyard/native/meshoptimizer-LICENSE.md). Built unchanged; makes the
  meshes lighter and cuts them into the clusters the game draws.
- **three.js** 0.170: MIT (junkyard/web/vendor/three/LICENSE). Draws the 3D view.
- **Archivo** and **Onest**: SIL Open Font License 1.1 (junkyard/web/fonts). **Lucide** icons (also vicetools/web/tools.svg): ISC
  (junkyard/web/icons-LICENSE.txt).
- The downloads for Linux and Mac use the Python of **python-build-standalone** (Astral, MPL-2.0 for its build files; the licences of what is in it are in
  app/licenses). Where launchers keep their folders on Linux and on a Mac comes from the installers and guides of **Kerosene** and **ViceHook**;
  none of their code is used.
- Each download also holds **Python** (PSF), **NumPy** and **SciPy** (BSD), **Pillow** (MIT-CMU), **mmh3** (MIT) and
  the small libraries Python needs, with their licences in app/licenses and beside each package.
- The garment drawings (junkyard/web/shapes.js) and the dress forms (junkyard/data/mannequin_*.npz) are made for this
  app: no picture, model or scan from a game is in them.
- **Non-rigid fitting** (`reshape`): the method of B. Amberg, S. Romdhani and T. Vetter, "Optimal Step
  Nonrigid ICP Algorithms for Surface Registration" (CVPR 2007), with the Laplacian surface term of
  O. Sorkine et al., "Laplacian Surface Editing" (SGP 2004); written anew.

- **Blender's FBX importer (io_scene_fbx)**: the Blender Foundation and contributors. GPL. Used for how
  FBX node transforms and axis settings are composed (the reader is written anew, and checked against
  Blender's own exports).

The Sims 4 is a trademark of Electronic Arts. Cyberpunk 2077 is a trademark of CD PROJEKT S.A. Grand Theft Auto VI is a trademark of Take-Two Interactive.
VRChat is a trademark of VRChat Inc. Unity is a trademark of Unity Technologies. This project is not
affiliated with or endorsed by any of them.
