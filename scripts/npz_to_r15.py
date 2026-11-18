"""Convert a Kimodo SOMA (somaskel77) NPZ into Roblox R15 keyframes JSON.

Rotations are parent-relative (Motor6D.Transform semantics):
R_b(t) = G_parent(t)^T * G_b(t), with G_parent the global rotation of the R15
parent bone. Only the root pose (HumanoidRootPart) carries translation.
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

REQUIRED_ARRAYS = (
    "posed_joints",
    "global_rot_mats",
    "local_rot_mats",
    "root_positions",
    "global_root_heading",
    "foot_contacts",
)

DEFAULT_RIG = Path(__file__).resolve().parent.parent / "rigs" / "soma_to_r15.json"


def load_rig(path):
    rig = json.loads(Path(path).read_text(encoding="utf-8"))
    if rig.get("mapping_status") != "verified":
        raise ValueError(
            f"Rig mapping is not verified (status={rig.get('mapping_status')!r}). "
            "Refusing to guess joint indices."
        )
    source = rig.get("joint_order_source") or {}
    if not source.get("verified"):
        raise ValueError(
            "Rig joint order is unverified. Refusing to convert with invented indices. "
            f"Source: {source.get('url') or 'not specified'}"
        )
    if not rig.get("bones"):
        raise ValueError(f"Rig {path} has no bone mapping.")
    return rig


def matrix_to_quaternion(matrix):
    m = np.asarray(matrix, dtype=np.float64)
    tr = float(m[0, 0] + m[1, 1] + m[2, 2])
    if tr > 0.0:
        s = np.sqrt(tr + 1.0) * 2.0
        w = 0.25 * s
        x = (m[2, 1] - m[1, 2]) / s
        y = (m[0, 2] - m[2, 0]) / s
        z = (m[1, 0] - m[0, 1]) / s
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = np.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2]) * 2.0
        w = (m[2, 1] - m[1, 2]) / s
        x = 0.25 * s
        y = (m[0, 1] + m[1, 0]) / s
        z = (m[0, 2] + m[2, 0]) / s
    elif m[1, 1] > m[2, 2]:
        s = np.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2]) * 2.0
        w = (m[0, 2] - m[2, 0]) / s
        x = (m[0, 1] + m[1, 0]) / s
        y = 0.25 * s
        z = (m[1, 2] + m[2, 1]) / s
    else:
        s = np.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1]) * 2.0
        w = (m[1, 0] - m[0, 1]) / s
        x = (m[0, 2] + m[2, 0]) / s
        y = (m[1, 2] + m[2, 1]) / s
        z = 0.25 * s
    q = np.array([w, x, y, z], dtype=np.float64)
    norm = np.linalg.norm(q)
    if not np.isfinite(norm) or norm == 0.0:
        raise ValueError("Degenerate rotation matrix produced an invalid quaternion.")
    return q / norm


def heading_to_quaternion(heading):
    hx, hz = float(heading[0]), float(heading[1])
    if hx == 0.0 and hz == 0.0:
        return np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float64)
    yaw = np.arctan2(hx, hz)
    half = 0.5 * yaw
    return np.array([np.cos(half), 0.0, np.sin(half), 0.0], dtype=np.float64)


def quaternion_values(quaternion):
    if isinstance(quaternion, dict):
        return [quaternion.get(key) for key in ("w", "x", "y", "z")]
    if isinstance(quaternion, np.ndarray):
        return list(quaternion) if quaternion.shape == (4,) else None
    if isinstance(quaternion, (list, tuple)) and len(quaternion) == 4:
        return list(quaternion)
    return None


def is_quaternion(quaternion):
    values = quaternion_values(quaternion)
    if values is None:
        return False
    try:
        return all(np.isfinite(float(value)) for value in values)
    except (TypeError, ValueError):
        return False


def quaternion_to_matrix(quaternion):
    values = quaternion_values(quaternion)
    if values is None:
        raise ValueError("Quaternion must be {w,x,y,z} or [w,x,y,z].")
    w, x, y, z = (float(value) for value in values)
    norm = np.sqrt(w * w + x * x + y * y + z * z)
    if not np.isfinite(norm) or norm == 0.0:
        raise ValueError("Degenerate quaternion cannot become a rotation matrix.")
    w, x, y, z = w / norm, x / norm, y / norm, z / norm
    return np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ],
        dtype=np.float64,
    )


def bone_hierarchy(bones):
    parents = {}
    roots = []
    for bone, spec in bones.items():
        parent = spec.get("r15_parent", spec.get("parent"))
        if parent == "null":
            parent = None
        parents[bone] = parent
        if parent is None:
            roots.append(bone)
    if len(roots) != 1:
        raise ValueError(
            f"Expected exactly one R15 root bone (parent=null), found {sorted(roots)!r}."
        )
    for bone, parent in parents.items():
        if parent is not None and parent not in bones:
            raise ValueError(f"Bone {bone!r} references unknown R15 parent {parent!r}.")
    return parents, roots[0]


def topological_order(bones, parents):
    ordered = []
    placed = set()
    remaining = sorted(bones)
    while remaining:
        ready = [
            bone for bone in remaining if parents[bone] is None or parents[bone] in placed
        ]
        if not ready:
            raise ValueError(
                "R15 bone hierarchy has a cycle or unreachable bones: "
                + ", ".join(sorted(remaining))
            )
        for bone in ready:
            ordered.append(bone)
            placed.add(bone)
        remaining = [bone for bone in remaining if bone not in placed]
    return ordered


def prepare_rest_calibration(rig, bones, root):
    rest = rig.get("rest_calibration") or {}
    if not rest.get("verified"):
        return None, "rest_calibration.verified is false (TODO: capture canonical SOMA77 T-pose rest rotations)"
    rest_rotations = rest.get("rest_rotations") or {}
    c1_rotations = rest.get("c1_rotations") or {}
    prepared = {}
    for bone in bones:
        if bone == root:
            continue
        if not is_quaternion(rest_rotations.get(bone)):
            return None, f"rest_calibration.rest_rotations[{bone!r}] is missing or invalid"
        c1 = c1_rotations.get(bone)
        prepared[bone] = {
            "rest": quaternion_to_matrix(rest_rotations[bone]),
            "c1": quaternion_to_matrix(c1) if is_quaternion(c1) else np.eye(3),
        }
    return prepared, None


def rounded(values):
    return [round(float(value), 6) for value in values]


def convert(npz_path, rig, fps):
    bones = rig["bones"]
    parents, root = bone_hierarchy(bones)
    ordered = topological_order(bones, parents)
    rest_matrices, rest_reason = prepare_rest_calibration(rig, bones, root)
    if rest_reason:
        print(
            "warning: rest calibration not applied ("
            + rest_reason
            + "); emitting parent-relative rotations without rest alignment",
            file=sys.stderr,
        )

    with np.load(npz_path) as data:
        missing = [name for name in REQUIRED_ARRAYS if name not in data]
        if missing:
            raise ValueError(f"NPZ {npz_path} is missing arrays: {missing}")

        posed_joints = data["posed_joints"]
        global_rot_mats = data["global_rot_mats"]
        local_rot_mats = data["local_rot_mats"]
        root_positions = data["root_positions"]
        global_root_heading = data["global_root_heading"]

        if posed_joints.ndim != 3 or posed_joints.shape[2] != 3:
            raise ValueError(f"posed_joints must be [T,J,3], got {posed_joints.shape}")
        if global_rot_mats.ndim != 4 or global_rot_mats.shape[2:] != (3, 3):
            raise ValueError(f"global_rot_mats must be [T,J,3,3], got {global_rot_mats.shape}")
        if local_rot_mats.ndim != 4 or local_rot_mats.shape[2:] != (3, 3):
            raise ValueError(f"local_rot_mats must be [T,J,3,3], got {local_rot_mats.shape}")
        if root_positions.ndim != 2 or root_positions.shape[1] != 3:
            raise ValueError(f"root_positions must be [T,3], got {root_positions.shape}")
        if global_root_heading.ndim != 2 or global_root_heading.shape[1] != 2:
            raise ValueError(
                f"global_root_heading must be [T,2], got {global_root_heading.shape}"
            )

        frames, joint_count = posed_joints.shape[:2]
        expected = int(rig.get("joint_count", 0))
        if joint_count != expected:
            raise ValueError(
                f"NPZ has {joint_count} joints but rig expects {expected} ({rig.get('skeleton')})."
            )
        if global_rot_mats.shape[:2] != (frames, joint_count):
            raise ValueError("Rotations and positions have inconsistent frame/joint counts.")
        if local_rot_mats.shape[:2] != (frames, joint_count):
            raise ValueError(
                "local_rot_mats has a different frame/joint count than global_rot_mats."
            )
        if root_positions.shape[0] != frames or global_root_heading.shape[0] != frames:
            raise ValueError("Root arrays have a different frame count than posed_joints.")

        for bone, spec in bones.items():
            index = spec.get("joint_index")
            if not isinstance(index, int) or not 0 <= index < joint_count:
                raise ValueError(
                    f"Bone {bone} has invalid joint_index={index!r} for {joint_count} joints."
                )

        scale = float(rig.get("scale_meters_to_studs", 1.0))
        axes = rig.get("axes") or {}
        indices = [int(i) for i in axes.get("position_indices", [0, 1, 2])]
        signs = [float(s) for s in axes.get("position_signs", [1, 1, 1])]
        if len(indices) != 3 or len(signs) != 3 or sorted(indices) != [0, 1, 2]:
            raise ValueError("axes.position_indices must be a permutation of [0,1,2].")

        keyframes = []
        for frame in range(frames):
            global_rot = global_rot_mats[frame]
            heading_matrix = quaternion_to_matrix(
                heading_to_quaternion(global_root_heading[frame])
            )

            def global_rotation(bone_name):
                if bone_name == root:
                    return heading_matrix
                return global_rot[int(bones[bone_name]["joint_index"])]

            poses = {}
            for bone in ordered:
                parent = parents[bone]
                if bone == root:
                    world = root_positions[frame]
                    position = [signs[i] * world[indices[i]] * scale for i in range(3)]
                    relative = heading_matrix
                else:
                    position = [0.0, 0.0, 0.0]
                    relative = global_rotation(parent).T @ global_rotation(bone)
                    if rest_matrices is not None:
                        calibration = rest_matrices[bone]
                        delta = calibration["rest"].T @ relative
                        c1 = calibration["c1"]
                        relative = c1.T @ delta @ c1
                quaternion = matrix_to_quaternion(relative)
                poses[bone] = {
                    "position": rounded(position),
                    "rotation": {
                        "w": round(float(quaternion[0]), 6),
                        "x": round(float(quaternion[1]), 6),
                        "y": round(float(quaternion[2]), 6),
                        "z": round(float(quaternion[3]), 6),
                    },
                    "parent": parent,
                }
            keyframes.append({"time": round(frame / fps, 6), "poses": poses})

    return {
        "fps": fps,
        "pose_space": "local",
        "rest_calibration_applied": rest_matrices is not None,
        "keyframes": keyframes,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("npz", type=Path, help="Kimodo SOMA NPZ input")
    parser.add_argument("--rig", type=Path, default=DEFAULT_RIG, help="SOMA->R15 rig JSON")
    parser.add_argument("--out", type=Path, default=None, help="Output .r15.json path")
    parser.add_argument("--fps", type=int, default=None, help="Playback fps (default: from rig or 30)")
    args = parser.parse_args(argv)

    try:
        rig = load_rig(args.rig)
        fps = args.fps or int(rig.get("fps", 30))
        if fps <= 0:
            raise ValueError("fps must be positive")
        result = convert(args.npz, rig, fps)
        out = args.out or args.npz.with_suffix(".r15.json")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, separators=(",", ":")), encoding="utf-8")
        print(f"Wrote {out} ({len(result['keyframes'])} keyframes @ {fps} fps)")
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
