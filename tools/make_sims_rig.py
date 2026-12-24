"""Write junkyard/data/sims_adult_rig.json: the joints of The Sims 4's adult skeleton, measured in metres.

    python tools/make_sims_rig.py <TS4SimRipper folder>

Read from the rig file that comes with TS4SimRipper by CmarNYC (GPL-3.0, https://github.com/CmarNYC-Tools/TS4SimRipper).
Every bone's name is kept, because a mesh names its bones by a hash of the name; only the joints a garment hangs on keep a
place of their own, and the rest (attachment points, face bones) go with the joint they hang from.
"""
import json
import os
import re
import struct
import sys

import numpy as np

KEEP = re.compile(r"^b__(ROOT_bind|Pelvis|Spine\d|Neck|Head|[LR]_(Clavicle|UpperArm|Forearm|ForearmTwist|ShoulderTwist|Hand|Thumb\d|"
                  r"Index\d|Mid\d|Ring\d|Pinky\d|Thigh|ThighTwist|Skirt|Calf|Foot|Toe)|CAS_[LR]_Breast)__$")


def turn(q):
    n = sum(v * v for v in q) ** 0.5
    if n < 1e-9:
        return np.eye(3)
    x, y, z, w = (v / n for v in q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def read(path):
    """[(name, parent index, place)] of a .grannyrig."""
    with open(path, "rb") as f:
        d = f.read()
    count, p, world, out = struct.unpack_from("<i", d, 8)[0], 12, [], []
    for _ in range(count):
        v = struct.unpack_from("<10f", d, p)
        n = struct.unpack_from("<i", d, p + 40)[0]
        name = d[p + 44:p + 44 + n].decode("ascii")
        p += 44 + n
        parent = struct.unpack_from("<i", d, p + 4)[0]
        p += 16
        m = np.eye(4)
        m[:3, :3], m[:3, 3] = turn(v[3:7]) * np.array(v[7:10]), v[:3]
        world.append(m if parent < 0 else world[parent] @ m)
        out.append((name, parent, world[-1][:3, 3]))
    return out


if __name__ == "__main__":
    rows = read(os.path.join(sys.argv[1], "src", "S4_Adult_RIG.grannyrig"))
    joints, others = [], []
    for name, parent, at in rows:
        up = parent
        while up >= 0 and not KEEP.match(rows[up][0]):
            up = rows[up][1]
        up = rows[up][0] if up >= 0 else None
        if KEEP.match(name):
            joints.append([name, up, *(round(float(v), 3) + 0.0 for v in at)])
        else:
            others.append([name, up])
    to = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "junkyard", "data", "sims_adult_rig.json")
    with open(to, "w", encoding="utf-8") as f:
        json.dump({"from": "Joint places measured from the rig in TS4SimRipper by CmarNYC (GPL-3.0)", "joints": joints, "others": others}, f, separators=(",", ":"))
    print(len(joints), "joints,", len(others), "others,", os.path.getsize(to), "bytes")
