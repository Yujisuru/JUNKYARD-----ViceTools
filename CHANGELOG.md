# What changed

## 0.26.1

- **Fixed: picking a character said "p.o?.split is not a function".** It came with 0.26.0 and hit every character of the app's own list.
- **Fixed: JUNKYARD could freeze for good with SixNG.** It happened once there was no picture of the clothes left to take, after six had failed in a row, or when pictures were switched off while one was being taken.
- **Fixed: in ViceTools' library, the 3D model was too large and off to the side** on screens that Windows shows at 125% or 150%.
- Searching for a character finds names first, then what people wear, and now for everyone: "cowboy hat", "high heels", "police".
- Fixed: typing in the search before the characters were there broke the page.
- Fixed in ViceTools: a change that was still on its way when you opened another project could go to the wrong one, or bring the first one back. Moving two sliders quickly could lose the first.
- Fixed in ViceTools: errors when a part was deleted, moved or painted on while another change was still running, and with fabrics on a model that has no picture layout.
- Fixed: saving a pack twice in a row, the help report while your game was being read, and options, "see" and "go to" on something that had just been removed.
- Both windows are now opened and clicked through by a test before each release.

## 0.26.0

- **ViceTools works in layers.** Put colours, fabrics, trims, fades, pictures and tints on top of each other, and recolour, hide, move or swap each one whenever you like. The brush paints on a layer of its own, or says where a layer shows.
- **Clothes from Cyberpunk 2077 mods open with the layers their maker painted them in**: base cloth, trim, metal, print. Turn the trim into denim, or hide the metal. From JUNKYARD too, with the paints and the dye that you chose there.
- **"Find its colours"** takes any picture apart: change one colour of a print, and the rest stays, with its folds.
- **"Trim on the edges"** follows hems, cuffs and necklines, also after you cut the piece anew.
- **Real names and pictures.** Drop the whole download of a Cyberpunk 2077 mod in, and its clothes have the names and icons that its maker wrote for the game's inventory, for each colour, instead of names guessed from the files.
- Bringing in a Sims 4 or Cyberpunk 2077 mod, ViceTools asks which colour you want, takes the version for men when you work on Jason, and picks the slot by itself.
- **"Check my mod"** looks a piece over before it goes to JUNKYARD: parts that hang on no bone, cloth that tears in a pose, skin that pokes through, small holes, loose bits, a piece that is inside out, pictures that are missing, coarse or
  clear, too many triangles, no slot, options that look the same. Each comes with what to do, most with a button that does it. "Send to JUNKYARD" checks first.
- Two new tools in ViceTools: close small holes, and take loose bits away.
- **JUNKYARD has a look of its own.** Black paper on a hot ground, everything on the slant, names cut out letter by letter, and a menu that snaps out where you point. The whole window goes with who you
  dress: Lucia in hot red, Jason in deep blue.
- **So does ViceTools.** A yellow room full of old television sets, with stripes of retro colour. The dial at the top changes the channel.
- **Rather calm? "Simple look"** at the bottom left, or the palette at the top right, turns both windows to quiet graphite with one accent colour. Press it again for the bold look.
- **Larger 3D views**, and the buttons over them no longer cover the head or the feet.
- **Who made it stands at the top now**, beside the name, on black.
- **What the batches made shows in JUNKYARD too.** Pick a character and their finished 3D model is there at once, also before your game is connected. Made by another copy of JUNKYARD? "3D pictures of everyone"
  has a button to choose its Renders folder. They show while more are being made.
- **Everyone the batch made is in both apps, about 1,290 people more than before.** The game has many characters under a number instead of a name. They stand in the lists as "Woman F713D8CB" or
  "Man 0007F78B", with their picture, their 3D model and what they wear. Search for clothes too: "high heels", "police", "cowboy hat". In ViceTools, "Known by number" shows only them.
- Pieces the wardrobe has no name for now say what they are ("Sneakers", "Cargo trousers") instead of "Unnamed piece".
- Fixed: ViceTools left the details of a character empty once a batch had made them.
- Fixed: ViceTools showed a wrong hash for the creatures of the story.
- **"What's new" greets you.** Both apps open on it at once and load behind it, under two palms with the washing hung between them: JUNKYARD at sunset, ViceTools in its workshop. Press Start, the
  palms part, and the window is there. Untick "Show this at every start" and it only comes after an update. It is also at the left, whenever you like.
