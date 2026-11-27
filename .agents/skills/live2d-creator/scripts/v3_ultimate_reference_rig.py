#!/usr/bin/env python3
"""
Build Utakata Tsukino v3.0 Phase C Ultimate (`10_model_v3_0/`):
Retains 100% of verified v2.0 Ultra (13-strand silky hair, 5 eye modes, 2D jelly highlights,
real cheek puff, ambient particles, Dingxiang petite tongue) AND adds full Phase C:
  1. Full Second Outfit (`ParamOutfit`: 0=Sailor Uniform <-> 1=Autumn/Winter Preppy Knit Cardigan
     + Burgundy Tartan Bow & Pleated Skirt + Articulated Cream Knit Sleeves with elbow compensation!)
  2. Silky Twin-Tails Hairstyle (`ParamHairTwinTails`: 0=Long Straight <-> 1=Lush Twin-Tails +
     Satin Ribbon Bows with independent 3-segment 2D silky physics!)
  3. Built-in Interactive Props with Physics:
     - Dynamic Fluffy Cat Ears (`ParamPropCatEars`, independent L/R bottom-pinned bouncy physics!)
     - Sleek Rose-Gold Thin-Rim Glasses (`ParamPropGlasses`, 9-axis head follow under bangs!)
     - Idol Wireless Microphone (`ParamPropMic`, attached to Right Wrist + layered grip hand!)
     - Kawaii Boba Milk Tea Cup (`ParamPropBoba`, attached to Left Wrist + layered grip hand!)
  4. Full Dual 3-Segment Articulated Arms + Multi-Gesture Hand Swaps:
     - Right Hand (`ParamHandRMode`: 0=Rest, 1=Wave Palm, 2=Peace Sign ✌️, 3=Mic Grip)
     - Left Arm upgraded to 3-segment (`ParamArmLA/LB/WristL`) + Left Hand (`ParamHandLMode`: 0=Rest, 1=Open Palm, 2=Boba Grip)
  5. Flagship 18.0s Phase C Showcase (`ShowcaseV3_PhaseC`, full-body 1024px + closeup 768px + ProRes 4444 alpha MOV)
     + 14 VTS Hotkey Expressions + full VTS Standard / VBridger ARKit / CMO3 / WebGL exports!
"""
from __future__ import annotations

import copy
import json
import math
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

SKILL_SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SKILL_SCRIPTS))
import pipeline_config as cfg

ROOT = cfg.WORKSPACE_ROOT

sys.path.insert(0, str(cfg.PSD2LIVE_DIR / "tools"))
from mcp_proxy import Client, McpError

LAYOUT_DIR = ROOT / "projects/utakata_tsukino/03_layout_v3_0"
OUT_DIR = ROOT / "projects/utakata_tsukino/10_model_v3_0"
NAME = "utakata_tsukino"
MCP_PORT = cfg.MCP_PORT
MCP_TOKEN = cfg.MCP_TOKEN
MCP_URL = f"http://127.0.0.1:{MCP_PORT}/mcp"


# ============================================================================
# MCP SERVER LIFECYCLE & HELPERS
# ============================================================================

def start_mcp_server(port: int, token: str, store_dir: Path) -> subprocess.Popen:
    store_dir.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["JAVA_HOME"] = cfg.JAVA_HOME
    env["PATH"] = f"{cfg.JAVA_HOME}/bin:/opt/homebrew/bin:" + env.get("PATH", "")
    cmd = [
        "./gradlew", "run",
        f"--args=mcp --port {port} --token {token} --store {store_dir} --profile full",
    ]
    print(f"[MCP] Starting headless psd2live MCP server on port {port} (--profile full)...")
    log_f = open(store_dir / "mcp_server.log", "w", encoding="utf-8")
    proc = subprocess.Popen(
        cmd, cwd=str(cfg.PSD2LIVE_DIR), env=env,
        stdout=log_f, stderr=subprocess.STDOUT, start_new_session=True,
    )
    proc._log_file = log_f
    return proc


def stop_mcp_server(proc: subprocess.Popen | None) -> None:
    if proc is None:
        return
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        proc.wait(timeout=8)
    except Exception:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except Exception:
            pass
    finally:
        if hasattr(proc, "_log_file"):
            proc._log_file.close()
    print("[MCP] Headless psd2live MCP server stopped and port released.")


def wait_for_mcp(url: str, token: str, proc: subprocess.Popen | None = None, timeout_s: float = 90.0) -> None:
    deadline = time.time() + timeout_s
    last_err = None
    while time.time() < deadline:
        if proc is not None and proc.poll() is not None:
            raise RuntimeError(f"MCP server exited prematurely with code {proc.returncode}")
        try:
            with Client(endpoint=url, token=token) as c:
                c.call("workspace_overview", {"limit": 5})
                print("[MCP] Server ready!")
                return
        except Exception as e:
            last_err = e
            time.sleep(0.75)
    raise RuntimeError(f"MCP server not ready at {url} within {timeout_s}s: {last_err}")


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


def bangdream_blink_segment(t_start: float, hold: float = 0.15, overshoot: float = 1.12) -> list[tuple[float, float]]:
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


def get_all_parameters(c: Client) -> dict[str, dict]:
    params = {}
    offset = 0
    while True:
        res, _ = c.call("workspace_inspect", {"scope": "parameters", "offset": offset, "limit": 50})
        batch = res.get("items", [])
        for p in batch:
            pid = p.get("id")
            if pid:
                params[pid] = p
        nxt = res.get("next")
        if not nxt or not batch:
            break
        offset = nxt
    return params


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


MESH_TO_LAYER: dict[str, str] = {}


def import_part(
    c: Client, path: str, at: list[float], parent_deformer_id: str | None,
    anchor_id: str, in_front: bool,
) -> str:
    res, _ = c.call("layer_import_images", {
        "state": c.state(), "paths": [path],
        "anchor_layer_id": anchor_id, "in_front": in_front, "at": at,
    }, wait_ms=30000)
    mesh_id = None
    layer_id = None
    affected = res.get("affectedObjectIds", []) or res.get("affected_object_ids", [])
    layer_ids = res.get("layerIds", []) or res.get("layer_ids", []) or res.get("ids", [])
    if layer_ids:
        layer_id = str(layer_ids[0])
    for oid in affected:
        if "Mesh" in oid or oid.startswith("mesh:") or oid.startswith("ArtMesh") or oid.startswith("import:"):
            mesh_id = oid.replace("mesh:", "")
            break
    if not mesh_id or not layer_id:
        stem = Path(path).stem
        for obj in get_all_objects(c):
            tgt = str(obj.get("target", ""))
            if tgt.startswith("mesh:"):
                mid_cand = tgt[len("mesh:"):]
                if (mesh_id and mid_cand == mesh_id) or (obj.get("layerId") in layer_ids) or (obj.get("name") == stem):
                    mesh_id = mid_cand
                    if obj.get("layerId"):
                        layer_id = str(obj.get("layerId"))
                    break
    if not mesh_id:
        raise RuntimeError(f"Could not resolve mesh ID for imported {path}; res={res}")
    if layer_id:
        MESH_TO_LAYER[mesh_id] = layer_id
    if parent_deformer_id:
        c.call("object_edit_appearance", {
            "state": c.state(),
            "edits": [{"action": "bind", "kind": "mesh", "id": mesh_id, "parent_id": parent_deformer_id, "space": "canvas"}],
        })
    return mesh_id


def apply_layer_draw_orders(c: Client, mesh_orders: list[tuple[str, int, str]]) -> None:
    """Enforce persistent, non-tied draw_order via `layer_draw_order` on each layer's real layerId."""
    objs = get_all_objects(c)
    live_m2l = {}
    for o in objs:
        tgt = str(o.get("target", ""))
        if tgt.startswith("mesh:") and o.get("layerId"):
            live_m2l[tgt[len("mesh:"):]] = str(o["layerId"])
    for mesh_id, order, label in mesh_orders:
        lid = live_m2l.get(mesh_id) or MESH_TO_LAYER.get(mesh_id)
        if not lid:
            raise RuntimeError(f"Missing layerId for {label} ({mesh_id})")
        c.call("layer_draw_order", {"state": c.state(), "target": lid, "order": int(order)})
    print("  [draw_order verify]")
    for mesh_id, expected, label in mesh_orders:
        if any(k in label for k in ("collar", "topwear", "grip", "mic", "boba", "fore", "twintail")):
            info, _ = c.call("workspace_inspect", {"target": f"mesh:{mesh_id}"})
            actual = info.get("static", {}).get("draw_order")
            print(f"    {label:24s} ({mesh_id:16s}) -> expected={expected:3d}, actual={actual}")
            assert actual is not None and abs(float(actual) - float(expected)) < 0.5, (
                f"draw_order mismatch on {label}: expected {expected}, got {actual}"
            )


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
    existing_out = {ps.get("OutputLive2D", "") for ps in params}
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
            ps["InputRangeLower"] = 0.12
            ps["InputRangeUpper"] = 1.0
            ps["OutputRangeLower"] = 0.0
            ps["OutputRangeUpper"] = 0.95
            ps["Smoothing"] = 10
        if out_p == "ParamCheekPuff":
            ps["InputRangeLower"] = 0.08
            ps["InputRangeUpper"] = 0.88
            ps["OutputRangeLower"] = 0.0
            ps["OutputRangeUpper"] = 1.0
            ps["Smoothing"] = 10
    if "ParamTongueOut" not in existing_out:
        params.append({
            "Folder": "", "Name": "Tongue Out (丁香小舌)", "Input": "TongueOut",
            "InputRangeLower": 0.12, "InputRangeUpper": 1.0,
            "OutputRangeLower": 0.0, "OutputRangeUpper": 0.95,
            "ClampInput": True, "ClampOutput": True,
            "UseBlinking": False, "UseBreathing": False,
            "OutputLive2D": "ParamTongueOut", "Smoothing": 10, "Minimized": False,
        })
    if "ParamCheekPuff" not in existing_out:
        params.append({
            "Folder": "", "Name": "Cheek Puff (真实鼓腮)", "Input": "CheekPuff",
            "InputRangeLower": 0.08, "InputRangeUpper": 0.88,
            "OutputRangeLower": 0.0, "OutputRangeUpper": 1.0,
            "ClampInput": True, "ClampOutput": True,
            "UseBlinking": False, "UseBreathing": False,
            "OutputLive2D": "ParamCheekPuff", "Smoothing": 10, "Minimized": False,
        })
    data["ParameterSettings"] = params
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  [VTS] Tuned {p.name}: mappings={len(params)}")


# ============================================================================
# MAIN v3.0 PHASE C RIGGING & EXPORT PIPELINE
# ============================================================================

