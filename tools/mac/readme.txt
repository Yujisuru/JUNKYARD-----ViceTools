START
1. Open the zip. Move JUNKYARD and ViceTools together to your Applications folder, or keep both in this one.
2. macOS stops apps that have no paid Apple signature, and these have none. To allow them, open Terminal, type
       xattr -dr com.apple.quarantine
   and a space, drag JUNKYARD onto the Terminal window, and press Return. Do the same with ViceTools. This takes
   away the "downloaded" mark from these two and changes nothing else on your Mac.
   Or open JUNKYARD once, then go to System Settings, Privacy & Security, and press "Open Anyway".
3. Open JUNKYARD. It shows in Chrome, Edge, Brave or Chromium as a window of its own, else in your usual browser.
It needs macOS 12.3 or later, on Apple Silicon or Intel.

NEW
Both apps were opened and tried on Macs with Apple Silicon and Intel, but not with GTA VI, which is itself at an early stage
on a Mac. Importing, fitting and making clothes don't need the game. Please say what works and what doesn't.

THE GAME ON A MAC
- WinMac loads mods from the "mods" folder beside its winmac.exe, inside its target folder, when it is started with
  WINMAC_MODS=1. In Setup, "What runs your game", choose the folder with winmac.exe.
- CrossOver and the like: JUNKYARD looks in their bottles. You can choose the whole bottle too.
Get vicerpf and SixNG for macOS, not the Windows ones. They need the same step 2.

EVERY CHARACTER AND HAIRSTYLE IN 3D
In Terminal, with JUNKYARD in Applications (SixNG and the game chosen in its Setup):
       /Applications/JUNKYARD.app/Contents/MacOS/JUNKYARD render characters
       /Applications/JUNKYARD.app/Contents/MacOS/JUNKYARD render hairstyles

