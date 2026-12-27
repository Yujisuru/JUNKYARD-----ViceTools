# JUNKYARD: the guide

Everything the app does, page by page. For a first look see the [README](../README.md); for making clothes, [ViceTools](VICETOOLS.md).

## Update

**Mac:** download the new zip and put its two apps in place of the old ones.

**Windows and Linux:** double-click `Update JUNKYARD.bat` in the app's folder (`Update JUNKYARD` on Linux), or press Update in Setup. It works the way Kerosene's
`update.bat` does:

- it asks GitHub for [the newest release](https://github.com/Yujisuru/JUNKYARD-----ViceTools/releases), shows it beside the version you have, and asks before it changes anything (`/check` only looks);
- it downloads it and checks it against the SHA-256 that GitHub lists: a download that doesn't match isn't used;
- only when GitHub doesn't answer does it look for a zip in the app's folder, the one above it, Downloads and Desktop. You can also drag one onto the .bat;
- it closes the app, moves the old files to `JUNKYARD-backup`, puts the new ones in place and starts the app again. If a file
  can't be replaced, the old version goes back;
- if files of the app are missing in the folder (an antivirus or an unzip program can do that), it gets them again;
- coming from VRC2GTAVI (0.19 or older)? Its updater doesn't know the new name. Unzip JUNKYARD to a new folder and open it: your mods and settings are
  there. Then delete the old folder.
- your mods, collections, settings and pictures stay, and so does anything else you keep in the folder. It never puts an older
  version over a newer one.

To keep it off the internet, write `off` in a text file `update-from.txt` beside the updater. A page of your own (`owner/name` on GitHub) can stand there too.

## The start

JUNKYARD and ViceTools open on **What's new** and load behind it. **Start** (or Enter, or Esc) takes you to the window, and "Show me" to the page in question. Untick **Show this at every start** and
it only comes after an update. "What's new" at the bottom left opens it again. With "reduce motion" switched on in your system's settings nothing moves.

**Two looks:** the bold one, and a simple one in quiet colours. "Simple look" at the bottom left, or the palette at the top right, switches between them. It goes for JUNKYARD and ViceTools together.

## Use

1. **Import** a VRChat `.unitypackage`, `.fbx` or `.glb`, a Sims 4 `.package`, a Cyberpunk 2077 `.archive`, or the `.zip`, `.7z` or
   `.rar` they came in (drop it on the window). If it has a model for several avatars, or several colours, pick them above the pieces.
2. **Place** the pieces: "Place all for me", or click a piece and then the GTA garment it takes the place of. Search takes
   names, colours and Save Garage's item codes. Each garment's code (its hash) is under its name: click it to copy it.
3. **Fit**: every piece is made to fit Lucia or Jason by itself (see below). By hand: size, width, length, position, looser or tighter.
   **Pose** above the stage bends the arms, lifts them or sits the lead down, with the clothes on: each part of a piece moves
   with the part of the body it lies on, as it will in the game.
4. **Install in GTA VI.** The first time, Setup asks for your game folder and
   [vicerpf](https://github.com/0x000NULL/vicerpf/releases), reads the names in your game once, and gets vicerpf's mod
   loader. Installing needs about 7 GB free.
5. **Wear the garment you replaced.** If you don't own it, copy its item code and wear it with Save Garage.
   **Undo in game** puts the game's own clothes back. Your game's files are never changed: vicerpf puts rebuilt
   copies in the mods folder.
6. **Changed your mind?** The bar at the bottom lists every change since your last install. **Undo** takes back the last one,
   **Undo all** goes back to what is in your game now. It works up to 40 steps back while JUNKYARD is open.

## How any outfit is made to fit (ideas from FFXIV modding)

VRChat clothes are cut for one avatar, whose body is nothing like Lucia's or Jason's. In Final Fantasy XIV the same problem is solved by
fitting gear from body to body; this app does it with four steps for every import:

1. **From body to body** (as the game's own "racial deformers", which Penumbra can edit, and TexTools' race conversion). The app works out
   the avatar's body from the outfit itself: from its tight pieces, its bones and its avatar mesh if the file has one. Then it carries
   every point of the cloth from there to the lead's body. Tight clothes lie on the skin again, loose ones stay as loose as they were made.
2. **The body's own weights** (as people do by hand with weight transfer in Blender). Cloth moves with the bones of the skin under it, so
   sleeves bend with the arms, and hems and skirts go with the thighs. A lining moves with its outside, and buttons stay stiff.
3. **Hidden skin** (as FFXIV gear hides parts of the body: EQP and attributes). The game leaves out skin that clothes cover, by lists that each
   garment has. The app works out which skin the new piece covers from every side in seven poses, and writes the piece's own list in place of
   the old garment's. Skin that isn't drawn can't poke through. It hides nothing under lace, or where you could look in. Untick
   "Hide the skin under it" to keep all of it.
4. **Layers.** A jacket is fitted over the top that is worn under it, and trousers over what is under them.

**Moves with** (in the Fit panel) says which bone weights a piece gets. *Automatic* keeps the weights of a file that is on the game's own bones,
and gives every other piece the body's. *The weights in the file* keeps the avatar's own, on the matching bones of the game. *The body under it*
always takes the body's.

### Set the weights yourself, in Blender

1. Place the piece and set its fit.
2. **Mods**, your mod, **Edit**, "Save ... on Lucia's bones". You get a `.glb` with the piece as it fits now, her body and the game's skeleton.
3. In Blender: File, Import, glTF 2.0. Paint the weights of the piece (its vertex groups are the game's bones, such as `SKEL_L_UpperArm`). To copy
   them from the body instead, use a Data Transfer modifier with the body as its source. Leave the skeleton where it is.
4. File, Export, glTF 2.0, as `.glb`. The body may stay in the file: it is left out.
5. Import that file in JUNKYARD. It lies where it lay, and your weights stay as you made them. Points without any weight get the skin's.

The body in that file comes from your own game when it is connected, so keep the file to yourself, or delete the body before you share it.
A point can hang on 4 bones in a `.glb`: Blender keeps the 4 strongest.

Cloth is also kept out of the skin in four poses. **Pose** above the stage shows the clothes with arms down, bent or up, walking, leaning
and sitting. What to expect: big jumps between body shapes can still leave a crease, and in a deep sit a stiff hem can sink into the lap.

## Pictures of the clothes

Once your game is connected, the wardrobe shows the game's real clothes: vicerpf reads the models on screen from your own
game, a few at a time, and the app photographs them and keeps them. Nothing from the game comes with the app.

- **The real colours, patterns and prints** come through [SixNG](https://github.com/holdmysocks/SixNG/releases) (free; see Characters
  below for setting it up). Each hash then gets a picture of that very item, straight from the front. They take some seconds
  each, once. What you look at comes first, and the rest comes by itself while the app is open, also behind other windows (Setup
  has a switch for that). It waits while GTA VI is open.
- Without SixNG the colours are the ones the wardrobe lists. The game mixes prints and patterns itself while it runs, so a
  printed shirt looks plainer than it does in the game.
- To use your own pictures, put them in the folder that Setup opens (folders in it work too), each with the garment's hash in its
  name (`98a3197b.png`, `Hoodie_0x98A3197B.jpg`) or named by its model (`hoodiezip_fr1_008.png`). Only use pictures you made or may use.
- "Pictures from your game" above the tiles switches back to the drawings.

## Characters

The **Characters** tab has 1,448 of the game's characters (the story's, creatures, and people of the city) and 434 ready-made
outfits for Lucia and Jason (the story's, modded looks, costumes).

- **Find** one by name, by the game's name (`cs_vicki`), or by the number of a look (1 to 2379, as XENO Custom Build counts them).
- **Pick** one and they stand on the stage in what they wear, taken from your own game, with each of their outfits.
- **Swap piece by piece:** click something they wear and put your piece on it, or "Put (your outfit) on (them)" for all of it. The
  swaps are ordinary ones: they are in your collection, under Changes, and Install puts them in the game.
- **Colours on them:** each character has a file of their own in the game with the colours of what they wear. Install changes that
  file for the characters you chose. Anyone else who wears the garment gets the new shape with the old colours.
- A piece can take the place of one garment on each lead's body. To use it on a second one, copy the mod.
- **They are the model on the stage in every tab.** Pick Vicki, then dress her from the wardrobe or try another outfit's colours on
  her. "Back to Lucia" ends that.
- **The real face, skin and hair** come through [SixNG](https://github.com/holdmysocks/SixNG/releases), a free tool that works out what
  the game does to a person while it runs. In Setup, choose its `sixng.exe` and press "Read the game for SixNG" (several minutes, once,
  up to 3 GB). Without it a character has the right clothes on a plain face, mostly without hair, because that is all vicerpf can read.
- **Pictures of everybody:** `Render characters.bat` in the app's folder makes a picture and a small 3D model of every character, and `Render hairstyles.bat`
  one of every hairstyle ([how](../README.md#guide-every-character-and-hairstyle-in-3d)). Setup starts them too. Their pictures then show in this tab and in
  ViceTools' library, and so does everyone who is only a number in the game, about 1,290 people more ("Woman F713D8CB"). Search by what they wear:
  "high heels", "police", "cowboy hat".

## Barber and tattoos

Six pages at the left, to look at: **hairstyles, hair colours, beards, brows and lashes, make-up and tattoos**. A mod can't replace these yet, except hair in place of a
full-head mask (that is **Hair** under **Head and hair**).

- **Lists:** what fits Lucia or Jason, whoever is chosen at the top left. Search takes names, hashes and models. Those with a picture come first.
- **A click on one** shows its hash and model (click to copy) and where it lies in the game's files. A tattoo's drawing shows large on the stage.
- **See it on Lucia** or **Jason** puts it on them, from your own game through SixNG. The button with its name on the stage takes it off again.
- **Hairstyles that `Render hairstyles.bat` made** go on the plain body at once, together with the outfit you are fitting.
- **Read them** lists what your version of the game sells, and takes the tattoos' drawings out (some minutes, once). Make-up has no list before that.
- **Take all pictures** puts everything on that page on Lucia or Jason, one after the other, and keeps a picture of each. It runs aside while you do something else, gives
  way when you pick a character, and goes on where it was when you press it again. ViceTools shows the same pictures.
- **3D models too** (the tick beside it) keeps a small 3D model of each as well: the head with the beard, brows, lashes or make-up on, or for a tattoo the whole person as
  they are dressed. When all have a picture, the button is called **Make all 3D models**. They then open at once when you click them, without SixNG, and **3D model** saves
  one as `.glb` for Blender. About 3 MB for a head and 5 MB for a person; it stops when less than 3 GB are free on the drive. What you look at with "See it on Lucia" is kept too.
- You need no pictures for the names and hashes. Without SixNG the pages show those alone.

## Mods and collections (as in Penumbra and TexTools)

- **Mods:** every imported outfit is a mod. Switch it on or off, give it a **priority**, sort it into folders. "Copy this
  mod" uses the same outfit twice, in two colours on two garments.
- **Collections** (top of the window) are full looks: which mods are on, their settings, and what each piece replaces.
  Install puts the one in use into the game.
- **Settings:** the outfit's colours, the avatar it was made for, its pieces, and the shape sliders its maker built in
  (chest size, length).
- **Edit:** dye a material, make it lighter or darker, hide it, replace or save its picture, or save the model for Blender
  (.glb, with bones and sliders) and import it again. "Save ... on Lucia's bones" is the one for weights made by hand.
- **Options:** let whoever uses a mod choose, see below.
- **Changes, Conflicts, Effective changes:** what a mod changes, which mods want the same garment and which one
  wins, and everything the game will get.
- **Mod packs:** one mod, or a whole look of many, in one file, see below.

Unlike Penumbra, nothing changes while the game runs: install, then start the game.

### Options for a mod

Any mod can have groups of options, an imported VRChat or Sims outfit too: "Colour: choose one", "Extras: any number".

1. Mods, your mod, **Options**, "New group".
2. Make the mod look as the option should: dyes, pictures and hidden parts under Edit; sliders, the outfit's own colours and which pieces are on under
   Settings.
3. Back under Options, press **"Add how it looks now"** and name it. It gets its picture from the stage by itself.
4. Change something and add the next one. "Add the original" makes an option that changes nothing.

Press an option's picture to show it. The buttons under it: make it how the mod looks now, take or choose its picture, its name and note, delete.
"Chosen at first" is what others start with. Whoever uses the mod chooses under Settings.

### Saving a pack

"Save a pack" (under the list of mods, or in the menu beside the collection's name) puts mods of the collection in use into one `.junkpack` file.
Give it a name, a description and a cover, and tick the mods that go in. Where each piece goes, the fit, colours, sliders, dyes, options and priorities
go along, with a small picture of every piece.

**"With its files"** puts the outfit itself in. It is off for everything you imported, because most Booth terms, many Sims creators and many mod makers don't allow
passing an outfit on, changed or not. Without the files the pack still works for everyone who has the same outfit. What you made yourself in ViceTools
goes along whole.

### Opening a pack

Drop the `.junkpack` on the window (a `.zip` with one in it works too). You see the cover, who made it, what it says, and every mod with its pieces and
options. **Nothing is added until you press Add.**

- Take the tick away from mods or pieces that you don't want, and choose the options.
- "This one is for the outfit ..." means that its files aren't in the pack. Get the outfit from its creator, then press "Choose my copy". Another
  version of it works too, as long as it has the same pieces.
- "Add to": the collection in use, or a new one of the pack's name.

Packs from 0.22 and older (`.v2gmod`) still open.

## Sims 4 clothes

- **One package or a set.** Several `.package` files in one zip, or dropped together, become one mod. Each item has its own
  colours: pick them in the Mods tab, or above the pieces after clicking one.
- **Bare skin is cut away.** A Sims top's mesh holds the whole torso and both arms, with the skin see-through in the
  picture. The app cuts along that line, then rounds the low-detail mesh so it lies on Lucia's body.
- **Recolours need the original mesh.** Put the mesh's `.package` in the same folder. For recolours of the game's own
  clothes, the mesh is taken from The Sims 4 if it is installed on the computer.
- **Left out, with a note:** clothes for children, toddlers and pets, hair, make-up and tattoos (Sims 4 hair isn't read yet), and tights or socks that are only
  painted on the skin. Script mods hold no clothes.
- See-through cloth and glass become solid: GTA VI's garments have no such parts here.
- Tested with the game's real adult body mesh and packages built for the tests, not with every creator's files. If one
  looks wrong, send its name and a help report.

## Cyberpunk 2077 mods

- **What to drop in:** the download from Nexus Mods as it is, or the `.archive` in its `archive\pc\mod` folder. Several archives in one download become one
  mod. You don't need Cyberpunk 2077.
- **Names and icons:** a download usually has lists beside the archive (`.archive.xl`, and `.yaml` in `r6\tweaks`). With them, each garment and each colour
  has the name and the picture that the mod's maker made for the game's inventory. That is why the whole download is better than its `.archive` alone. An
  archive that you unpacked yourself finds its lists as long as the folders stay as they were.
- **What comes out:** one piece for each garment, sorted by the mod's own file names (`t1` a top, `t2` a jacket, `l1` trousers, `s1` shoes), with
  its appearances as colours. Without lists, the names come from the files too. Prints, zips and the like in files of their own go along with their garment. Hair works too.
- **V as a woman or a man:** a mod with both has a choice above the pieces. Take the one nearer to who you dress.
- **Colours.** A garment with pictures of its own keeps them. Most are painted in layers instead: a mask says where, a list says with which paint, and the
  paint is a file of Cyberpunk 2077 itself, which JUNKYARD doesn't open. So **the places are exact and the colours guessed** from names such as
  `black_red`. Under Mods, Edit every paint has its colour and how much of the garment it covers. Paints that the mod brings along are exact.
- **Layer by layer:** "Edit in ViceTools" opens the garment with its layers, as you coloured them. There you can also hide a layer, change the order, make
  one into a fabric, or add your own.
- **Plain parts.** A picture that is only in the game shows as a plain colour. A print of that kind is left out.
- **Left out, with a note:** clothes for children, bodies, skin, cyberware and tattoos.
- **Recolours of the game's own clothes** hold no shapes, so there is nothing to bring in.
- **What stays behind:** glow, holograms, shine and swinging cloth. See-through parts come out solid.
- **Sharing.** A mod stays its maker's, and its page on Nexus Mods says what may be done with it. CD PROJEKT RED's
  [guidelines](https://www.cdprojektred.com/en/fan-content) ask for their permission before their content goes into another game. A pack leaves the mod's
  files out unless you tick them.
- Checked with real mods and with files made up for the tests, not with every maker's. If one looks wrong, send its name and a help report.

## Physics

- **Garments with a hood or loose cloth** (hoodies, robes) are a poor place for a piece: the game may go on moving the old hood, and the
  hair that rests on it. "Place all for me" leaves them alone, and the bar at the bottom offers to move a piece that is on one.
- Clothes bend and move with the body.
- Close to the skin, a piece takes over the body's own bones (once your game is connected), the ones that move chest and
  hips among them, so it should bounce with the body. Not seen in the game yet.
- **VRChat's PhysBones don't carry over.** Chains, ribbons, hoods and skirts follow the nearest body part and don't swing.
  GTA VI's own loose clothes have separate cloth simulation files; modding tools can read them, but none can write new
  ones yet. For the same reason, a tight garment is a safer one to replace than a flowing one.

## In the game

In the game, open Kerosene's menu, then **Addons**, **JUNKYARD**:

- **Modded Clothes** says whether the game has your swaps, and why not.
- **Wear ...** puts a whole outfit on Lucia or Jason. What it replaces, or what would hide it, comes off.
- One switch for each piece.
- **My Own Clothes Back** puts back what was on before.
- **Keep Them On** puts them on again after a respawn, and each time you start the game. A piece that you change for something else
  in the wardrobe is not kept on.

You don't have to own the garment. The page changes only what your lead looks like now, not the save or the wardrobe. It needs Kerosene
0.14.5 or newer (its ViceHook 0.29.2 brought the way to put a garment on); with an older one it still shows, and says so.

A few seconds after you are in the game, a message says whether your swaps are on. When they are not, it says why.

Which garment gets which modded piece is still chosen in the app: the game reads its clothes once, when it starts, so a new choice
needs an install and a restart.

All this is a small plugin (`JUNKYARD.asi`, its source is `tools/windows/alert/alert.c`) for ViceHook and Kerosene. The app puts it
into the mods folder with your swaps and takes it out with "Undo in game"; Setup has a switch for it.

## Not showing in the game?

The bar at the bottom says whether your game read the swaps, from the logs that the launchers and vicerpf's mod loader write.

- **"... without the pictures"**, or the clothes have the right shape and the surface of something else: close the game, open JUNKYARD once, and start the game
  again. Up to 0.24.1 JUNKYARD's helper could leave the picture file out under larp-more-better.
- **A piece from a `.glb` looks flat, or has no picture**: update to 0.24.2 or newer and press "Install again". It reads bumps, plain colours, Mapping nodes and WebP
  pictures. Pictures as KTX2 can't be read: export the file with PNG or JPEG. A bump picture on another UV map than the colours is left out.
- **"... ran without it"**: press **Fix it**. The swaps were in a mods folder that your launcher didn't use. See
  [Which mods folder](#which-mods-folder).
- **On Linux** those are the same folders inside the launcher's Wine or Proton prefix: `%LOCALAPPDATA%` is
  `<prefix>/drive_c/users/<you>/AppData/Local`. The app looks through the prefixes of Steam (also Flatpak and Snap), Lutris, Heroic, Bottles and umu, through
  what Kerosene's installer wrote down, and through Games, Downloads, Desktop and your other drives. While the game is open it sees which program runs it.
- **On a Mac** it looks in CrossOver's, Whisky's and Sikarugir's bottles and beside WinMac's `winmac.exe`. WinMac loads mods only when it is started with
  `WINMAC_MODS=1`.
- **"Your game read it"** and you still see the old clothes: a swap only shows on the garment you put it on. "Don't see it?"
  lists the ones to wear, with their hashes.
- **larp-more-better** maps the game first and starts its mods after it, too late for vicerpf's mod loader, which then does nothing: until
  0.14.0 no swap could show there. JUNKYARD now puts a helper of its own beside the loader (`JUNKYARD-files.dll`, its source is
  `tools/windows/files/files.c`). Under such a launcher it gives the game the rebuilt archives, and everywhere else it does nothing. What it
  did is in `JUNKYARD-files.log` in the mods folder. "Undo in game" takes it out.
- larp and builds made from it start without mods after a crash (Safe Mode): close the game the normal way and start it again.
  In larp-more-better, "Clean Session" must be off.
- Still nothing? Setup, "Copy a help report", and send that.

## Which mods folder

Every launcher has its own, and some go through more than one. The app takes the one that your game last took its mods from: it reads the logs that
ViceHook, Kerosene and vicerpf's mod loader leave there, and, while it is open, sees which launcher runs the game. Setup lists every folder it found
under **What runs your game**, with "Used" at the one it takes. **Use this one** takes another.

| Launcher | Its mods folder |
|---|---|
| VIctory, VIctory-NVIDIA, foxhound, Ocean Drive | `%LOCALAPPDATA%\victory\mods`, or `mods` in `VICTORY_HOME` (not foxhound) |
| Bogdy's VIctory | `mods` next to its `victory-amd.exe` |
| ReVIctory | `mods` in the game's folder, then `%LOCALAPPDATA%\revictory\mods`. It loads mods only with `VICTORY_MODS=1` |
| darner | `%LOCALAPPDATA%\darner\mods`, or where you moved it |
| larp, larp-more-better, Nerr | `mods` next to its `bin` folder, then next to `larp.exe`, then `%LOCALAPPDATA%\larp\mods`. From larp-more-better 0.9.0: next to `larp.exe` |
| larp and larp-amd from AmericasLauncher | `mods` in `%LOCALAPPDATA%\CNF-Larp-Community` or `CNF-Larp-AMD` |
| VODKA | The extra mods folder set in its launcher, or `%LOCALAPPDATA%\VODKA\mods` under AmericasLauncher, then `mods` next to `vodka.exe` |
| Vodka Continued, Tequila | `mods` in `%LOCALAPPDATA%\vodka-continued`; `mods` next to Tequila's `bin` folder |
| Vodka-RDNA, Kovak | `%APPDATA%\app.vglalala.vodka-rdna\mods`, `%APPDATA%\app.kovak\mods` |
| MiniXS | `%LOCALAPPDATA%\minixs\mods` or `%LOCALAPPDATA%\larp\mods` |

- **VODKA with two folders** skips a file that it had already in the first one. With a mod loader in `%LOCALAPPDATA%\VODKA\mods`, a second one next to
  `vodka.exe` never starts, and the swaps beside it never show. Until 0.24.0 they went next to `vodka.exe`; "Fix it" moves them.
- **By hand**: Setup, "What runs your game", then paste the folder (also as `%LOCALAPPDATA%\VODKA\mods`) or press "Browse", press "Get the mod loader"
  if it asks for it, and install again. It stays set until you choose "Find it for me".
- Kelvaroq, Coroq, Vesper, Keystone, Leonida, PengVIn, the first CNF larp and GIMZZY's build don't load mods from a folder like this, so
  swaps can't show there.

## What to know

- A swap changes the garment's **model**, so all its colours change. People in the city who wear it get the new shape
  too, but keep their own copy of its old colours, so they can look odd. A garment few people wear is the better pick.
- All swaps share one 2048 x 2048 picture (the game has one spare pair to show it with), so each install holds the
  whole set. Fewer pieces look sharper.
- A piece can have up to 32,766 points and 65,025 triangles in the game; bigger ones are made lighter by themselves.
- **Hair from an avatar** goes in the Hair slot. The game's own hair is simulated strands with no mesh to replace, but wearing a full-head
  mask makes the game hide it. So the new hair takes such a mask's place, sized to the skull, and the face stays in sight. It turns with the
  head and hangs down the back; it doesn't swing. On Jason the beard is hidden along with his hair. A mask with fur or hair of its own may keep it: pick a
  smooth one.
- Hair ribbons, tails and other pieces with no slot in GTA VI can go on any garment you choose.
- VRChat shaders, animations and menus don't carry over.
- An outfit stays its creator's. Most Booth terms, and many Sims creators, allow changing it for yourself, not sharing it,
  and a mod made from it contains it. EA's own Sims clothes can't be shared.

## How it works

Each piece is lined up with the lead's skeleton bone by bone, moved out of the skin, given the game's bones and written
into the files of a plain garment of the game (three levels of detail), under the name of the garment it replaces. The
kits that use the garment are changed to show a plain picture instead of made cloth. How a new mesh and its picture go
into GTA VI clothes was found by [VicePeds](https://github.com/FrosttysBots/VicePeds), who confirmed it in the game; the
model writer here is our own. Before the game is connected, the fit uses a drawn dress form; after, Lucia's and Jason's
real skeletons and bodies from your own game.

If something goes wrong: Setup, "Copy a help report". It lists versions, settings and the last steps, no outfit files.

More: [VICETOOLS.md](VICETOOLS.md), [COMMANDS.md](COMMANDS.md) (the commands, and Sims 4 outfits on VRChat avatars), [CREDITS.md](../CREDITS.md).
