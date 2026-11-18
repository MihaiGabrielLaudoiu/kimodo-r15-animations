"""Generate anime-style R15 animation clips compatible with scripts/import_r15.py."""

import argparse
import json
import math
from pathlib import Path

BONES = {
    "HumanoidRootPart": None,
    "LowerTorso": "HumanoidRootPart",
    "UpperTorso": "LowerTorso",
    "Head": "UpperTorso",
    "LeftUpperArm": "UpperTorso",
    "LeftLowerArm": "LeftUpperArm",
    "LeftHand": "LeftLowerArm",
    "RightUpperArm": "UpperTorso",
    "RightLowerArm": "RightUpperArm",
    "RightHand": "RightLowerArm",
    "LeftUpperLeg": "LowerTorso",
    "LeftLowerLeg": "LeftUpperLeg",
    "LeftFoot": "LeftLowerLeg",
    "RightUpperLeg": "LowerTorso",
    "RightLowerLeg": "RightUpperLeg",
    "RightFoot": "RightLowerLeg",
}

IDENTITY = (0.0, 0.0, 0.0)
FPS = 30


def q(x=0.0, y=0.0, z=0.0):
    """Quaternion from degrees in XYZ order, returned as {w,x,y,z}."""
    rx, ry, rz = [math.radians(v) * 0.5 for v in (x, y, z)]
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    w = cx * cy * cz + sx * sy * sz
    qx = sx * cy * cz - cx * sy * sz
    qy = cx * sy * cz + sx * cy * sz
    qz = cx * cy * sz - sx * sy * cz
    return {"w": round(w, 6), "x": round(qx, 6), "y": round(qy, 6), "z": round(qz, 6)}


