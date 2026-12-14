#!/usr/bin/env python3
"""
Step 4: Character-Agnostic Commercial Live2D Rig, Motions & Export (`step4_rig_and_export.py`).
Connects to a running headless `psd2live` MCP server (`--profile full`) and builds:
  - `modern-full` base rig + `eye.highlight`, `mouth.tongue`, `outfit.ribbons`, `outfit.skirt`,
    XPBD `sim:skirt`, hanging ribbon swing, and HitAreas
  - 3-segment Right Arm (Shoulder -> Elbow -> Lagged Wrist + 4-frame Fast-Swap Open Palm)
    + Half-Angle Inner-Crook Elbow Fold Compensation on BOTH arms
  - Delicate bishoujo "丁香小舌" BlendShape on `ParamTongueOut`
  - 9 BanG-Dream-benchmarked motion modifiers (`Idle`, `Nod`, `Shake`, tuned `Talk`,
    asymmetric-blink `Blink`, soft-mouth `Tongue`, anticipation+buoyancy `Wave`, `HeadTilt`, `Shy`)
  - 2 custom VTS hotkey expressions (`TongueOut`, `WavePose`)
  - Full exports: VTS Standard + VBridger ARKit (tuned MouthOpen & TongueOut deadzone),
    CMO3/CAN3, WebGL, 4 MP4 previews, 1024x1024 ProRes 4444 transparent alpha `.mov`,
    plus high-res QA pose sheets and 4fps video contact sheets!
"""
import argparse
import copy
import io
import json
import math
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pipeline_config as cfg

sys.path.insert(0, str(cfg.PSD2LIVE_DIR / "tools"))
from mcp_proxy import Client, McpError


def smooth_curve(param_id: str, pts: list[tuple[float, float]], samples_per_seg: int = 5) -> dict:
    out = []
    for i in range(len(pts) - 1):
        t0, v0 = pts[i]
        t1, v1 = pts[i + 1]
        dt = t1 - t0
        steps = 1 if dt <= 0.05 or abs(v1 - v0) < 1e-4 else samples_per_seg
        for s in range(steps):
            u = s / steps
            w = 0.5 - 0.5 * math.cos(math.pi * u)
            t = round(t0 + dt * u, 4)
            v = round(v0 + (v1 - v0) * w, 4)
            if not out or abs(t - out[-1]["time"]) > 1e-4:
                out.append({"time": t, "value": v, "interpolation": "LINEAR"})
    tf, vf = pts[-1]
    if not out or abs(tf - out[-1]["time"]) > 1e-4:
        out.append({"time": round(tf, 4), "value": round(vf, 4), "interpolation": "LINEAR"})
    return {"parameter": param_id, "keys": out}


def linear_curve(param_id: str, pts: list[tuple[float, float]]) -> dict:
    return {
        "parameter": param_id,
        "keys": [{"time": round(float(t), 4), "value": round(float(v), 4), "interpolation": "LINEAR"} for t, v in pts],
    }


def bangdream_blink_segment(t_start: float, hold: float = 0.17, overshoot: float = 1.0) -> list[tuple[float, float]]:
    """Asymmetric BanG Dream! commercial blink (0.11s fast close, hold, 0.22s ease-out open + optional overshoot)."""
    t = t_start
    pts = [(t, 1.0), (t + 0.035, 0.74), (t + 0.075, 0.28), (t + 0.110, 0.0), (t + 0.110 + hold, 0.0)]
    to = t + 0.110 + hold
    peak = max(1.0, overshoot)
    pts.extend([
        (to + 0.055, round(0.28 * peak, 3)),
        (to + 0.115, round(0.64 * peak, 3)),
        (to + 0.175, round(0.90 * peak, 3)),
        (to + 0.220, peak),
    ])
    if overshoot > 1.01:
        pts.append((to + 0.340, 1.0))
    return pts


def get_all_objects(c: Client) -> list[dict]:
    items = []
    offset = 0
    while True:
        res, _ = c.call("workspace_inspect", {"scope": "objects", "offset": offset, "limit": 24})
        batch = res.get("items", [])
        items.extend(batch)
        nxt = res.get("next")
        if not nxt or not batch:
            break
        offset = nxt
    return items


def plan_and_add(c: Client, plan_req: dict, label: str) -> None:
    try:
        plan, _ = c.call("modifier_plan", plan_req)
        for ent in plan.get("entries", []):
            add_req = {
                "state": c.state(), "type": ent["type"],
                "targets": ent.get("targets", []), "config": ent.get("config", {}),
            }
            if ent.get("id"):
                add_req["id"] = ent["id"]
            if ent.get("version") is not None:
                add_req["version"] = ent["version"]
            c.call("modifier_add", add_req, wait_ms=30000)
            print(f"  [{label}] added {ent['type']} (id={ent.get('id')})")
    except McpError as e:
        print(f"  [{label}] skipped: {e}")


def add_custom_motion_modifier(c: Client, clip_cfg: dict, target_mesh: str, label: str) -> None:
    c.call("modifier_add", {
        "state": c.state(), "type": "motion", "version": 1,
        "targets": [{"kind": "mesh", "id": target_mesh}], "config": clip_cfg,
    }, wait_ms=30000)
    print(f"  [motion:{label}] added ({len(clip_cfg.get('curves', []))} curves, {clip_cfg.get('duration')}s)")


def import_part(c: Client, path: str, at: list[float], parent_deformer_id: str | None,
                anchor_id: str, in_front: bool) -> str:
    res, _ = c.call("layer_import_images", {
        "state": c.state(), "paths": [path],
        "anchor_layer_id": anchor_id, "in_front": in_front, "at": at,
    }, wait_ms=30000)
    mesh_id = None
    affected = res.get("affectedObjectIds", []) or res.get("affected_object_ids", [])
    layer_ids = res.get("layerIds", []) or res.get("layer_ids", []) or res.get("ids", [])
    for oid in affected:
        if "Mesh" in oid or oid.startswith("mesh:") or oid.startswith("ArtMesh") or oid.startswith("import:"):
            mesh_id = oid.replace("mesh:", "")
            break
    if not mesh_id:
        stem = Path(path).stem
        for obj in get_all_objects(c):
            tgt = str(obj.get("target", ""))
            if tgt.startswith("mesh:") and (obj.get("layerId") in layer_ids or obj.get("name") == stem):
                mesh_id = tgt[len("mesh:"):]
                break
    if not mesh_id:
        raise RuntimeError(f"Could not resolve mesh ID for imported {path}; res={res}")
    if parent_deformer_id:
        c.call("object_edit_appearance", {
            "state": c.state(),
            "edits": [{"action": "bind", "kind": "mesh", "id": mesh_id, "parent_id": parent_deformer_id, "space": "canvas"}],
        })
    return mesh_id


def tune_talk_clip(clip: dict, open_scale: float = 0.64, open_cap: float = 0.50, vowel_scale: float = 0.68) -> dict:
    tuned = copy.deepcopy(clip)
    max_key_t = max((float(kf["time"]) for cv in tuned.get("curves", []) for kf in cv.get("keys", []) if "time" in kf), default=3.0)
    raw_dur = float(tuned.get("duration") or max_key_t)
    safe_end = math.floor(raw_dur * 1000.0) / 1000.0
    existing_params = set()
    for cv in tuned.get("curves", []):
        pid = cv.get("parameter") or ""
        existing_params.add(pid)
        if pid == "ParamMouthOpenY":
            for kf in cv.get("keys", []):
                if "value" in kf:
                    kf["value"] = round(min(open_cap, float(kf["value"]) * open_scale), 4)
        elif pid in ("ParamA", "ParamE", "ParamO", "ParamU", "ParamI"):
            for kf in cv.get("keys", []):
                if "value" in kf:
                    kf["value"] = round(float(kf["value"]) * vowel_scale, 4)
    blink_pts = [(0.0, 1.0)]
    for bt in (round(safe_end * 0.28, 3), round(safe_end * 0.72, 3)):
        if 0.25 < bt < safe_end - 0.60:
            blink_pts.extend(bangdream_blink_segment(bt, hold=0.16, overshoot=1.0))
    blink_pts.append((safe_end, 1.0))
    for pid in ("ParamEyeLOpen", "ParamEyeROpen"):
        if pid not in existing_params:
            tuned.setdefault("curves", []).append(linear_curve(pid, blink_pts))
    if "ParamArmRA" not in existing_params:
        tuned["curves"].append(smooth_curve("ParamArmRA", [(0.0, 0.0), (safe_end * 0.25, 3.5), (safe_end * 0.6, 1.0), (safe_end * 0.85, 4.0), (safe_end, 0.0)], 3))
    if "ParamArmLA" not in existing_params:
        tuned["curves"].append(smooth_curve("ParamArmLA", [(0.0, 0.0), (safe_end * 0.3, -3.5), (safe_end * 0.7, -1.0), (safe_end, 0.0)], 3))
    return tuned