- **New logos.** JUNKYARD's is a pile of clothes on old wrecked cars, with a palm tree next to it. ViceTools' V has a sewing needle for its right arm. Their names light up in neon at the top.
- **A new look for both windows.** Your mods in sections at the left, the model on a stage in the middle, the wardrobe at the right, and one bar at the bottom that counts your changes.
- **It says when something is done.** Installed, saved, sent and undone each get a clear message, with what to do next.
- **Undo and Undo all.** The bar lists every change since your last install. Take back the last one, or all of them.
- **ViceTools has a library.** Clothes, hair, beards, make-up, tattoos and every character: pictures, the hash to copy, and where each one lies in the game's files. "See it on Lucia" puts it on her. The pictures are made from your own game.
- **JUNKYARD has pages for hairstyles, hair colours, beards, brows, lashes, make-up and tattoos**, under "Barber and tattoos". They are to look at: names, pictures, the hash to copy, where each one lies, and "See it on Lucia" (or Jason). The pictures and hair models that `Render hairstyles.bat` made show there too, on Lucia with your outfit.
- **"Take all pictures"** goes through a page by itself, in both windows: it puts each beard, make-up or tattoo on Lucia or Jason and keeps a picture. You can go on working, stop at any time, and go on later.
- **3D models of beards, brows, lashes, make-up and tattoos too.** Tick "3D models too", or press "Make all 3D models" when the pictures are there. They open at once from then on, and each can be saved as `.glb`: the head with it on, or for a tattoo the whole person.
- **ViceTools says what works.** "What works" shows, for each kind of thing, whether it can be modded today, and how.
- **`Render characters.bat` and `Render hairstyles.bat`** make a small 3D model and pictures of every character and every hairstyle of your game, with SixNG. They start with Mandy and a few test runs, stop after 12 hours at the latest, and go on
  where they were when you start them again. With SixNG 0.55 or newer, hair strands are joined into flat pieces: smaller files, quicker, and better to look at.
- **Buttons for the Discord and for reporting a problem on GitHub** in both windows.
- Fixed: **"Unable to allocate 2.93 TiB"** at the install, with a hat whose small knit pattern repeats hundreds of times (GitHub issue 2). It came with 0.24.2.
- Fixed: a few stray faces with wild texture coordinates no longer spoil the picture of the whole piece.
- Fixed: a mod couldn't be removed when its file lay on another drive than JUNKYARD's own folder.
- **larp-more-better 0.9.0 works.** It turns the game into a program of its own and opens the archives with Microsoft's DirectStorage library, past vicerpf's mod loader and past JUNKYARD's helper. The helper now also looks where every opening of a file ends up.
- Its mods folder is `mods` next to `larp.exe`; JUNKYARD finds it.
- Fixed: a tiny tear in some of ViceTools' own patterns for Jason. "Check my mod" found it.

## 0.24.2

- **Fixed: wrong pictures on swaps under larp-more-better.** JUNKYARD's helper for launchers that start their mods late could pass over the file with the pictures, by what the launcher had left in memory. The clothes had the right
  shape and the surface of something else. Opening this version puts the corrected helper in: close the game first, open JUNKYARD, then play. If a file is ever left out again, JUNKYARD says so.
- **`.glb` and `.vrm` files keep their whole look.** Bumps (the knit of a hat, seams, folds), colours without a picture, patterns repeated or turned with Blender's Mapping node, a second set of coordinates, cut-outs, and WebP pictures.
  Until now only the plain colour picture was read. Press "Install again" for swaps from such files.
- The 3D view shows bumps, and "Save for Blender" writes them.
- Fixed: a plain colour with fine bumps got too few pixels in the game.
- The help report says which pictures each piece has.

## 0.24.1

- **Fixed: swaps went into the wrong mods folder with VODKA.** VODKA can have two: one in AppData and one next to `vodka.exe`. JUNKYARD took the second, while the game took its mods from the first.
  It now knows the folders of every launcher that loads mods this way, in the order each goes through them, and takes the one your game really used. Swaps in the wrong one? Press "Fix it": it moves them.
- **Setup lists every mods folder it found**, with its path and when your game last used it. "Use this one" takes another.
- The Mods folder box takes a path with `%LOCALAPPDATA%` in it, and makes the `mods` folder if your launcher has none yet.
- Choosing a launcher from the list takes the folder it really uses (larp-more-better's own, not larp's). "VODKA" found nothing there before.
- Vodka Continued, Tequila, Nerr and larp-amd are recognised while the game is open. For Bogdy's VIctory it is the folder next to its program, for darner the one you moved it to.
- The guide has a table of every launcher's folder.

## 0.24.0

- **Clothes from Cyberpunk 2077 mods.** Drop the download from Nexus Mods on the window, or its `.archive`. Each garment goes to its slot, with its own appearances as colours, and is fitted from V's body to Lucia's or Jason's.
- **Paint by paint.** Most clothes there are painted in layers. JUNKYARD puts every paint where the mod's maker did. Its colour is a guess from the names, because the paints themselves are part of
  Cyberpunk 2077 and JUNKYARD only reads the mod: change each one under Mods, Edit.
- Hair from such mods works too, as hair from avatars does.
- **`.7z` and `.rar` downloads** open as `.zip` does, for every kind of outfit. (A `.rar` needs `tar`, which Windows and macOS have; on Linux, bsdtar, 7-Zip or unrar.)
- ViceTools brings in Cyberpunk 2077 clothes as well.

## 0.23.0

