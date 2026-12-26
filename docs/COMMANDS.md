# JUNKYARD's commands

The window (see README.md) does the usual job: a VRChat outfit in place of GTA VI garments, with its own meshes. **What this page says about
bones, weights and limits is about these commands, not about the window.** For weights in the window, see
[GUIDE.md](GUIDE.md#set-the-weights-yourself-in-blender). These commands are the earlier way and some extra jobs. Type them after `junkyard` (or after `"Start JUNKYARD.cmd"` in the
Windows folder).

| From | To | What carries over | Command |
|---|---|---|---|
| VRChat clothing (`.unitypackage` or `.fbx`) | a GTA VI garment swapped for it (vicerpf mod) | the shape, the print and colours | `slots`, `swap`, then `mod` |
| VRChat clothing (`.unitypackage` or `.fbx`) | GTA VI garment (vicerpf mod) | the print and colours | `bake --source`, then `mod` |
| Sims 4 `.package` | in place of a GTA VI garment, with its own mesh | everything | the window (README.md) |
| Sims 4 `.package` | GTA VI garment (vicerpf mod) | the print and colours | `bake --package`, then `mod` |
| Sims 4 `.package` | VRChat avatar (FBX for Unity) | the whole outfit: mesh, texture, bone weights | `fit-avatar` (runs Blender) |

The GTA VI jobs are explained first (the swap has its own section); the VRChat avatar job has its own
section further down.

> **The GTA VI jobs are experimental.** Every step up to the mod folder is tested here, but the result has
> **not been seen in the game yet**. They need the PC route that vicerpf mods need (the Xbox Series build
> 1.0.2.1 under VIctory, larp, darner or VODKA). They do **not** work on a normal PS5 or Xbox, and Save
> Garage can't do them.

## Install

Python 3.10 or newer, then in this folder:

```
pip install .
```

That adds the `junkyard` command (or run `python -m junkyard`).