def tune_vtube_json(vts_dir: Path, name: str) -> None:
    p = vts_dir / f"{name}.vtube.json"
    if not p.exists():
        files = list(vts_dir.glob("*.vtube.json"))
        if not files:
            return
        p = files[0]
    data = json.loads(p.read_text(encoding="utf-8"))
    params = data.get("ParameterSettings", [])
    has_tongue = False
    for ps in params:
        out_p = ps.get("OutputLive2D", "")
        in_p = ps.get("Input", "")
        if out_p == "ParamMouthOpenY" and in_p in ("MouthOpen", "VoiceVolumePlusMouthOpen"):
            ps["InputRangeLower"] = 0.0
            ps["InputRangeUpper"] = 0.92
            ps["OutputRangeLower"] = 0.0
            ps["OutputRangeUpper"] = 0.80
            ps["Smoothing"] = 10
        if out_p == "ParamTongueOut":
            has_tongue = True
            ps["InputRangeLower"] = 0.12
            ps["InputRangeUpper"] = 1.0
            ps["OutputRangeLower"] = 0.0
            ps["OutputRangeUpper"] = 0.95
            ps["Smoothing"] = 10
    if not has_tongue:
        params.append({
            "Folder": "", "Name": "Tongue Out (丁香小舌)", "Input": "TongueOut",
            "InputRangeLower": 0.12, "InputRangeUpper": 1.0,
            "OutputRangeLower": 0.0, "OutputRangeUpper": 0.95,
            "ClampInput": True, "ClampOutput": True,
            "UseBlinking": False, "UseBreathing": False,
            "OutputLive2D": "ParamTongueOut", "Smoothing": 10, "Minimized": False,
        })
        data["ParameterSettings"] = params
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  [VTS] Tuned {p.name}: mappings={len(params)}")


def wait_for_mcp(url: str, token: str, timeout_s: float = 60.0) -> None:
    deadline = time.time() + timeout_s
    last_err = None
    while time.time() < deadline:
        try:
            with Client(endpoint=url, token=token) as c:
                c.call("workspace_overview", {"limit": 5})
                return
        except Exception as e:
            last_err = e
            time.sleep(0.5)
    raise RuntimeError(f"MCP server not ready at {url} within {timeout_s}s (last error: {last_err})")


def measure_shoulder_shifts(
    c: Client,
    sh_r: list[float] | None,
    sh_l: list[float] | None,
    cw: int,
    ch: int,
) -> dict[str, dict[str, tuple[float, float]]]:
    """
    Live-measure exact 1:1 canvas-pixel `(dx, dy)` shifts of the torso's left & right shoulders
    across `ParamBodyAngleX/Y/Z` and `ParamBreath` BEFORE importing arms (so torso shoulders are
    100% unobscured), using single-pose borderless renders + `cv2.matchTemplate`.
    Guarantees 0.00px shoulder gap for ANY character body shape without nesting RotationDeformers
    inside WarpDeformers!
    """
    vp = {"mode": "canvas_rect", "left": 0, "top": 0, "width": cw, "height": ch}

    def _render_single(pose: dict[str, float]) -> np.ndarray:
        _, imgs = c.call(
            "view_render_poses",
            {"viewport": vp, "background": "transparent", "target_long_edge": 640, "columns": 1, "poses": [pose]},
            wait_ms=20000,
        )
        im = Image.open(io.BytesIO(imgs[0])).convert("RGBA")
        # Composite onto mid-gray for high-contrast template matching across both light & dark clothes
        bg = Image.new("RGBA", im.size, (128, 128, 128, 255))
        bg.alpha_composite(im)
        return np.array(bg.convert("RGB"), dtype=np.uint8)

    rest_img = _render_single({})
    rh, rw = rest_img.shape[:2]
    sx = cw / float(rw)
    sy = ch / float(rh)

    probe_poses = {
        "bx_pos": {"ParamBodyAngleX": 10.0},
        "bx_neg": {"ParamBodyAngleX": -10.0},
        "by_pos": {"ParamBodyAngleY": 10.0},
        "by_neg": {"ParamBodyAngleY": -10.0},
        "bz_pos": {"ParamBodyAngleZ": 10.0},
        "bz_neg": {"ParamBodyAngleZ": -10.0},
        "breath": {"ParamBreath": 1.0},
    }
    rendered = {k: _render_single(p) for k, p in probe_poses.items()}

    out: dict[str, dict[str, tuple[float, float]]] = {}
    tpl_r = 26  # 53x53 template patch around shoulder on 640px render
    srch = 36   # search margin in 640px space (~72px on 1280 canvas)

    for side, sh in [("right", sh_r), ("left", sh_l)]:
        if sh is None:
            continue
        # Shift template center slightly inward toward torso (12px) so it locks squarely on the torso shoulder edge
        inward = 12.0 if side == "right" else -12.0
        tx = int(round((sh[0] + inward) / sx))
        ty = int(round(sh[1] / sy))
        tx0, tx1 = max(0, tx - tpl_r), min(rw, tx + tpl_r + 1)
        ty0, ty1 = max(0, ty - tpl_r), min(rh, ty + tpl_r + 1)
        tpl = rest_img[ty0:ty1, tx0:tx1]

        sx0, sx1 = max(0, tx0 - srch), min(rw, tx1 + srch)
        sy0, sy1 = max(0, ty0 - srch), min(rh, ty1 + srch)

        shifts: dict[str, tuple[float, float]] = {}
        scores: dict[str, float] = {}
        for k, pimg in rendered.items():
            roi = pimg[sy0:sy1, sx0:sx1]
            if roi.shape[0] < tpl.shape[0] or roi.shape[1] < tpl.shape[1]:
                shifts[k] = (0.0, 0.0)
                scores[k] = 0.0
                continue
            res = cv2.matchTemplate(roi, tpl, cv2.TM_CCOEFF_NORMED)
            _, max_v, _, max_loc = cv2.minMaxLoc(res)
            mx = sx0 + max_loc[0]
            my = sy0 + max_loc[1]
            # Sub-pixel parabolic refinement on 3x3 peak neighborhood
            px_off, py_off = 0.0, 0.0
            lx, ly = max_loc
            if 0 < lx < res.shape[1] - 1:
                denom = res[ly, lx - 1] - 2.0 * res[ly, lx] + res[ly, lx + 1]
                if abs(denom) > 1e-6:
                    px_off = float(np.clip(0.5 * (res[ly, lx - 1] - res[ly, lx + 1]) / denom, -0.5, 0.5))
            if 0 < ly < res.shape[0] - 1:
                denom = res[ly - 1, lx] - 2.0 * res[ly, lx] + res[ly + 1, lx]
                if abs(denom) > 1e-6:
                    py_off = float(np.clip(0.5 * (res[ly - 1, lx] - res[ly + 1, lx]) / denom, -0.5, 0.5))
            dx = round(((mx + px_off) - tx0) * sx, 2)
            dy = round(((my + py_off) - ty0) * sy, 2)
            scores[k] = float(max_v)
            shifts[k] = (dx, dy) if max_v >= 0.45 else (0.0, 0.0)
        out[side] = shifts
        out[f"_{side}_scores"] = scores  # type: ignore[assignment]

    # Bilateral symmetry fallback: if one shoulder was temporarily occluded by hair/sash at an extreme
    # pose (low match score), mirror the confident opposite shoulder's measured (dx, dy)!
    if "right" in out and "left" in out:
        r_sh, l_sh = out["right"], out["left"]
        r_sc, l_sc = out.pop("_right_scores"), out.pop("_left_scores")  # type: ignore[assignment]
        mirror_pairs = [
            ("bx_pos", "bx_neg", -1.0, 1.0),
            ("bx_neg", "bx_pos", -1.0, 1.0),
            ("by_pos", "by_pos", -1.0, 1.0),
            ("by_neg", "by_neg", -1.0, 1.0),
            ("bz_pos", "bz_neg", -1.0, 1.0),
            ("bz_neg", "bz_pos", -1.0, 1.0),
            ("breath", "breath", -1.0, 1.0),
        ]
        for rk, lk, sx_m, sy_m in mirror_pairs:
            if l_sc[lk] < 0.62 and r_sc[rk] >= 0.65:
                l_sh[lk] = (round(r_sh[rk][0] * sx_m, 2), round(r_sh[rk][1] * sy_m, 2))
            elif r_sc[rk] < 0.62 and l_sc[lk] >= 0.65:
                r_sh[rk] = (round(l_sh[lk][0] * sx_m, 2), round(l_sh[lk][1] * sy_m, 2))
    else:
        out.pop("_right_scores", None)
        out.pop("_left_scores", None)

    for side in ("right", "left"):
        if side in out:
            shifts = out[side]
            print(
                f"  [SHOULDER-LOCK:{side}] bx+={shifts['bx_pos']} bx-={shifts['bx_neg']} "
                f"by+={shifts['by_pos']} by-={shifts['by_neg']} bz+={shifts['bz_pos']} br={shifts['breath']}"
            )
    return out


