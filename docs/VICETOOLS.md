# ViceTools

The workshop beside JUNKYARD: look at, change and make clothes for GTA VI, and send them to JUNKYARD as mods. In the Final Fantasy XIV modding
world, Penumbra manages the mods and TexTools makes them; here JUNKYARD manages and ViceTools makes.

![A set of clothes made in ViceTools](images/vicetools.png)

Open `ViceTools.exe`, or press **ViceTools** at the top of JUNKYARD. From JUNKYARD you can also take something along: "Edit in ViceTools" beside a
piece's fit and under Mods, Edit; "Open it in ViceTools" on a garment.

## Your first piece

1. **Create:** choose Lucia or Jason, then a kind of clothing. It is cut to the body.
2. **Model** (right): drag the sliders for length, neckline, sleeves and looseness.
3. **Picture:** pick a fabric and its colours. Paint or put a print on the piece.
4. **Wear:** pick the garment of the game that it takes the place of.
5. **Check my mod** (top right) says what would go wrong in the game, and fixes most of it for you.
6. **Send to JUNKYARD**, and press Install there.

Change something and send it again: the same mod is updated, and the choices you made for it in JUNKYARD stay.

## Three pages

- **Library:** the game's clothes, hair, beards, brows, lashes, make-up, tattoos and characters, with their pictures, hashes and places.
- **Workshop:** where you make and change clothes.
- **What works:** what can be modded today and what can't, your first mod in six steps, and what to do when it goes wrong.

### The library

- **Search** takes names, hashes and models. **Lucia**, **Jason** or both chooses for whom.
- **A click on something** shows it large, with its hash and model (click one to copy it) and where it lies: the archive and the place in it.
- **See it on Lucia** or **Jason** puts it on them. Characters show from head to feet and can be turned.
- **Make a mod from it** opens a garment in the workshop.
- **Read them** takes the newest lists out of your own game, and the tattoos' drawings with them (some minutes, once). Until then you see the lists that come with the app.
- **Take all pictures** puts every beard, brow, lash, make-up or tattoo without a picture on Lucia or Jason, one after the other, and keeps a picture of each. You can go on
  working. JUNKYARD's pages under "Barber and tattoos" show the same pictures. Tick **3D models too** and each also gets a small `.glb`: the head with it on, or for a tattoo
  the whole person.