def smooth(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def blend(a, b, t):
    return a + (b - a) * smooth(t)


BASE = {}


def pose(**angles):
    out = {}
    for bone, parent in BONES.items():
        value = angles.get(bone, IDENTITY)
        if bone != "Head" and value[0] == 0.0 and value[1] == 0.0 and value[2] != 0.0:
            value = (value[2], 0.0, 0.0)
        base = BASE.get(bone, IDENTITY)
        rot = q(base[0] + value[0], base[1] + value[1], base[2] + value[2])
        out[bone] = {
            "position": [0.0, 0.0, 0.0],
            "rotation": rot,
            "parent": parent,
        }
    return out


def clip_idle(seconds=3.0):
    frames = int(seconds * FPS)
    keys = []
    for f in range(frames):
        p = f / FPS
        breath = math.sin(p * 2.0 * math.pi / seconds)
        sway = math.sin(p * 2.0 * math.pi / seconds + 0.6)
        poses = pose(
            LowerTorso=(0, 0, breath * 1.2),
            UpperTorso=(0, 0, -breath * 1.5),
            Head=(sway * 2.0, sway * 3.0, 0),
            LeftUpperArm=(0, 0, -8 + breath * 1.5),
            RightUpperArm=(0, 0, 8 - breath * 1.5),
            LeftLowerArm=(0, 0, -12),
            RightLowerArm=(0, 0, 12),
        )
        keys.append({"time": round(p, 4), "poses": poses})
    return keys


def clip_run(seconds=1.2):
    frames = int(seconds * FPS)
    keys = []
    cycle = seconds / 2.0
    for f in range(frames):
        p = f / FPS
        phase = 2.0 * math.pi * (p % cycle) / cycle
        swing = math.sin(phase)
        lift = max(0.0, math.sin(phase + math.pi / 2))
        poses = pose(
            HumanoidRootPart=(0, 0, 0),
            LowerTorso=(0, 0, 14 + swing * 2.0),
            UpperTorso=(0, 0, -6),
            Head=(0, -swing * 3.0, 4),
            LeftUpperArm=(0, 0, -35 - swing * 34),
            LeftLowerArm=(0, 0, -52 - abs(swing) * 18),
            RightUpperArm=(0, 0, 35 + swing * 34),
            RightLowerArm=(0, 0, 52 + abs(swing) * 18),
            LeftUpperLeg=(0, 0, -28 * swing),
            LeftLowerLeg=(0, 0, -18 - lift * 42),
            LeftFoot=(0, 0, 8 + lift * 10),
            RightUpperLeg=(0, 0, 28 * swing),
            RightLowerLeg=(0, 0, -18 - (1.0 - lift) * 42),
            RightFoot=(0, 0, 8 + (1.0 - lift) * 10),
        )
        keys.append({"time": round(p, 4), "poses": poses})
    return keys


def clip_limp(seconds=2.0):
    frames = int(seconds * FPS)
    keys = []
    for f in range(frames):
        p = f / FPS
        phase = 2.0 * math.pi * p / seconds
        s = math.sin(phase)
        dip = max(0.0, s)
        poses = pose(
            LowerTorso=(0, 0, 3 + dip * 5),
            UpperTorso=(0, 0, -4 - dip * 3),
            Head=(dip * 4, -dip * 5, 0),
            LeftUpperArm=(0, 0, -18 - s * 16),
            LeftLowerArm=(0, 0, -30),
            RightUpperArm=(0, 0, 22 + s * 14),
            RightLowerArm=(0, 0, -55 - dip * 18),
            LeftUpperLeg=(0, 0, -22 * s),
            LeftLowerLeg=(0, 0, -12 - max(0.0, -s) * 30),
            RightUpperLeg=(0, 0, 12 * s - 6),
            RightLowerLeg=(0, 0, -18 - dip * 12),
            RightFoot=(0, 0, 10),
        )
        keys.append({"time": round(p, 4), "poses": poses})
    return keys


def clip_slash(seconds=1.5):
    frames = int(seconds * FPS)
    keys = []
    stops = [
        (0.00, {"RightUpperArm": (0, 0, -55), "RightLowerArm": (0, 0, -35),
                "UpperTorso": (0, -20, 0), "LeftUpperArm": (0, 0, -45)}),
        (0.30, {"RightUpperArm": (0, 0, 30), "RightLowerArm": (0, 0, -8),
                "UpperTorso": (0, 28, 0), "LeftUpperArm": (0, 0, 30),
                "Head": (0, 14, 0)}),
        (0.62, {"RightUpperArm": (0, 0, -70), "RightLowerArm": (0, 0, -50),
                "UpperTorso": (0, -26, 0), "LeftUpperArm": (0, 0, -50)}),
        (0.95, {"RightUpperArm": (0, 0, 40), "RightLowerArm": (0, 0, -5),
                "UpperTorso": (0, 32, 0), "LeftUpperArm": (0, 0, 35),
                "Head": (0, 16, 0)}),
        (1.25, {"RightUpperArm": (0, 0, 8), "RightLowerArm": (0, 0, -18),
                "UpperTorso": (0, 4, 0), "LeftUpperArm": (0, 0, -12)}),
        (1.50, {"RightUpperArm": (0, 0, 0), "RightLowerArm": (0, 0, 0),
                "UpperTorso": (0, 0, 0), "LeftUpperArm": (0, 0, 0)}),
    ]
    for f in range(frames):
        p = f / FPS
        i = 0
        while i < len(stops) - 2 and p > stops[i + 1][0]:
            i += 1
        t0, a = stops[i]
        t1, b = stops[i + 1]
        t = (p - t0) / max(1e-6, t1 - t0)
        angles = {}
        for bone in set(a) | set(b):
            angles[bone] = tuple(
                blend(a.get(bone, IDENTITY)[j], b.get(bone, IDENTITY)[j], t)
                for j in range(3)
            )
        angles.setdefault("LeftLowerLeg", (0, 0, -6))
        angles.setdefault("RightLowerLeg", (0, 0, -10))
        keys.append({"time": round(p, 4), "poses": pose(**angles)})
    return keys


CLIPS = {
    "anime_idle": clip_idle,
    "anime_run": clip_run,
    "anime_limp": clip_limp,
    "anime_slash_combo": clip_slash,
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parent.parent / "out")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for name, fn in CLIPS.items():
        data = {
            "fps": FPS,
            "pose_space": "local",
            "rest_calibration_applied": False,
            "clip": name,
            "keyframes": fn(),
        }
        path = args.out / f"{name}.r15.json"
        path.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
        print(f"wrote {path} ({len(data['keyframes'])} frames)")


if __name__ == "__main__":
    main()