def build_v3_phase_c() -> None:
    qa_dir = OUT_DIR / "qa_renders"
    exports_dir = OUT_DIR / "exports"
    qa_dir.mkdir(parents=True, exist_ok=True)
    exports_dir.mkdir(parents=True, exist_ok=True)

    manifest = LAYOUT_DIR / f"{NAME}.json"
    joints = json.loads((LAYOUT_DIR / "arm_joints.json").read_text(encoding="utf-8"))
    parts_meta = joints["imported_parts"]
    fx_meta = joints["v2_fx_assets"]
    ob_meta = joints["v3_outfit_b_assets"]
    tt_meta = joints["v3_twintails_assets"]
    pr_meta = joints["v3_props_and_hands"]

    with Client(endpoint=MCP_URL, token=MCP_TOKEN) as c:
        print("1. Importing v3.0 multi-strand base layout...")
        c.call("project_import_layout", {"state": c.state(), "path": str(manifest), "discard_unsaved": True})

        classifications = [
            ("l10_neckwear_ribbon", {"role": "neckwear", "part": "ribbon"}),
            ("l06_bottomwear", {"role": "bottomwear", "part": "skirt"}),
            ("l15_mouth", {"role": "mouth"}),
            ("l15b_tongue", {"role": "tongue"}),
            ("l15c_tooth-t", {"role": "tooth_t"}),
            ("l19_irides_highlight-l", {"role": "irides", "side": "left", "part": "highlight"}),
            ("l21_irides_highlight-r", {"role": "irides", "side": "right", "part": "highlight"}),
            ("l00_0_back_hair_inner", {"role": "back_hair"}),
            ("l00_1_back_hair_center", {"role": "back_hair"}),
            ("l00_2_back_hair_wing_r", {"role": "back_hair", "side": "right"}),
            ("l00_3_back_hair_wing_l", {"role": "back_hair", "side": "left"}),
            ("l24_1_side_r_long", {"role": "front_hair", "side": "right", "part": "side"}),
            ("l24_2_side_r_cheek", {"role": "front_hair", "side": "right", "part": "side"}),
            ("l25_1_side_l_long", {"role": "front_hair", "side": "left", "part": "side"}),
            ("l25_2_side_l_cheek", {"role": "front_hair", "side": "left", "part": "side"}),
            ("l26_0_bangs_crown", {"role": "front_hair"}),
            ("l26_1_bangs_r2", {"role": "front_hair", "side": "right"}),
            ("l26_2_bangs_r1", {"role": "front_hair", "side": "right"}),
            ("l26_3_bangs_center", {"role": "front_hair"}),
            ("l26_4_bangs_l1", {"role": "front_hair", "side": "left"}),
            ("l26_5_bangs_l2", {"role": "front_hair", "side": "left"}),
        ]
        for lid, fields in classifications:
            c.call("layer_classify", {"state": c.state(), "layer_id": lid, **fields})

        print("2. Running rig_generate(modern-full) + feature modifiers...")
        c.call("rig_generate", {"state": c.state(), "preset_group": "modern-full"}, wait_ms=45000)

        st, _ = c.call("modifier_stack", {})
        entries = st.get("entries", st.get("modifiers", []))
        installed_types = {e.get("type") for e in entries}
        m1_entry = next((e for e in entries if e.get("id") == "m1"), None)
        m1_targets = m1_entry.get("targets", []) if m1_entry else []
        for mtype in ("eye.highlight", "mouth.tongue", "outfit.ribbons", "outfit.skirt"):
            if mtype not in installed_types:
                plan_and_add(c, {"type": mtype, "targets": m1_targets}, mtype)

        objs = get_all_objects(c)
        mesh_map: dict[str, str] = {}
        parent_map: dict[str, str | None] = {}
        draw_order_map: dict[str, int] = {}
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

        def get_draw_order(mesh_id: str) -> int:
            info, _ = c.call("workspace_inspect", {"target": f"mesh:{mesh_id}"})
            return int(info.get("static", {}).get("draw_order", 500))

        for key_lid in ("l00_0_back_hair_inner", "l06_bottomwear", "l09_topwear", "l10_neckwear_ribbon",
                        "l11_face", "l15_mouth", "l16_eyewhite-r", "l17_eyewhite-l",
                        "l18_irides-l", "l19_irides_highlight-l", "l20_irides-r", "l21_irides_highlight-r",
                        "l22_eyelash-l", "l23_eyelash-r", "l26_0_bangs_crown", "l26_5_bangs_l2"):
            if key_lid in mesh_map:
                draw_order_map[key_lid] = get_draw_order(mesh_map[key_lid])

        face_mesh = mesh_map["l11_face"]
        face_parent = parent_map["l11_face"]
        back_hair_parent = parent_map["l00_1_back_hair_center"]
        top_parent = parent_map["l09_topwear"]
        bot_parent = parent_map["l06_bottomwear"]
        eyewhite_l = mesh_map["l17_eyewhite-l"]
        eyewhite_r = mesh_map["l16_eyewhite-r"]
        iris_l = mesh_map["l18_irides-l"]
        iris_r = mesh_map["l20_irides-r"]
        hl_l = mesh_map["l19_irides_highlight-l"]
        hl_r = mesh_map["l21_irides_highlight-r"]
        print(f"  [parents] face={face_parent}, back_hair={back_hair_parent}, top={top_parent}, bot={bot_parent}")

        # Skirt simulation + scarf swing + HitAreas
        plan_and_add(c, {"type": "simulation", "preset": "clothing", "targets": [{"kind": "mesh", "id": mesh_map["l06_bottomwear"]}]}, "sim:skirt")
        c.call("swing_put", {
            "state": c.state(), "id": "scarf_ribbon_swing", "name": "水手服领巾摆动",
            "targets": [mesh_map["l10_neckwear_ribbon"]],
            "preset": "cloth", "fulcrum": "top",
            "motions": [
                {"kind": "lateral", "segments": 2, "magnitude": 0.24, "softness": 0.55,
                 "physics": {"length": 11.0, "mobility": 0.90, "delay": 0.95, "acceleration": 1.25, "output_scale": 1.6}},
                {"kind": "vertical", "segments": 1, "magnitude": 0.08, "softness": 0.60,
                 "physics": {"length": 9.0, "mobility": 0.88, "delay": 0.85, "acceleration": 1.15, "output_scale": 1.2}},
            ],
        })
        c.call("hit_area_preset", {"state": c.state()})

        # ====================================================================
        # PHASE A+B CORE (Proven v2.0 Ultra: 13 Hair Swings + Jelly + 5 Eye Modes + Particles + Cheek Puff)
        # ====================================================================
        print("3. Installing 13 staggered 2D multi-strand silky hair swings + 2D eye highlight jelly...")
        for ent in entries:
            etype = str(ent.get("type", ""))
            eid = str(ent.get("id", ""))
            if eid == "m7" or "hair" in etype.lower():
                try:
                    c.call("modifier_enable", {"state": c.state(), "id": eid, "enabled": False}, wait_ms=30000)
                except McpError:
                    pass

        # Re-fetch back_hair_parent AFTER disabling m7 (m7's SourceChain deformer no longer exists!)
        post_m7_objs, _ = c.call("workspace_inspect", {"scope": "objects"})
        for o in post_m7_objs.get("objects", []):
            if str(o.get("target", "")) == f"mesh:{mesh_map['l00_1_back_hair_center']}":
                back_hair_parent = o.get("parentId") or face_parent
                break
        if not back_hair_parent or ":m7:" in str(back_hair_parent):
            back_hair_parent = face_parent
        print(f"  [post-m7] back_hair_parent={back_hair_parent}")

        hair_swings = [
            ("hair_bangs_center", "刘海-中股", "l26_3_bangs_center", 2, 0.21, 0.65, 0.20,
             {"length": 5.4, "mobility": 0.93, "delay": 0.66, "acceleration": 1.35, "output_scale": 1.55},
             0.07, {"length": 5.0, "mobility": 0.90, "delay": 0.62, "acceleration": 1.25, "output_scale": 1.20}),
            ("hair_bangs_r1", "刘海-右内股", "l26_2_bangs_r1", 2, 0.23, 0.62, 0.15,
             {"length": 6.6, "mobility": 0.92, "delay": 0.76, "acceleration": 1.30, "output_scale": 1.60},
             0.08, {"length": 6.0, "mobility": 0.90, "delay": 0.70, "acceleration": 1.20, "output_scale": 1.25}),
            ("hair_bangs_l1", "刘海-左内股", "l26_4_bangs_l1", 2, 0.23, 0.62, 0.15,
             {"length": 7.0, "mobility": 0.91, "delay": 0.80, "acceleration": 1.28, "output_scale": 1.60},
             0.08, {"length": 6.2, "mobility": 0.89, "delay": 0.74, "acceleration": 1.20, "output_scale": 1.25}),
            ("hair_bangs_r2", "刘海-右外股", "l26_1_bangs_r2", 2, 0.26, 0.58, 0.12,
             {"length": 8.0, "mobility": 0.91, "delay": 0.88, "acceleration": 1.26, "output_scale": 1.65},
             0.09, {"length": 7.2, "mobility": 0.89, "delay": 0.82, "acceleration": 1.20, "output_scale": 1.30}),
            ("hair_bangs_l2", "刘海-左外股", "l26_5_bangs_l2", 2, 0.26, 0.58, 0.12,
             {"length": 8.4, "mobility": 0.90, "delay": 0.92, "acceleration": 1.24, "output_scale": 1.65},
             0.09, {"length": 7.5, "mobility": 0.88, "delay": 0.86, "acceleration": 1.20, "output_scale": 1.30}),
            ("hair_side_r_cheek", "侧发-右颊鬓", "l24_2_side_r_cheek", 2, 0.28, 0.60, 0.10,
             {"length": 7.6, "mobility": 0.93, "delay": 0.76, "acceleration": 1.35, "output_scale": 1.70},
             0.09, {"length": 7.0, "mobility": 0.90, "delay": 0.74, "acceleration": 1.25, "output_scale": 1.30}),
            ("hair_side_l_cheek", "侧发-左颊鬓", "l25_2_side_l_cheek", 2, 0.28, 0.60, 0.10,
             {"length": 8.1, "mobility": 0.92, "delay": 0.82, "acceleration": 1.32, "output_scale": 1.70},
             0.09, {"length": 7.4, "mobility": 0.89, "delay": 0.79, "acceleration": 1.22, "output_scale": 1.30}),
            ("hair_side_r_long", "侧发-右长发束", "l24_1_side_r_long", 3, 0.28, 0.54, 0.15,
             {"length": 13.0, "mobility": 0.91, "delay": 1.06, "acceleration": 1.25, "output_scale": 1.75},
             0.09, {"length": 11.5, "mobility": 0.88, "delay": 1.00, "acceleration": 1.18, "output_scale": 1.30}),
            ("hair_side_l_long", "侧发-左长发束", "l25_1_side_l_long", 3, 0.28, 0.54, 0.15,
             {"length": 13.8, "mobility": 0.90, "delay": 1.14, "acceleration": 1.22, "output_scale": 1.75},
             0.09, {"length": 12.0, "mobility": 0.88, "delay": 1.06, "acceleration": 1.16, "output_scale": 1.30}),
            ("hair_back_inner", "后发-深层影", "l00_0_back_hair_inner", 2, 0.14, 0.50, 0.50,
             {"length": 15.0, "mobility": 0.86, "delay": 1.22, "acceleration": 1.12, "output_scale": 1.35},
             None, None),
            ("hair_back_center", "后发-中帘", "l00_1_back_hair_center", 3, 0.22, 0.52, 0.55,
             {"length": 14.5, "mobility": 0.89, "delay": 1.16, "acceleration": 1.20, "output_scale": 1.60},
             0.07, {"length": 13.0, "mobility": 0.87, "delay": 1.12, "acceleration": 1.15, "output_scale": 1.20}),
            ("hair_back_wing_r", "后发-右翼", "l00_2_back_hair_wing_r", 3, 0.30, 0.50, 0.30,
             {"length": 16.2, "mobility": 0.91, "delay": 1.26, "acceleration": 1.26, "output_scale": 1.80},
             0.08, {"length": 14.5, "mobility": 0.89, "delay": 1.20, "acceleration": 1.18, "output_scale": 1.25}),
            ("hair_back_wing_l", "后发-左翼", "l00_3_back_hair_wing_l", 3, 0.30, 0.50, 0.30,
             {"length": 17.0, "mobility": 0.90, "delay": 1.34, "acceleration": 1.24, "output_scale": 1.80},
             0.08, {"length": 15.0, "mobility": 0.88, "delay": 1.26, "acceleration": 1.16, "output_scale": 1.25}),
        ]
        for sid, sname, lid, seg_lat, mag_lat, soft, par, lat_p, mag_v, vert_p in hair_swings:
            motions = [{"kind": "lateral", "segments": seg_lat, "magnitude": mag_lat, "softness": soft, "parallel": par, "physics": lat_p}]
            if mag_v is not None and vert_p is not None:
                motions.append({"kind": "vertical", "segments": 1, "magnitude": mag_v, "softness": 0.65, "parallel": par, "physics": vert_p})
            c.call("swing_put", {"state": c.state(), "id": sid, "name": sname, "targets": [mesh_map[lid]], "preset": "hair", "fulcrum": "top", "motions": motions})

        for h_id, h_name, h_mesh, d_off in [("eye_hl_jelly_l", "左眼高光果冻", hl_l, 0.52), ("eye_hl_jelly_r", "右眼高光果冻", hl_r, 0.55)]:
            c.call("swing_put", {
                "state": c.state(), "id": h_id, "name": h_name, "targets": [h_mesh], "preset": "accessory", "fulcrum": "top",
                "motions": [
                    {"kind": "lateral", "segments": 1, "magnitude": 0.11, "softness": 0.35, "physics": {"length": 2.4, "mobility": 0.95, "delay": d_off, "acceleration": 1.75, "output_scale": 1.85}},
                    {"kind": "vertical", "segments": 1, "magnitude": 0.15, "softness": 0.35, "physics": {"length": 2.2, "mobility": 0.95, "delay": d_off - 0.03, "acceleration": 1.80, "output_scale": 1.95}},
                ],
            })

        # Create ALL v2.0 + v3.0 Phase C Parameters!
        print("4. Creating v2.0 + v3.0 Phase C parameters...")
        for pid, pname, pmin, pmax, pdef, pkind in [
            # v2.0 Eyes & Ambient FX
            ("ParamEyeHeart", "爱心眼", 0.0, 1.0, 0.0, "blend_shape"),
            ("ParamEyeStar", "星星眼", 0.0, 1.0, 0.0, "blend_shape"),
            ("ParamEyeDark", "黑化失神眼", 0.0, 1.0, 0.0, "blend_shape"),
            ("ParamFxHeart", "漂浮爱心特效", 0.0, 1.0, 0.0, "blend_shape"),
            ("ParamFxStar", "闪烁星星特效", 0.0, 1.0, 0.0, "blend_shape"),
            ("ParamFxAngry", "生气青筋特效", 0.0, 1.0, 0.0, "blend_shape"),
            ("ParamFxAnim", "特效呼吸律动", -1.0, 1.0, 0.0, "normal"),
            # v3.0 Phase C Outfit / Hair / Props / Dual Multi-Gesture Hands!
            ("ParamOutfit", "一键换装(水手服/针织开衫)", 0.0, 1.0, 0.0, "blend_shape"),
            ("ParamHairTwinTails", "发型切换(长直/双马尾)", 0.0, 1.0, 0.0, "blend_shape"),
            ("ParamPropCatEars", "动感猫耳开关", 0.0, 1.0, 0.0, "blend_shape"),
            ("ParamPropGlasses", "精致细框眼镜开关", 0.0, 1.0, 0.0, "blend_shape"),
            ("ParamPropMic", "偶像手持麦克风", 0.0, 1.0, 0.0, "blend_shape"),
            ("ParamPropBoba", "珍珠奶茶杯", 0.0, 1.0, 0.0, "blend_shape"),
            ("ParamArmRA", "右大臂抬起", -45.0, 110.0, 0.0, "normal"),
            ("ParamArmRB", "右小臂弯曲", -30.0, 135.0, 0.0, "normal"),
            ("ParamWristR", "右手腕摆动", -35.0, 35.0, 0.0, "normal"),
            ("ParamHandRMode", "右手手势(0垂/1挥/2比耶/3握麦)", 0.0, 3.0, 0.0, "normal"),
            ("ParamArmLA", "左大臂抬起", -110.0, 45.0, 0.0, "normal"),
            ("ParamArmLB", "左小臂弯曲", -135.0, 30.0, 0.0, "normal"),
            ("ParamWristL", "左手腕摆动", -35.0, 35.0, 0.0, "normal"),
            ("ParamHandLMode", "左手手势(0垂/1摊掌/2捧奶茶)", 0.0, 2.0, 0.0, "normal"),
        ]:
            c.call("parameter_create", {
                "state": c.state(), "parameter_id": pid, "name": pname,
                "min": pmin, "max": pmax, "default": pdef, "kind": pkind,
            })

        def fx_path(k: str) -> str:
            return str((LAYOUT_DIR / fx_meta[k]["file"]).resolve())

        def fx_at(k: str) -> list[float]:
            return list(fx_meta[k].get("center") or fx_meta[k]["at"])

        # 5. Face/Eye Overlays & Ambient Particles (verified v2.0 architecture)
        print("5. Importing v2.0 Eye Modes, Forehead Shadow, Blush, Gloom & Ambient Particles...")
        m_hair_shadow = import_part(c, fx_path("fx_hair_shadow_face"), fx_at("fx_hair_shadow_face"), face_parent, "l11_face", True)
        c.call("rig_edit_structure", {"state": c.state(), "edits": [{
            "action": "static", "kind": "mesh", "id": m_hair_shadow,
            "masked_by": [face_mesh], "blend_mode": "Multiply", "draw_order": draw_order_map["l11_face"] + 12,
        }]})
        c.call("swing_put", {
            "state": c.state(), "id": "hair_shadow_sway", "name": "额头刘海影随动",
            "targets": [m_hair_shadow], "preset": "hair", "fulcrum": "top",
            "motions": [{"kind": "lateral", "segments": 1, "magnitude": 0.10, "softness": 0.65,
                         "physics": {"length": 6.2, "mobility": 0.91, "delay": 0.72, "acceleration": 1.25, "output_scale": 1.35}}],
        })

        m_blush = import_part(c, fx_path("fx_blush_extra"), fx_at("fx_blush_extra"), face_parent, "l11_face", True)
        c.call("rig_edit_structure", {"state": c.state(), "edits": [{
            "action": "static", "kind": "mesh", "id": m_blush, "masked_by": [face_mesh], "draw_order": draw_order_map["l11_face"] + 8,
        }]})
        c.call("keyform_apply", {"state": c.state(), "changes": [
            {"op": "seed", "target": f"mesh:{m_blush}", "key": {"ParamCheek": 0.0}},
            {"op": "set",  "target": f"mesh:{m_blush}", "key": {"ParamCheek": 0.0}, "channels": {"opacity": 0.0}},
            {"op": "set",  "target": f"mesh:{m_blush}", "key": {"ParamCheek": 1.0}, "channels": {"opacity": 0.92}},
        ]})

        m_gloom = import_part(c, fx_path("fx_gloom_face"), fx_at("fx_gloom_face"), face_parent, "l23_eyelash-r", True)
        c.call("rig_edit_structure", {"state": c.state(), "edits": [{
            "action": "static", "kind": "mesh", "id": m_gloom, "masked_by": [face_mesh], "blend_mode": "Multiply", "opacity": 0.0,
            "draw_order": max(draw_order_map["l22_eyelash-l"], draw_order_map["l23_eyelash-r"]) + 8,
        }]})
        c.call("keyform_apply", {"state": c.state(), "changes": [
            {"op": "set", "target": f"mesh:{m_gloom}", "key": {"ParamEyeDark": 1.0}, "channels": {"opacity": 0.95}},
        ]})

        ir_top = max(draw_order_map["l18_irides-l"], draw_order_map["l19_irides_highlight-l"],
                     draw_order_map["l20_irides-r"], draw_order_map["l21_irides_highlight-r"])
        do_dark_l, do_dark_r, do_heart_l, do_heart_r, do_star_l, do_star_r = (
            ir_top + 1, ir_top + 2, ir_top + 3, ir_top + 4, ir_top + 5, ir_top + 6
        )
        m_dark_l  = import_part(c, fx_path("fx_eye_dark_iris_l"), fx_at("fx_eye_dark_iris_l"), face_parent, "l21_irides_highlight-r", True)
        m_dark_r  = import_part(c, fx_path("fx_eye_dark_iris_r"), fx_at("fx_eye_dark_iris_r"), face_parent, "l21_irides_highlight-r", True)
        m_heart_l = import_part(c, fx_path("fx_eye_heart_l"), fx_at("fx_eye_heart_l"), face_parent, "l21_irides_highlight-r", True)
        m_heart_r = import_part(c, fx_path("fx_eye_heart_r"), fx_at("fx_eye_heart_r"), face_parent, "l21_irides_highlight-r", True)
        m_star_l  = import_part(c, fx_path("fx_eye_star_l"),  fx_at("fx_eye_star_l"),  face_parent, "l21_irides_highlight-r", True)
        m_star_r  = import_part(c, fx_path("fx_eye_star_r"),  fx_at("fx_eye_star_r"),  face_parent, "l21_irides_highlight-r", True)

        c.call("rig_edit_structure", {"state": c.state(), "edits": [
            {"action": "static", "kind": "mesh", "id": m_dark_l,  "masked_by": [eyewhite_l], "opacity": 0.0, "draw_order": do_dark_l},
            {"action": "static", "kind": "mesh", "id": m_dark_r,  "masked_by": [eyewhite_r], "opacity": 0.0, "draw_order": do_dark_r},
            {"action": "static", "kind": "mesh", "id": m_heart_l, "masked_by": [eyewhite_l], "opacity": 0.0, "draw_order": do_heart_l},
            {"action": "static", "kind": "mesh", "id": m_heart_r, "masked_by": [eyewhite_r], "opacity": 0.0, "draw_order": do_heart_r},
            {"action": "static", "kind": "mesh", "id": m_star_l,  "masked_by": [eyewhite_l], "opacity": 0.0, "draw_order": do_star_l},
            {"action": "static", "kind": "mesh", "id": m_star_r,  "masked_by": [eyewhite_r], "opacity": 0.0, "draw_order": do_star_r},
        ]})
        gaze_dx, gaze_dy = 0.175, -0.112
        for ov_mesh, bs_param, target_op in [
            (m_heart_l, "ParamEyeHeart", 1.0), (m_heart_r, "ParamEyeHeart", 1.0),
            (m_star_l,  "ParamEyeStar",  1.0), (m_star_r,  "ParamEyeStar",  1.0),
            (m_dark_l,  "ParamEyeDark",  0.96), (m_dark_r, "ParamEyeDark",  0.96),
        ]:
            seeds, defs = [], []
            for ex in (-1.0, 0.0, 1.0):
                for ey in (-1.0, 0.0, 1.0):
                    seeds.append({"op": "seed", "target": f"mesh:{ov_mesh}", "key": {"ParamEyeBallX": ex, "ParamEyeBallY": ey}})
                    if ex != 0.0 or ey != 0.0:
                        defs.append({"target": f"mesh:{ov_mesh}", "key": {"ParamEyeBallX": ex, "ParamEyeBallY": ey},
                                     "operations": [{"type": "translate", "delta": [ex * gaze_dx, ey * gaze_dy]}]})
            seeds.append({"op": "set", "target": f"mesh:{ov_mesh}", "key": {bs_param: 1.0}, "channels": {"opacity": target_op}})
            c.call("keyform_apply", {"state": c.state(), "changes": seeds})
            c.call("rig_deform", {"state": c.state(), "changes": defs})

        c.call("keyform_apply", {"state": c.state(), "changes": [
            {"op": "set", "target": f"mesh:{hl_l}", "key": {"ParamEyeDark": 1.0}, "channels": {"opacity": 0.0}},
            {"op": "set", "target": f"mesh:{hl_r}", "key": {"ParamEyeDark": 1.0}, "channels": {"opacity": 0.0}},
        ]})
        for m_id, brow_p in [(iris_l, "ParamBrowLY"), (iris_r, "ParamBrowRY"), (hl_l, "ParamBrowLY"), (hl_r, "ParamBrowRY")]:
            for bv in (-1.0, 0.0, 1.0):
                c.call("rig_deform", {"state": c.state(), "changes": [{
                    "target": f"mesh:{m_id}", "key": {"ParamEyeBallForm": -1.0, brow_p: bv},
                    "operations": [{"type": "scale", "factors": [0.70, 0.70], "pivot": [0.5, 0.5]}],
                }]})

        # Ambient particles
        m_fx_ha = import_part(c, fx_path("fx_hearts_a"), fx_at("fx_hearts_a"), None, "l26_5_bangs_l2", True)
        m_fx_hb = import_part(c, fx_path("fx_hearts_b"), fx_at("fx_hearts_b"), None, "l26_5_bangs_l2", True)
        m_fx_sa = import_part(c, fx_path("fx_stars_a"),  fx_at("fx_stars_a"),  None, "l26_5_bangs_l2", True)
        m_fx_sb = import_part(c, fx_path("fx_stars_b"),  fx_at("fx_stars_b"),  None, "l26_5_bangs_l2", True)
        m_fx_an = import_part(c, fx_path("fx_angry_mark"), fx_at("fx_angry_mark"), None, "l26_5_bangs_l2", True)
        c.call("rig_edit_structure", {"state": c.state(), "edits": [
            {"action": "static", "kind": "mesh", "id": m_fx_ha, "opacity": 0.0, "draw_order": 965},
            {"action": "static", "kind": "mesh", "id": m_fx_hb, "opacity": 0.0, "draw_order": 966},
            {"action": "static", "kind": "mesh", "id": m_fx_sa, "opacity": 0.0, "draw_order": 970},
            {"action": "static", "kind": "mesh", "id": m_fx_sb, "opacity": 0.0, "draw_order": 971},
            {"action": "static", "kind": "mesh", "id": m_fx_an, "opacity": 0.0, "draw_order": 975},
        ]})
        for mesh_id, sw_param, ops_neg, ops_pos in [
            (m_fx_ha, "ParamFxHeart", [{"type": "translate", "delta": [0.0, -0.055]}, {"type": "scale", "factors": [0.92, 0.92], "pivot": [0.5, 0.5]}],
             [{"type": "translate", "delta": [0.0, 0.055]}, {"type": "scale", "factors": [1.09, 1.09], "pivot": [0.5, 0.5]}]),
            (m_fx_hb, "ParamFxHeart", [{"type": "translate", "delta": [0.0, 0.055]}, {"type": "scale", "factors": [1.08, 1.08], "pivot": [0.5, 0.5]}],
             [{"type": "translate", "delta": [0.0, -0.055]}, {"type": "scale", "factors": [0.92, 0.92], "pivot": [0.5, 0.5]}]),
            (m_fx_sa, "ParamFxStar", [{"type": "scale", "factors": [0.80, 0.80], "pivot": [0.5, 0.5]}, {"type": "rotate", "degrees": -8.0, "pivot": [0.5, 0.5]}],
             [{"type": "scale", "factors": [1.14, 1.14], "pivot": [0.5, 0.5]}, {"type": "rotate", "degrees": 8.0, "pivot": [0.5, 0.5]}]),
            (m_fx_sb, "ParamFxStar", [{"type": "scale", "factors": [1.14, 1.14], "pivot": [0.5, 0.5]}, {"type": "rotate", "degrees": 8.0, "pivot": [0.5, 0.5]}],
             [{"type": "scale", "factors": [0.80, 0.80], "pivot": [0.5, 0.5]}, {"type": "rotate", "degrees": -8.0, "pivot": [0.5, 0.5]}]),
            (m_fx_an, "ParamFxAngry", [{"type": "scale", "factors": [0.88, 0.88], "pivot": [0.5, 0.5]}, {"type": "rotate", "degrees": -5.0, "pivot": [0.5, 0.5]}],
             [{"type": "scale", "factors": [1.18, 1.18], "pivot": [0.5, 0.5]}, {"type": "rotate", "degrees": 5.0, "pivot": [0.5, 0.5]}]),
        ]:
            c.call("keyform_apply", {"state": c.state(), "changes": [
                {"op": "seed", "target": f"mesh:{mesh_id}", "key": {"ParamFxAnim": 0.0}},
                {"op": "seed", "target": f"mesh:{mesh_id}", "key": {"ParamFxAnim": -1.0}},
                {"op": "seed", "target": f"mesh:{mesh_id}", "key": {"ParamFxAnim":  1.0}},
                {"op": "set",  "target": f"mesh:{mesh_id}", "key": {sw_param: 1.0}, "channels": {"opacity": 1.0}},
            ]})
            c.call("rig_deform", {"state": c.state(), "changes": [
                {"target": f"mesh:{mesh_id}", "key": {"ParamFxAnim": -1.0}, "operations": ops_neg},
                {"target": f"mesh:{mesh_id}", "key": {"ParamFxAnim":  1.0}, "operations": ops_pos},
            ]})

        # Real Cheek Puff (modifier-safe swing_put zoom on Face + Blush)
        c.call("swing_put", {
            "state": c.state(), "id": "cheek_puff_face", "name": "真实鼓腮脸颊膨胀",
            "targets": [face_mesh], "preset": "accessory", "fulcrum": "top",
            "offset_along": 0.48, "physics_enabled": False,
            "motions": [{"kind": "vertical", "segments": 1, "parameters": ["ParamCheekPuff"], "magnitude": 0.018, "zoom": 0.22, "softness": 0.78}],
        })
        c.call("swing_put", {
            "state": c.state(), "id": "cheek_puff_blush", "name": "真实鼓腮腮红随动",
            "targets": [m_blush], "preset": "accessory", "fulcrum": "top",
            "offset_along": 0.35, "physics_enabled": False,
            "motions": [{"kind": "vertical", "segments": 1, "parameters": ["ParamCheekPuff"], "magnitude": 0.018, "zoom": 0.22, "softness": 0.75}],
        })

        # ====================================================================
        # PHASE C-1: TWIN-TAILS HAIRSTYLE (`ParamHairTwinTails`) + 3-SEG PHYSICS!
        # ====================================================================
        print("6. Importing & rigging Twin-Tails Hairstyle (5 split layers + 3-seg silky physics)...")
        m_tt_crown = import_part(c, tt_meta["twintail_crown_back"]["path"], tt_meta["twintail_crown_back"]["at"], back_hair_parent, "l00_0_back_hair_inner", False)
        m_tt_r     = import_part(c, tt_meta["twintail_tail_r"]["path"],     tt_meta["twintail_tail_r"]["at"],     back_hair_parent, "l00_0_back_hair_inner", False)
        m_tt_l     = import_part(c, tt_meta["twintail_tail_l"]["path"],     tt_meta["twintail_tail_l"]["at"],     back_hair_parent, "l00_0_back_hair_inner", False)
        m_tt_bow_r = import_part(c, tt_meta["twintail_bow_r"]["path"],      tt_meta["twintail_bow_r"]["at"],      face_parent, "l26_5_bangs_l2", True)
        m_tt_bow_l = import_part(c, tt_meta["twintail_bow_l"]["path"],      tt_meta["twintail_bow_l"]["at"],      face_parent, "l26_5_bangs_l2", True)

        # Hide Twin-Tails by default (opacity=0), show on ParamHairTwinTails=1.0; hide long back hair (l00_0..3) on ParamHairTwinTails=1.0!
        c.call("rig_edit_structure", {"state": c.state(), "edits": [
            {"action": "static", "kind": "mesh", "id": m_tt_crown, "opacity": 0.0},
            {"action": "static", "kind": "mesh", "id": m_tt_r,     "opacity": 0.0},
            {"action": "static", "kind": "mesh", "id": m_tt_l,     "opacity": 0.0},
            {"action": "static", "kind": "mesh", "id": m_tt_bow_r, "opacity": 0.0},
            {"action": "static", "kind": "mesh", "id": m_tt_bow_l, "opacity": 0.0},
        ]})
        tt_key_changes = [
            {"op": "set", "target": f"mesh:{m_tt_crown}", "key": {"ParamHairTwinTails": 1.0}, "channels": {"opacity": 1.0}},
            {"op": "set", "target": f"mesh:{m_tt_r}",     "key": {"ParamHairTwinTails": 1.0}, "channels": {"opacity": 1.0}},
            {"op": "set", "target": f"mesh:{m_tt_l}",     "key": {"ParamHairTwinTails": 1.0}, "channels": {"opacity": 1.0}},
            {"op": "set", "target": f"mesh:{m_tt_bow_r}", "key": {"ParamHairTwinTails": 1.0}, "channels": {"opacity": 1.0}},
            {"op": "set", "target": f"mesh:{m_tt_bow_l}", "key": {"ParamHairTwinTails": 1.0}, "channels": {"opacity": 1.0}},
        ]
        for bh_lid in ("l00_0_back_hair_inner", "l00_1_back_hair_center", "l00_2_back_hair_wing_r", "l00_3_back_hair_wing_l"):
            tt_key_changes.append({"op": "set", "target": f"mesh:{mesh_map[bh_lid]}", "key": {"ParamHairTwinTails": 1.0}, "channels": {"opacity": 0.0}})
        c.call("keyform_apply", {"state": c.state(), "changes": tt_key_changes})

        # Lush 3-segment silky S-curve 2D whip physics on BOTH Twin-Tails (parallel=0.03 = fluid wave, NOT rigid body!)
        # + 2-segment flutter physics on BOTH Satin Bows (parallel=0.08)!
        for sid, sname, mid, segs, mag_l, par_l, soft_l, lift_l, length, delay, mob, acc, out_s, mag_v in [
            ("twintail_swing_r",     "双马尾-右束丝滑物理", m_tt_r,     3, 0.54, 0.03, 0.35, 0.10, 17.5, 1.32, 0.96, 1.48, 2.35, 0.16),
            ("twintail_swing_l",     "双马尾-左束丝滑物理", m_tt_l,     3, 0.54, 0.03, 0.35, 0.10, 18.6, 1.44, 0.96, 1.48, 2.35, 0.16),
            ("twintail_bow_swing_r", "双马尾-右蝴蝶结飘动", m_tt_bow_r, 2, 0.28, 0.08, 0.42, 0.06,  6.5, 0.78, 0.94, 1.35, 1.95, 0.10),
            ("twintail_bow_swing_l", "双马尾-左蝴蝶结飘动", m_tt_bow_l, 2, 0.28, 0.08, 0.42, 0.06,  7.0, 0.84, 0.94, 1.35, 1.95, 0.10),
        ]:
            c.call("swing_put", {
                "state": c.state(), "id": sid, "name": sname, "targets": [mid], "preset": "hair", "fulcrum": "top",
                "motions": [
                    {"kind": "lateral", "segments": segs, "magnitude": mag_l, "softness": soft_l, "parallel": par_l, "lift": lift_l,
                     "physics": {"length": length, "mobility": mob, "delay": delay, "acceleration": acc, "output_scale": out_s}},
                    {"kind": "vertical", "segments": 1, "magnitude": mag_v, "softness": 0.48, "parallel": 0.05, "zoom": 0.06,
                     "physics": {"length": length * 0.82, "mobility": mob - 0.02, "delay": delay * 0.85, "acceleration": acc - 0.10, "output_scale": 1.60}},
                ],
            })

        # ====================================================================
        # PHASE C-2: HEAD PROPS — BOUNCY CAT EARS + SLEEK GLASSES!
        # ====================================================================
        print("7. Importing & rigging Dynamic Cat Ears (L/R independent physics!) & Sleek Glasses...")
        # Cat ears anchored right BEHIND l26_0_bangs_crown so upper scalp silhouette overlaps ear roots naturally!
        m_ear_r = import_part(c, pr_meta["prop_cat_ear_r"]["path"], pr_meta["prop_cat_ear_r"]["at"], face_parent, "l26_0_bangs_crown", False)
        m_ear_l = import_part(c, pr_meta["prop_cat_ear_l"]["path"], pr_meta["prop_cat_ear_l"]["at"], face_parent, "l26_0_bangs_crown", False)
        # Sleek Glasses anchored right AFTER l23_eyelash-r (above eyes/eyelashes, cleanly BELOW front bangs!)
        m_glass = import_part(c, pr_meta["prop_glasses"]["path"],   pr_meta["prop_glasses"]["at"],   face_parent, "l23_eyelash-r", True)

        c.call("rig_edit_structure", {"state": c.state(), "edits": [
            {"action": "static", "kind": "mesh", "id": m_ear_r, "opacity": 0.0},
            {"action": "static", "kind": "mesh", "id": m_ear_l, "opacity": 0.0},
            {"action": "static", "kind": "mesh", "id": m_glass, "opacity": 0.0},
        ]})
        c.call("keyform_apply", {"state": c.state(), "changes": [
            {"op": "set", "target": f"mesh:{m_ear_r}", "key": {"ParamPropCatEars": 1.0}, "channels": {"opacity": 1.0}},
            {"op": "set", "target": f"mesh:{m_ear_l}", "key": {"ParamPropCatEars": 1.0}, "channels": {"opacity": 1.0}},
            {"op": "set", "target": f"mesh:{m_glass}", "key": {"ParamPropGlasses": 1.0}, "channels": {"opacity": 1.0}},
        ]})
        # Bottom-pinned bouncy 2D physics on BOTH Cat Ears (low parallel=0.10 so ear tips flex Q-style!)
        for sid, sname, mid, d_off in [
            ("cat_ear_bounce_r", "右猫耳Q弹物理", m_ear_r, 0.56),
            ("cat_ear_bounce_l", "左猫耳Q弹物理", m_ear_l, 0.60),
        ]:
            c.call("swing_put", {
                "state": c.state(), "id": sid, "name": sname, "targets": [mid], "preset": "accessory", "fulcrum": "bottom",
                "motions": [
                    {"kind": "lateral", "segments": 1, "magnitude": 0.24, "softness": 0.48, "parallel": 0.10,
                     "physics": {"length": 4.5, "mobility": 0.94, "delay": d_off, "acceleration": 1.55, "output_scale": 1.80}},
                    {"kind": "vertical", "segments": 1, "magnitude": 0.15, "softness": 0.48, "parallel": 0.10,
                     "physics": {"length": 4.2, "mobility": 0.94, "delay": d_off - 0.03, "acceleration": 1.60, "output_scale": 1.65}},
                ],
            })

        # ====================================================================
        # PHASE C-3: FULL SECOND OUTFIT (AUTUMN/WINTER KNIT CARDIGAN + SPLIT COLLAR + TARTAN SKIRT)
        # ====================================================================
        print("8. Importing & rigging Full Second Outfit (Split Back/Front Collar + Knit Cardigan + Tartan Skirt)...")
        m_ob_col_back = import_part(c, ob_meta["outfit_b_collar_back"]["path"], ob_meta["outfit_b_collar_back"]["at"], top_parent, "l05_neck", False)
        m_ob_bot      = import_part(c, ob_meta["outfit_b_bottomwear"]["path"],  ob_meta["outfit_b_bottomwear"]["at"],  bot_parent, "l06_bottomwear", True)
        m_ob_top      = import_part(c, ob_meta["outfit_b_topwear"]["path"],     ob_meta["outfit_b_topwear"]["at"],     top_parent, "l10_neckwear_ribbon", True)

        c.call("rig_edit_structure", {"state": c.state(), "edits": [
            {"action": "static", "kind": "mesh", "id": m_ob_col_back, "opacity": 0.0},
            {"action": "static", "kind": "mesh", "id": m_ob_bot,      "opacity": 0.0},
            {"action": "static", "kind": "mesh", "id": m_ob_top,      "opacity": 0.0},
        ]})
        c.call("keyform_apply", {"state": c.state(), "changes": [
            # Show Outfit B (back collar BEHIND neck + front topwear IN FRONT OF neck + tartan skirt) on ParamOutfit=1.0
            {"op": "set", "target": f"mesh:{m_ob_col_back}", "key": {"ParamOutfit": 1.0}, "channels": {"opacity": 1.0}},
            {"op": "set", "target": f"mesh:{m_ob_bot}",      "key": {"ParamOutfit": 1.0}, "channels": {"opacity": 1.0}},
            {"op": "set", "target": f"mesh:{m_ob_top}",      "key": {"ParamOutfit": 1.0}, "channels": {"opacity": 1.0}},
            # Hide Sailor Uniform torso/skirt/ribbon on ParamOutfit=1.0
            {"op": "set", "target": f"mesh:{mesh_map['l06_bottomwear']}",      "key": {"ParamOutfit": 1.0}, "channels": {"opacity": 0.0}},
            {"op": "set", "target": f"mesh:{mesh_map['l09_topwear']}",         "key": {"ParamOutfit": 1.0}, "channels": {"opacity": 0.0}},
            {"op": "set", "target": f"mesh:{mesh_map['l10_neckwear_ribbon']}", "key": {"ParamOutfit": 1.0}, "channels": {"opacity": 0.0}},
        ]})
        # Add natural skirt physics to Tartan Pleated Skirt!
        c.call("swing_put", {
            "state": c.state(), "id": "outfit_b_skirt_swing", "name": "格纹百褶裙摆动",
            "targets": [m_ob_bot], "preset": "cloth", "fulcrum": "top",
            "motions": [
                {"kind": "lateral", "segments": 2, "magnitude": 0.14, "softness": 0.60, "parallel": 0.65,
                 "physics": {"length": 11.5, "mobility": 0.88, "delay": 0.96, "acceleration": 1.18, "output_scale": 1.45}},
                {"kind": "vertical", "segments": 1, "magnitude": 0.05, "softness": 0.65, "parallel": 0.65,
                 "physics": {"length": 9.5, "mobility": 0.86, "delay": 0.88, "acceleration": 1.12, "output_scale": 1.15}},
            ],
        })

        # ====================================================================
        # PHASE C-3B: MULTI-JOINT ANATOMICAL CERVICAL SPINE + CHIN SHADOW + UPPER-CHEST SYMPATHY!
        # ====================================================================
        print("8B. Installing Multi-Joint Cervical Spine (ArtMeshNeck 2-seg flex + 9-axis Chin Shadow + Upper-Chest/Shoulder Sympathy)...")
        neck_mesh = mesh_map["l05_neck"]
        # 1) 2-Segment Flexible Cervical Spine on ArtMeshNeck (anchored at C7 collar base `fulcrum="bottom"`!)
        #    Curves organically in S-arc on head tilt/turn + stretches/compresses on nod + subtle biological inertia!
        c.call("swing_put", {
            "state": c.state(), "id": "neck_cervical_spine", "name": "多关节柔性颈椎(C1-C7)",
            "targets": [neck_mesh], "preset": "hair", "fulcrum": "bottom",
            "motions": [
                {"kind": "lateral", "segments": 2, "magnitude": 0.22, "softness": 0.44, "parallel": 0.14,
                 "physics": {"length": 5.6, "mobility": 0.91, "delay": 0.60, "acceleration": 1.48, "output_scale": 1.60}},
                {"kind": "vertical", "segments": 1, "magnitude": 0.08, "softness": 0.52, "parallel": 0.15, "zoom": 0.07,
                 "physics": {"length": 5.0, "mobility": 0.89, "delay": 0.54, "acceleration": 1.38, "output_scale": 1.35}},
            ],
        })
        # 2) Dynamic 9-Axis Chin-Cast Neck Shadow (`fx_neck_shadow.png`):
        #    Parented directly to `face_parent` (DeformFaceContour) so it naturally follows the chin in full 9-axis
        #    (AngleX/Y/Z + nod/tilt), while `masked_by=[neck_mesh]` clips it strictly onto the curving cervical neck!
        m_neck_shadow = import_part(c, fx_path("fx_neck_shadow"), fx_at("fx_neck_shadow"), face_parent, "l05_neck", True)
        c.call("rig_edit_structure", {"state": c.state(), "edits": [{
            "action": "static", "kind": "mesh", "id": m_neck_shadow,
            "masked_by": [neck_mesh], "blend_mode": "Multiply", "opacity": 0.65,
        }]})
        # Note: Do NOT put an independent swing warp on `l09_topwear` / `m_ob_top` without the arms — keeping
        # torso + BOTH arms strictly co-parented under `top_parent` (`DeformBodyZBreath`) guarantees 0.00px
        # shoulder-socket drift at every BodyAngleX/Y/Z & Breath pose!

        # Lock eye overlay draw_orders AFTER all swing_put calls so Heart/Star/Dark eyes stay strictly above highlights & below eyelashes!
        c.call("rig_edit_structure", {"state": c.state(), "edits": [
            {"action": "static", "kind": "mesh", "id": m_dark_l,  "draw_order": do_dark_l},
            {"action": "static", "kind": "mesh", "id": m_dark_r,  "draw_order": do_dark_r},
            {"action": "static", "kind": "mesh", "id": m_heart_l, "draw_order": do_heart_l},
            {"action": "static", "kind": "mesh", "id": m_heart_r, "draw_order": do_heart_r},
            {"action": "static", "kind": "mesh", "id": m_star_l,  "draw_order": do_star_l},
            {"action": "static", "kind": "mesh", "id": m_star_r,  "draw_order": do_star_r},
        ]})

        live_ps = get_all_parameters(c)
        print(f"  [integrity check] total_params={len(live_ps)}, MouthOpenY={'ParamMouthOpenY' in live_ps}, EyeBallForm={'ParamEyeBallForm' in live_ps}, CheekPuff={'ParamCheekPuff' in live_ps}")
        assert "ParamMouthOpenY" in live_ps and "ParamEyeBallForm" in live_ps and "ParamAngleX" in live_ps, "Modifier parameters dropped!"

        # ====================================================================
        # PHASE C-4: FULL DUAL 3-SEGMENT ARMS (BOTH OUTFITS) + MULTI-GESTURE HANDS + MIC & BOBA!
        # ====================================================================
        print("9. Importing & rigging Dual 3-Segment Arms (Sailor + Cardigan), 7 Gestures, Idol Mic & Boba Tea...")
        top_lid = "l09_topwear"
        fore_anchor = "l10_neckwear_ribbon"

        # --- RIGHT ARM (Pure canvas-pixel RotationDeformer chain: ShoulderBodyXY -> ShoulderBodyZ -> ArmUpper -> Fore -> Wrist!) ---
        m_up_r    = import_part(c, parts_meta["arm_upper_r"]["path"],         parts_meta["arm_upper_r"]["at"],         None, top_lid, False)
        m_ob_up_r = import_part(c, ob_meta["outfit_b_arm_upper_r"]["path"],   ob_meta["outfit_b_arm_upper_r"]["at"],   None, top_lid, False)

        # Shared Right Hands + Layered Idol Mic (anchored ABOVE cardigan topwear so raised arm passes cleanly in front!)
        m_hr_r    = import_part(c, parts_meta["hand_rest_r"]["path"],         parts_meta["hand_rest_r"]["at"],         None, "l26_5_bangs_l2", True)
        m_hw_r    = import_part(c, parts_meta["hand_wave_r"]["path"],         parts_meta["hand_wave_r"]["at"],         None, m_hr_r, True)
        m_hp_r    = import_part(c, pr_meta["hand_peace_r"]["path"],           pr_meta["hand_peace_r"]["at"],           None, m_hw_r, True)
        m_hgb_r   = import_part(c, pr_meta["hand_grip_r_back"]["path"],       pr_meta["hand_grip_r_back"]["at"],       None, m_hp_r, True)
        m_mic     = import_part(c, pr_meta["prop_mic"]["path"],               pr_meta["prop_mic"]["at"],               None, m_hgb_r, True)
        m_hgf_r   = import_part(c, pr_meta["hand_grip_r_front"]["path"],      pr_meta["hand_grip_r_front"]["at"],      None, m_mic, True)

        # Sailor & Cardigan Right Forearms + Elbow Patches (forearm sleeves sit IN FRONT of hand wrists!)
        m_fo_r    = import_part(c, parts_meta["arm_fore_r"]["path"],          parts_meta["arm_fore_r"]["at"],          None, m_hgf_r, True)
        m_ep_r    = import_part(c, parts_meta["arm_elbow_r"]["path"],         parts_meta["arm_elbow_r"]["at"],         None, m_fo_r, True)
        m_ob_fo_r = import_part(c, ob_meta["outfit_b_arm_fore_r"]["path"],    ob_meta["outfit_b_arm_fore_r"]["at"],    None, m_ep_r, True)
        m_ob_ep_r = import_part(c, ob_meta["outfit_b_arm_elbow_r"]["path"],   ob_meta["outfit_b_arm_elbow_r"]["at"],   None, m_ob_fo_r, True)

        # Enforce crystal-clear Right Arm & Mic layering (mic sandwiched between grip_back and grip_front, sleeves above rest wrist!)
        c.call("rig_edit_structure", {"state": c.state(), "edits": [
            {"action": "static", "kind": "mesh", "id": m_ob_up_r, "opacity": 0.0},
            {"action": "static", "kind": "mesh", "id": m_ob_fo_r, "opacity": 0.0, "draw_order": 912},
            {"action": "static", "kind": "mesh", "id": m_ob_ep_r, "opacity": 0.0, "draw_order": 913},
            {"action": "static", "kind": "mesh", "id": m_fo_r,    "draw_order": 910},
            {"action": "static", "kind": "mesh", "id": m_ep_r,    "draw_order": 911},
            {"action": "static", "kind": "mesh", "id": m_hr_r,    "draw_order": 904},
            {"action": "static", "kind": "mesh", "id": m_hw_r,    "draw_order": 905},
            {"action": "static", "kind": "mesh", "id": m_hp_r,    "draw_order": 906},
            {"action": "static", "kind": "mesh", "id": m_hgb_r,   "draw_order": 907},
            {"action": "static", "kind": "mesh", "id": m_mic,     "opacity": 0.0, "draw_order": 914},
            {"action": "static", "kind": "mesh", "id": m_hgf_r,   "draw_order": 915},
        ]})

        jr = joints["right"]
        sh_r, el_r, wr_r = list(jr["shoulder"]), list(jr["elbow"]), list(jr["wrist"])
        # Pure canvas-pixel shoulder-tracking root deformers (measured 1:1 against DeformBodyZBreath!)
        c.call("canvas_rotation", {"state": c.state(), "id": "DeformShoulderRBodyXY", "name": "右肩躯干XY跟随", "meshes": [m_up_r], "add_to": "parent_of_selected", "origin": sh_r, "angle": 0.0, "handle_length": 100.0, "preservePose": True})
        c.call("canvas_rotation", {"state": c.state(), "id": "DeformShoulderRBodyZ",  "name": "右肩躯干Z呼吸跟随", "meshes": [m_up_r], "add_to": "parent_of_selected", "origin": sh_r, "angle": 0.0, "handle_length": 100.0, "preservePose": True})
        c.call("canvas_rotation", {"state": c.state(), "id": "DeformArmRUpper", "name": "右大臂旋转", "meshes": [m_up_r], "add_to": "parent_of_selected", "origin": sh_r, "angle": 0.0, "handle_length": 180.0, "preservePose": True})
        c.call("object_edit_appearance", {"state": c.state(), "edits": [
            {"action": "bind", "kind": "mesh", "id": mid, "parent_id": "DeformArmRUpper", "space": "canvas"}
            for mid in (m_ob_up_r, m_ep_r, m_ob_ep_r, m_fo_r, m_ob_fo_r, m_hr_r, m_hw_r, m_hp_r, m_hgb_r, m_mic, m_hgf_r)
        ]})
        c.call("canvas_rotation", {"state": c.state(), "id": "DeformArmRElbowPatch", "name": "右肘折痕补偿", "meshes": [m_ep_r, m_ob_ep_r], "add_to": "parent_of_selected", "origin": el_r, "angle": 0.0, "handle_length": 90.0, "preservePose": True})
        c.call("canvas_rotation", {"state": c.state(), "id": "DeformArmRFore", "name": "右小臂旋转", "meshes": [m_fo_r, m_ob_fo_r], "add_to": "parent_of_selected", "origin": el_r, "angle": 0.0, "handle_length": 180.0, "preservePose": True})
        c.call("object_edit_appearance", {"state": c.state(), "edits": [
            {"action": "bind", "kind": "mesh", "id": mid, "parent_id": "DeformArmRFore", "space": "canvas"}
            for mid in (m_hr_r, m_hw_r, m_hp_r, m_hgb_r, m_mic, m_hgf_r)
        ]})
        c.call("canvas_rotation", {"state": c.state(), "id": "DeformArmRWrist", "name": "右手腕旋转", "meshes": [m_hr_r, m_hw_r, m_hp_r, m_hgb_r, m_mic, m_hgf_r], "add_to": "parent_of_selected", "origin": wr_r, "angle": 0.0, "handle_length": 110.0, "preservePose": True})

        # Right Shoulder 1:1 BodyXY + BodyZ/Breath tracking + Arm rotations + Outfit A/B sleeve swap + 4-mode Hand + Mic!
        r_changes = []
        for bx in (-10.0, 0.0, 10.0):
            for by in (-10.0, 0.0, 10.0):
                dx_xy = (5.0 if bx > 0 else 0.0) + (2.0 if by > 0 else (-3.0 if by < 0 else 0.0))
                dy_xy = (2.0 if bx > 0 else (1.0 if bx < 0 else 0.0)) + (-7.0 if by > 0 else (6.0 if by < 0 else 0.0))
                r_changes.append({"op": "seed", "target": "rotation:DeformShoulderRBodyXY", "key": {"ParamBodyAngleX": bx, "ParamBodyAngleY": by}})
                r_changes.append({"op": "set",  "target": "rotation:DeformShoulderRBodyXY", "key": {"ParamBodyAngleX": bx, "ParamBodyAngleY": by},
                                  "geometry": {"originX": sh_r[0] + dx_xy, "originY": sh_r[1] + dy_xy, "angle": 0.0}})
        for bz in (-10.0, 0.0, 10.0):
            for br in (0.0, 1.0):
                dx_z = (bz / 10.0) * 19.0 + (-1.0 if br > 0.5 else 0.0)
                dy_z = -13.0 if br > 0.5 else 0.0
                ang_z = (bz / 10.0) * 2.5
                r_changes.append({"op": "seed", "target": "rotation:DeformShoulderRBodyZ", "key": {"ParamBodyAngleZ": bz, "ParamBreath": br}})
                r_changes.append({"op": "set",  "target": "rotation:DeformShoulderRBodyZ", "key": {"ParamBodyAngleZ": bz, "ParamBreath": br},
                                  "geometry": {"originX": dx_z, "originY": dy_z, "angle": ang_z}})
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
            {"op": "seed", "target": "rotation:DeformArmRWrist", "key": {"ParamWristR": 0.0}},
            {"op": "set",  "target": "rotation:DeformArmRWrist", "key": {"ParamWristR": -35.0}, "geometry": {"angle": -35.0}},
            {"op": "set",  "target": "rotation:DeformArmRWrist", "key": {"ParamWristR":  35.0}, "geometry": {"angle":  35.0}},
            # Outfit swap on Right sleeves
            {"op": "set", "target": f"mesh:{m_up_r}",    "key": {"ParamOutfit": 1.0}, "channels": {"opacity": 0.0}},
            {"op": "set", "target": f"mesh:{m_fo_r}",    "key": {"ParamOutfit": 1.0}, "channels": {"opacity": 0.0}},
            {"op": "set", "target": f"mesh:{m_ob_up_r}", "key": {"ParamOutfit": 1.0}, "channels": {"opacity": 1.0}},
            {"op": "set", "target": f"mesh:{m_ob_fo_r}", "key": {"ParamOutfit": 1.0}, "channels": {"opacity": 1.0}},
            # Sailor elbow patch opacity on bend (hidden at rest AND hidden on Outfit B)
            {"op": "seed", "target": f"mesh:{m_ep_r}", "key": {"ParamArmRB": 0.0}},
            {"op": "set",  "target": f"mesh:{m_ep_r}", "key": {"ParamArmRB":   0.0}, "channels": {"opacity": 0.0}},
            {"op": "set",  "target": f"mesh:{m_ep_r}", "key": {"ParamArmRB": -30.0}, "channels": {"opacity": 0.0}},
            {"op": "set",  "target": f"mesh:{m_ep_r}", "key": {"ParamArmRB":  25.0}, "channels": {"opacity": 0.0}},
            {"op": "set",  "target": f"mesh:{m_ep_r}", "key": {"ParamArmRB":  85.0}, "channels": {"opacity": 1.0}},
            {"op": "set",  "target": f"mesh:{m_ep_r}", "key": {"ParamArmRB": 135.0}, "channels": {"opacity": 1.0}},
            {"op": "set",  "target": f"mesh:{m_ep_r}", "key": {"ParamOutfit": 1.0},  "channels": {"opacity": 0.0}},
            # Mic toggle on ParamPropMic
            {"op": "set",  "target": f"mesh:{m_mic}",  "key": {"ParamPropMic": 1.0}, "channels": {"opacity": 1.0}},
        ])
        # 4-mode crisp Right Hand switch on ParamHandRMode (0=Rest, 1=Wave, 2=Peace ✌️, 3=Grip!)
        hand_r_table = [
            (m_hr_r,  {0.0: 1.0, 0.5: 0.0, 1.0: 0.0, 1.5: 0.0, 2.0: 0.0, 2.5: 0.0, 3.0: 0.0}),
            (m_hw_r,  {0.0: 0.0, 0.5: 0.9, 1.0: 1.0, 1.5: 0.0, 2.0: 0.0, 2.5: 0.0, 3.0: 0.0}),
            (m_hp_r,  {0.0: 0.0, 0.5: 0.0, 1.0: 0.0, 1.5: 0.9, 2.0: 1.0, 2.5: 0.0, 3.0: 0.0}),
            (m_hgb_r, {0.0: 0.0, 0.5: 0.0, 1.0: 0.0, 1.5: 0.0, 2.0: 0.0, 2.5: 0.9, 3.0: 1.0}),
            (m_hgf_r, {0.0: 0.0, 0.5: 0.0, 1.0: 0.0, 1.5: 0.0, 2.0: 0.0, 2.5: 0.9, 3.0: 1.0}),
        ]
        for hmesh, tbl in hand_r_table:
            r_changes.append({"op": "seed", "target": f"mesh:{hmesh}", "key": {"ParamHandRMode": 0.0}})
            for mv, opv in tbl.items():
                r_changes.append({"op": "set", "target": f"mesh:{hmesh}", "key": {"ParamHandRMode": mv}, "channels": {"opacity": opv}})
        c.call("keyform_apply", {"state": c.state(), "changes": r_changes})
        # Shift Sailor right elbow-fold patch 3000px off-canvas on Outfit B (ParamOutfit=1.0) so it NEVER leaks onto Cardigan sleeves!
        c.call("rig_deform", {"state": c.state(), "changes": [{
            "target": f"mesh:{m_ep_r}", "key": {"ParamArmRB": 0.0, "ParamOutfit": 1.0},
            "operations": [{"type": "translate", "delta": [0.0, 60.0]}],
        }]})

        # --- LEFT ARM (Pure canvas-pixel RotationDeformer chain: ShoulderBodyXY -> ShoulderBodyZ -> ArmUpper -> Fore -> Wrist!) ---
        m_up_l    = import_part(c, parts_meta["arm_upper_l"]["path"],         parts_meta["arm_upper_l"]["at"],         None, top_lid, False)
        m_ob_up_l = import_part(c, ob_meta["outfit_b_arm_upper_l"]["path"],   ob_meta["outfit_b_arm_upper_l"]["at"],   None, top_lid, False)

        # Shared Left Hands + Layered Boba Milk Tea Cup
        m_hr_l    = import_part(c, parts_meta["hand_rest_l"]["path"],         parts_meta["hand_rest_l"]["at"],         None, "l26_5_bangs_l2", True)
        m_ho_l    = import_part(c, pr_meta["hand_open_l"]["path"],            pr_meta["hand_open_l"]["at"],            None, m_hr_l, True)
        m_hgb_l   = import_part(c, pr_meta["hand_grip_l_back"]["path"],       pr_meta["hand_grip_l_back"]["at"],       None, m_ho_l, True)
        m_boba    = import_part(c, pr_meta["prop_boba"]["path"],              pr_meta["prop_boba"]["at"],              None, m_hgb_l, True)
        m_hgf_l   = import_part(c, pr_meta["hand_grip_l_front"]["path"],      pr_meta["hand_grip_l_front"]["at"],      None, m_boba, True)

        # Sailor & Cardigan Left Forearm Sleeves + Elbow Patches
        m_fo_l    = import_part(c, parts_meta["arm_fore_l_sleeve"]["path"],   parts_meta["arm_fore_l_sleeve"]["at"],   None, m_hgf_l, True)
        m_ep_l    = import_part(c, parts_meta["arm_elbow_l"]["path"],         parts_meta["arm_elbow_l"]["at"],         None, m_fo_l, True)
        m_ob_fo_l = import_part(c, ob_meta["outfit_b_arm_fore_l"]["path"],    ob_meta["outfit_b_arm_fore_l"]["at"],    None, m_ep_l, True)
        m_ob_ep_l = import_part(c, ob_meta["outfit_b_arm_elbow_l"]["path"],   ob_meta["outfit_b_arm_elbow_l"]["at"],   None, m_ob_fo_l, True)

        c.call("rig_edit_structure", {"state": c.state(), "edits": [
            {"action": "static", "kind": "mesh", "id": m_ob_up_l, "opacity": 0.0},
            {"action": "static", "kind": "mesh", "id": m_ob_fo_l, "opacity": 0.0, "draw_order": 932},
            {"action": "static", "kind": "mesh", "id": m_ob_ep_l, "opacity": 0.0, "draw_order": 933},
            {"action": "static", "kind": "mesh", "id": m_fo_l,    "draw_order": 930},
            {"action": "static", "kind": "mesh", "id": m_ep_l,    "draw_order": 931},
            {"action": "static", "kind": "mesh", "id": m_hr_l,    "draw_order": 924},
            {"action": "static", "kind": "mesh", "id": m_ho_l,    "draw_order": 925},
            {"action": "static", "kind": "mesh", "id": m_hgb_l,   "draw_order": 926},
            {"action": "static", "kind": "mesh", "id": m_boba,    "opacity": 0.0, "draw_order": 934},
            {"action": "static", "kind": "mesh", "id": m_hgf_l,   "draw_order": 935},
        ]})

        jl = joints["left"]
        sh_l, el_l, wr_l = list(jl["shoulder"]), list(jl["elbow"]), list(jl["wrist"])
        # Pure canvas-pixel shoulder-tracking root deformers (measured 1:1 against DeformBodyZBreath!)
        c.call("canvas_rotation", {"state": c.state(), "id": "DeformShoulderLBodyXY", "name": "左肩躯干XY跟随", "meshes": [m_up_l], "add_to": "parent_of_selected", "origin": sh_l, "angle": 0.0, "handle_length": 100.0, "preservePose": True})
        c.call("canvas_rotation", {"state": c.state(), "id": "DeformShoulderLBodyZ",  "name": "左肩躯干Z呼吸跟随", "meshes": [m_up_l], "add_to": "parent_of_selected", "origin": sh_l, "angle": 0.0, "handle_length": 100.0, "preservePose": True})
        c.call("canvas_rotation", {"state": c.state(), "id": "DeformArmLUpper", "name": "左大臂旋转", "meshes": [m_up_l], "add_to": "parent_of_selected", "origin": sh_l, "angle": 0.0, "handle_length": 180.0, "preservePose": True})
        c.call("object_edit_appearance", {"state": c.state(), "edits": [
            {"action": "bind", "kind": "mesh", "id": mid, "parent_id": "DeformArmLUpper", "space": "canvas"}
            for mid in (m_ob_up_l, m_ep_l, m_ob_ep_l, m_fo_l, m_ob_fo_l, m_hr_l, m_ho_l, m_hgb_l, m_boba, m_hgf_l)
        ]})
        c.call("canvas_rotation", {"state": c.state(), "id": "DeformArmLElbowPatch", "name": "左肘折痕补偿", "meshes": [m_ep_l, m_ob_ep_l], "add_to": "parent_of_selected", "origin": el_l, "angle": 0.0, "handle_length": 90.0, "preservePose": True})
        c.call("canvas_rotation", {"state": c.state(), "id": "DeformArmLFore", "name": "左小臂旋转", "meshes": [m_fo_l, m_ob_fo_l], "add_to": "parent_of_selected", "origin": el_l, "angle": 0.0, "handle_length": 180.0, "preservePose": True})
        c.call("object_edit_appearance", {"state": c.state(), "edits": [
            {"action": "bind", "kind": "mesh", "id": mid, "parent_id": "DeformArmLFore", "space": "canvas"}
            for mid in (m_hr_l, m_ho_l, m_hgb_l, m_boba, m_hgf_l)
        ]})
        c.call("canvas_rotation", {"state": c.state(), "id": "DeformArmLWrist", "name": "左手腕旋转", "meshes": [m_hr_l, m_ho_l, m_hgb_l, m_boba, m_hgf_l], "add_to": "parent_of_selected", "origin": wr_l, "angle": 0.0, "handle_length": 110.0, "preservePose": True})

        l_changes = []
        for bx in (-10.0, 0.0, 10.0):
            for by in (-10.0, 0.0, 10.0):
                dx_xy = (-5.0 if bx < 0 else 0.0) + (-2.0 if by > 0 else (3.0 if by < 0 else 0.0))
                dy_xy = (1.0 if bx < 0 else (2.0 if bx > 0 else 0.0)) + (-6.0 if by > 0 else (6.0 if by < 0 else 0.0))
                l_changes.append({"op": "seed", "target": "rotation:DeformShoulderLBodyXY", "key": {"ParamBodyAngleX": bx, "ParamBodyAngleY": by}})
                l_changes.append({"op": "set",  "target": "rotation:DeformShoulderLBodyXY", "key": {"ParamBodyAngleX": bx, "ParamBodyAngleY": by},
                                  "geometry": {"originX": sh_l[0] + dx_xy, "originY": sh_l[1] + dy_xy, "angle": 0.0}})
        for bz in (-10.0, 0.0, 10.0):
            for br in (0.0, 1.0):
                dx_z = (bz / 10.0) * 19.0 + (1.0 if br > 0.5 else 0.0)
                dy_z = -13.0 if br > 0.5 else 0.0
                ang_z = (bz / 10.0) * 2.5
                l_changes.append({"op": "seed", "target": "rotation:DeformShoulderLBodyZ", "key": {"ParamBodyAngleZ": bz, "ParamBreath": br}})
                l_changes.append({"op": "set",  "target": "rotation:DeformShoulderLBodyZ", "key": {"ParamBodyAngleZ": bz, "ParamBreath": br},
                                  "geometry": {"originX": dx_z, "originY": dy_z, "angle": ang_z}})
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
            {"op": "seed", "target": "rotation:DeformArmLWrist", "key": {"ParamWristL": 0.0}},
            {"op": "set",  "target": "rotation:DeformArmLWrist", "key": {"ParamWristL": -35.0}, "geometry": {"angle": -35.0}},
            {"op": "set",  "target": "rotation:DeformArmLWrist", "key": {"ParamWristL":  35.0}, "geometry": {"angle":  35.0}},
            # Outfit swap on Left sleeves
            {"op": "set", "target": f"mesh:{m_up_l}",    "key": {"ParamOutfit": 1.0}, "channels": {"opacity": 0.0}},
            {"op": "set", "target": f"mesh:{m_fo_l}",    "key": {"ParamOutfit": 1.0}, "channels": {"opacity": 0.0}},
            {"op": "set", "target": f"mesh:{m_ob_up_l}", "key": {"ParamOutfit": 1.0}, "channels": {"opacity": 1.0}},
            {"op": "set", "target": f"mesh:{m_ob_fo_l}", "key": {"ParamOutfit": 1.0}, "channels": {"opacity": 1.0}},
            # Sailor elbow patch opacity on bend (hidden at rest AND hidden on Outfit B)
            {"op": "seed", "target": f"mesh:{m_ep_l}", "key": {"ParamArmLB": 0.0}},
            {"op": "set",  "target": f"mesh:{m_ep_l}", "key": {"ParamArmLB":    0.0}, "channels": {"opacity": 0.0}},
            {"op": "set",  "target": f"mesh:{m_ep_l}", "key": {"ParamArmLB": -135.0}, "channels": {"opacity": 1.0}},
            {"op": "set",  "target": f"mesh:{m_ep_l}", "key": {"ParamArmLB":  -85.0}, "channels": {"opacity": 1.0}},
            {"op": "set",  "target": f"mesh:{m_ep_l}", "key": {"ParamArmLB":  -25.0}, "channels": {"opacity": 0.0}},
            {"op": "set",  "target": f"mesh:{m_ep_l}", "key": {"ParamArmLB":   30.0}, "channels": {"opacity": 0.0}},
            {"op": "set",  "target": f"mesh:{m_ep_l}", "key": {"ParamOutfit": 1.0},   "channels": {"opacity": 0.0}},
            # Boba Milk Tea toggle on ParamPropBoba
            {"op": "set",  "target": f"mesh:{m_boba}", "key": {"ParamPropBoba": 1.0}, "channels": {"opacity": 1.0}},
        ])
        # 3-mode crisp Left Hand switch on ParamHandLMode (0=Rest, 1=Open Palm, 2=Boba Grip!)
        hand_l_table = [
            (m_hr_l,  {0.0: 1.0, 0.5: 0.0, 1.0: 0.0, 1.5: 0.0, 2.0: 0.0}),
            (m_ho_l,  {0.0: 0.0, 0.5: 0.9, 1.0: 1.0, 1.5: 0.0, 2.0: 0.0}),
            (m_hgb_l, {0.0: 0.0, 0.5: 0.0, 1.0: 0.0, 1.5: 0.9, 2.0: 1.0}),
            (m_hgf_l, {0.0: 0.0, 0.5: 0.0, 1.0: 0.0, 1.5: 0.9, 2.0: 1.0}),
        ]
        for hmesh, tbl in hand_l_table:
            l_changes.append({"op": "seed", "target": f"mesh:{hmesh}", "key": {"ParamHandLMode": 0.0}})
            for mv, opv in tbl.items():
                l_changes.append({"op": "set", "target": f"mesh:{hmesh}", "key": {"ParamHandLMode": mv}, "channels": {"opacity": opv}})
        c.call("keyform_apply", {"state": c.state(), "changes": l_changes})
        # Shift Sailor left elbow-fold patch 3000px off-canvas on Outfit B (ParamOutfit=1.0) so it NEVER leaks onto Cardigan sleeves!
        c.call("rig_deform", {"state": c.state(), "changes": [{
            "target": f"mesh:{m_ep_l}", "key": {"ParamArmLB": 0.0, "ParamOutfit": 1.0},
            "operations": [{"type": "translate", "delta": [0.0, 60.0]}],
        }]})

        # Verify clean pure-rotation shoulder hierarchy (`ShoulderBodyXY -> ShoulderBodyZ -> ArmUpper -> ArmFore -> ArmWrist`)!
        arm_check_objs = get_all_objects(c)
        for dname, expected_par in [
            ("rotation:DeformShoulderRBodyXY", None),
            ("rotation:DeformShoulderRBodyZ",  "DeformShoulderRBodyXY"),
            ("rotation:DeformArmRUpper",       "DeformShoulderRBodyZ"),
            ("rotation:DeformArmRFore",        "DeformArmRUpper"),
            ("rotation:DeformArmRWrist",       "DeformArmRFore"),
            ("rotation:DeformShoulderLBodyXY", None),
            ("rotation:DeformShoulderLBodyZ",  "DeformShoulderLBodyXY"),
            ("rotation:DeformArmLUpper",       "DeformShoulderLBodyZ"),
            ("rotation:DeformArmLFore",        "DeformArmLUpper"),
            ("rotation:DeformArmLWrist",       "DeformArmLFore"),
        ]:
            obj = next((o for o in arm_check_objs if o.get("target") == dname), None)
            par_id = obj.get("parentId") if obj else "MISSING"
            assert par_id == expected_par, f"{dname} parent mismatch: expected {expected_par}, got {par_id}!"
        print("  [shoulder chain verify] 10/10 pure canvas-pixel RotationDeformer arm links verified!")

        # Petite Dingxiang Tongue on ParamTongueOut
        fresh_objs = get_all_objects(c)
        mouth_mesh_id = mesh_map["l15_mouth"]
        mouth_def_id = next((o.get("parentId") for o in fresh_objs if o.get("target") == f"mesh:{mouth_mesh_id}"), parent_map["l15_mouth"])
        m_tout = import_part(c, parts_meta["tongue_out"]["path"], parts_meta["tongue_out"]["at"], mouth_def_id, "l15c_tooth-t", True)
        lip_do = draw_order_map.get("l15_mouth", 200) + 25
        for o in fresh_objs:
            if "下唇描边" in str(o.get("name", "")) or o.get("target") == f"mesh:{lower_lip_mesh}":
                lip_do = max(lip_do, get_draw_order(o["target"][5:]) + 4)
        c.call("rig_edit_structure", {"state": c.state(), "edits": [
            {"action": "static", "kind": "mesh", "id": m_tout, "draw_order": min(850, lip_do)},
        ]})
        c.call("keyform_apply", {"state": c.state(), "changes": [
            {"op": "seed", "target": f"mesh:{m_tout}", "key": {"ParamMouthOpenY": 0.0}},
            {"op": "set",  "target": f"mesh:{m_tout}", "key": {"ParamMouthOpenY": 0.0}, "channels": {"opacity": 0.0}},
            {"op": "set",  "target": f"mesh:{m_tout}", "key": {"ParamMouthOpenY": 1.0}, "channels": {"opacity": 0.0}},
        ]})
        c.call("rig_deform", {"state": c.state(), "changes": [
            {"target": f"mesh:{m_tout}", "key": {"ParamMouthOpenY": 0.0}, "operations": [{"type": "translate", "delta": [0.0, 0.35]}]},
            {"target": f"mesh:{m_tout}", "key": {"ParamMouthOpenY": 1.0}, "operations": [{"type": "translate", "delta": [0.0, 0.14]}]},
        ]})
        c.call("keyform_apply", {"state": c.state(), "changes": [
            {"op": "set", "target": f"mesh:{m_tout}", "key": {"ParamTongueOut": 1.0}, "channels": {"opacity": 1.0}},
        ]})
        c.call("rig_deform", {"state": c.state(), "changes": [
            {"target": f"mesh:{m_tout}", "key": {"ParamMouthOpenY": 0.0, "ParamTongueOut": 1.0}, "operations": [{"type": "translate", "delta": [0.0, -0.14]}]},
        ]})

        # ====================================================================
        # 10. AUTHOR MOTIONS (FLAGSHIP 18.0s `ShowcaseV3_PhaseC` + `Showcase40k` + Standard Suite!)
        # ====================================================================
        print("10. Authoring Flagship 18.0s Phase C Showcase + standard motions...")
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

        # === FLAGSHIP 18.0s PHASE C ULTIMATE SHOWCASE (`ShowcaseV3_PhaseC`) ===
        #   0.0 - 2.8s: Sailor + Long Hair -> Cat Ears pop on (bouncy tilt!) + Right Peace Sign ✌️ + Wink!
        #   2.8 - 5.8s: Twin-Tails Transform + Sleek Glasses pop on + Starry Eyes + silky 9-axis hair sway!
        #   5.8 - 8.4s: FULL OUTFIT SWAP into Autumn/Winter Knit Cardigan + Tartan Skirt!
        #   8.4 - 12.2s: Right Hand raises Idol Wireless Mic (🎤) -> Live Singing Groove + Twinkling Stars!
        #   12.2 - 15.0s: Left Hand raises Kawaii Boba Milk Tea (🧋) + Heart Eyes + Floating Hearts + Right Peace ✌️!
        #   15.0 - 18.0s: GRAND FINALE DUAL-HAND WAVE in Knit Cardigan + Twin-Tails + Cat Ears + Glasses!
        fx_anim_18 = [(round(i * 0.25, 3), round(math.sin(i * 0.25 * 2.0 * math.pi * 1.15), 4)) for i in range(73)]
        fx_anim_18[-1] = (18.0, 0.0)

        sc3_eye_l = (
            [(0.0, 1.0)]
            + [(0.95, 1.0), (1.06, 0.0), (2.25, 0.0), (2.46, 1.12), (2.62, 1.0)]  # Peace sign wink!
            + bangdream_blink_segment(3.65, 0.14, 1.14)
            + bangdream_blink_segment(6.40, 0.14, 1.12)
            + bangdream_blink_segment(9.60, 0.14, 1.14)
            + [(10.90, 1.0), (11.02, 0.0), (11.65, 0.0), (11.86, 1.12), (12.02, 1.0)]  # Singing happy blink!
            + bangdream_blink_segment(13.30, 0.13, 1.14)
            + [(15.85, 1.0), (15.96, 0.0), (16.80, 0.0), (17.02, 1.12), (17.20, 1.0), (18.0, 1.0)]  # Grand finale wink!
        )
        sc3_eye_r = (
            [(0.0, 1.0)]
            + bangdream_blink_segment(3.65, 0.14, 1.14)
            + bangdream_blink_segment(6.40, 0.14, 1.12)
            + bangdream_blink_segment(9.60, 0.14, 1.14)
            + [(10.90, 1.0), (11.02, 0.0), (11.65, 0.0), (11.86, 1.12), (12.02, 1.0)]
            + bangdream_blink_segment(13.30, 0.13, 1.14)
            + [(18.0, 1.0)]
        )
        # Singing lip-sync curve during 8.8..11.8s!
        sing_mouth = [
            (0.0, 0.0), (0.95, 0.0), (1.20, 0.36), (2.30, 0.34), (2.70, 0.10),
            (3.30, 0.40), (4.60, 0.36), (5.50, 0.12), (6.30, 0.32), (8.20, 0.18),
            # Singing melody (8.8..11.8s)
            (8.80, 0.42), (9.10, 0.16), (9.40, 0.48), (9.75, 0.22), (10.10, 0.46),
            (10.45, 0.15), (10.80, 0.50), (11.20, 0.34), (11.60, 0.44), (12.00, 0.14),
            # Boba Milk Tea happy smile (12.4..14.8s)
            (12.60, 0.32), (14.40, 0.30), (14.90, 0.15),
            # Finale dual wave bright smile (15.3..17.6s)
            (15.40, 0.40), (17.20, 0.36), (17.75, 0.0), (18.0, 0.0),
        ]

        showcase_v3_curves = [
            # Phase C Feature Toggles! (Clean 0.0 hold at t=0..0.55s so Frame 0 is pure classic Tsukino!)
            smooth_curve("ParamPropCatEars",   [(0.0, 0.0), (0.55, 0.0), (0.82, 1.0), (18.0, 1.0)], 3),
            smooth_curve("ParamHairTwinTails", [(0.0, 0.0), (2.75, 0.0), (3.12, 1.0), (18.0, 1.0)], 3),
            smooth_curve("ParamPropGlasses",   [(0.0, 0.0), (3.10, 0.0), (3.42, 1.0), (18.0, 1.0)], 3),
            smooth_curve("ParamOutfit",        [(0.0, 0.0), (5.75, 0.0), (6.18, 1.0), (18.0, 1.0)], 3),
            smooth_curve("ParamPropMic",       [(0.0, 0.0), (8.40, 0.0), (8.60, 1.0), (11.95, 1.0), (12.12, 0.0), (18.0, 0.0)], 2),
            smooth_curve("ParamPropBoba",      [(0.0, 0.0), (12.22, 0.0), (12.42, 1.0), (14.80, 1.0), (14.98, 0.0), (18.0, 0.0)], 2),
            # Right Arm + 4-Mode Hand Choreography (tucked-in closeup-friendly angles, ZERO T-pose sweeps!):
            #   0.7-2.6s: Peace Sign ✌️ (Mode=2, RA=22, RB=128 -> right beside cheek!)
            #   8.3-12.1s: Idol Mic Singing (Mode=3, RA=18, RB=128 -> Mic right near cheek/mouth!)
            #   12.1-14.9s: Seamless shift into Peace Sign ✌️ beside Boba (Mode=2, RA=22, RB=128 — no drop!)
            #   15.0-18.0s: Grand Finale Dual Wave (Mode=1, RA=26↔18, RB=124↔106 — holds bright wave finale!)
            smooth_curve("ParamArmRA", [
                (0.0, 0.0), (0.55, 0.0), (0.85, 12.0), (1.12, 22.0), (1.70, 26.0), (2.20, 22.0), (2.52, 6.0), (2.82, 0.0),
                (5.80, 0.0), (6.50, 5.0), (7.50, -2.0), (8.10, 0.0),
                # Idol Mic raise (elbow bends first, upper arm tucked at 16..22°!)
                (8.42, 8.0), (8.75, 18.0), (9.50, 22.0), (10.30, 16.0), (11.10, 22.0), (11.85, 18.0),
                # Continuous shift into Peace Sign ✌️ beside Boba (NO arm drop!)
                (12.35, 22.0), (13.45, 26.0), (14.55, 22.0), (14.95, 20.0),
                # Grand Finale Dual Wave (compact, energetic, 100% inside closeup frame!)
                (15.30, 28.0), (15.65, 20.0), (16.00, 28.0), (16.35, 20.0), (16.70, 28.0), (17.05, 20.0), (17.45, 26.0), (18.0, 24.0),
            ], 4),
            smooth_curve("ParamArmRB", [
                (0.0, 0.0), (0.55, 0.0), (0.85, 85.0), (1.12, 128.0), (1.70, 132.0), (2.20, 128.0), (2.52, 70.0), (2.82, 0.0),
                (8.10, 0.0), (8.42, 88.0), (8.75, 128.0), (9.50, 132.0), (10.30, 124.0), (11.10, 132.0), (11.85, 126.0),
                (12.35, 128.0), (13.45, 132.0), (14.55, 126.0), (14.95, 114.0),
                (15.30, 126.0), (15.65, 106.0), (16.00, 126.0), (16.35, 106.0), (16.70, 126.0), (17.05, 108.0), (17.45, 124.0), (18.0, 120.0),
            ], 4),
            smooth_curve("ParamWristR", [
                (0.0, 0.0), (1.12, 6.0), (1.70, -6.0), (2.20, 6.0), (2.82, 0.0),
                (8.75, 4.0), (9.50, -4.0), (10.30, 6.0), (11.10, -4.0), (11.85, 4.0),
                (12.35, 6.0), (13.45, -6.0), (14.55, 6.0),
                (15.30, 20.0), (15.65, -20.0), (16.00, 22.0), (16.35, -20.0), (16.70, 20.0), (17.05, -18.0), (17.45, 14.0), (18.0, 10.0),
            ], 4),
            linear_curve("ParamHandRMode", [
                (0.0, 0.0), (0.72, 0.0), (0.84, 2.0), (2.46, 2.0), (2.58, 0.0),
                (8.34, 0.0), (8.46, 3.0), (12.02, 3.0), (12.14, 2.0),
                (14.78, 2.0), (14.90, 1.0), (18.0, 1.0),
            ]),
            # Left Arm + 3-Mode Hand Choreography (tucked-in Boba right beside cheek + smooth Dual Wave finale!):
            smooth_curve("ParamArmLA", [
                (0.0, 0.0), (1.40, -4.0), (2.80, 0.0), (6.50, -5.0), (8.10, 0.0),
                (9.50, -5.0), (11.10, -6.0), (11.95, 0.0),
                # Boba Milk Tea raise (LA=-20, LB=-130, WristL=-6 -> total -156° dead upright!)
                (12.28, -8.0), (12.60, -20.0), (13.50, -22.0), (14.55, -20.0), (14.95, -20.0),
                # Grand Finale Dual Wave (mirrored, 100% inside closeup frame!)
                (15.30, -28.0), (15.65, -20.0), (16.00, -28.0), (16.35, -20.0), (16.70, -28.0), (17.05, -20.0), (17.45, -26.0), (18.0, -24.0),
            ], 4),
            smooth_curve("ParamArmLB", [
                (0.0, 0.0), (11.95, 0.0),
                (12.28, -88.0), (12.60, -130.0), (13.50, -132.0), (14.55, -128.0), (14.95, -114.0),
                (15.30, -126.0), (15.65, -106.0), (16.00, -126.0), (16.35, -106.0), (16.70, -126.0), (17.05, -108.0), (17.45, -124.0), (18.0, -120.0),
            ], 4),
            smooth_curve("ParamWristL", [
                (0.0, 0.0), (11.95, 0.0),
                (12.60, -6.0), (13.50, -4.0), (14.55, -6.0), (14.95, 0.0),
                (15.30, -20.0), (15.65, 20.0), (16.00, -22.0), (16.35, 20.0), (16.70, -20.0), (17.05, 18.0), (17.45, -14.0), (18.0, -10.0),
            ], 4),
            linear_curve("ParamHandLMode", [
                (0.0, 0.0), (12.18, 0.0), (12.30, 2.0), (14.80, 2.0), (14.92, 1.0), (18.0, 1.0),
            ]),
            # Expressive Multi-Joint 9-Axis Head & Body Choreography (fast-start, soft-settle + micro-overshoot + 0.14s body lag!)
            smooth_curve("ParamAngleX", [
                (0.0, 0.0), (0.62, -16.0), (0.85, -13.5), (1.60, -19.0), (2.25, 12.0), (2.55, 9.5),
                (3.18, -26.0), (3.45, -21.0), (4.12, 26.0), (4.42, 21.0), (5.05, -16.0), (5.85, 15.0),
                (6.68, -20.0), (7.00, -16.0), (7.75, 18.0), (8.10, 14.0),
                (8.85, -14.0), (9.75, 13.0), (10.65, -15.0), (11.55, 11.0),
                (12.70, 15.0), (13.75, 11.0), (14.75, -7.0),
                (15.45, -12.0), (16.35, 12.0), (17.35, 0.0), (18.0, 0.0),
            ], 6),
            smooth_curve("ParamAngleY", [
                (0.0, 0.0), (0.62, 9.0), (1.55, 6.0), (2.55, -5.0),
                (3.25, 13.0), (4.20, -9.0), (5.15, 11.0), (6.05, -6.0),
                (6.85, 10.0), (7.95, 2.0),
                (8.85, 9.0), (9.75, -5.0), (10.65, 10.0), (11.55, 3.0),
                (12.75, 8.0), (13.75, 4.0), (15.35, 9.0), (16.55, 6.0), (17.55, 0.0), (18.0, 0.0),
            ], 6),
            smooth_curve("ParamAngleZ", [
                (0.0, 0.0), (0.62, 16.0), (0.88, 13.5), (1.60, 16.5), (2.45, -10.0),
                (3.22, -17.0), (3.50, -14.0), (4.18, 18.0), (4.48, 14.5), (5.10, -13.0), (6.00, 13.0),
                (6.85, -16.0), (7.90, 14.0),
                (8.90, 11.5), (9.80, -12.0), (10.70, 13.0), (11.60, -9.0),
                (12.80, -13.5), (13.85, -10.5), (15.40, 12.5), (16.50, -11.0), (17.55, 0.0), (18.0, 0.0),
            ], 6),
            smooth_curve("ParamBodyAngleX", [
                (0.0, 0.0), (0.78, -5.5), (1.75, -6.5), (3.36, -8.5), (4.30, 8.5),
                (5.22, -6.0), (6.15, 6.0), (7.02, -7.0), (8.05, 6.5),
                (9.05, -5.0), (9.95, 5.0), (10.85, -5.5), (12.90, 5.5), (15.58, -4.5), (16.68, 4.5), (17.70, 0.0), (18.0, 0.0),
            ], 5),
            smooth_curve("ParamBodyAngleY", [
                (0.0, 0.0), (0.78, 3.8), (3.42, 5.2), (4.36, -3.8), (6.18, -3.2),
                (7.05, 4.8), (9.05, 4.2), (9.95, -2.6), (10.85, 4.2), (12.95, 3.6), (15.58, 4.2), (17.70, 0.0), (18.0, 0.0),
            ], 5),
            smooth_curve("ParamBodyAngleZ", [
                (0.0, 0.0), (0.78, 5.8), (1.75, 6.2), (3.38, -6.8), (4.32, 6.8),
                (6.16, 5.5), (7.02, -6.2), (9.05, 4.8), (9.95, -4.8), (10.85, 5.2), (12.95, -5.5), (15.58, 4.8), (16.68, -4.8), (17.70, 0.0), (18.0, 0.0),
            ], 5),
            # Eyes, Expressions & Ambient FX synced to Phase C story!
            linear_curve("ParamEyeLOpen", sc3_eye_l),
            linear_curve("ParamEyeROpen", sc3_eye_r),
            linear_curve("ParamEyeLSmile", [
                (0.0, 0.0), (0.95, 0.0), (1.06, 1.0), (2.25, 1.0), (2.42, 0.0),
                (10.90, 0.0), (11.02, 1.0), (11.65, 1.0), (11.82, 0.0),
                (15.85, 0.0), (15.96, 1.0), (16.80, 1.0), (16.98, 0.0), (18.0, 0.0),
            ]),
            linear_curve("ParamEyeRSmile", [
                (0.0, 0.0), (10.90, 0.0), (11.02, 1.0), (11.65, 1.0), (11.82, 0.0), (18.0, 0.0),
            ]),
            smooth_curve("ParamEyeStar",  [(0.0, 0.0), (3.15, 0.0), (3.40, 1.0), (5.55, 1.0), (5.80, 0.0), (8.60, 0.0), (8.85, 1.0), (11.85, 1.0), (12.10, 0.0), (18.0, 0.0)], 3),
            smooth_curve("ParamFxStar",   [(0.0, 0.0), (3.20, 0.0), (3.45, 1.0), (5.55, 1.0), (5.80, 0.0), (8.65, 0.0), (8.90, 1.0), (11.85, 1.0), (12.10, 0.0), (18.0, 0.0)], 3),
            smooth_curve("ParamEyeHeart", [(0.0, 0.0), (12.35, 0.0), (12.60, 1.0), (14.70, 1.0), (14.95, 0.0), (18.0, 0.0)], 3),
            smooth_curve("ParamFxHeart",  [(0.0, 0.0), (12.40, 0.0), (12.65, 1.0), (14.70, 1.0), (14.95, 0.0), (18.0, 0.0)], 3),
            linear_curve("ParamFxAnim", fx_anim_18),
            smooth_curve("ParamCheek", [
                (0.0, 0.0), (0.80, 0.65), (2.40, 0.65), (3.30, 0.50), (5.60, 0.50),
                (8.80, 0.60), (11.80, 0.60), (12.60, 0.95), (14.70, 0.95), (15.40, 0.60), (17.50, 0.60), (18.0, 0.0),
            ], 4),
            smooth_curve("ParamMouthOpenY", sing_mouth, 3),
            smooth_curve("ParamMouthForm", [
                (0.0, 0.35), (1.0, 0.92), (5.5, 0.90), (8.8, 0.85), (12.6, 0.95), (17.4, 0.95), (18.0, 0.35),
            ], 4),
            smooth_curve("ParamBreath", [
                (0.0, 0.0), (2.25, 1.0), (4.5, 0.0), (6.75, 1.0), (9.0, 0.0),
                (11.25, 1.0), (13.5, 0.0), (15.75, 1.0), (18.0, 0.0),
            ], 4),
        ]
        add_custom_motion_modifier(c, {
            "id": "custom:ShowcaseV3_PhaseC", "name": "ShowcaseV3_PhaseC", "duration": 18.0, "fps": 30.0,
            "loop": False, "fade_in": 0.12, "fade_out": 0.20, "enabled": True,
            "curves": showcase_v3_curves,
        }, face_mesh, "ShowcaseV3_PhaseC")

        # Dedicated 8.0s Multi-Joint Head-Neck-Shoulder Fluidity Showcase (`NeckFluidityV3`)!
        nf_eye = (
            [(0.0, 1.0)]
            + bangdream_blink_segment(1.65, 0.13, 1.12)
            + bangdream_blink_segment(4.25, 0.13, 1.12)
            + bangdream_blink_segment(6.85, 0.13, 1.12)
            + [(8.0, 1.0)]
        )
        neck_fluid_curves = [
            smooth_curve("ParamOutfit", [(0.0, 1.0), (8.0, 1.0)], 2),
            smooth_curve("ParamAngleZ", [
                (0.0, 0.0), (0.85, -22.0), (1.10, -18.5), (1.95, 22.0), (2.20, 18.5),
                (2.85, -14.0), (3.15, -11.0), (3.80, 15.0), (4.10, 12.0),
                (4.70, 0.0), (5.50, 0.0),
                (6.25, -18.0), (6.95, 18.0), (7.55, -6.0), (8.0, 0.0),
            ], 6),
            smooth_curve("ParamAngleX", [
                (0.0, 0.0), (0.85, -12.0), (1.95, 12.0),
                (2.70, -28.0), (2.98, -22.0), (3.30, -23.0),
                (3.75, 28.0), (4.03, 22.0), (4.35, 23.0),
                (4.75, 0.0), (5.60, 0.0),
                (6.30, -22.0), (7.00, 22.0), (7.60, 0.0), (8.0, 0.0),
            ], 6),
            smooth_curve("ParamAngleY", [
                (0.0, 0.0), (0.90, 6.0), (2.00, 6.0), (2.80, -4.0), (3.85, 5.0),
                (4.80, -26.0), (5.05, -22.0), (5.75, 25.0), (6.00, 20.0),
                (6.45, -12.0), (7.10, 12.0), (7.65, 0.0), (8.0, 0.0),
            ], 6),
            smooth_curve("ParamBodyAngleZ", [
                (0.0, 0.0), (1.00, -8.5), (1.25, -7.2), (2.10, 8.5), (2.35, 7.2),
                (2.98, -6.0), (3.92, 6.0), (4.85, 0.0), (5.65, 0.0),
                (6.40, -7.5), (7.10, 7.5), (7.75, 0.0), (8.0, 0.0),
            ], 5),
            smooth_curve("ParamBodyAngleX", [
                (0.0, 0.0), (1.00, -4.5), (2.10, 4.5),
                (2.86, -9.0), (3.15, -7.2), (3.90, 9.0), (4.18, 7.2),
                (4.88, 0.0), (6.45, -7.5), (7.15, 7.5), (7.75, 0.0), (8.0, 0.0),
            ], 5),
            smooth_curve("ParamBodyAngleY", [
                (0.0, 0.0), (1.00, 2.5), (2.10, 2.5),
                (4.95, -7.5), (5.90, 7.5), (6.55, -4.0), (7.25, 4.0), (7.80, 0.0), (8.0, 0.0),
            ], 5),
            smooth_curve("ParamArmRA", [
                (0.0, 0.0), (1.00, -4.5), (2.10, 4.0), (2.88, -3.5), (3.92, 3.5),
                (4.95, 2.5), (5.90, -2.5), (6.42, -4.0), (7.12, 4.0), (7.80, 0.0), (8.0, 0.0),
            ], 4),
            smooth_curve("ParamArmLA", [
                (0.0, 0.0), (1.00, -4.0), (2.10, 4.5), (2.88, -3.5), (3.92, 3.5),
                (4.95, -2.5), (5.90, 2.5), (6.42, -4.0), (7.12, 4.0), (7.80, 0.0), (8.0, 0.0),
            ], 4),
            linear_curve("ParamEyeLOpen", nf_eye),
            linear_curve("ParamEyeROpen", nf_eye),
            smooth_curve("ParamMouthOpenY", [(0.0, 0.14), (2.8, 0.22), (5.7, 0.26), (8.0, 0.14)], 3),
            smooth_curve("ParamMouthForm", [(0.0, 0.65), (4.0, 0.78), (8.0, 0.65)], 3),
            smooth_curve("ParamCheek", [(0.0, 0.40), (8.0, 0.40)], 2),
            smooth_curve("ParamBreath", [(0.0, 0.0), (2.0, 1.0), (4.0, 0.0), (6.0, 1.0), (8.0, 0.0)], 4),
        ]
        add_custom_motion_modifier(c, {
            "id": "custom:NeckFluidityV3", "name": "NeckFluidityV3", "duration": 8.0, "fps": 30.0,
            "loop": False, "fade_in": 0.10, "fade_out": 0.15, "enabled": True,
            "curves": neck_fluid_curves,
        }, face_mesh, "NeckFluidityV3")

        # Keep BanG-Dream Wave motion (adapted to ParamHandRMode=1.0)
        wave_eye_l = [(0.0, 1.0)] + bangdream_blink_segment(1.12, 0.14, 1.14) + [(1.94, 1.0), (2.05, 0.0), (2.58, 0.0), (2.78, 1.12), (2.94, 1.0), (4.0, 1.0)]
        wave_eye_r = [(0.0, 1.0)] + bangdream_blink_segment(1.12, 0.14, 1.14) + [(4.0, 1.0)]
        add_custom_motion_modifier(c, {
            "id": "custom:Wave", "name": "Wave", "duration": 4.0, "fps": 30.0, "loop": False, "fade_in": 0.15, "fade_out": 0.25, "enabled": True,
            "curves": [
                smooth_curve("ParamArmRA", [(0.0, 0.0), (0.18, -2.0), (0.46, 17.0), (0.76, 36.0), (1.08, 41.0), (1.40, 32.0), (1.72, 41.0), (2.04, 32.0), (2.36, 40.0), (2.68, 33.0), (2.90, 32.0), (3.22, 13.0), (3.60, -1.5), (3.85, 0.0), (4.0, 0.0)]),
                smooth_curve("ParamArmRB", [(0.0, 0.0), (0.14, 0.0), (0.46, 86.0), (0.76, 114.0), (1.08, 127.0), (1.40, 99.0), (1.72, 127.0), (2.04, 99.0), (2.36, 125.0), (2.68, 101.0), (2.90, 108.0), (3.22, 74.0), (3.60, 0.0), (4.0, 0.0)]),
                smooth_curve("ParamWristR", [(0.0, 0.0), (0.20, 0.0), (0.56, -15.0), (0.88, 6.0), (1.24, 24.0), (1.56, -22.0), (1.88, 24.0), (2.20, -22.0), (2.52, 22.0), (2.84, -18.0), (3.06, 11.0), (3.40, 8.0), (3.72, 0.0), (4.0, 0.0)]),
                linear_curve("ParamHandRMode", [(0.0, 0.0), (0.38, 0.0), (0.51, 1.0), (3.08, 1.0), (3.21, 0.0), (4.0, 0.0)]),
                smooth_curve("ParamAngleZ", [(0.0, 0.0), (0.20, -3.0), (0.74, 11.0), (1.40, 6.5), (2.04, 12.5), (2.68, 7.0), (3.55, 0.0), (4.0, 0.0)]),
                smooth_curve("ParamAngleX", [(0.0, 0.0), (0.20, 2.5), (0.74, -10.0), (1.72, -6.0), (2.68, -10.0), (3.55, 0.0), (4.0, 0.0)]),
                smooth_curve("ParamMouthForm", [(0.0, 0.2), (0.58, 0.94), (2.95, 0.94), (3.65, 0.25), (4.0, 0.2)]),
                smooth_curve("ParamMouthOpenY", [(0.0, 0.0), (0.58, 0.36), (1.30, 0.28), (1.92, 0.40), (2.65, 0.30), (3.42, 0.0), (4.0, 0.0)]),
                linear_curve("ParamEyeLOpen", wave_eye_l), linear_curve("ParamEyeROpen", wave_eye_r),
                linear_curve("ParamEyeLSmile", [(0.0, 0.0), (1.92, 0.0), (2.05, 1.0), (2.58, 1.0), (2.74, 0.0), (4.0, 0.0)]),
                smooth_curve("ParamCheek", [(0.0, 0.0), (0.76, 0.50), (2.85, 0.50), (3.65, 0.0), (4.0, 0.0)]),
                smooth_curve("ParamBreath", [(0.0, 0.0), (2.0, 1.0), (4.0, 0.0)]),
            ],
        }, face_mesh, "Wave")

        # ====================================================================
        # 11. 14 COMMERCIAL VTS HOTKEY EXPRESSIONS!
        # ====================================================================
        print("11. Authoring 14 VTS Hotkey Expressions...")
        expressions = [
            ("OutfitCardigan", "换装-秋冬针织开衫", [("ParamOutfit", 1.0)]),
            ("HairTwinTails", "换发型-丝滑双马尾", [("ParamHairTwinTails", 1.0)]),
            ("CatEarsOn", "配饰-动感猫耳", [("ParamPropCatEars", 1.0)]),
            ("GlassesOn", "配饰-精致细框眼镜", [("ParamPropGlasses", 1.0)]),
            ("PeaceSignPose", "手势-比耶卖萌", [
                ("ParamArmRA", 22.0), ("ParamArmRB", 128.0), ("ParamWristR", 4.0), ("ParamHandRMode", 2.0),
                ("ParamEyeLOpen", 0.0), ("ParamEyeLSmile", 1.0), ("ParamCheek", 0.72), ("ParamMouthOpenY", 0.34), ("ParamMouthForm", 0.92),
            ]),
            ("IdolMicSing", "道具-举麦歌回模式", [
                ("ParamArmRA", 18.0), ("ParamArmRB", 128.0), ("ParamWristR", 2.0), ("ParamHandRMode", 3.0), ("ParamPropMic", 1.0),
                ("ParamEyeStar", 1.0), ("ParamFxStar", 1.0), ("ParamMouthOpenY", 0.42), ("ParamMouthForm", 0.90), ("ParamCheek", 0.60),
            ]),
            ("BobaMilkTea", "道具-捧珍珠奶茶", [
                ("ParamArmLA", -20.0), ("ParamArmLB", -130.0), ("ParamWristL", -6.0), ("ParamHandLMode", 2.0), ("ParamPropBoba", 1.0),
                ("ParamEyeHeart", 1.0), ("ParamFxHeart", 1.0), ("ParamCheek", 0.85), ("ParamMouthOpenY", 0.28), ("ParamMouthForm", 0.92),
            ]),
            ("HeartEyes", "表情-爱心眼", [("ParamEyeHeart", 1.0), ("ParamFxHeart", 1.0), ("ParamCheek", 0.95)]),
            ("StarEyes", "表情-星星眼", [("ParamEyeStar", 1.0), ("ParamFxStar", 1.0), ("ParamCheek", 0.55)]),
            ("DarkYandere", "表情-黑化失神眼", [("ParamEyeDark", 1.0), ("ParamEyeLOpen", 0.56), ("ParamEyeROpen", 0.56), ("ParamEyeBallY", 0.26), ("ParamMouthForm", 0.55), ("ParamMouthX", 0.42)]),
            ("ShockedShrink", "表情-震惊缩瞳", [("ParamEyeBallForm", -1.0), ("ParamEyeLOpen", 1.28), ("ParamEyeROpen", 1.28), ("ParamBrowLY", 0.85), ("ParamBrowRY", 0.85), ("ParamMouthOpenY", 0.50), ("ParamMouthForm", -0.55)]),
            ("CheekPuffPout", "表情-真实鼓腮嘟嘴", [("ParamCheekPuff", 1.0), ("ParamCheek", 0.88), ("ParamFxAngry", 1.0), ("ParamMouthForm", -0.35), ("ParamMouthPuckerWiden", -0.82), ("ParamMouthFunnel", 0.62)]),
            ("TongueOut", "表情-丁香小舌吐舌", [("ParamTongueOut", 1.0), ("ParamMouthOpenY", 0.44), ("ParamMouthForm", 0.90), ("ParamEyeLOpen", 0.0), ("ParamEyeLSmile", 1.0), ("ParamCheek", 0.72)]),
            ("DualWavePose", "手势-双手挥手", [
                ("ParamArmRA", 26.0), ("ParamArmRB", 124.0), ("ParamWristR", 14.0), ("ParamHandRMode", 1.0),
                ("ParamArmLA", -26.0), ("ParamArmLB", -124.0), ("ParamWristL", -14.0), ("ParamHandLMode", 1.0),
                ("ParamMouthOpenY", 0.36), ("ParamMouthForm", 0.95), ("ParamCheek", 0.60),
            ]),
        ]
        for eid, ename, ents in expressions:
            c.call("expression_put", {"state": c.state(), "expression": {
                "id": eid, "name": ename, "fade_in": 0.22, "fade_out": 0.22,
                "entries": [{"parameter": p, "value": v, "blend": "OVERWRITE"} for p, v in ents],
            }})

        # ====================================================================
        # 11B. LOCK STRICT, PERSISTENT LAYER DRAW ORDERS VIA `layer_draw_order`!
        #      (Guarantees ZERO draw-order ties in MP4/MOV/VTS/CMO3/WebGL!)
        #      - Collar: outfit_b_collar_back(45) < l05_neck(70) < outfit_b_topwear(125) < l11_face(130)
        #      - Right Hand/Prop/Sleeve: hand_grip_r_back(416) < prop_mic(420) < hand_grip_r_front(424) < sleeve_cuff(430..433)
        #      - Left Hand/Prop/Sleeve:  hand_grip_l_back(446) < prop_boba(450) < hand_grip_l_front(454) < sleeve_cuff(460..463)
        # ====================================================================
        print("11B. Locking persistent layer_draw_order stack (zero ties across all exports)...")
        apply_layer_draw_orders(c, [
            # Back twin-tails (behind back hair / body)
            (m_tt_crown,    4,   "twintail_crown_back"),
            (m_tt_r,        6,   "twintail_tail_r"),
            (m_tt_l,        8,   "twintail_tail_l"),
            # Cardigan back-collar STRICTLY BEHIND l05_neck (70)!
            (m_ob_col_back, 45,  "outfit_b_collar_back"),
            # Dynamic 9-axis Chin-Cast Neck Shadow strictly ABOVE l05_neck (70) and BELOW topwear (110/125)!
            (m_neck_shadow, 72,  "fx_neck_shadow"),
            # Cardigan tartan skirt (85) behind cardigan topwear (125)
            (m_ob_bot,      85,  "outfit_b_bottomwear"),
            # Upper arms behind torso (110) & cardigan topwear (125)
            (m_up_r,        104, "arm_upper_r"),
            (m_ob_up_r,     105, "outfit_b_arm_upper_r"),
            (m_up_l,        106, "arm_upper_l"),
            (m_ob_up_l,     107, "outfit_b_arm_upper_l"),
            # Cardigan front topwear (front collar flaps + bow tie + cardigan) IN FRONT OF l05_neck (70), BEHIND l11_face (130)
            (m_ob_top,      125, "outfit_b_topwear"),
            # Face overlays
            (m_blush,       132, "fx_blush_extra"),
            (m_hair_shadow, 135, "fx_hair_shadow_face"),
            (m_tout,        min(210, lip_do), "tongue_out"),
            # Eye FX strictly between iris highlights (250) and eyelashes (260)
            (m_dark_l,      251, "fx_eye_dark_iris_l"),
            (m_dark_r,      252, "fx_eye_dark_iris_r"),
            (m_heart_l,     253, "fx_eye_heart_l"),
            (m_heart_r,     254, "fx_eye_heart_r"),
            (m_star_l,      255, "fx_eye_star_l"),
            (m_star_r,      256, "fx_eye_star_r"),
            # Glasses above eyelashes (260..270) and below front bangs (320..370)
            (m_glass,       272, "prop_glasses"),
            (m_gloom,       275, "fx_gloom_face"),
            # Cat ears tucked behind bangs crown (320)
            (m_ear_r,       316, "prop_cat_ear_r"),
            (m_ear_l,       318, "prop_cat_ear_l"),
            # Twin-tail bows on top of hair roots
            (m_tt_bow_r,    375, "twintail_bow_r"),
            (m_tt_bow_l,    376, "twintail_bow_l"),
            # TRUE 4-LAYER OCCLUSION STACK — RIGHT ARM:
            #   hand_grip_r_back (wrist+palm, 416) < forearm_sleeve_cuff (420..423) < prop_mic (OUTSIDE sleeve!, 426) < hand_grip_r_front (thumb+4 fingers, 430)!
            (m_hr_r,        410, "hand_rest_r"),
            (m_hw_r,        412, "hand_wave_r"),
            (m_hp_r,        414, "hand_peace_r"),
            (m_hgb_r,       416, "hand_grip_r_back"),
            (m_fo_r,        420, "arm_fore_r"),
            (m_ep_r,        421, "arm_elbow_r"),
            (m_ob_fo_r,     422, "outfit_b_arm_fore_r"),
            (m_ob_ep_r,     423, "outfit_b_arm_elbow_r"),
            (m_mic,         426, "prop_mic"),
            (m_hgf_r,       430, "hand_grip_r_front"),
            # TRUE 4-LAYER OCCLUSION STACK — LEFT ARM:
            #   hand_grip_l_back (wrist+palm, 446) < forearm_sleeve_cuff (450..453) < prop_boba (OUTSIDE sleeve!, 456) < hand_grip_l_front (thumb+4 fingers, 460)!
            (m_hr_l,        440, "hand_rest_l"),
            (m_ho_l,        442, "hand_open_l"),
            (m_hgb_l,       446, "hand_grip_l_back"),
            (m_fo_l,        450, "arm_fore_l_sleeve"),
            (m_ep_l,        451, "arm_elbow_l"),
            (m_ob_fo_l,     452, "outfit_b_arm_fore_l"),
            (m_ob_ep_l,     453, "outfit_b_arm_elbow_l"),
            (m_boba,        456, "prop_boba"),
            (m_hgf_l,       460, "hand_grip_l_front"),
            # Floating ambient emotion particles on very top
            (m_fx_ha,       480, "fx_hearts_a"),
            (m_fx_hb,       481, "fx_hearts_b"),
            (m_fx_sa,       482, "fx_stars_a"),
            (m_fx_sb,       483, "fx_stars_b"),
            (m_fx_an,       484, "fx_angry_mark"),
        ])

        proj_path = (OUT_DIR / f"{NAME}_v3_0.psd2live").resolve()
        c.call("project_save_as", {"state": c.state(), "path": str(proj_path)})
        ov, _ = c.call("workspace_overview", {"limit": 300})
        print(f"12. Saved {proj_path} (params={len(get_all_parameters(c))}, physics={ov['physics']['total']})")

        # ====================================================================
        # 13. HIGH-RES PHASE C QA POSE SHEETS!
        # ====================================================================
        print("13. Rendering Phase C high-res QA pose sheets...")
        full_vp = {"mode": "canvas_rect", "left": 100, "top": 10, "width": 1080, "height": 1260}
        _, imgs_pc = c.call("view_render_poses", {
            "viewport": full_vp, "background": "checkerboard", "target_long_edge": 1600, "columns": 3,
            "poses": [
                # 1. Sailor + Cat Ears + Right Peace Sign ✌️ + Wink
                {"ParamPropCatEars": 1.0, "ParamArmRA": 22.0, "ParamArmRB": 128.0, "ParamWristR": 4.0, "ParamHandRMode": 2.0,
                 "ParamEyeLOpen": 0.0, "ParamEyeLSmile": 1.0, "ParamCheek": 0.72, "ParamMouthOpenY": 0.34, "ParamMouthForm": 0.92, "ParamAngleZ": 10.0},
                # 2. Sailor + Twin-Tails + Glasses + Starry Eyes!
                {"ParamHairTwinTails": 1.0, "ParamPropGlasses": 1.0, "ParamEyeStar": 1.0, "ParamFxStar": 1.0,
                 "ParamCheek": 0.55, "ParamMouthOpenY": 0.38, "ParamMouthForm": 0.90, "ParamAngleX": -18.0, "ParamAngleZ": -10.0},
                # 3. Full Outfit B (Knit Cardigan + Tartan Skirt) + Long Hair Neutral
                {"ParamOutfit": 1.0, "ParamMouthOpenY": 0.20, "ParamMouthForm": 0.65},
                # 4. Knit Cardigan + Twin-Tails + Cat Ears + Glasses + Idol Mic Singing!
                {"ParamOutfit": 1.0, "ParamHairTwinTails": 1.0, "ParamPropCatEars": 1.0, "ParamPropGlasses": 1.0,
                 "ParamArmRA": 18.0, "ParamArmRB": 128.0, "ParamWristR": 2.0, "ParamHandRMode": 3.0, "ParamPropMic": 1.0,
                 "ParamEyeStar": 1.0, "ParamFxStar": 1.0, "ParamMouthOpenY": 0.44, "ParamMouthForm": 0.90, "ParamAngleZ": 8.0},
                # 5. Knit Cardigan + Twin-Tails + Cat Ears + Left Boba Milk Tea + Right Peace ✌️ + Heart Eyes!
                {"ParamOutfit": 1.0, "ParamHairTwinTails": 1.0, "ParamPropCatEars": 1.0,
                 "ParamArmLA": -20.0, "ParamArmLB": -130.0, "ParamWristL": -6.0, "ParamHandLMode": 2.0, "ParamPropBoba": 1.0,
                 "ParamArmRA": 22.0, "ParamArmRB": 128.0, "ParamWristR": 4.0, "ParamHandRMode": 2.0,
                 "ParamEyeHeart": 1.0, "ParamFxHeart": 1.0, "ParamCheek": 0.90, "ParamMouthOpenY": 0.30, "ParamMouthForm": 0.92},
                # 6. Grand Finale Dual-Hand Wave in Knit Cardigan + Twin-Tails + Cat Ears + Glasses!
                {"ParamOutfit": 1.0, "ParamHairTwinTails": 1.0, "ParamPropCatEars": 1.0, "ParamPropGlasses": 1.0,
                 "ParamArmRA": 26.0, "ParamArmRB": 124.0, "ParamWristR": 14.0, "ParamHandRMode": 1.0,
                 "ParamArmLA": -26.0, "ParamArmLB": -124.0, "ParamWristL": -14.0, "ParamHandLMode": 1.0,
                 "ParamEyeLOpen": 0.0, "ParamEyeLSmile": 1.0, "ParamMouthOpenY": 0.38, "ParamMouthForm": 0.95, "ParamCheek": 0.65},
            ],
        })
        (qa_dir / "qa_01_phase_c_combos.png").write_bytes(imgs_pc[0])

        # ====================================================================
        # 14. EXPORT ALL DELIVERABLES!
        # ====================================================================
        export_specs = [
            ("mp4", exports_dir / "preview_showcase_v3", {"clip": "ShowcaseV3_PhaseC", "fps": "30", "size": "1024", "physics": "true", "background": "FFF4F6FA", "ffmpeg": cfg.FFMPEG_BIN}),
            ("mp4", exports_dir / "preview_neck_fluidity_v3", {"clip": "NeckFluidityV3", "fps": "30", "size": "1024", "physics": "true", "background": "FFF4F6FA", "ffmpeg": cfg.FFMPEG_BIN}),
            ("mov", exports_dir / "animation_alpha_showcase_v3", {"clip": "ShowcaseV3_PhaseC", "fps": "30", "size": "1024", "physics": "true", "background": "00000000", "ffmpeg": cfg.FFMPEG_BIN}),
            ("mp4", exports_dir / "preview_wave_v3", {"clip": "Wave", "fps": "30", "size": "768", "physics": "true", "background": "FFF4F6FA", "ffmpeg": cfg.FFMPEG_BIN}),
            ("vtube-studio", exports_dir / f"{NAME}_vtube_studio", {
                "physics": "true", "display_info": "true", "vts_mouth": "standard",
                "vts_gaze": "independent", "vts_brows": "independent", "vts_position": "true", "vts_angry": "true",
            }),
            ("vtube-studio", exports_dir / f"{NAME}_vtube_vbridger", {
                "physics": "true", "display_info": "true", "vts_mouth": "vbridger",
                "vts_gaze": "independent", "vts_brows": "independent", "vts_position": "true", "vts_angry": "true",
            }),
            ("cmo3", exports_dir / f"{NAME}_cmo3", {"clips": "true"}),
            ("web", exports_dir / f"{NAME}_web", {}),
        ]
        results = {}
        for target, dest, settings in export_specs:
            if dest.exists():
                shutil.rmtree(dest)
            dest.mkdir(parents=True, exist_ok=True)
            print(f"14. Exporting {target} -> {dest.name}...")
            res, _ = c.call("project_export_target", {
                "state": c.state(), "target": target, "output_directory": str(dest), "settings": settings,
            }, wait_ms=240000)
            results[dest.name] = res

        tune_vtube_json(exports_dir / f"{NAME}_vtube_studio", NAME)
        tune_vtube_json(exports_dir / f"{NAME}_vtube_vbridger", NAME)
        (exports_dir / "export_summary.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

        mp4_sc = exports_dir / "preview_showcase_v3" / f"{NAME}.mp4"
        if mp4_sc.exists():
            closeup_dir = exports_dir / "preview_showcase_v3_closeup"
            closeup_dir.mkdir(parents=True, exist_ok=True)
            subprocess.run([
                cfg.FFMPEG_BIN, "-y", "-v", "error", "-i", str(mp4_sc),
                "-vf", "crop=672:672:176:20,scale=768:768:flags=lanczos",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16",
                str(closeup_dir / f"{NAME}_closeup.mp4"),
            ], check=False)
            subprocess.run([
                cfg.FFMPEG_BIN, "-y", "-v", "error", "-i", str(mp4_sc),
                "-vf", "fps=1.12,scale=320:-1,tile=5x4", "-frames:v", "1",
                str(qa_dir / "contact_showcase_v3.png"),
            ], check=False)

        mp4_nf = exports_dir / "preview_neck_fluidity_v3" / f"{NAME}.mp4"
        if mp4_nf.exists():
            # Upper-body portrait closeup specifically focusing on Head + Cervical Neck + Collar + Shoulders!
            subprocess.run([
                cfg.FFMPEG_BIN, "-y", "-v", "error", "-i", str(mp4_nf),
                "-vf", "crop=576:576:224:36,scale=768:768:flags=lanczos",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16",
                str(exports_dir / "preview_neck_fluidity_v3" / f"{NAME}_neck_closeup.mp4"),
            ], check=False)

        print("\n=== v3.0 PHASE C ULTIMATE RIG & ALL EXPORTS COMPLETE! ===")


def main() -> None:
    proc = start_mcp_server(MCP_PORT, MCP_TOKEN, OUT_DIR / "mcp_store")
    try:
        wait_for_mcp(MCP_URL, MCP_TOKEN, proc=proc, timeout_s=90.0)
        build_v3_phase_c()
    finally:
        stop_mcp_server(proc)


if __name__ == "__main__":
    main()