- Everything shown comes from your game, so it needs the game connected in JUNKYARD's Setup, and SixNG. The pictures of characters and hairstyles come from
  [the two batch files](../README.md#guide-every-character-and-hairstyle-in-3d).

## Where a piece comes from

- **Create.** Top, open jacket, dress, trousers, leggings, skirt, swimsuit or bodysuit, briefs, bandeau or crop top, socks or stockings, gloves. The
  cloth is laid flat panel by panel, as a tailor would, so patterns lie on it undistorted; skirts are cut in gores.
- **Game clothes.** The wardrobe with search. Open a garment in any of its colours, look up any clothing model by its file name, or save the game's own
  file. This needs your game, connected in JUNKYARD's Setup. With SixNG the colours and prints are the real ones.
- **A file.** Drop in `.glb`, `.fbx`, `.obj`, `.vrm`, a VRChat `.unitypackage`, a Sims 4 `.package`, a Cyberpunk 2077 `.archive`, or a `.zip`, `.7z` or `.rar` with one. What was made for another
  body is fitted to the lead's. A Sims 4 or Cyberpunk 2077 mod with several garments lets you pick which, and in which colour.

## The tools

| Key | Tool | |
|---|---|---|
| 1 | Look around | Drag to turn, scroll to zoom, right-drag to move. Double-click a part to choose it. |
| 2 | Pull | Drags the cloth under the brush. |
| 3 | Push out | Hold Shift to push in. |
| 4 | Smooth | |
| 5 | Cut away | What you go over is cut out, with an even edge. |
| 6 | Straight cut | Drag a line across the piece, then say which side goes. |
| 7 | Paint | Colour, size, strength, softness. |
| 8 | Put a picture on it | A print or logo, with size, turn and strength. |
| 9 | Fill the whole part | |
| 0 | Pick a colour | |

`[` and `]` change the brush size. `Ctrl+Z` and `Ctrl+Y` undo and redo, 60 steps back, also after closing. "Both sides" does the same on the other
half of the body.

**On the whole part** (Model): smooth, out of the skin, looser, tighter, finer or lighter mesh, copy left to right, turn in the edges, give it an inside,
turn inside out, size and place, split loose parts. "Check my mod" has two more: close small holes, and take loose bits away.

**How it moves:** a new piece takes its bone weights from the skin under it. "Show the bones" colours the cloth by how much each bone holds it.

## The picture

- **17 fabrics:** plain, jersey, ribbed, denim, canvas, knitted, leather, satin, stripes, pinstripe, plaid, checks, dots, camouflage, leopard,
  tie-dye, palm leaves. Two colours, pattern size, stitches, and 512 to 2048 pixels.
- **Replace** and **Save it:** take the picture to another program and back. The lines on it are the edges of the panels.
- **Material:** dye, brightness, relief (from the picture or from a normal map), show the inside, cut out where the picture is clear.

### Layers

![A plaid top taken apart by its colours: one of its reds is green now, and a trim follows the edges](images/layers.png)

Under Picture, "Work in layers" turns the picture into a stack. The top one lies over the others.

- **Add** a colour, a fabric (with its weave), a trim along the edges, a fade from below, a picture, or a tint, which colours what lies under it and keeps
  its folds and print.
- **Each layer** has its colour, strength and brightness, can be hidden, renamed, copied and moved up or down, and can become another kind: a colour into
  leather, say.
- **Where it shows:** everywhere, along the edges (hems, cuffs, neckline, with a width), from below (up to a height), or in its own shape. "Brush on" and
  "Rub away" paint that shape on the piece; "Shape from a picture" takes a black and white picture and shows the layer where it is white. "Show where it is"
  lights it up.
- **Find its colours** takes a picture apart into two to six colours. Change one, and only that one changes.
- **The brush and the stamp** paint on a layer of their own, so nothing under it is lost.
- **Clothes from Cyberpunk 2077 mods** come with their maker's layers. Layers of the same paint change colour together; switch that off in the layer.
- **Make one picture of them** ends it. Options, packs, Blender and JUNKYARD always get the finished picture, so nothing else changes.

## Check my mod

![What "Check my mod" says about a broken top](images/check.png)

Looks at every part and says what it found, the worst first: red would look broken in the game, yellow is worth a look, blue is a tip.

| It says | What it means |
|---|---|
| Parts of it hang on no bone | They would stay behind when the character moves. |
| It tears when she raises her arms | Some of the cloth follows the wrong bones. "Show me" puts her in that pose. |
| Skin would poke through | Some of the piece lies in the body. |
| It is inside out | The game shows a triangle from its front only. |
| Small holes, floating bits | Left over from cutting, or from another program. |
| Clear parts would be solid | The picture has holes, but cutting them out is off. |
| It has too many triangles | The game's copy is thinned to 32,000. |
| No slot, two options that look the same | What JUNKYARD would ask, or what whoever uses it would wonder about. |

Most come with a button that puts it right, and every one of those can be undone. "Send to JUNKYARD" checks first, and stops only for red and yellow ones
that you haven't waved through.

## Wear

- **Slot** and **in place of:** the garment of the game that the piece replaces. You can leave it open and place it in JUNKYARD.
- **The skin under it:** the game leaves out skin that clothes cover. JUNKYARD works out which; "Choose it by hand" lets you click it.
- **For the other lead too:** makes a second project, fitted to the other body.

## Options

Groups that whoever uses the mod chooses from: one of them, or any number. Make the piece look as the option should (colour, print, which parts
are on), then press "Add how it looks now". It gets its picture by itself; the pencil changes its name and note. They show in JUNKYARD under Mods, Settings,
and when someone opens your pack.

## Who wears it

The list above the stage: a plain body, the real Lucia or Jason, any other character of your own game, or nobody. With SixNG set up in JUNKYARD they
have their real face, skin and hair. They stand still: choose a pose, and the plain body shows it.

## Blender

"Open in Blender" shows the piece on the body there (3.6 or newer). Change it, press N, open the ViceTools tab and press "Send to ViceTools". It comes
back by itself. No add-on is installed and no setting of Blender is changed.

Weights that you paint there stay as you made them, here and in JUNKYARD. Points without any weight get the skin's.

## Saving and sharing

- **Mod pack** (`.junkpack`): the piece, its options and where it goes, with a cover and a description. Whoever has JUNKYARD drops it into the window
  and sees all of it before anything is added. For a pack of several mods, send them to JUNKYARD and press "Save a pack" there.
- **Model** (`.glb`), with or without the body, and a **plain shape** (`.obj`).

Say who made it, and check the terms of anything you brought in. A piece that began as a garment of the game holds Rockstar's model: keep that for
your own game.

## What it can't do

- Lace, nets and see-through cloth: they come out solid in the game, so they aren't offered.
- Change the shine: it is that of the garment you replace.
- Cloth that swings.