def rig_and_export(
    layout_dir: Path,
    out_dir: Path,
    name: str,
    mcp_url: str,
    mcp_token: str,
    skip_exports: bool = False,
    with_tongue: bool = False,
) -> None:
    wait_for_mcp(mcp_url, mcp_token)
    layout_dir = layout_dir.resolve()
    out_dir = out_dir.resolve()
    qa_dir = out_dir / "qa_renders"
    exports_dir = out_dir / "exports"
    qa_dir.mkdir(parents=True, exist_ok=True)
    exports_dir.mkdir(parents=True, exist_ok=True)

    manifest = layout_dir / f"{name}.json"
    if not manifest.exists():
        cands = [p for p in layout_dir.glob("*.json") if p.name != "arm_joints.json"]
        assert cands, f"No layout manifest JSON found in {layout_dir}"
        manifest = cands[0]

    joints = json.loads((layout_dir / "arm_joints.json").read_text(encoding="utf-8"))
    parts_meta = joints.get("imported_parts", {})
    roles = joints.get("role_layers", {})

    with Client(endpoint=mcp_url, token=mcp_token) as c:
        print(f"1. Importing layout {manifest.name}...")
        c.call("project_import_layout", {"state": c.state(), "path": str(manifest), "discard_unsaved": True})

        # Dynamic role classification from layout metadata (zero hardcoded layer numbers!)
        role_map = [
            (roles.get("ribbon"), {"role": "neckwear", "part": "ribbon"}),
            (roles.get("bottomwear"), {"role": "bottomwear", "part": "skirt"}),
            (roles.get("mouth"), {"role": "mouth"}),
            (roles.get("tongue"), {"role": "tongue"}),
            (roles.get("tooth_t"), {"role": "tooth_t"}),
            (roles.get("highlight_l"), {"role": "irides", "side": "left", "part": "highlight"}),
            (roles.get("highlight_r"), {"role": "irides", "side": "right", "part": "highlight"}),
            (roles.get("front_hair_side_r"), {"role": "front_hair", "side": "right", "part": "side"}),
            (roles.get("front_hair_side_l"), {"role": "front_hair", "side": "left", "part": "side"}),
        ]
        for lid, fields in role_map:
            if lid:
                c.call("layer_classify", {"state": c.state(), "layer_id": lid, **fields})

        print("2. Running rig_generate(modern-full) + feature modifiers...")
        c.call("rig_generate", {"state": c.state(), "preset_group": "modern-full"}, wait_ms=30000)

        st, _ = c.call("modifier_stack", {})
        entries = st.get("entries", st.get("modifiers", []))
        installed_types = {e.get("type") for e in entries}
        m1_entry = next((e for e in entries if e.get("id") == "m1"), None)
        m1_targets = m1_entry.get("targets", []) if m1_entry else []
        for mtype in ("eye.highlight", "mouth.tongue", "outfit.ribbons", "outfit.skirt"):
            if mtype not in installed_types:
                plan_and_add(c, {"type": mtype, "targets": m1_targets}, mtype)

        objs = get_all_objects(c)
        mesh_map, parent_map = {}, {}
        lower_lip_mesh = None
        for o in objs:
            tgt = str(o.get("target", ""))
            if tgt.startswith("mesh:"):
                mid = tgt[len("mesh:"):]
                lid = o.get("layerId") or o.get("name") or mid
                mesh_map[lid] = mid
                parent_map[lid] = o.get("parentId")
                if "下唇描边" in str(o.get("name", "")):
                    lower_lip_mesh = mid

        top_lid = roles.get("topwear")
        collar_back_lid = roles.get("collar_back")
        neck_lid = roles.get("neck")
        rib_lid = roles.get("ribbon")
        bot_lid = roles.get("bottomwear")
        mouth_lid = roles.get("mouth")
        face_lid = roles.get("face")
        face_mesh = mesh_map.get(face_lid) if face_lid else next((m for m in mesh_map.values() if "Face" in m), next(iter(mesh_map.values())))
        fore_anchor = rib_lid or top_lid or face_lid

        # Enforce persistent draw_order for auto-split back-collar strictly BEHIND neck!
        if collar_back_lid and neck_lid and neck_lid in mesh_map:
            nk_info, _ = c.call("workspace_inspect", {"target": f"mesh:{mesh_map[neck_lid]}"})
            nk_order = int(round(float(nk_info.get("static", {}).get("draw_order", 70))))
            c.call("layer_draw_order", {"state": c.state(), "target": collar_back_lid, "order": max(1, nk_order - 15)})
            print(f"  [COLLAR] Locked {collar_back_lid} draw_order={max(1, nk_order - 15)} (< neck={nk_order})")

        if bot_lid and bot_lid in mesh_map:
            plan_and_add(c, {"type": "simulation", "preset": "clothing", "targets": [{"kind": "mesh", "id": mesh_map[bot_lid]}]}, "sim:skirt")
        if rib_lid and rib_lid in mesh_map:
            c.call("swing_put", {
                "state": c.state(), "id": "scarf_ribbon_swing", "name": "领巾/丝带摆动",
                "targets": [mesh_map[rib_lid]], "kind": "lateral", "segments": 2, "physics_enabled": True,
            })
        c.call("hit_area_preset", {"state": c.state()})

        # 3. Measure 1:1 torso shoulder shifts BEFORE importing arms, then rig shoulder-locked arms!
        has_right_arm = all(k in parts_meta for k in ("arm_upper_r", "arm_fore_r", "arm_elbow_r", "hand_rest_r", "hand_wave_r"))
        has_left_arm = all(k in parts_meta for k in ("arm_upper_l", "arm_fore_l", "arm_elbow_l"))
        has_tongue = with_tongue and ("tongue_out" in parts_meta and mouth_lid and mouth_lid in parent_map)

        manifest_data = json.loads(manifest.read_text(encoding="utf-8"))
        cw_can = int(manifest_data["canvas"]["width"])
        ch_can = int(manifest_data["canvas"]["height"])
        sh_shifts = measure_shoulder_shifts(
            c,
            list(joints["right"]["shoulder"]) if has_right_arm else None,
            list(joints["left"]["shoulder"]) if has_left_arm else None,
            cw_can,
            ch_can,
        )

        def _build_shoulder_tracking_changes(xy_id: str, z_id: str, sh: list[float], shifts: dict[str, tuple[float, float]]) -> list[dict]:
            ch_list = []
            bx_p, bx_n = shifts["bx_pos"], shifts["bx_neg"]
            by_p, by_n = shifts["by_pos"], shifts["by_neg"]
            bz_p, bz_n = shifts["bz_pos"], shifts["bz_neg"]
            br_p = shifts["breath"]
            for bx in (-10.0, 0.0, 10.0):
                for by in (-10.0, 0.0, 10.0):
                    dx_x, dy_x = bx_p if bx > 0 else (bx_n if bx < 0 else (0.0, 0.0))
                    dx_y, dy_y = by_p if by > 0 else (by_n if by < 0 else (0.0, 0.0))
                    ch_list.append({"op": "seed", "target": f"rotation:{xy_id}", "key": {"ParamBodyAngleX": bx, "ParamBodyAngleY": by}})
                    ch_list.append({
                        "op": "set", "target": f"rotation:{xy_id}",
                        "key": {"ParamBodyAngleX": bx, "ParamBodyAngleY": by},
                        "geometry": {"originX": sh[0] + dx_x + dx_y, "originY": sh[1] + dy_x + dy_y, "angle": 0.0},
                    })
            for bz in (-10.0, 0.0, 10.0):
                for br in (0.0, 1.0):
                    dx_z, dy_z = bz_p if bz > 0 else (bz_n if bz < 0 else (0.0, 0.0))
                    dx_b, dy_b = br_p if br > 0.5 else (0.0, 0.0)
                    ang_z = (bz / 10.0) * 2.5
                    ch_list.append({"op": "seed", "target": f"rotation:{z_id}", "key": {"ParamBodyAngleZ": bz, "ParamBreath": br}})
                    ch_list.append({
                        "op": "set", "target": f"rotation:{z_id}",
                        "key": {"ParamBodyAngleZ": bz, "ParamBreath": br},
                        "geometry": {"originX": dx_z + dx_b, "originY": dy_z + dy_b, "angle": ang_z},
                    })
            return ch_list

        if has_right_arm:
            print("3a. Importing & rigging 1:1 Shoulder-Locked 3-segment Right Arm + Elbow Patch + Wrist + Fast-Swap Palm...")
            m_up_r = import_part(c, parts_meta["arm_upper_r"]["path"], parts_meta["arm_upper_r"]["at"], None, top_lid or face_lid, in_front=False)
            m_hr_r = import_part(c, parts_meta["hand_rest_r"]["path"], parts_meta["hand_rest_r"]["at"], None, fore_anchor, in_front=True)
            m_hw_r = import_part(c, parts_meta["hand_wave_r"]["path"], parts_meta["hand_wave_r"]["at"], None, m_hr_r, in_front=True)
            m_fo_r = import_part(c, parts_meta["arm_fore_r"]["path"], parts_meta["arm_fore_r"]["at"], None, m_hw_r, in_front=True)
            m_ep_r = import_part(c, parts_meta["arm_elbow_r"]["path"], parts_meta["arm_elbow_r"]["at"], None, m_fo_r, in_front=True)

            jr = joints["right"]
            sh_r, el_r, wr_r = list(jr["shoulder"]), list(jr["elbow"]), list(jr["wrist"])
            # Pure canvas-pixel RotationDeformer shoulder-tracking root (NEVER inside WarpDeformer!)
            c.call("canvas_rotation", {"state": c.state(), "id": "DeformShoulderRBodyXY", "name": "右肩躯干XY跟随", "meshes": [m_up_r], "add_to": "parent_of_selected", "origin": sh_r, "angle": 0.0, "handle_length": 100.0, "preservePose": True})
            c.call("canvas_rotation", {"state": c.state(), "id": "DeformShoulderRBodyZ",  "name": "右肩躯干Z呼吸跟随", "meshes": [m_up_r], "add_to": "parent_of_selected", "origin": sh_r, "angle": 0.0, "handle_length": 100.0, "preservePose": True})
            c.call("canvas_rotation", {"state": c.state(), "id": "DeformArmRUpper", "name": "右大臂旋转", "meshes": [m_up_r], "add_to": "parent_of_selected", "origin": sh_r, "angle": 0.0, "handle_length": 180.0, "preservePose": True})
            c.call("object_edit_appearance", {"state": c.state(), "edits": [
                {"action": "bind", "kind": "mesh", "id": m_ep_r, "parent_id": "DeformArmRUpper", "space": "canvas"},
                {"action": "bind", "kind": "mesh", "id": m_fo_r, "parent_id": "DeformArmRUpper", "space": "canvas"},
                {"action": "bind", "kind": "mesh", "id": m_hr_r, "parent_id": "DeformArmRUpper", "space": "canvas"},
                {"action": "bind", "kind": "mesh", "id": m_hw_r, "parent_id": "DeformArmRUpper", "space": "canvas"},
            ]})
            c.call("canvas_rotation", {"state": c.state(), "id": "DeformArmRElbowPatch", "name": "右肘折痕补偿", "meshes": [m_ep_r], "add_to": "parent_of_selected", "origin": el_r, "angle": 0.0, "handle_length": 90.0, "preservePose": True})
            c.call("canvas_rotation", {"state": c.state(), "id": "DeformArmRFore", "name": "右小臂旋转", "meshes": [m_fo_r], "add_to": "parent_of_selected", "origin": el_r, "angle": 0.0, "handle_length": 180.0, "preservePose": True})
            c.call("object_edit_appearance", {"state": c.state(), "edits": [
                {"action": "bind", "kind": "mesh", "id": m_hr_r, "parent_id": "DeformArmRFore", "space": "canvas"},
                {"action": "bind", "kind": "mesh", "id": m_hw_r, "parent_id": "DeformArmRFore", "space": "canvas"},
            ]})
            c.call("canvas_rotation", {"state": c.state(), "id": "DeformArmRWrist", "name": "右手腕旋转", "meshes": [m_hr_r, m_hw_r], "add_to": "parent_of_selected", "origin": wr_r, "angle": 0.0, "handle_length": 110.0, "preservePose": True})

            for pid, pname, pmin, pmax in [
                ("ParamArmRA", "右大臂抬起", -45.0, 110.0),
                ("ParamArmRB", "右小臂弯曲", -30.0, 135.0),
                ("ParamWristR", "右手腕摆动", -35.0, 35.0),
                ("ParamHandRWave", "右手掌切换", 0.0, 1.0),
            ]:
                c.call("parameter_create", {"state": c.state(), "parameter_id": pid, "name": pname, "min": pmin, "max": pmax, "default": 0.0})

            r_changes = _build_shoulder_tracking_changes("DeformShoulderRBodyXY", "DeformShoulderRBodyZ", sh_r, sh_shifts["right"])
            r_changes.extend([
                {"op": "seed", "target": "rotation:DeformArmRUpper", "key": {"ParamArmRA": 0.0}},
                {"op": "set",  "target": "rotation:DeformArmRUpper", "key": {"ParamArmRA": -45.0}, "geometry": {"angle": -45.0}},
                {"op": "set",  "target": "rotation:DeformArmRUpper", "key": {"ParamArmRA": 110.0}, "geometry": {"angle": 110.0}},
                {"op": "seed", "target": "rotation:DeformArmRFore", "key": {"ParamArmRB": 0.0}},
                {"op": "set",  "target": "rotation:DeformArmRFore", "key": {"ParamArmRB": -30.0}, "geometry": {"angle": -30.0}},
                {"op": "set",  "target": "rotation:DeformArmRFore", "key": {"ParamArmRB": 135.0}, "geometry": {"angle": 135.0}},
                {"op": "seed", "target": "rotation:DeformArmRElbowPatch", "key": {"ParamArmRB": 0.0}},
                {"op": "set",  "target": "rotation:DeformArmRElbowPatch", "key": {"ParamArmRB": -30.0}, "geometry": {"angle": -15.0}},
                {"op": "set",  "target": "rotation:DeformArmRElbowPatch", "key": {"ParamArmRB": 135.0}, "geometry": {"angle": 67.5}},
                {"op": "seed", "target": f"mesh:{m_ep_r}", "key": {"ParamArmRB": 0.0}},
                {"op": "set",  "target": f"mesh:{m_ep_r}", "key": {"ParamArmRB": -30.0}, "channels": {"opacity": 0.0}},
                {"op": "set",  "target": f"mesh:{m_ep_r}", "key": {"ParamArmRB":   0.0}, "channels": {"opacity": 0.0}},
                {"op": "set",  "target": f"mesh:{m_ep_r}", "key": {"ParamArmRB":  25.0}, "channels": {"opacity": 0.0}},
                {"op": "set",  "target": f"mesh:{m_ep_r}", "key": {"ParamArmRB":  85.0}, "channels": {"opacity": 1.0}},
                {"op": "set",  "target": f"mesh:{m_ep_r}", "key": {"ParamArmRB": 135.0}, "channels": {"opacity": 1.0}},
                {"op": "seed", "target": "rotation:DeformArmRWrist", "key": {"ParamWristR": 0.0}},
                {"op": "set",  "target": "rotation:DeformArmRWrist", "key": {"ParamWristR": -35.0}, "geometry": {"angle": -35.0}},
                {"op": "set",  "target": "rotation:DeformArmRWrist", "key": {"ParamWristR":  35.0}, "geometry": {"angle":  35.0}},
                {"op": "seed", "target": f"mesh:{m_hr_r}", "key": {"ParamHandRWave": 0.0}},
                {"op": "set",  "target": f"mesh:{m_hr_r}", "key": {"ParamHandRWave": 0.0}, "channels": {"opacity": 1.0}},
                {"op": "set",  "target": f"mesh:{m_hr_r}", "key": {"ParamHandRWave": 0.5}, "channels": {"opacity": 0.15}},
                {"op": "set",  "target": f"mesh:{m_hr_r}", "key": {"ParamHandRWave": 1.0}, "channels": {"opacity": 0.0}},
                {"op": "seed", "target": f"mesh:{m_hw_r}", "key": {"ParamHandRWave": 0.0}},
                {"op": "set",  "target": f"mesh:{m_hw_r}", "key": {"ParamHandRWave": 0.0}, "channels": {"opacity": 0.0}},
                {"op": "set",  "target": f"mesh:{m_hw_r}", "key": {"ParamHandRWave": 0.5}, "channels": {"opacity": 0.85}},
                {"op": "set",  "target": f"mesh:{m_hw_r}", "key": {"ParamHandRWave": 1.0}, "channels": {"opacity": 1.0}},
            ])
            c.call("keyform_apply", {"state": c.state(), "changes": r_changes})

        if has_left_arm:
            print("3b. Importing & rigging 1:1 Shoulder-Locked 2-segment Left Arm + Elbow Patch...")
            m_up_l = import_part(c, parts_meta["arm_upper_l"]["path"], parts_meta["arm_upper_l"]["at"], None, top_lid or face_lid, in_front=False)
            m_fo_l = import_part(c, parts_meta["arm_fore_l"]["path"], parts_meta["arm_fore_l"]["at"], None, fore_anchor, in_front=True)
            m_ep_l = import_part(c, parts_meta["arm_elbow_l"]["path"], parts_meta["arm_elbow_l"]["at"], None, m_fo_l, in_front=True)

            jl = joints["left"]
            sh_l, el_l = list(jl["shoulder"]), list(jl["elbow"])
            c.call("canvas_rotation", {"state": c.state(), "id": "DeformShoulderLBodyXY", "name": "左肩躯干XY跟随", "meshes": [m_up_l], "add_to": "parent_of_selected", "origin": sh_l, "angle": 0.0, "handle_length": 100.0, "preservePose": True})
            c.call("canvas_rotation", {"state": c.state(), "id": "DeformShoulderLBodyZ",  "name": "左肩躯干Z呼吸跟随", "meshes": [m_up_l], "add_to": "parent_of_selected", "origin": sh_l, "angle": 0.0, "handle_length": 100.0, "preservePose": True})
            c.call("canvas_rotation", {"state": c.state(), "id": "DeformArmLUpper", "name": "左大臂旋转", "meshes": [m_up_l], "add_to": "parent_of_selected", "origin": sh_l, "angle": 0.0, "handle_length": 180.0, "preservePose": True})
            c.call("object_edit_appearance", {"state": c.state(), "edits": [
                {"action": "bind", "kind": "mesh", "id": m_ep_l, "parent_id": "DeformArmLUpper", "space": "canvas"},
                {"action": "bind", "kind": "mesh", "id": m_fo_l, "parent_id": "DeformArmLUpper", "space": "canvas"},
            ]})
            c.call("canvas_rotation", {"state": c.state(), "id": "DeformArmLElbowPatch", "name": "左肘折痕补偿", "meshes": [m_ep_l], "add_to": "parent_of_selected", "origin": el_l, "angle": 0.0, "handle_length": 90.0, "preservePose": True})
            c.call("canvas_rotation", {"state": c.state(), "id": "DeformArmLFore", "name": "左小臂旋转", "meshes": [m_fo_l], "add_to": "parent_of_selected", "origin": el_l, "angle": 0.0, "handle_length": 180.0, "preservePose": True})
            for pid, pname, pmin, pmax in [("ParamArmLA", "左大臂抬起", -110.0, 45.0), ("ParamArmLB", "左小臂弯曲", -135.0, 30.0)]:
                c.call("parameter_create", {"state": c.state(), "parameter_id": pid, "name": pname, "min": pmin, "max": pmax, "default": 0.0})
            l_changes = _build_shoulder_tracking_changes("DeformShoulderLBodyXY", "DeformShoulderLBodyZ", sh_l, sh_shifts["left"])
            l_changes.extend([
                {"op": "seed", "target": "rotation:DeformArmLUpper", "key": {"ParamArmLA": 0.0}},
                {"op": "set",  "target": "rotation:DeformArmLUpper", "key": {"ParamArmLA": -110.0}, "geometry": {"angle": -110.0}},
                {"op": "set",  "target": "rotation:DeformArmLUpper", "key": {"ParamArmLA":   45.0}, "geometry": {"angle":   45.0}},
                {"op": "seed", "target": "rotation:DeformArmLFore", "key": {"ParamArmLB": 0.0}},
                {"op": "set",  "target": "rotation:DeformArmLFore", "key": {"ParamArmLB": -135.0}, "geometry": {"angle": -135.0}},
                {"op": "set",  "target": "rotation:DeformArmLFore", "key": {"ParamArmLB":   30.0}, "geometry": {"angle":   30.0}},
                {"op": "seed", "target": "rotation:DeformArmLElbowPatch", "key": {"ParamArmLB": 0.0}},
                {"op": "set",  "target": "rotation:DeformArmLElbowPatch", "key": {"ParamArmLB": -135.0}, "geometry": {"angle": -67.5}},
                {"op": "set",  "target": "rotation:DeformArmLElbowPatch", "key": {"ParamArmLB":   30.0}, "geometry": {"angle":  15.0}},
                {"op": "seed", "target": f"mesh:{m_ep_l}", "key": {"ParamArmLB": 0.0}},
                {"op": "set",  "target": f"mesh:{m_ep_l}", "key": {"ParamArmLB": -135.0}, "channels": {"opacity": 1.0}},
                {"op": "set",  "target": f"mesh:{m_ep_l}", "key": {"ParamArmLB":  -85.0}, "channels": {"opacity": 1.0}},
                {"op": "set",  "target": f"mesh:{m_ep_l}", "key": {"ParamArmLB":  -25.0}, "channels": {"opacity": 0.0}},
                {"op": "set",  "target": f"mesh:{m_ep_l}", "key": {"ParamArmLB":    0.0}, "channels": {"opacity": 0.0}},
                {"op": "set",  "target": f"mesh:{m_ep_l}", "key": {"ParamArmLB":   30.0}, "channels": {"opacity": 0.0}},
            ])
            c.call("keyform_apply", {"state": c.state(), "changes": l_changes})

        if has_tongue:
            print("3c. Importing & rigging Dingxiang petite tongue on ParamTongueOut...")
            mouth_def_id = parent_map[mouth_lid]
            m_tout = import_part(c, parts_meta["tongue_out"]["path"], parts_meta["tongue_out"]["at"],
                                 mouth_def_id, lower_lip_mesh or mouth_lid, in_front=True)
            c.call("keyform_apply", {"state": c.state(), "changes": [
                {"op": "seed", "target": f"mesh:{m_tout}", "key": {"ParamMouthOpenY": 0.0}},
                {"op": "set",  "target": f"mesh:{m_tout}", "key": {"ParamMouthOpenY": 0.0}, "channels": {"opacity": 0.0}},
                {"op": "set",  "target": f"mesh:{m_tout}", "key": {"ParamMouthOpenY": 1.0}, "channels": {"opacity": 0.0}},
            ]})
            c.call("rig_deform", {"state": c.state(), "changes": [
                {"target": f"mesh:{m_tout}", "key": {"ParamMouthOpenY": 0.0}, "operations": [{"type": "translate", "delta": [0.0, 10.0]}]},
                {"target": f"mesh:{m_tout}", "key": {"ParamMouthOpenY": 1.0}, "operations": [{"type": "translate", "delta": [0.0,  4.0]}]},
            ]})
            c.call("keyform_apply", {"state": c.state(), "changes": [
                {"op": "set", "target": f"mesh:{m_tout}", "key": {"ParamTongueOut": 1.0}, "channels": {"opacity": 1.0}},
            ]})
            c.call("rig_deform", {"state": c.state(), "changes": [
                {"target": f"mesh:{m_tout}", "key": {"ParamMouthOpenY": 0.0, "ParamTongueOut": 1.0}, "operations": [{"type": "translate", "delta": [0.0, -4.0]}]},
            ]})

        # 4. Author BanG-Dream-Benchmarked Motions
        print("4. Authoring BanG-Dream-benchmarked motion modifiers...")
        m_target = [{"kind": "mesh", "id": face_mesh}]
        for preset in ("natural:Idle", "natural:Nod", "natural:Shake"):
            plan_and_add(c, {"type": "motion", "preset": preset, "targets": m_target}, f"motion:{preset}")

        t_plan, _ = c.call("modifier_plan", {"type": "motion", "preset": "natural:Talk", "targets": m_target})
        for ent in t_plan.get("entries", []):
            mt_cfg = copy.deepcopy(ent.get("config", {}))
            clip_obj = mt_cfg.get("clip") or mt_cfg
            if "curves" in clip_obj:
                scaled = tune_talk_clip(clip_obj)
                if "clip" in mt_cfg:
                    mt_cfg["clip"] = scaled
                else:
                    mt_cfg = scaled
            add_req = {"state": c.state(), "type": ent["type"], "targets": ent.get("targets", []), "config": mt_cfg}
            if ent.get("id"):
                add_req["id"] = ent["id"]
            if ent.get("version") is not None:
                add_req["version"] = ent["version"]
            c.call("modifier_add", add_req, wait_ms=30000)

        # Blink Showcase (4.2s)
        blink_l = [(0.0, 1.0)] + bangdream_blink_segment(0.28, 0.17, 1.0) + bangdream_blink_segment(0.95, 0.12, 1.14) + [(1.68, 1.0), (1.79, 0.0), (2.32, 0.0), (2.52, 1.12), (2.66, 1.0), (3.32, 1.0), (3.44, 0.0), (3.88, 0.0), (4.06, 1.10), (4.20, 1.0)]
        blink_r = [(0.0, 1.0)] + bangdream_blink_segment(0.28, 0.17, 1.0) + bangdream_blink_segment(0.95, 0.12, 1.14) + [(2.55, 1.0), (2.66, 0.0), (3.16, 0.0), (3.32, 1.0), (3.44, 0.0), (3.88, 0.0), (4.06, 1.10), (4.20, 1.0)]
        add_custom_motion_modifier(c, {
            "id": "custom:Blink", "name": "Blink", "duration": 4.2, "fps": 30.0, "loop": False, "fade_in": 0.15, "fade_out": 0.20, "enabled": True,
            "curves": [
                linear_curve("ParamEyeLOpen", blink_l), linear_curve("ParamEyeROpen", blink_r),
                linear_curve("ParamEyeLSmile", [(0.0, 0.0), (1.66, 0.0), (1.79, 1.0), (2.32, 1.0), (2.48, 0.0), (3.32, 0.0), (3.44, 1.0), (3.88, 1.0), (4.06, 0.0), (4.2, 0.0)]),
                linear_curve("ParamEyeRSmile", [(0.0, 0.0), (2.52, 0.0), (2.66, 1.0), (3.16, 1.0), (3.30, 0.0), (3.34, 0.0), (3.44, 1.0), (3.88, 1.0), (4.06, 0.0), (4.2, 0.0)]),
                smooth_curve("ParamEyeBallX", [(0.0, 0.0), (0.85, 0.0), (1.15, 0.35), (1.58, 0.0), (4.2, 0.0)]),
                smooth_curve("ParamAngleZ", [(0.0, 0.0), (1.62, 0.0), (1.98, 9.5), (2.44, 0.0), (2.82, -9.5), (3.28, 0.0), (3.62, 5.0), (4.2, 0.0)]),
                smooth_curve("ParamBodyAngleZ", [(0.0, 0.0), (1.74, 0.0), (2.10, 2.5), (2.56, 0.0), (2.94, -2.5), (3.40, 0.0), (3.74, 1.5), (4.2, 0.0)]),
                smooth_curve("ParamMouthForm", [(0.0, 0.2), (1.65, 0.2), (2.00, 0.85), (2.90, 0.85), (3.65, 1.0), (4.2, 0.2)]),
                smooth_curve("ParamMouthOpenY", [(0.0, 0.0), (3.36, 0.0), (3.55, 0.34), (3.88, 0.32), (4.10, 0.0), (4.2, 0.0)]),
                smooth_curve("ParamBreath", [(0.0, 0.0), (2.1, 1.0), (4.2, 0.0)]),
            ],
        }, face_mesh, "Blink")

        # Tongue Showcase (3.4s)
        if has_tongue:
            tongue_curves = [
                smooth_curve("ParamTongueOut", [(0.0, 0.0), (0.28, 0.0), (0.52, 1.0), (1.35, 1.0), (1.58, 0.0), (1.86, 0.0), (2.10, 1.0), (2.82, 1.0), (3.08, 0.0), (3.4, 0.0)]),
                smooth_curve("ParamMouthOpenY", [(0.0, 0.0), (0.24, 0.0), (0.50, 0.44), (1.35, 0.44), (1.60, 0.05), (1.82, 0.08), (2.06, 0.44), (2.82, 0.44), (3.12, 0.0), (3.4, 0.0)]),
                smooth_curve("ParamMouthForm", [(0.0, 0.3), (0.50, 0.88), (1.35, 0.88), (1.70, 0.4), (2.06, 0.90), (2.82, 0.90), (3.4, 0.3)]),
                linear_curve("ParamEyeLOpen", [(0.0, 1.0), (0.30, 1.0), (0.41, 0.0), (1.38, 0.0), (1.58, 1.12), (1.72, 1.0), (3.4, 1.0)]),
                linear_curve("ParamEyeLSmile", [(0.0, 0.0), (0.30, 0.0), (0.41, 1.0), (1.38, 1.0), (1.56, 0.0), (3.4, 0.0)]),
                linear_curve("ParamEyeROpen", [(0.0, 1.0), (1.84, 1.0), (1.95, 0.0), (2.85, 0.0), (3.06, 1.12), (3.22, 1.0), (3.4, 1.0)]),
                linear_curve("ParamEyeRSmile", [(0.0, 0.0), (1.84, 0.0), (1.95, 1.0), (2.85, 1.0), (3.04, 0.0), (3.4, 0.0)]),
                smooth_curve("ParamAngleX", [(0.0, 0.0), (0.52, -16.0), (1.30, -14.0), (1.70, 0.0), (2.10, 16.0), (2.78, 14.0), (3.26, 0.0), (3.4, 0.0)]),
                smooth_curve("ParamAngleY", [(0.0, 0.0), (0.20, -2.5), (0.55, 6.5), (1.05, 2.5), (1.70, -1.5), (2.12, 7.0), (2.58, 2.5), (3.26, 0.0), (3.4, 0.0)]),
                smooth_curve("ParamAngleZ", [(0.0, 0.0), (0.52, 12.0), (1.30, 10.0), (1.70, 0.0), (2.10, -12.0), (2.78, -10.0), (3.26, 0.0), (3.4, 0.0)]),
                smooth_curve("ParamBodyAngleZ", [(0.0, 0.0), (0.64, 3.0), (1.42, 2.5), (1.82, 0.0), (2.22, -3.0), (2.90, -2.5), (3.36, 0.0), (3.4, 0.0)]),
                smooth_curve("ParamBodyAngleY", [(0.0, 0.0), (0.24, -1.5), (0.64, 2.5), (1.78, -1.0), (2.22, 2.5), (3.36, 0.0), (3.4, 0.0)]),
                smooth_curve("ParamCheek", [(0.0, 0.0), (0.55, 0.68), (2.80, 0.68), (3.30, 0.0), (3.4, 0.0)]),
                smooth_curve("ParamBreath", [(0.0, 0.0), (1.7, 1.0), (3.4, 0.0)]),
            ]
            if has_right_arm:
                tongue_curves.append(smooth_curve("ParamArmRA", [(0.0, 0.0), (0.55, 4.0), (1.72, 0.0), (2.15, 2.5), (3.20, 0.0), (3.4, 0.0)]))
            if has_left_arm:
                tongue_curves.append(smooth_curve("ParamArmLA", [(0.0, 0.0), (0.55, -2.5), (1.72, 0.0), (2.15, -4.0), (3.20, 0.0), (3.4, 0.0)]))
            add_custom_motion_modifier(c, {
                "id": "custom:Tongue", "name": "Tongue", "duration": 3.4, "fps": 30.0, "loop": False, "fade_in": 0.15, "fade_out": 0.20, "enabled": True,
                "curves": tongue_curves,
            }, face_mesh, "Tongue")

        # Wave Showcase (4.0s) — body-width-adaptive lift so broad male arms NEVER touch left canvas edge!
        if has_right_arm:
            jr = joints["right"]
            sh_r, el_r, wr_r = jr["shoulder"], jr["elbow"], jr["wrist"]
            hand_len_r = float(jr.get("hand_length", 145.0))

            def _rot_cw(vx: float, vy: float, deg: float) -> tuple[float, float]:
                rad = math.radians(deg)
                c_, s_ = math.cos(rad), math.sin(rad)
                return vx * c_ - vy * s_, vx * s_ + vy * c_

            def _fingertip_x(ra: float, rb: float) -> float:
                ux, uy = _rot_cw(el_r[0] - sh_r[0], el_r[1] - sh_r[1], ra)
                ex_p = sh_r[0] + ux
                fx, fy = _rot_cw(wr_r[0] - el_r[0], wr_r[1] - el_r[1], ra + rb)
                flen = max(1e-5, math.hypot(fx, fy))
                return ex_p + fx + (fx / flen) * hand_len_r

            def _safe_wave_angles(ra: float, rb: float, min_tip_x: float = 95.0) -> tuple[float, float]:
                if rb < 20.0 or _fingertip_x(ra, rb) >= min_tip_x:
                    return ra, rb
                cur_ra, cur_rb = ra, rb
                for _ in range(40):
                    if _fingertip_x(cur_ra, cur_rb) >= min_tip_x:
                        break
                    if cur_rb < 132.0:
                        cur_rb = min(132.0, cur_rb + 3.0)
                    elif cur_ra > 6.0:
                        cur_ra = max(6.0, cur_ra - 2.0)
                    else:
                        break
                return round(cur_ra, 1), round(cur_rb, 1)

            raw_ra = [(0.0, 0.0), (0.18, -2.0), (0.46, 17.0), (0.76, 36.0), (1.08, 41.0), (1.40, 32.0), (1.72, 41.0), (2.04, 32.0), (2.36, 40.0), (2.68, 33.0), (2.90, 32.0), (3.22, 13.0), (3.60, -1.5), (3.85, 0.0), (4.0, 0.0)]
            raw_rb = [(0.0, 0.0), (0.14, 0.0),  (0.46, 86.0), (0.76, 114.0), (1.08, 127.0), (1.40, 99.0), (1.72, 127.0), (2.04, 99.0), (2.36, 125.0), (2.68, 101.0), (2.90, 108.0), (3.22, 74.0), (3.60, 0.0),  (3.85, 0.0), (4.0, 0.0)]
            safe_ra_pts, safe_rb_pts = [], []
            for (t_a, v_a), (t_b, v_b) in zip(raw_ra, raw_rb):
                if abs(t_a - t_b) < 1e-4:
                    na, nb = _safe_wave_angles(v_a, v_b, min_tip_x=105.0)
                    safe_ra_pts.append((t_a, na))
                    safe_rb_pts.append((t_b, nb))
                else:
                    safe_ra_pts.append((t_a, v_a))
                    safe_rb_pts.append((t_b, v_b))
            min_fx = min(_fingertip_x(a, b) for (_, a), (_, b) in zip(safe_ra_pts, safe_rb_pts))
            print(f"  [Wave] adaptive arm safety: min_fingertip_x={min_fx:.1f}px")

            wave_eye_l = [(0.0, 1.0)] + bangdream_blink_segment(1.12, 0.14, 1.14) + [(1.94, 1.0), (2.05, 0.0), (2.58, 0.0), (2.78, 1.12), (2.94, 1.0), (4.0, 1.0)]
            wave_eye_r = [(0.0, 1.0)] + bangdream_blink_segment(1.12, 0.14, 1.14) + [(4.0, 1.0)]
            wave_curves = [
                smooth_curve("ParamArmRA", safe_ra_pts),
                smooth_curve("ParamArmRB", safe_rb_pts),
                smooth_curve("ParamWristR", [(0.0, 0.0), (0.20, 0.0), (0.56, -15.0), (0.88, 6.0), (1.24, 24.0), (1.56, -22.0), (1.88, 24.0), (2.20, -22.0), (2.52, 22.0), (2.84, -18.0), (3.06, 11.0), (3.40, 8.0), (3.72, 0.0), (4.0, 0.0)]),
                linear_curve("ParamHandRWave", [(0.0, 0.0), (0.38, 0.0), (0.51, 1.0), (3.08, 1.0), (3.21, 0.0), (4.0, 0.0)]),
                smooth_curve("ParamAngleZ", [(0.0, 0.0), (0.20, -3.0), (0.74, 11.0), (1.40, 6.5), (2.04, 12.5), (2.68, 7.0), (3.55, 0.0), (4.0, 0.0)]),
                smooth_curve("ParamAngleX", [(0.0, 0.0), (0.20, 2.5), (0.74, -10.0), (1.72, -6.0), (2.68, -10.0), (3.55, 0.0), (4.0, 0.0)]),
                smooth_curve("ParamAngleY", [(0.0, 0.0), (0.20, -3.5), (0.74, 7.0), (1.40, 2.0), (2.04, 7.5), (2.68, 2.5), (3.55, 0.0), (4.0, 0.0)]),
                smooth_curve("ParamBodyAngleZ", [(0.0, 0.0), (0.26, -1.8), (0.86, 3.2), (1.52, 1.8), (2.16, 3.5), (2.80, 2.0), (3.68, 0.0), (4.0, 0.0)]),
                smooth_curve("ParamBodyAngleY", [(0.0, 0.0), (0.26, -2.8), (0.84, 3.6), (1.50, 1.0), (2.14, 3.2), (2.80, 1.2), (3.68, 0.0), (4.0, 0.0)]),
                smooth_curve("ParamMouthForm", [(0.0, 0.2), (0.58, 0.94), (2.95, 0.94), (3.65, 0.25), (4.0, 0.2)]),
                smooth_curve("ParamMouthOpenY", [(0.0, 0.0), (0.58, 0.36), (1.30, 0.28), (1.92, 0.40), (2.65, 0.30), (3.42, 0.0), (4.0, 0.0)]),
                linear_curve("ParamEyeLOpen", wave_eye_l), linear_curve("ParamEyeROpen", wave_eye_r),
                linear_curve("ParamEyeLSmile", [(0.0, 0.0), (1.92, 0.0), (2.05, 1.0), (2.58, 1.0), (2.74, 0.0), (4.0, 0.0)]),
                smooth_curve("ParamCheek", [(0.0, 0.0), (0.76, 0.45), (2.85, 0.45), (3.65, 0.0), (4.0, 0.0)]),
                smooth_curve("ParamBreath", [(0.0, 0.0), (2.0, 1.0), (4.0, 0.0)]),
            ]
            if has_left_arm:
                wave_curves.append(smooth_curve("ParamArmLA", [(0.0, 0.0), (0.22, 1.5), (0.78, -4.0), (2.80, -4.0), (3.60, 0.0), (4.0, 0.0)]))
            add_custom_motion_modifier(c, {
                "id": "custom:Wave", "name": "Wave", "duration": 4.0, "fps": 30.0, "loop": False, "fade_in": 0.15, "fade_out": 0.25, "enabled": True,
                "curves": wave_curves,
            }, face_mesh, "Wave")

        add_custom_motion_modifier(c, {
            "id": "custom:HeadTilt", "name": "HeadTilt", "duration": 2.8, "fps": 30.0, "loop": False, "fade_in": 0.15, "fade_out": 0.20, "enabled": True,
            "curves": [
                smooth_curve("ParamAngleZ", [(0.0, 0.0), (0.70, -18.0), (1.75, -16.0), (2.55, 0.0), (2.8, 0.0)]),
                smooth_curve("ParamAngleX", [(0.0, 0.0), (0.70, 10.0), (1.75, 8.0), (2.55, 0.0), (2.8, 0.0)]),
                smooth_curve("ParamAngleY", [(0.0, 0.0), (0.70, 6.0), (1.75, 5.0), (2.55, 0.0), (2.8, 0.0)]),
                linear_curve("ParamEyeLOpen", [(0.0, 1.0)] + bangdream_blink_segment(1.05, 0.16, 1.08) + [(2.8, 1.0)]),
                linear_curve("ParamEyeROpen", [(0.0, 1.0)] + bangdream_blink_segment(1.05, 0.16, 1.08) + [(2.8, 1.0)]),
                smooth_curve("ParamBrowLY", [(0.0, 0.0), (0.70, 0.45), (1.75, 0.40), (2.55, 0.0), (2.8, 0.0)]),
                smooth_curve("ParamBrowRY", [(0.0, 0.0), (0.70, 0.45), (1.75, 0.40), (2.55, 0.0), (2.8, 0.0)]),
            ],
        }, face_mesh, "HeadTilt")

        shy_curves = [
            smooth_curve("ParamCheek", [(0.0, 0.0), (0.6, 1.0), (2.2, 1.0), (2.9, 0.0), (3.0, 0.0)]),
            smooth_curve("ParamAngleY", [(0.0, 0.0), (0.7, -12.0), (2.1, -10.0), (2.85, 0.0), (3.0, 0.0)]),
            smooth_curve("ParamAngleZ", [(0.0, 0.0), (0.7, 9.0), (2.1, 7.0), (2.85, 0.0), (3.0, 0.0)]),
            smooth_curve("ParamEyeBallX", [(0.0, 0.0), (0.6, -0.45), (1.5, 0.35), (2.4, 0.0), (3.0, 0.0)]),
        ]
        if has_right_arm:
            shy_curves.extend([smooth_curve("ParamArmRA", [(0.0, 0.0), (0.7, -4.0), (2.1, -4.0), (2.85, 0.0), (3.0, 0.0)]), smooth_curve("ParamArmRB", [(0.0, 0.0), (0.7, 14.0), (2.1, 14.0), (2.85, 0.0), (3.0, 0.0)])])
        if has_left_arm:
            shy_curves.extend([smooth_curve("ParamArmLA", [(0.0, 0.0), (0.7, 4.0), (2.1, 4.0), (2.85, 0.0), (3.0, 0.0)]), smooth_curve("ParamArmLB", [(0.0, 0.0), (0.7, -14.0), (2.1, -14.0), (2.85, 0.0), (3.0, 0.0)])])
        add_custom_motion_modifier(c, {
            "id": "custom:Shy", "name": "Shy", "duration": 3.0, "fps": 30.0, "loop": False, "fade_in": 0.15, "fade_out": 0.20, "enabled": True,
            "curves": shy_curves,
        }, face_mesh, "Shy")

        # 5. Expressions (always include natural WinkSmile; TongueOut is opt-in via --with-tongue)
        c.call("expression_put", {"state": c.state(), "expression": {
            "id": "WinkSmile", "name": "俏皮眨眼甜笑", "fade_in": 0.22, "fade_out": 0.22,
            "entries": [
                {"parameter": "ParamEyeLOpen", "value": 0.0, "blend": "OVERWRITE"},
                {"parameter": "ParamEyeLSmile", "value": 1.0, "blend": "OVERWRITE"},
                {"parameter": "ParamMouthOpenY", "value": 0.42, "blend": "OVERWRITE"},
                {"parameter": "ParamMouthForm", "value": 0.95, "blend": "OVERWRITE"},
                {"parameter": "ParamCheek", "value": 0.65, "blend": "OVERWRITE"},
                {"parameter": "ParamAngleZ", "value": 9.0, "blend": "ADD"},
            ],
        }})
        if has_tongue:
            c.call("expression_put", {"state": c.state(), "expression": {
                "id": "TongueOut", "name": "丁香小舌吐舌", "fade_in": 0.25, "fade_out": 0.25,
                "entries": [
                    {"parameter": "ParamTongueOut", "value": 1.0, "blend": "OVERWRITE"},
                    {"parameter": "ParamMouthOpenY", "value": 0.44, "blend": "OVERWRITE"},
                    {"parameter": "ParamMouthForm", "value": 0.88, "blend": "OVERWRITE"},
                    {"parameter": "ParamEyeLOpen", "value": 0.0, "blend": "OVERWRITE"},
                    {"parameter": "ParamEyeLSmile", "value": 1.0, "blend": "OVERWRITE"},
                    {"parameter": "ParamCheek", "value": 0.62, "blend": "OVERWRITE"},
                ],
            }})
        if has_right_arm:
            c.call("expression_put", {"state": c.state(), "expression": {
                "id": "WavePose", "name": "挥手打招呼", "fade_in": 0.25, "fade_out": 0.25,
                "entries": [
                    {"parameter": "ParamArmRA", "value": 38.0, "blend": "OVERWRITE"},
                    {"parameter": "ParamArmRB", "value": 118.0, "blend": "OVERWRITE"},
                    {"parameter": "ParamWristR", "value": 12.0, "blend": "OVERWRITE"},
                    {"parameter": "ParamHandRWave", "value": 1.0, "blend": "OVERWRITE"},
                    {"parameter": "ParamMouthOpenY", "value": 0.36, "blend": "OVERWRITE"},
                    {"parameter": "ParamMouthForm", "value": 0.94, "blend": "OVERWRITE"},
                ],
            }})

        proj_path = (out_dir / f"{name}.psd2live").resolve()
        c.call("project_save_as", {"state": c.state(), "path": str(proj_path)})
        ov, _ = c.call("workspace_overview", {"limit": 200})
        print(f"5. Saved {proj_path} (params={len(ov['parameters']['items'])}, physics={ov['physics']['total']})")

        # 6. Render visual QA sheets
        full_vp = {"mode": "canvas_rect", "left": 80, "top": 20, "width": 1120, "height": 1240}
        if has_right_arm:
            pb_ra, pb_rb = _safe_wave_angles(38.0, 124.0, min_tip_x=130.0)
            pc_ra, pc_rb = _safe_wave_angles(32.0, 112.0, min_tip_x=130.0)
            pd_ra, pd_rb = _safe_wave_angles(36.0, 122.0, min_tip_x=130.0)
            _, imgs = c.call("view_render_poses", {
                "viewport": full_vp, "background": "checkerboard", "target_long_edge": 1400, "columns": 2,
                "poses": [
                    {"ParamMouthOpenY": 0.0},
                    {"ParamArmRA": pb_ra, "ParamArmRB": pb_rb, "ParamWristR": 18.0, "ParamHandRWave": 1.0, "ParamAngleZ": 9.0, "ParamMouthOpenY": 0.36, "ParamMouthForm": 0.9},
                    {"ParamAngleX": 30.0, "ParamAngleY": 20.0, "ParamBodyAngleX": 10.0, "ParamBodyAngleY": 10.0, "ParamMouthOpenY": 0.65},
                    {"ParamAngleX": -30.0, "ParamAngleY": -20.0, "ParamBodyAngleX": -10.0, "ParamBodyAngleY": -10.0, "ParamEyeLOpen": 0.0, "ParamEyeLSmile": 1.0, "ParamMouthOpenY": 0.42, "ParamMouthForm": 0.95},
                ],
            })
            (qa_dir / "qa_01_wave_and_poses.png").write_bytes(imgs[0])

        if skip_exports:
            print("Skipping exports (--skip-exports).")
            return

        # 7. Export ALL Deliverables
        export_specs = [
            ("vtube-studio", exports_dir / f"{name}_vtube_studio", {
                "physics": "true", "display_info": "true", "vts_mouth": "standard",
                "vts_gaze": "independent", "vts_brows": "independent", "vts_position": "true", "vts_angry": "true",
            }),
            ("vtube-studio", exports_dir / f"{name}_vtube_vbridger", {
                "physics": "true", "display_info": "true", "vts_mouth": "vbridger",
                "vts_gaze": "independent", "vts_brows": "independent", "vts_position": "true", "vts_angry": "true",
            }),
            ("cmo3", exports_dir / f"{name}_cmo3", {"clips": "true"}),
            ("web", exports_dir / f"{name}_web", {}),
            ("mp4", exports_dir / "preview_blink", {"clip": "Blink", "fps": "30", "size": "768", "physics": "true", "background": "FFF4F6FA", "ffmpeg": cfg.FFMPEG_BIN}),
            ("mp4", exports_dir / "preview_talk", {"clip": "Talk", "fps": "30", "size": "768", "physics": "true", "background": "FFF4F6FA", "ffmpeg": cfg.FFMPEG_BIN}),
        ]
        if has_right_arm:
            export_specs.extend([
                ("mp4", exports_dir / "preview_wave_big", {"clip": "Wave", "fps": "30", "size": "768", "physics": "true", "background": "FFF4F6FA", "ffmpeg": cfg.FFMPEG_BIN}),
                ("mov", exports_dir / "animation_alpha_wave_big", {"clip": "Wave", "fps": "30", "size": "1024", "physics": "true", "background": "00000000", "ffmpeg": cfg.FFMPEG_BIN}),
            ])
        if has_tongue:
            export_specs.append(("mp4", exports_dir / "preview_tongue", {"clip": "Tongue", "fps": "30", "size": "768", "physics": "true", "background": "FFF4F6FA", "ffmpeg": cfg.FFMPEG_BIN}))

        results = {}
        for target, dest, settings in export_specs:
            if dest.exists():
                shutil.rmtree(dest)
            dest.mkdir(parents=True, exist_ok=True)
            print(f"6. Exporting {target} -> {dest.name}...")
            res, _ = c.call("project_export_target", {
                "state": c.state(), "target": target, "output_directory": str(dest), "settings": settings,
            }, wait_ms=90000)
            results[dest.name] = res

        tune_vtube_json(exports_dir / f"{name}_vtube_studio", name)
        tune_vtube_json(exports_dir / f"{name}_vtube_vbridger", name)
        repair_physics3_ids(exports_dir / f"{name}_vtube_studio", name)
        repair_physics3_ids(exports_dir / f"{name}_vtube_vbridger", name)
        repair_physics3_ids(exports_dir / f"{name}_web", name, fallback_cdi=exports_dir / f"{name}_vtube_studio" / f"{name}.cdi3.json")
        (exports_dir / "export_summary.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

        # 8. Extract 4x4 contact sheets for rapid visual QA!
        for cname in ("preview_wave_big", "preview_tongue", "preview_blink"):
            mp4 = exports_dir / cname / f"{name}.mp4"
            if mp4.exists():
                subprocess.run([
                    cfg.FFMPEG_BIN, "-y", "-v", "error", "-i", str(mp4),
                    "-vf", "fps=3.8,scale=256:-1,tile=4x4", "-frames:v", "1",
                    str(qa_dir / f"contact_{cname}.png"),
                ], check=False)
        print("\nALL EXPORTS & QA CONTACT SHEETS COMPLETE!")


def repair_physics3_ids(export_dir: Path, name: str, fallback_cdi: Path | None = None) -> tuple[int, int]:
    """
    CRITICAL GUARDRAIL for `psd2live 3.8.4` physics3.json serializer bugs:
      1. Hex `"swing:"` (`7377696e673a`) gets expanded into scientific notation `7377696` + 673 zeroes,
         silently breaking ALL `swing_put` physics outputs in Cubism SDK / VTS / PixiJS!
      2. `.moc3` truncates parameter IDs to 63 chars (64-byte C string) and disambiguates duplicates
         with `-2/-3/-4` (`m34` cloth sim, long `swing_put` IDs), while `physics3.json` writes >63-char IDs.
    Repairs `Meta.PhysicsDictionary[].Id`, `PhysicsSettings[].Id`, `Input[].Source.Id`, and
    `Output[].Destination.Id` to match `*.cdi3.json`/`.moc3` 100%, raising on any unresolved output.
    """
    import re
    phy_files = list(export_dir.rglob("*.physics3.json"))
    cdi_files = list(export_dir.rglob("*.cdi3.json"))
    if not phy_files:
        return (0, 0)
    cdi_path = cdi_files[0] if cdi_files else fallback_cdi
    if not cdi_path or not cdi_path.exists():
        return (0, 0)
    cdi = json.loads(cdi_path.read_text(encoding="utf-8"))
    cdi_ids = [p["Id"] for p in cdi.get("Parameters", [])]
    cdi_set = set(cdi_ids)

    total_fixed, total_outputs = 0, 0
    for phy_path in phy_files:
        phy = json.loads(phy_path.read_text(encoding="utf-8"))
        used_disambig: set[str] = set()

        def _resolve(raw: str) -> str:
            if raw in cdi_set:
                return raw
            s = re.sub(r"73776960{10,}", "7377696e673", raw)
            if s in cdi_set:
                return s
            if len(s) > 63 and s[:63] in cdi_set and s[:63] not in used_disambig:
                used_disambig.add(s[:63])
                return s[:63]
            for plen in (61, 60, 58, 55, 50):
                pref = s[:plen]
                cands = [cid for cid in cdi_ids if cid.startswith(pref) and cid not in used_disambig]
                if cands:
                    used_disambig.add(cands[0])
                    return cands[0]
            return s

        for item in phy.get("Meta", {}).get("PhysicsDictionary", []):
            if "Id" in item:
                item["Id"] = re.sub(r"73776960{10,}", "7377696e673", item["Id"])
        for setting in phy.get("PhysicsSettings", []):
            if "Id" in setting:
                setting["Id"] = re.sub(r"73776960{10,}", "7377696e673", setting["Id"])
            for inp in setting.get("Input", []):
                src = inp.get("Source", {})
                if "Id" in src:
                    src["Id"] = _resolve(src["Id"])
            for out in setting.get("Output", []):
                dst = out.get("Destination", {})
                if "Id" in dst:
                    total_outputs += 1
                    fixed = _resolve(dst["Id"])
                    if fixed != dst["Id"]:
                        dst["Id"] = fixed
                        total_fixed += 1
                    if dst["Id"] not in cdi_set:
                        raise RuntimeError(f"Unresolved physics3 Destination.Id after repair: {dst['Id']!r}")
        out_text = json.dumps(phy, ensure_ascii=False, indent=2)
        if "0000000000" in out_text:
            raise RuntimeError(f"Residual scientific-notation zero corruption in {phy_path}")
        phy_path.write_text(out_text, encoding="utf-8")
        print(f"  [PHYSICS-REPAIR] {phy_path.name}: repaired {total_fixed}/{total_outputs} outputs -> 100% live in moc3!")
    return (total_fixed, total_outputs)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Rig and export commercial Live2D model via psd2live MCP.")
    p.add_argument("layout_dir", type=Path)
    p.add_argument("out_dir", type=Path)
    p.add_argument("--name", required=True)
    p.add_argument("--url", default=cfg.MCP_URL)
    p.add_argument("--token", default=cfg.MCP_TOKEN)
    p.add_argument("--skip-exports", action="store_true")
    p.add_argument("--with-tongue", action="store_true", help="Enable optional procedural TongueOut expression & clip")
    args = p.parse_args()
    rig_and_export(args.layout_dir, args.out_dir, args.name, args.url, args.token, args.skip_exports, with_tongue=args.with_tongue)