- **Several mods in one pack.** "Save a pack" puts any mods of a collection, or the whole look, into one `.junkpack` file, with a cover, a description and a picture of every piece.
- **Look before you add.** Opening a pack shows who made it, what is in it and what each option looks like. Nothing is added until you say so.
- **Take only what you want.** Untick mods or single pieces, choose the options, and put them into the collection in use or a new one. If an outfit isn't in the pack, show JUNKYARD your own copy.
- **Options for every mod.** VRChat and Sims outfits can have groups of options too: Mods, Options, "Add how it looks now". Each gets its picture by itself.
- ViceTools: a cover for the pack, notes and pictures for options.
- A pack inside a `.zip` opens too. Packs from older versions (`.v2gmod`) still open; new ones need 0.23.0.
- Fixed: a copy of a mod from ViceTools lost its options and showed parts that should be hidden.

## 0.22.0

- **Your own bone weights stay.** Weight a piece on the game's bones in Blender, import the .glb, and it moves as you made it. Until now JUNKYARD put the body's weights over them.
- **"Save ... on Lucia's bones"** (Mods, Edit): the piece as it fits now, with the body and the game's skeleton, ready for weight painting. The guide has the steps.
- **"Moves with"** in the Fit panel: automatic, the weights in the file, or the body under it. So an avatar's own weights can be kept too.

## 0.21.3

- **Fixed: "python312.dll was not found".** Windows' own "Extract all" left four files out of the zips of 0.21.1 and 0.21.2, because they were packed in a way it can't read. The zip is packed
  the plain way again, and GitHub unpacks every version as Windows does and compares each file before it is published.
- **Every version is scanned with Windows Security** (Microsoft Defender, newest definitions, strictest setting) before it is published.
- **A folder with missing files repairs itself.** JUNKYARD.exe says which file is missing, and `Update JUNKYARD.bat` gets it again. It works even when Python itself is missing.
- After an update, every file is checked. If an antivirus takes one away, the updater says which one and puts the old version back.
- **VRC2GTAVI is gone:** no VRC2GTAVI.exe and no other file of that name in the download any more, and an update removes what is left of it.
- `Start ViceTools.cmd` opens ViceTools without its .exe.

## 0.21.2

- **Update goes straight to the releases on GitHub**, as Kerosene's does: it shows the newest version, asks once, downloads and checks it, and puts both programs in place. It looks
  among your downloads only when GitHub doesn't answer.
- When GitHub has been asked too often from your address, it finds the newest release another way.

## 0.21.1

- Update looks for new versions on GitHub by itself, on Windows and Linux. A Mac gets a button to the download page.
- "Report a problem" in Setup opens the form on GitHub.
- GitHub tests every change on Windows, Linux and Mac, and opens the downloads on real computers of each kind.
- Smaller downloads: parts of the libraries that nothing here uses are left out. Linux's is a `.tar.xz` now.

## 0.21.0

- **JUNKYARD and ViceTools for Linux and Mac**, each as one download with everything in it.
- **Linux:** finds the launchers inside the Wine and Proton prefixes of Steam, Lutris, Heroic, Bottles and umu, and sees which one runs the game. Has the
  desktop's own file window, an updater, and a button that puts both programs in the app menu.
- **Mac:** two apps for Apple Silicon and Intel. Looks in CrossOver's bottles and beside WinMac.
- Setup asks for the tools of your system, and says so when a tool is the one for Windows.
- A much longer README, with guides and how both programs work.

## 0.20.0

- **VRC2GTAVI is called JUNKYARD now.** The program, its window, the page in Kerosene's menu, the updater and the files in the mods folder have the
  new name. The old updater does the step, and your mods, settings, projects and installed swaps stay.
- The files an older version put into the mods folder get their new names the next time JUNKYARD is open while the game is closed.
- The Python package is `junkyard`, and so is the command. `VRC2GTAVI_DATA` still works beside `JUNKYARD_DATA`.
- The updater closes an open ViceTools too, which 0.19 forgot.
- Mod packs keep their ending, `.v2gmod`, so old and new ones open in both.

## 0.19.0

- **ViceTools:** a program of its own to make and change clothes: eleven kinds cut to the body, shaping, cutting and painting tools, 17 fabrics, Blender
  and back, options, packs, and "Send to JUNKYARD".
- Option groups in mods, as in Penumbra.
- The real Lucia, Jason and other characters on the stage of both programs, from the player's own game.

## 0.18.0

- Every import is fitted from the body it was made for to the lead's body, with the body's own bone weights, the skin under it left out, and layers kept
  apart. New poses: walking and leaning.

## 0.17.0

- An avatar's hair goes in the Hair slot, in place of a full-head mask.

## 0.16

- Sleeves and legs follow the lead's real joints. Poses on the stage.
- Pieces on garments with a hood or loose cloth can be moved to a calmer one with one button.

## 0.15

- Swaps show under larp-more-better, which starts its mods after the game.

## 0.14.0

- A page in Kerosene's menu puts the clothes on in the game.
- The real colours and prints of the wardrobe's clothes, through SixNG.

## Earlier

- 0.11: the updater, and the search for the launcher that is really used.
- 0.9: the game's characters and ready-made outfits.
- 0.8: pictures of the clothes from the player's own game.
- 0.7: Sims 4 clothes.
- 0.6: mods, collections, priorities, conflicts and packs.
- 0.5: the first window: import, fit, place, install.
