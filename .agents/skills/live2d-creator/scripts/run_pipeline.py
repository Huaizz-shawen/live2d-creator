#!/usr/bin/env python3
"""
One-Command Live2D Pipeline Orchestrator (`run_pipeline.py`):
Takes a See-through decomposed PSD and automatically executes:
  1. Step 3: Commercial layout generation (auto-detected arm joints, outlined elbow caps,
     BanG-Dream open waving palm, 3-layer mouth + Dingxiang petite tongue, highlights, ribbon)
  2. Auto-starts headless `psd2live` MCP server (`--profile full`) on a clean port
  3. Step 4: Full rigging, BanG-Dream-benchmarked motions, expressions, VTS/VBridger/CMO3/Web/MP4/MOV exports
  4. ALWAYS stops the headless `psd2live` MCP server cleanly in `finally:` so the port is freed!

Example:
  python run_pipeline.py \
    --psd projects/my_char/02_layers/portrait_rgba.psd \
    --ref projects/my_char/01_portrait/portrait_rgba.png \
    --name my_char \
    --project-dir projects/my_char
"""
import argparse
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pipeline_config as cfg
from step3_build_layout import build_commercial_layout
from step3_5_verify_layers import verify_layout
from step4_rig_and_export import rig_and_export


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
    log_path = store_dir / "mcp_server.log"
    log_f = open(log_path, "w", encoding="utf-8")
    proc = subprocess.Popen(
        cmd,
        cwd=str(cfg.PSD2LIVE_DIR),
        env=env,
        stdout=log_f,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    proc._log_file = log_f  # keep reference so we close cleanly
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


def main():
    p = argparse.ArgumentParser(description="End-to-end See-through PSD -> Commercial Live2D deliverables.")
    p.add_argument("--psd", type=Path, required=True, help="See-through decomposed PSD (--tblr_split)")
    p.add_argument("--name", required=True, help="Character slug (e.g. utakata_tsukino)")
    p.add_argument("--project-dir", type=Path, required=True, help="Project output root directory")
    p.add_argument("--ref", type=Path, default=None, help="Optional RGBA portrait reference PNG")
    p.add_argument("--no-ribbon", action="store_true", help="Skip auto hanging scarf/tie extraction")
    p.add_argument("--no-eye-highlights", action="store_true", help="Skip eye highlight separation")
    p.add_argument("--joints-override", type=Path, default=None, help="Optional JSON overriding arm joints")
    p.add_argument("--head-psd", type=Path, default=None, help="Optional 2x Face-Pass See-through PSD")
    p.add_argument("--head-meta", type=Path, default=None, help="Optional head_crop_meta.json for --head-psd")
    p.add_argument("--back-hair-inpaint", type=Path, default=None, help="Optional AI-inpainted back hair RGBA")
    p.add_argument("--skip-verify", action="store_true", help="Skip Step 3.5 12-gate layer integrity verification")
    p.add_argument("--strict-verify", action="store_true", help="Abort before rigging if any Step 3.5 gate fails")
    p.add_argument("--port", type=int, default=cfg.MCP_PORT)
    p.add_argument("--token", default=cfg.MCP_TOKEN)
    p.add_argument("--skip-exports", action="store_true")
    p.add_argument("--with-tongue", action="store_true", help="Enable optional procedural TongueOut expression")
    args = p.parse_args()

    proj_dir = args.project_dir.resolve()
    layout_dir = proj_dir / "03_layout"
    model_dir = proj_dir / "04_model"

    print("=== STAGE 1/3: Building Commercial Layout ===")
    manifest_path = build_commercial_layout(
        psd_path=args.psd.resolve(),
        out_dir=layout_dir,
        character_name=args.name,
        ref_img_path=args.ref.resolve() if args.ref else None,
        extract_ribbon=not args.no_ribbon,
        split_eye_highlights=not args.no_eye_highlights,
        joints_override_path=args.joints_override.resolve() if args.joints_override else None,
        head_psd_path=args.head_psd.resolve() if args.head_psd else None,
        head_meta_path=args.head_meta.resolve() if args.head_meta else None,
        back_hair_inpaint_path=args.back_hair_inpaint.resolve() if args.back_hair_inpaint else None,
    )

    if not args.skip_verify:
        print("\n=== STAGE 2/3: 12-Gate Automated Layer Integrity Verification ===")
        qa_res = verify_layout(layout_dir, manifest_path=manifest_path, write_artifacts=True)
        print(f"[QA] Passed {qa_res['passed_count']}/{qa_res['total_gates']} gates -> {layout_dir / 'qa_verify' / 'qa_receipt.json'}")
        for gname, gval in qa_res["gates"].items():
            if not gval["passed"]:
                print(f"  [WARN/FAIL] {gname}: { {k: v for k, v in gval.items() if k != 'passed'} }")
        if args.strict_verify and not qa_res["passed"]:
            sys.exit(2)

    print("\n=== STAGE 3/3: Rigging, Motions & Exporting via psd2live MCP ===")
    proc = None
    try:
        proc = start_mcp_server(args.port, args.token, model_dir / "mcp_store")
        url = f"http://127.0.0.1:{args.port}/mcp"
        rig_and_export(layout_dir, model_dir, args.name, url, args.token, skip_exports=args.skip_exports, with_tongue=args.with_tongue)
    finally:
        stop_mcp_server(proc)


if __name__ == "__main__":
    main()
