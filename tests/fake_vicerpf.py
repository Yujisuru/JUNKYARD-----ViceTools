"""A stand-in for vicerpf.exe over a made-up game folder (fake_game.py): only the commands the app runs, in its forms."""
import json
import os
import shutil
import sys

args = sys.argv[1:]
opts = {}
for k in ("--layer", "--names", "--mods", "-o", "--skeleton"):
    if k in args:
        i = args.index(k)
        opts[k] = args[i + 1]
        del args[i:i + 2]
joins = [args[i + 1] for i, a in enumerate(args) if a == "--join"]
as_json = "--json" in args
args = [a for a in args if a not in ("--json", "--yes", "--force")]
if os.environ.get("FAKE_FAIL") and args and args[0] in os.environ["FAKE_FAIL"].split(","):
    sys.stderr.write("error: " + os.environ.get("FAKE_SAYS", "it broke") + "\n")
    sys.exit(1)
if args == ["--version"]:
    print("vicerpf 9.9.9 (stand-in)")
    sys.exit()
with open("fake.json", encoding="utf-8") as f:
    game = json.load(f)
mods = opts.get("--mods") or os.path.join((os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share")), "victory", "mods")
named = os.path.exists("names-read")

if args[0] == "names":
    open("names-read", "w").close()
    sys.stderr.write("reading names 1/2\nreading names 2/2\n")
elif args[0] == "ls":
    if args[1] == "packs.rpf":
        for a in game["archives"]:
            print(json.dumps({"path": "packs.rpf/" + a + ".rpf", "name": a if named else None, "hash": "0", "type": "rpf"}))
    else:
        for e in game["parts"]:
            if e["archive"] == args[1]:
                print(json.dumps({"path": args[1] + "/" + e["name"] + ".zdd", "name": e["name"] if named else None, "hash": e["hash"], "type": "zdd", "virtual": e["virtual"]}))
elif args[0] == "cat":
    e = next(e for e in game["parts"] if e["archive"] + "/" + e["name"] + ".zdd" == args[1])
    with open(e["file"], "rb") as f:
        sys.stdout.buffer.write(f.read())
elif args[0] == "convert" and (args[1].endswith(".zdd") or joins and not all("nude" in j or "player_" in j for j in joins)):
    # garments as models: joined ones with their picture under the entry's name, a lone one bare, as vicerpf does
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    import numpy as np
    from junkyard import gltf
    with open("asked.txt", "a", encoding="utf-8") as f:
        f.write(" ".join(joins or args[1:]) + "\n")
    w, have = gltf.Writer(), {e["archive"] + "/" + e["name"] + ".zdd" for e in game["parts"]}
    for j in joins or [args[1]]:
        if j not in have:
            sys.exit(f"error: no model matches {j}")
        name = os.path.basename(j)
        if joins and name.split("_")[0] in os.environ.get("FAKE_WATCH", "none").split(","):
            sys.stderr.write("left out 1 watches\n")
            continue
        pic = game.get("looks", {}).get(name.split("_")[0]) if joins else None
        p = np.array([[0, 0, 0], [.3, 0, 0], [.3, .5, 0], [0, .5, 0]], np.float32)
        w.add_mesh(name + "_0" if joins else name[:-4], p, np.array([[0, 1, 2], [0, 2, 3]]), [np.array([[0, 1], [1, 1], [1, 0], [0, 0]], np.float32)],
                   normals=np.tile([0, 0, 1], (4, 1)), png=open(pic, "rb").read() if pic else None)
    os.makedirs(os.path.join(opts["-o"], "deep"), exist_ok=True)
    w.save(os.path.join(opts["-o"], "deep", "out.glb"))
elif args[0] == "convert":
    name = "body.glb" if opts.get("--skeleton") else os.path.basename(args[1]) + ".xml"
    if not opts.get("--skeleton") and args[1] not in game["xml"]:
        sys.exit(f"error: {args[1]} is not an entry")
    src = game["bodies"]["female" if "female" in opts["--skeleton"] else "male"] if opts.get("--skeleton") else game["xml"][args[1]]
    if joins and not all(j.split(".rpf/")[-1].split("/")[-1][:-4] in {e["name"] for e in game["parts"]} for j in joins):
        sys.exit("error: a pattern matches no model")
    os.makedirs(os.path.join(opts["-o"], "deep"), exist_ok=True)
    shutil.copy(src, os.path.join(opts["-o"], "deep", name))
elif args[0] == "mod":
    os.makedirs(mods, exist_ok=True)
    if args[1] == "check":
        with open(os.path.join(args[3], "vicerpf-mod.json"), encoding="utf-8") as f:
            m = json.load(f)
        have = {os.path.relpath(os.path.join(r, x), args[3]).replace(os.sep, "/") for r, _, fs in os.walk(args[3]) for x in fs}
        extra = have - set(m["files"]) - {"vicerpf-mod.json"}
        for x in sorted(extra):
            sys.stderr.write(f"error: {x}: names no entry\n")
        sys.exit(1 if extra else 0)
    if args[1] == "install":
        if os.environ.get("FAKE_SLOW"):
            import subprocess
            import time
            sys.stderr.write("rebuilding\n")
            sys.stderr.flush()
            subprocess.Popen([sys.executable, "-c", "import time; time.sleep(6)"])  # holds the output open after a stop
            time.sleep(60)
        to = os.path.join(mods, "vicerpf", "packages", "vrc2gtavi")
        shutil.rmtree(to, ignore_errors=True)
        shutil.copytree(args[3], to, copy_function=shutil.copyfile)
        with open(os.path.join(mods, "vicerpf", "mods.json"), "w", encoding="utf-8") as f:
            json.dump({"mods": [{"name": "vrc2gtavi", "version": "1.0"}], "deployed": ["packs.rpf"]}, f)
        print("vrc2gtavi: installed")
    if args[1] == "uninstall":
        shutil.rmtree(os.path.join(mods, "vicerpf"))
    if args[1] == "list" and os.path.isdir(os.path.join(mods, "vicerpf", "packages", "vrc2gtavi")):
        print(json.dumps({"order": 1, "name": "vrc2gtavi", "version": "1.0", "build": "1.0.2.1", "files": 1}))
    if args[1] == "loader":
        open(os.path.join(mods, "vicerpf_mods.dll"), "w").close()
