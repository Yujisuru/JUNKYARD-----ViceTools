<p align="center"><img src="junkyard/web/logo.svg" width="96" alt="JUNKYARD's logo: clothes piled up on wrecked cars at sunset, with a palm tree next to them"> &nbsp; <img src="vicetools/web/logo.svg" width="96" alt="ViceTools' logo: a neon V whose right arm is a sewing needle, between palm trees at sunset"></p>
<h1 align="center">JUNKYARD + ViceTools</h1>
<p align="center"><b>Put VRChat, Sims 4, Cyberpunk 2077 clothes (and clothes you make yourself) into GTA VI, in place of clothes the game already has.</b></p>
<p align="center">
<a href="../../releases/latest"><img src="https://img.shields.io/github/v/release/Yujisuru/JUNKYARD-----ViceTools?label=download&color=ff3d6e" alt="Newest release"></a>
<a href="../../actions/workflows/tests.yml"><img src="https://img.shields.io/github/actions/workflow/status/Yujisuru/JUNKYARD-----ViceTools/tests.yml?branch=main&label=tests" alt="Tests"></a>
<img src="https://img.shields.io/badge/Windows%20%C2%B7%20Linux%20%C2%B7%20Mac-2ec4c6" alt="Windows, Linux, Mac">
<a href="LICENSE"><img src="https://img.shields.io/badge/licence-GPL--3.0--or--later-blue" alt="GPL-3.0-or-later"></a>
<a href="https://discord.gg/FtReAqN5Nh"><img src="https://img.shields.io/badge/Discord-join-5865F2?logo=discord&logoColor=white" alt="Join the Discord"></a>
</p>