- **For the GTA VI jobs** you also need [SixNG](https://github.com/holdmysocks/SixNG),
  [vicerpf](https://github.com/0x000NULL/vicerpf) and your own copy of the game.
- **For the VRChat avatar job** you need [Blender](https://www.blender.org) 4.2 or newer, and Unity with
  the VRChat SDK and Modular Avatar.

## GTA VI: what it does, and why it works this way

GTA VI clothing has no colour image. A garment's colours come from its **material preset**, which has up to
8 sub-materials, each with its own colour, fabric and layers. One layer is the **pattern map**
(`tintablepatternmap`). With its tint's alpha at 0 the game draws that map in full colour over the fabric,
laid out on the garment's second UV set. (This is how SixNG reads the clothing shader.)

So JUNKYARD:

1. Reads the outfit: a VRChat `.unitypackage` or FBX (meshes, materials, textures, skeleton and bone
   weights), or a Sims 4 `.package` (its CAS part, mesh and diffuse texture in LRLE, RLE2, DST or DDS).
2. Lines the outfit up with the GTA VI garment that SixNG exported (bone to bone when both have a skeleton),
   and bakes the outfit's texture onto the garment's second UV set (`print.png`). Where the outfit doesn't
   reach, the print is see-through, so the garment's own look stays.
3. Writes a vicerpf mod folder with two parts:
   - the print, added to a texture store;
   - a `.patch.json` that points the garment's preset at the print, for each sub-material.

With these commands only the print and colours carry over (or, with `swap`, a reshaped GTA garment). The window puts
the outfit's own meshes in.

## GTA VI: steps (Sims 4 outfit)

**1. Pick the Sims outfit**

```
junkyard list MyTop.package -v
```

This shows each outfit's number, name, body part, and whether its mesh and texture are in the package. A
recolour often has only the texture: add the package with the original mesh with a second `--package`.

**2. Export the GTA VI garment with SixNG**

Export one garment model (a folder with `model.glb` and `model.json`):

```
sixng extract packs --name "^tshirtcrewneck_fr1_001_slim_cc_un_short_full" -o work\out
```

Or export a whole outfit with `sixng outfit ... -o top.glb --parts ...`. With a whole outfit, pass
`--mesh-name` in step 3 to pick the garment's meshes.

Pick a garment of the same kind as the Sims outfit (a top for a top), and for Lucia use an `fr1` model.

**3. Bake**

```
junkyard bake --package MyTop.package --part 1 --garment work\out\<garment folder> --out bake
```

Check the result before going on:

- `bake\preview.png`: the garment from the front and the back, with the print on it.
- `bake\preview_alignment.glb`: the Sims outfit over the GTA garment. Open it in Blender, or any glTF viewer.

If the outfit is the wrong way round or doesn't line up, try these options:

- `--turn 0` or `--turn 180`
- `--fit uniform` or `--fit none`
- `--icp`
- `--scale 1.05`
- `--offset 0 0.02 0`

`--size` sets the print's size (default 1024). It must be a size the chosen texture store already holds a
texture of (step 5).

**4. Get the garment's preset and the clothing library**

- **The preset:** the wardrobe item's `GarmentPreset`. `sixng ped-variations <ped>` lists it for each item,
  and `sixng materials --preset <hex>` prints a preset. If the garment's `model.json` names one, `mod` uses it.
- **The library:** the clothing library is a PSO file in `data.rpf` with root struct `8419ab01`. SixNG's
  `materials` command reads it. Convert it to XML with vicerpf: `vicerpf convert data.rpf/<its path> -o lib`.
  I couldn't confirm the file's name. `vicerpf find <game folder> "*mat*"` should find it.

**5. Write the mod**

```
junkyard mod --bake bake\bake.json --name "my top" --out mods ^
  --store data/ttdb/<folder>/<store>.ttpf ^
  --library-xml lib\<library>.xml --library-entry data.rpf/<library path> --preset 8337d622
```

- `--store` is a texture store's path in the game folder. A good pick is the store the garment's own
  textures are in; `bake.json` lists their names, and `vicerpf find` gives the full path.
- `--subs auto` (the default) prints on every sub-material the preset uses. Or list them, such as `--subs 0`.
- `--clear-layers` also hides the garment's own prints and washes, so they don't sit on top of yours.

**6. Check and install with vicerpf**

```
vicerpf mod check <game folder> mods\my-top
vicerpf mod install <game folder> mods\my-top
```

Then put the garment on Lucia, in game or with Save Garage, and look.

## GTA VI: VRChat clothing

**1. Export the GTA VI garment with its skeleton.** Use SixNG's `outfit` command with only that garment in
`--parts`. That writes one `.glb` with the ped skeleton:

```
sixng outfit lucia_tshirt -o work\out\tshirt.glb --parts "^tshirtcrewneck_fr1_001_slim_cc_un_short_full$"
```

A garment exported with `extract` (a `model.glb` with `model.json`) works too, but has no skeleton, so it can
only be lined up by outline.

**2. Bake.**

```
junkyard list CoolOutfit.unitypackage
junkyard bake --source CoolOutfit.unitypackage --object Top --garment work\out\tshirt.glb --out bake
```

When both sides have a skeleton, the outfit is **lined up by bones**:

- the feet, knees, hips, shoulders, neck and head of the avatar the outfit was made for go onto the ped's
  (accessory bones such as `Necklace` or `Hair_Neck` don't count);
- the body's width follows the shoulders, but never more than 1.6 times wider or narrower than its height
  scale (anime avatars often have very narrow shoulder bones);
- the sleeves follow the arm bones, using the outfit's own bone weights: turned to the ped's arm angle,
  lengthened by the ratio of the two upper arms, and thickened like the body. A T-pose outfit's sleeves
  land on the A-pose garment's sleeves.

Skin weights that don't add up to 1 are fixed the way Unity fixes them: each vertex keeps its 4 strongest
bones, rescaled. Many Booth outfits need this.

Without skeletons it falls back to the outline fit. `--fit box` forces the outline fit, and `--no-arms` leaves
the arms as they are.

**Picking the source:**

- `list` shows the FBX files, their meshes, and the material and texture each part uses.
- **Colour variants.** Booth outfits usually come with one prefab per colour, e.g. `(Sio) 014 Mow Mow
  Milky.prefab`. JUNKYARD takes the materials from a prefab, slot by slot, pairing each FBX material with
  the prefab's material of the most similar name. `--variant "014"` picks a prefab (any part of its name);
  the default is the first. `list` names them all. Without prefabs, the texture is found through the FBX's
  import settings, else through a material of the same name.
- Materials named `(invisible)` in Unity are left out, and so are **metal trims**: zips, chains, buttons,
  buckles (materials named Metal, Silver, Gold, Chrome, Zip, Chain and so on). They are drawn as chrome in
  Unity, so in a print they only come out flat white or grey. `--keep-hardware` keeps them, and
  `--skip-material PATTERN` leaves out others.
- VRChat outfit files usually hold the avatar's body too, so pick the clothing with `--object` (a name or a
  pattern such as `"Top|Jacket"`). A package with several FBX files takes `--object "Outfit.fbx:Top"`.
- `--material Top_White` uses one material's texture on every part. `--image path/in/package.png` uses any image.
- A plain `.fbx` (with its textures in the same folder), `.glb` or `.obj` works as `--source` too.
- Only binary FBX is read. Blender and Unity both write binary FBX by default.

Bone names are recognised in the usual spellings: Unity humanoid (`UpperArm_L`), Blender (`UpperArm.L`),
Mixamo (`mixamorig:LeftArm`), VRoid (`J_Bip_L_UpperArm`), Japanese (`左腕`), and GTA VI's
`SKEL_L_UpperArm` and the rest.

**Outfits cut differently from the garment.** The print only goes where the outfit is. An open jacket, an
off-the-shoulder top or a crop top leaves parts of a T-shirt with no outfit near them, and those parts keep
the garment's own colour in game. `--max-distance 0.5` fills them from the nearest outfit surface instead;
that stretches the print, so look at `preview.png` both ways. The closer the garment is to the outfit's cut
(a hoodie for a hoodie, swimwear for a bikini), the better the result.

**Painted lighting.** Many VRChat textures have shading and highlights painted in. Those carry over into
the print, and the game lights the garment again on top.

**3. Write the mod and test it**, as in steps 5 and 6 above. SixNG's outfit export keeps the garment's
preset in the `.glb`, and `mod` uses it. If `bake.json` lists no preset, find it with
`sixng ped-variations` and give `mod` the `--preset`.

## GTA VI: swapping a garment for a VRChat piece

vicerpf puts an edited model back into the game only when it keeps **the same triangles**. So a VRChat piece
can't be dropped into a slot as its own mesh. Instead `swap` takes a GTA VI garment in that slot (the donor)
and moves its vertices onto the piece's surface, keeping every triangle. The donor keeps its bone weights, so
the result still follows Lucia's bones. The piece's texture is then baked onto the reshaped garment as a print.

**1. Sort the pieces into slots.** Each piece goes into one of Save Garage's outfit slots (Top, Shirt, Jacket,
Sweater or hoodie, Trousers shorts or skirt, Shoes, Socks, Hat, Mask, Glasses, Watch, Bracelet, Necklace,
Earrings, Bra or bikini top, Underwear, Swimsuit, Bag). It's placed by its name (English and Japanese) first,
then by where it sits on the avatar. With your Save Garage folder it lists Lucia's garments in that slot, best
match first:

```
junkyard slots Outfit.unitypackage --save-garage "C:\Save Garage"
```

```
2.Parker: Sweater or hoodie  (name: 'parker')
    hoodiezip_fr1_008    Vice Vinyl Zipped Hoodie / Heat Zipped Hoodie / Baddie Zipped Hoodie / ... [...]
4.Sandal: Shoes  (name: 'sandal')
    shoessandals_fr1_006 Gladiator Strap Sandals [White, Almond, Tan, Gold (+2)]
3-b.Thigh Ribbon: no slot  (... has no outfit slot in GTA VI)
```

Pick a donor whose shape is closest to the piece: a zip hoodie for a parka, a bikini top for a bikini top.
The closer it is, the better the swap looks.

**2. Export the donor twice.**

- With vicerpf, the model file the mod replaces: `vicerpf find <game folder> "hoodiezip_fr1_008_*+hi.zdd"`,
  then `vicerpf convert <that entry> -o donor`. Keep the folders `convert` makes: they're the entry's path in
  the game, and the mod uses the same path.
- With SixNG, the same garment on Lucia's skeleton, for the bone fit and the print:
  `sixng outfit lucia_hoodie -o hoodie.glb --parts "^hoodiezip_fr1_008_...$"`.

**3. Swap.**

```
junkyard swap --source Outfit.unitypackage --object Parker --variant 014 ^
  --donor donor\packs.rpf\...\metapeds_t.rpf\hoodiezip_fr1_008_..._full+hi.glb ^
  --garment hoodie.glb --name "Sol Paraiso Parka" --out mods
```

It writes the reshaped model into `mods\sol-paraiso-parka\` at the donor's path, with `vicerpf-mod.json`, and
bakes the print. It says how much of the garment now lies on the piece and how much of the piece it covers.
`mods\sol-paraiso-parka.junkyard\` holds `swap_preview.glb` (the donor before, reshaped, and the piece) and
`swap.json`.

**4. Add the print to the same mod**, with the command `swap` prints (`junkyard mod --bake ... --name
sol-paraiso-parka --out mods`, plus `--store` and the library options as in the steps above). Then
`vicerpf mod install` as usual.

**Options.** `--reach` (default 0.08 m) is how far a garment point looks for the piece. `--max-inward`
(default 0.01 m) is how far a point may move inward of where it was, which keeps the garment off the body.
`--no-print` writes the model only. Without `--garment` the piece is lined up by outline and nothing is
printed. The fit options are the same as `bake`'s.

**Limits.**

- **A garment can only take shapes its triangles allow.** A closed hoodie can't grow an open front, a hood it
  doesn't have, or a bow. Parts of the donor with no piece near them keep the donor's shape. Parts of the piece
  the donor can't reach stay uncovered: a donor closer to the piece's shape covers more.
- **Detail follows the donor.** A garment of 10,000 triangles can't show the folds of a piece of 60,000.
- **Bone weights stay the donor's.** A point moved a long way (a long hem made from a short top) still follows
  the bones it followed before, so it may bend oddly when Lucia moves.
- **The far-away versions stay the donor's.** vicerpf writes the model's most detailed version only; from far
  away the game shows its lower-detail versions, which keep the donor's shape.
- **Normal maps** are the donor's, so its fabric detail can light a little wrongly on the new shape.
- **Not seen in game yet.** vicerpf has put edited models back into the game (billboards), but no edited
  clothing has been tried yet. The file vicerpf takes was checked here: JUNKYARD's edit of vicerpf's own test
  model goes back through vicerpf's `apply` with the moved vertices exact to 0.01 mm and the normals to
  0.002.

## GTA VI: unknowns and limits

- **Not seen in game yet.** The way the pattern map is used comes from SixNG's reading of the shader. The
  first test will show whether the game draws the print as described.
- **The print is shared.** The patch changes the preset, and every garment that uses that preset changes with it.
- **The added texture takes a donor's format.** vicerpf gives an added texture the format of one of the same
  size in that store. If that format has no alpha (BC1), the parts the Sims outfit didn't reach won't be
  see-through.
- **Shared layout on the second UV set.** If parts of the garment share it (mirrored or stacked pieces), they
  share the print. `bake` says how much is shared.
- **Only prints and colours carry over.** Sleeves, length, ruffles and other shapes don't.
- **Unknown CAS part versions.** JUNKYARD reads versions up to 52. For newer ones it still finds the mesh and
  texture by type, and says so.

## Sims 4 clothing onto a VRChat avatar

This one needs [Blender](https://www.blender.org) 4.2 or newer. JUNKYARD exports the outfit, then runs
`fit_to_avatar.py` in Blender:

```
junkyard fit-avatar --package MyTop.package --part 1 --avatar MyAvatar.fbx --out fitted
```

If the outfit has sleeves and your avatar is in a T-pose, add `--arm-angle 45`: the Sims sleeves hang down,
so the script poses the avatar's arms to match while fitting, then puts them back.

It writes these files to `fitted`:

- `<outfit>.fbx`: the avatar's armature plus the outfit, weighted to its bones;
- the outfit's texture;
- `<outfit>.blend`, to fix things by hand;
- `<outfit>_preview_front.png` and `<outfit>_preview_back.png`.

What the script does:

1. Scales the outfit by height: an adult Sim is about 1.87 m.
2. Moves the knees, hips, waist, chest and neck of the Sims body onto the avatar's bones, so the outfit sits
   right on different proportions.
3. Pushes the outfit out wherever it goes inside the body (`--offset`, 3 mm).
4. Copies the bone weights from the nearest point of the body.

If Blender isn't found, give `--blender "C:\Program Files\Blender Foundation\Blender 4.2\blender.exe"`.
You can also open `junkyard/fit_to_avatar.py` in Blender's Scripting tab, fill in its SETTINGS and press Run.

**In Unity:**

1. Copy the FBX and its texture into the avatar's project.
2. Drag the FBX onto your avatar in the scene.
3. Right-click the outfit and choose Modular Avatar's **Setup Outfit**. That merges the outfit's bones into
   the avatar's by name.
4. Give its material your usual shader (lilToon, Poiyomi) and the texture.
5. Test in Play mode, then upload.

**Limits of the avatar fit:**

- The Sims body's landmark heights are estimates here. If an outfit sits too high or low, use `--lift 0.02`
  (metres); if it's too wide or narrow, use `--scale 0.95`.
- The fit is a starting point, not a finished outfit. Tight clothes come out well. Skirts, coats and anything
  loose may need hand work in the .blend (proportional editing), and so may outfits on very stylised avatars.
- The Sims model has a fixed number of polygons, so it can look low-detail next to VRChat clothing.

## Every character and hairstyle in 3D

What `Render characters.bat` and `Render hairstyles.bat` start. SixNG and your game are taken from JUNKYARD's Setup; without them it asks.

```
junkyard render characters
junkyard render hairstyles --hours 6 --quality high
junkyard render characters --only "mandy|cal" --test
```

| | |
|---|---|
| `--out FOLDER` | Where they go. Usually `Renders` in JUNKYARD's folder. |
| `--hours N` | The longest it may take. 12 when you don't say. |
| `--quality low, medium, high` | medium when you don't say. When the time wouldn't be enough, the rest is made lighter. |
| `--only WORDS` | Only those whose name or model fits (a regular expression). |
| `--test` | Only the test runs. |
| `--workers N` | How many at once. It picks what your computer can do. |
| `--again` | Makes them anew. |
| `--open` | Opens the page with the pictures at the end. |

Each run writes, next to the pictures and models, `list.json`, a `.csv` for a spreadsheet and a page (`.html`) to look through. Child characters are left out,
and those who wear nothing get a picture of the face only.

## Permission

Sims 4 custom content belongs to its creators, and many of them don't allow conversions. Ask before you share
anything made from someone else's CC. EA's own Sims clothing can't be shared.

Paid VRChat clothing comes with terms of use (on Booth, often the VN3 licence) that say where you may use it,
and whether you may change it or move it to another game. Read them before you convert an outfit, and don't
share the result unless the terms allow it.

## Tests

```
pip install pytest
python -m pytest tests
```

The tests use:

- real Sims 4 packages and DST/DDS images from the Sims 4 Toolkit test data, where present;
- test meshes, CAS parts, RLE2 and LRLE images built the way s4pi and TS4SimRipper write them;
- a SixNG-style garment;
- vicerpf-style library XML, in both map layouts;
- FBX files written by Blender, checked against Blender's own glTF export of the same scene;
- a VRChat-style outfit packed as Unity packs it;
- a T-posed VRChat-style top on a humanoid skeleton, and an A-posed, taller GTA VI-style top on a `SKEL_`
  skeleton (both made in Blender). With the bone fit, the sleeves land on the sleeves and front on front;
- bone-name spellings from Unity, Blender, Mixamo, VRoid, Japanese avatars and GTA VI;
- a GTA VI garment laid out the way `vicerpf convert` writes one, swapped for the VRChat-style top: the
  model keeps its triangles and moves onto the piece, its untouched bytes stay, the mod and the print go
  into one folder;
- a small Save Garage folder, for the garments `slots` lists;
- a T-posed test avatar. `tests/test_blender.py` fits a sleeved Sims-style top onto it and checks the
  result: nothing inside the body, sleeves weighted to the arms and following them, and the FBX re-imports.
  It runs when Blender is found: `blender` on PATH, or `JUNKYARD_BLENDER` set.

## Credits and licence

GPL-3.0-or-later (see LICENSE). The FBX transform and axis rules follow Blender's FBX importer (GPL). The Sims 4 formats follow s4pi/s4pe (Sims4Tools) and TS4SimRipper, both
GPL-3.0. The GTA VI material, shader and model-export facts come from SixNG (GPL-3.0). The mod layout,
texture-name hash, patch format and the model glb that goes back come from vicerpf (MIT). `slots` reads
Save Garage's own data from your Save Garage folder. See CREDITS.md.