| Your system | Get this from the [newest release](../../releases/latest) | Then |
|---|---|---|
| **Windows** 10, 11 | `JUNKYARD-...-Windows.zip` | Unzip it, open `JUNKYARD.exe` |
| **Linux**, Steam Deck | `JUNKYARD-...-Linux-x86_64.tar.xz` | Unpack it, open `JUNKYARD` |
| **Mac** | `JUNKYARD-...-macOS.zip` | Move both apps to Applications, then [allow them](#install-and-set-up) |

- **JUNKYARD** is the mod manager. It takes in an outfit, fits it to Lucia or Jason, puts each piece on a garment of the game and installs it.
- **ViceTools** is the workshop. It makes new clothes and changes existing ones in 3D, then sends them to JUNKYARD.

Both come in one download for **Windows, Linux
or Mac**, run on your own computer and are free software (GPL-3.0).

> **Experimental.** Swaps have been seen in the game. The newer fitting (since 0.18) and what ViceTools makes are tested up to the installed
> files, not in the game yet. Start with one piece. The Linux and Mac versions open and work on real computers, but haven't been tried
> with the real game yet.
> **PC only:** a standard PS5 or Xbox can't load modded clothing.

![JUNKYARD: Lucia on the stage, her wardrobe beside her](docs/images/junkyard.png)

## Contents

1. [What you need](#what-you-need)
2. [Install and set up](#install-and-set-up)
3. [Guide: your first outfit in the game](#guide-your-first-outfit-in-the-game)
4. [Guide: getting a good fit](#guide-getting-a-good-fit)
5. [Guide: make your own clothes in ViceTools](#guide-make-your-own-clothes-in-vicetools)
6. [Guide: change one of the game's own garments](#guide-change-one-of-the-games-own-garments)
7. [Guide: look things up in the library](#guide-look-things-up-in-the-library)
8. [Guide: every character and hairstyle in 3D](#guide-every-character-and-hairstyle-in-3d)
9. [Guide: Sims 4 clothes](#guide-sims-4-clothes)
10. [Guide: Cyberpunk 2077 mods](#guide-cyberpunk-2077-mods)
11. [Guide: dress other characters](#guide-dress-other-characters)
12. [Guide: mods, collections and packs](#guide-mods-collections-and-packs)
13. [Guide: wearing them in the game](#guide-wearing-them-in-the-game)
14. [Guide: update, undo, remove](#guide-update-undo-remove)
15. [How JUNKYARD works](#how-junkyard-works)
16. [How ViceTools works](#how-vicetools-works)
17. [It doesn't show: what to check](#it-doesnt-show-what-to-check)
18. [Limits](#limits) and [questions](#questions)
19. [For developers](#for-developers)
20. [Credits and licence](#credits-and-licence)

## What you need

| | |
|---|---|
| **A computer** | Windows 10 or 11, Linux on a 64-bit PC (also a Steam Deck in desktop mode), or macOS 12.3 or later. |
| **GTA VI on it**, with a launcher that loads mods | VIctory, larp, larp-more-better, darner or VODKA. On Linux through Wine or Proton, on a Mac through WinMac or CrossOver. |
| **[vicerpf](https://github.com/0x000NULL/vicerpf/releases)** | Free. Reads your game and installs the swaps. Take the one for your system. |
| **About 7 GB free** | For the rebuilt game archive in the mods folder. |
| [Kerosene](https://github.com/ACDevkit/Kerosene) 0.14.5 or newer | The menu in the game that puts the clothes on. |
| [SixNG](https://github.com/holdmysocks/SixNG/releases) | Optional: real colours and prints, and characters with their real face, skin and hair. |
| [Blender](https://www.blender.org) 3.6 or newer | Optional: for work beyond ViceTools' own tools. |

You can import, fit and make clothes without the game. You need it to install, and to see its real clothes and bodies.

## Install and set up

**Windows**

1. Download `JUNKYARD-...-Windows.zip` from [Releases](../../releases/latest) and unzip the **whole folder**.
2. Open `JUNKYARD.exe`. It isn't signed, so Windows may ask: "More info", then "Run anyway".

**Linux**

1. Download `JUNKYARD-...-Linux-x86_64.tar.xz` and unpack the **whole folder** somewhere in your home folder.
2. Double-click `JUNKYARD`, or right-click it and choose "Run as a Program". In a terminal: `./JUNKYARD`. Nothing has to be installed.
3. In Setup, "In your app menu" puts both programs among your others.

**Mac**

1. Download `JUNKYARD-...-macOS.zip`, open it, and move **JUNKYARD** and **ViceTools** together to Applications. They run on Apple Silicon and Intel.
2. macOS stops apps without a paid Apple signature, and these have none. If you trust them, open Terminal and run
   `xattr -dr com.apple.quarantine /Applications/JUNKYARD.app /Applications/ViceTools.app`. It takes away the "downloaded" mark from these two and
   changes nothing else. Or open JUNKYARD once, then press "Open Anyway" in System Settings, Privacy & Security.
3. Open JUNKYARD.

**Then, on every system:** open **Setup** and go down the list. A tick shows what is done.

| Step in Setup | What to do |
|---|---|
| **Your GTA VI folder** | Choose the folder with `packs.rpf` in it. It is only read, never changed. |
| **vicerpf** | Press "Get vicerpf", take the one for your system, unpack it, then choose `vicerpf.exe` (`vicerpf` on Linux and Mac). |
| **The names in your game** | Press "Read the game's names". Once, a few minutes. |
| **The mod loader** | Press "Get the mod loader". vicerpf downloads it into your mods folder. |
| **SixNG** (optional) | Choose `sixng.exe` (`sixng` on Linux, `SixNG.app` on a Mac), then "Read the game for SixNG". Once, several minutes, up to 3 GB. |
| **What runs your game** | Leave it on "Find it for me". It lists every mods folder it found; press "Use this one" at yours if it took another. |
| **JUNKYARD in the game** | Leave it on if you use Kerosene. |

ViceTools uses the same settings, so there is nothing more to set up for it.

**Where the mods folder is on Linux.** The launchers are Windows programs there too, and run in a Wine or Proton "prefix". JUNKYARD looks through the prefixes
of Steam, Lutris, Heroic, Bottles and umu, plus Games, Downloads and the like, and takes the launcher that your game last ran with. Start the game once
before you install. If it finds nothing, choose the launcher's folder or the whole prefix. PengVIn takes only mods made for Linux, so it can't load these.

**On a Mac**, choose the folder with `winmac.exe` (inside WinMac's `target` folder) and start WinMac with `WINMAC_MODS=1`. For CrossOver, choose the
whole bottle. GTA VI on a Mac is itself at an early stage. Making and fitting clothes doesn't need the game.

## Guide: your first outfit in the game

1. **Drop the outfit on the window.** A VRChat `.unitypackage`, `.fbx`, `.glb`, `.vrm` or `.obj`, a Sims 4 `.package`, a Cyberpunk 2077 mod, or the
   `.zip`, `.7z` or `.rar` it came in.
2. **Choose the version**, if it has several: which avatar it was made for, and which colour.
3. **Press "Place all for me".** Each piece goes to a fitting slot (top, trousers, shoes, hat ...) and onto a garment there. To choose yourself: click a
   piece, then click a garment in the wardrobe.
4. **Look at it.** Turn Lucia or Jason with the mouse, and use **Pose** above the stage to bend the arms, walk, lean and sit.
5. **Press "Install in GTA VI"** and wait until it says "Installed". Close the game first if it is open.
6. **Start the game and wear the garment you replaced**, or use [Kerosene's menu](#guide-wearing-them-in-the-game).

**Changed your mind?** The bar at the bottom lists every change since your last install. **Undo** takes back the last one, **Undo all** all of them.

**Which garment should I replace?**

- One you own, or copy its item code (under its name) and wear it with [Save Garage](https://github.com/NotHGM/save-garage).
- One of the same kind and about the same size: a jacket on a jacket.
- Not a hoodie, robe or other loose garment: the game may go on moving its old hood or cloth. "Place all for me" skips those.
- One that few people in the city wear, because they get the new shape too.

## Guide: getting a good fit

Every piece is fitted by itself when you import it. When something still looks off:

| You see | Try |
|---|---|
| Too tight, or skin comes through | Move **Looser / tighter** a little towards looser. Check that "Hide the skin under it" is on. |
| Too big or floating | **Looser / tighter** the other way, or a smaller **Size**. |
| Sits too high, low or to one side | The position sliders. |
| The wrong slot, such as a belt fitted as trousers | Give the piece another slot. |
| Chest or hips have the wrong shape | The outfit's own shape sliders, under Mods, Settings. |
| A hole in the body | Untick "Hide the skin under it". |
| One bad spot | "Edit in ViceTools", then pull, push or smooth it there. |

Check it in all the poses before you install. A stiff hem can still sink into the lap when sitting, and a very different body shape can leave a crease.

## Guide: make your own clothes in ViceTools

![ViceTools: a set of clothes made in it](docs/images/vicetools.png)

1. **Create:** choose Lucia or Jason, then a kind: top, open jacket, dress, trousers, leggings, skirt, swimsuit or bodysuit, briefs, bandeau or crop
   top, socks or stockings, gloves. It is cut to the body.
2. **Model:** drag the sliders for length, neckline, sleeves, looseness and flare.
3. **Shape it by hand** with the tools below. "Both sides" does the same on the other half of the body.
4. **Picture:** choose one of 17 fabrics, its two colours and the pattern's size. Then paint, or put a print on it. "Work in layers" keeps every colour,
   trim and picture apart, so that you can change one later.
5. **Wear:** choose the slot and the garment it takes the place of.
6. **Press "Check my mod".** It says what would go wrong in the game, and fixes most of it.
7. **Press "Send to JUNKYARD"**, and "Install in GTA VI" there.

Change it later and send it again: the same mod is updated, with the choices you made for it in JUNKYARD.

| Key | Tool | Key | Tool |
|---|---|---|---|
| `1` | Look around | `6` | Straight cut |
| `2` | Pull | `7` | Paint |
| `3` | Push out (`Shift`: in) | `8` | Put a picture on it |
| `4` | Smooth | `9` | Fill the whole part |
| `5` | Cut away | `0` | Pick a colour |

`[` and `]` change the brush size. `Ctrl+Z` and `Ctrl+Y` undo and redo, 60 steps back, also after closing.

**More it can do**

- **Whole part at once:** smooth, looser, tighter, finer or lighter mesh, mirror, turned-in edges, an inside, split loose parts.
- **Layers:** colours, fabrics, trims along the edges, fades, pictures and tints. Hide, move or change each one, and paint where it shows. "Find its colours" takes
  a print apart, so that you can change one colour of it. Clothes from Cyberpunk 2077 mods come with their maker's layers.
- **Material:** dye, brightness, relief from the picture or a normal map.
- **Options:** make the piece look one way, press "Add how it looks now", make it look another way, add that too. Whoever uses the mod then picks one in JUNKYARD.
- **Who wears it:** a plain body, the real Lucia or Jason, any other character of your game, or nobody.
- **Blender:** "Open in Blender" shows the piece on the body. Change it, press `N`, open the ViceTools tab, press "Send to ViceTools".
- **Save:** a mod pack, a `.glb` with or without the body, an `.obj`, or the picture to edit in another program.

Every button is explained in [docs/VICETOOLS.md](docs/VICETOOLS.md).

## Guide: change one of the game's own garments

1. In ViceTools, open **Game clothes** (your game must be connected in JUNKYARD's Setup).
2. Search by name, colour or item code, and open a garment in the colour you want.
3. Recolour it, print on it, shorten it, or change its shape.
4. In **Wear**, let it replace itself or another garment, then send it to JUNKYARD.

Such a piece holds Rockstar's model. Keep it for your own game; don't share it.

## Guide: look things up in the library

In ViceTools, press **Library** at the top: clothes, hair, beards, make-up, tattoos and characters. In JUNKYARD, the same hair, beards, make-up and tattoos are
under **Barber and tattoos** at the left, to look at.

| | |
|---|---|
| **Search** | By name, hash or model, for Lucia or Jason. |
| **The hash** | Under each name. Click it to copy it, for Save Garage and other tools. |
| **Where it is** | The file of the game that holds it, and where in it. |
| **See it on Lucia** (or Jason) | Puts it on them, from your own game. |
| **Read them** | Takes the newest list and the tattoos' pictures out of your game, once. |

The names and hashes come with the app; you need nothing else for those. Pictures are made from your own game, so they need it connected, and SixNG set up in JUNKYARD:

| Pictures of | How to get them |
|---|---|
| Tattoos | "Read them": all the drawings in one go. |
| Beards, brows, lashes, make-up | "Take all pictures" on that page. Some seconds each; it stops and goes on when you like. |
| Hairstyles | `Render hairstyles.bat` ([below](#guide-every-character-and-hairstyle-in-3d)), or one at a time with "See it on Lucia". |
| Hair colours | None needed: they are shown as colours. |

**3D models too:** tick that beside "Take all pictures", or press "Make all 3D models" once the pictures are there. You get the head with the beard, brows, lashes or
make-up on (about 3 MB each), and for a tattoo the whole person as they are dressed (about 5 MB each; what lies under the clothes stays hidden). "3D model" saves one as `.glb`.

**What works?** The page of that name says, for each kind of thing, whether you can mod it today:

| | |
|---|---|
| Clothes, shoes, hats, bags, watches, jewellery | Yes: new models and pictures. |
| Hair | An avatar's hair, in place of a full-head mask. The game's own hair is strands, which can't be replaced yet. |
| What characters wear | Yes, piece by piece. |
| Make-up, tattoos, faces | To look at and copy hashes. JUNKYARD can't replace them yet. |

## Guide: every character and hairstyle in 3D

Two files in JUNKYARD's folder make pictures and small 3D models of everybody in your game. They need [SixNG](https://github.com/holdmysocks/SixNG/releases),
best 0.55 or newer, chosen in JUNKYARD's Setup.

| Start | You get |
|---|---|
| `Render characters.bat` | Every story and street character: head to feet, face, and a `.glb` model |
| `Render hairstyles.bat` | Every hairstyle: front, back, and a `.glb` of the hair alone, its strands joined into flat pieces |

1. **Test runs first.** It finds Mandy, checks that she comes out right, then tries characters of other kinds.
2. **It tells you how long everything takes** and how much room it needs. On a gaming PC, everybody takes about half a day. It stops after 12 hours at the latest, the story's characters first.
3. **Leave it running.** You can use the computer. Close the window to stop, and start it again to go on from there.
4. **Look at them:** `Renders`, then `characters`, then `characters.html`. Names, hashes and places are in `characters.csv` too. ViceTools' library and JUNKYARD's
   pages for characters and hairstyles show the pictures and the 3D models by themselves. Were they made in another JUNKYARD folder? Press "3D pictures of everyone", then "Choose a Renders folder".
   Characters that are only a number in the game show as "Woman F713D8CB" or "Man 0007F78B", and you can search for what they wear.

On Linux the files are `Render characters` and `Render hairstyles`. On a Mac, type in Terminal, with JUNKYARD in Applications:
`/Applications/JUNKYARD.app/Contents/MacOS/JUNKYARD render characters`. Options such as `--only mandy`, `--hours 6` and `--quality high` are in
[the commands](docs/COMMANDS.md#every-character-and-hairstyle-in-3d).

These are models of your own copy of the game: keep them for yourself.

## Guide: Sims 4 clothes

- Drop in one `.package`, or a whole set at once. Each item keeps its own colours to choose from.
- **Recolours need the original mesh.** Put the mesh's `.package` in the same folder. For recolours of EA's own clothes, the mesh is taken from
  The Sims 4 if it is installed.
- A Sims top's mesh holds the bare arms and torso too. JUNKYARD cuts that skin away and keeps the cloth.
- Left out, with a note: clothes for children, toddlers and pets, hair, make-up, tattoos, and tights that are only painted on the skin.

There is also a command that fits Sims 4 clothes to a **VRChat avatar**: see [docs/COMMANDS.md](docs/COMMANDS.md).

## Guide: Cyberpunk 2077 mods

1. **Get a clothing mod** from Nexus Mods. It has to bring its own clothes: one that only recolours the game's own has no shapes in it.
2. **Drop the download on the window**, as it is. Nothing has to be installed in Cyberpunk 2077, and you don't need that game.
3. **Choose** the version for V as a woman or a man, and a colour for each garment. Then place and install it like any other outfit.
   With the whole download, not only its `.archive`, clothes and colours have the mod's own names and icons.
4. **Set the paints** under Mods, Edit. Most clothes there are painted in layers: JUNKYARD knows where each paint goes, and guesses its colour from
   the names in the mod. A picture that isn't in the mod shows as a plain colour.
5. **For more than colours,** press "Edit in ViceTools": there each layer can be hidden, moved, or made into denim or leather.

JUNKYARD reads the mod and nothing else: no file of Cyberpunk 2077 itself is opened or included. A mod stays its maker's. Look at its permissions on Nexus
Mods, and at [CD Projekt Red's fan content guidelines](https://www.cdprojektred.com/en/fan-content), which ask for their permission before their content
goes into another game, before you share anything you make from it. [More about these mods](docs/GUIDE.md#cyberpunk-2077-mods)

## Guide: dress other characters

The **Characters** tab has 1,448 of the game's people and 434 ready-made outfits for Lucia and Jason.

1. Find someone by name, by the game's name (`cs_vicki`) or by the number of a look.
2. They stand on the stage in what they wear in your game.
3. Click something they wear and put your piece on it, or put your whole outfit on them.
4. Install.

With SixNG they have their real face, skin and hair. Without it: the right clothes on a plain face.

## Guide: mods, collections and packs

![Options in JUNKYARD: one outfit in three colours](docs/images/junkyard-mods.png)

- **Mods:** every imported outfit is one. Switch it on or off, choose its options and colours, dye it, or use "Copy this mod" to wear it twice.
- **Priority:** when two mods want the same garment, the higher number wins. **Conflicts** lists them.
- **Collections:** whole looks you can switch between at the top of the window. Install puts the current one into the game.
- **Effective changes:** everything the game will get, in one list.
- **Options:** give any mod choices of your own, such as "Colour: choose one" or "Extras: any number". Make it look right, then press "Add how it looks
  now" under Mods, Options.
- **Packs** (`.junkpack`): one mod or a whole look of many in one file, with a cover and a description. "Save a pack" makes one.

![A pack of four mods, opened: the cover, the pieces and the options to choose from](docs/images/junkyard-pack.png)

Drop a pack on the window to see what is in it. **Nothing is added until you say so**: untick what you don't want, choose the options, and put it into
your look or into a new collection. Outfits from VRChat, The Sims and Cyberpunk 2077 are left out of a pack unless you tick "With its files", because
most creators don't allow passing them on. Whoever opens it then needs their own copy. [More about packs and options](docs/GUIDE.md#options-for-a-mod)

## Guide: wearing them in the game

With Kerosene 0.14.5 or newer, open its menu, then **Addons**, **JUNKYARD**:

| | |
|---|---|
| **Modded Clothes** | Says whether the game has your swaps, and if not, why. |
| **Wear ...** | Puts a whole outfit on Lucia or Jason. You don't have to own the garments. |
| One switch for each piece | On or off by itself. |
| **My Own Clothes Back** | What you wore before. |
| **Keep Them On** | Puts them on again after a respawn and at the next start. |

Your save and wardrobe aren't changed. The game reads its clothes once, when it starts, so after a new install you have to restart it.

## Guide: update, undo, remove

- **Update on Windows and Linux:** double-click `Update JUNKYARD.bat` in the app's folder (`Update JUNKYARD` on Linux), or press **Update** in Setup. It gets the newest JUNKYARD
  and ViceTools straight from [the releases here](../../releases/latest), asks first, checks the download, and keeps the old version in `JUNKYARD-backup`. Your mods, settings and
  pictures stay.
- **Update on a Mac:** download the new zip and put its two apps in place of the old ones.
- **Without the internet:** drag a zip you downloaded onto the .bat (on Linux, name it behind the command).
- **Undo in the game:** "Undo in game" takes everything of JUNKYARD out of the mods folder. The game has its own clothes again.
- **Remove:** press "Undo in game", then delete the folder (or the two apps). To delete your mods and settings too, delete
  [their folder](#how-junkyard-works).

*JUNKYARD was called VRC2GTAVI up to 0.19. Coming from there, unzip JUNKYARD to a new folder and delete the old one: your mods and settings are kept apart from it and stay.*

## How JUNKYARD works

The game's own files are never changed. JUNKYARD builds new garment files, vicerpf makes a rebuilt copy of the game's archive with them in the mods
folder, and a small mod loader lets the game open that copy instead of its own.

```mermaid
flowchart LR
    A[Outfit file] --> B[Read]
    B --> C[Fit to the body]
    C --> D[Hide covered skin]
    D --> E[Write garment files]
    E --> F[vicerpf rebuilds the archive]
    F --> G[Mods folder]
    G --> H[GTA VI]
    I[(Your own game)] -. bodies, garments, names .-> C
    I -. read only .-> F
```

**1. Reading.** A `.unitypackage` is unpacked and its models, materials, colours and avatar versions are matched up. FBX, glTF/VRM, OBJ, Sims 4
packages and Cyberpunk 2077 archives are read by JUNKYARD's own readers, so neither Unity nor Blender is needed.

**2. Choosing the slot.** By the piece's name first (English, Japanese and the words Booth creators use), then by where it sits on the avatar. There
are 30 slots, from hats to shoes.

**3. Fitting.** An anime avatar has a big head, small feet and long legs, so scaling alone never works. Instead:

- **From body to body.** JUNKYARD works out the avatar's body from the outfit: its tight pieces, its bones, and the avatar mesh if there is one. Each
  point of the cloth is then carried from that body to Lucia's or Jason's. Tight stays tight, loose stays loose.
- **Hard things keep their shape.** Hats, glasses, masks and shoes are sized by the head or the foot, not stretched.
- **Layers.** A jacket goes over the top, a top over the bra.
- **Movement.** Each point follows the same bones as the skin under it. Buttons and buckles stay stiff, and a lining moves with its outside.
- **Pushed out of the skin** in several poses, not only standing still.

**4. Hiding skin.** The game leaves out skin that clothes cover, by a list in each garment. JUNKYARD looks at each patch of skin from every side in seven
poses, and hides only what can never be seen. Skin that isn't drawn can't poke through.

**5. Writing the garment.** The piece goes into the game's garment format, in three levels of detail for near and far, with at most 32,766 points and
65,025 triangles. The pictures of all pieces are packed into one of 2048 × 2048, because the game has one spare pair to show them with. GTA VI normally
mixes a garment's colours itself, so the garment's entry is changed to show this picture instead.

**6. Installing.** vicerpf rebuilds the archive in the mods folder. Two small helpers go in beside it:

| File | What it does |
|---|---|
| `JUNKYARD-files.dll` | For launchers that start mods too late for vicerpf's loader, such as larp-more-better: it hands the game the rebuilt archives. Elsewhere it does nothing. |
| `JUNKYARD.asi` | The page in Kerosene's menu, and the message that says whether your swaps are on. |

**7. Checking.** JUNKYARD reads the logs of the launcher and the loader, and says in the bar at the bottom whether your game really read the swaps.

**The window** is a page in Edge, Chrome, Chromium or Brave (else your usual browser), served by the program on your own computer only. Nothing about you or your outfits is sent anywhere.

**Linux and Mac** run the same program with the same Python and libraries. Only the mesh simplifier and the way to open files and windows differ. The two helpers above
stay Windows files, because the game is a Windows program everywhere.

**Where your things are:** `%LOCALAPPDATA%\JUNKYARD` on Windows (or `VRC2GTAVI` there if you had it under its first name), `~/.local/share/junkyard` on Linux,
`~/Library/Application Support/JUNKYARD` on a Mac.

| | |
|---|---|
| `project.json` | Your mods, collections and settings |
| `imports` | Outfits that you uploaded through the window |
| `garment pictures` | Your own pictures for the wardrobe |
| `game`, `sixng` | What was read from your game, kept so that it loads fast |
| `build` | The last build and its report |
| `ViceTools` | Your ViceTools projects |

## How ViceTools works

```mermaid
flowchart LR
    A[Create: cut from the body] --> D[Project]
    B[A garment of your game] --> D
    C[A file: VRChat, Sims, Cyberpunk, glb, fbx, obj] --> D
    D <--> E[Blender]
    D --> F[Mod pack]
    F --> G[JUNKYARD]
```

- **New clothes are cut from the body.** ViceTools takes the surface of the lead's body, cuts it along smooth lines for the neckline, sleeves and hem,
  moves it off the skin by the looseness you chose, and lets it hang from where it rests. Skirts are rings of cloth hung on the hips.
- **Then they are laid flat**, panel by panel, as a tailor would, all at the same scale. So a check or stripe has the same size everywhere and isn't
  stretched. The lines on the picture are the edges of those panels.
- **Fabrics are drawn**, not photographed, at their real size, with stitches along the seams if you want.
- **They move straight away.** The cloth takes its bone weights from the skin under it.
- **Nothing is lost.** Every step of a project is kept as a new file, so undo is putting the earlier one back.
- **Sending** writes a mod pack into JUNKYARD's inbox. JUNKYARD picks it up, or opens and does it then.

## It doesn't show: what to check

Look at the bar at the bottom of JUNKYARD first.

| It says, or you see | Do this |
|---|---|
| "... ran without it" | Press **Fix it**. The swaps were in a mods folder that your launcher doesn't use. |
| The swaps go into the wrong mods folder (VODKA has two) | Setup, "What runs your game": press "Use this one" at the right folder, or paste it. [Every launcher's folder](docs/GUIDE.md#which-mods-folder). |
| "Your game read it", but you see the old clothes | You wear another garment than the one you replaced. "Don't see it?" lists the right ones, with their codes. |
| Nothing after you changed something | Install again, then restart the game. |
| larp-more-better shows no mods | "Clean Session" must be off. |
| larp and its forks after a crash | They start once without mods (Safe Mode). Close the game normally and start it again. |
| Linux: your launcher isn't found | Start the game once, press "Check again", or choose the launcher's folder or its whole prefix. |
| Mac: the game shows no mods | Start WinMac with `WINMAC_MODS=1`. |
| Mac: "macOS stopped vicerpf" | Allow it in System Settings, Privacy & Security, "Open Anyway". |
| "python312.dll was not found", or files are missing | Start `Update JUNKYARD.bat`: it gets the missing files again. If that file can't do it (0.21.2 and older), unzip a fresh download to a new folder. |
| A piece bends wrong | Fit panel, "Moves with": try the other choices. Or [set the weights yourself in Blender](docs/GUIDE.md#set-the-weights-yourself-in-blender). |
| JUNKYARD isn't in Kerosene's menu | Update Kerosene to 0.14.5 or newer, in the same mods folder, and install again. |
| "Your drive is full" | Free about 7 GB on the drive of the mods folder. |
| "The game's files are in use" | Close GTA VI and other modding tools. |

**Still stuck?** In Setup press **"Copy a help report"** and paste it in an [issue](../../issues/new/choose) with a picture. It holds versions, settings
and the last steps, no outfit files. Or ask on the [Discord](https://discord.gg/FtReAqN5Nh). Both windows have a button for each.

## Limits

- A swap changes a garment's **model**, so all its colours change, and people in the city who wear it get the new shape too.
- Lace, nets and see-through cloth come out solid.
- The shine is that of the garment you replace.
- Chains, ribbons, skirts and hair move with the body, but don't swing yet. VRChat's PhysBones, shaders and animations don't carry over.
- All pieces share one picture, so fewer pieces look sharper.
- The game's own hair is strands, which can't be replaced. An avatar's hair goes in place of a full-head mask instead.
- Nothing changes while the game runs: install, then start it.

## Questions

**Is the Mac version tested?** GitHub opens both apps on real Macs, Apple Silicon and Intel, and has them bring in an outfit and make clothes. Nobody has tried
them with GTA VI on a Mac yet. Please say in an issue what works and what doesn't.

**Does it work on PS5 or Xbox?** No. A console can't load mods, and JUNKYARD can't change that.

**Does it change my save?** No. It doesn't open saves.

**Are game files included?** No. No files, pictures or models of the game are in this repository or the download. They are read from your own copy.

**Does it use the internet?** Only when you ask: vicerpf downloads its mod loader and a public list of names, and the updater asks GitHub
for a newer release.

## For developers

Python 3.10 or newer:

```
pip install .
junkyard        # the app
vicetools       # the workshop
```

| | |
|---|---|
| `junkyard/` | Reading outfits, fitting, writing garments, and the service behind the window |
| `junkyard/web/` | JUNKYARD's window: plain JavaScript and three.js, no build step |
| `vicetools/` | Patterns, mesh tools, fabrics, projects, and its window |
| `tools/windows/` | The launcher, the updater (Linux uses it too), and the C source of the two helpers in the mods folder |
| `tools/linux/`, `tools/mac/` | What starts it there, and their notes |
| `tests/` | The tests, with a small pretend game, so you don't need the real one |

Tests: `pip install .[test]`, then `python -m pytest`. `tools/make_windows.py` puts the Windows folder together, `tools/make_unix.py` the Linux package and
the Mac apps; what they need is written at their tops.

More to read: [the long guide](docs/GUIDE.md), [ViceTools](docs/VICETOOLS.md), [commands](docs/COMMANDS.md), [helping out](CONTRIBUTING.md),
[what changed](CHANGELOG.md).

## Credits and licence

[Based on Save Garage by NotHGM (https://github.com/NotHGM/save-garage)](https://github.com/NotHGM/save-garage)

JUNKYARD is a **modified version, not the official Save Garage**. NotHGM doesn't make, check or support it. The wardrobe's garments, names,
colours, slots and item codes, and the look of the window, are Save Garage's work, under GPL-3.0 with the terms in
[NOTICE-SaveGarage.txt](NOTICE-SaveGarage.txt). You can [support the original](https://savegarage.dev/support).

The numbered looks and ready-made outfits come from Astra XO:

Astra XO by JazzBuzz (https://github.com/jazzbuzz/astraxo-gta6-save-editor) - Discord: https://discord.gg/vmpcVMerAN

Those tables are changed here, and JUNKYARD is not an official Astra XO. See [NOTICE-AstraXO.txt](NOTICE-AstraXO.txt).

**JUNKYARD + ViceTools Features and Development by 3ˣ‿ˣSTYLE**

Base UI inspiration by Boyley1996's LeonidaLabsSE (https://github.com/Boyley1996)

It stands on the work of vicerpf (0x000NULL), VicePeds (FrosttysBots), SixNG (holdmysocks), Kerosene and ViceHook, s4pi and TS4SimRipper, and on the
ideas of Penumbra and TexTools. Everyone is in [CREDITS.md](CREDITS.md).

Copyright (C) 2026 3Style, and the authors named in CREDITS.md for their parts. **GPL-3.0-or-later**, no warranty. Not made or approved by Rockstar Games, Take-Two Interactive, VRChat, Electronic Arts, Maxis or CD PROJEKT RED.
