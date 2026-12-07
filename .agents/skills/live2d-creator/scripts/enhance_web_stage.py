#!/usr/bin/env python3
"""
Interactive Browser Live2D Stage Enhancer (`enhance_web_stage.py`).

Upgrades any `psd2live`-exported `*_web/` folder (containing `p2l.js`, `p2l_runtime.wasm`,
and `<slug>.p2lrt`) into a streamer-ready interactive browser preview stage with:
  - Zero-install browser webcam face tracking via MediaPipe Face Landmarker
    (`@mediapipe/tasks-vision`, 52 Blendshapes + 3D head pose -> Live2D params)
  - Interactive pointer-drag hair/cloth wind impulse (`player.wind(vx, vy)`)
  - Toggleable real-time Skeleton & Collider debug overlay (`player.boneFrames()`)
  - Background switcher (Studio Light / Dark / OBS Chroma Green) & Live FPS HUD
  - Deterministic QA hooks (`window.__p2l`) for zero-dependency Node CDP physics &
    6-pose automated testing (`step4_5_cdp_qa.mjs`)

Backs up the original `index.html` to `index.orig.html` on first run.

Usage:
  python3 enhance_web_stage.py projects/libai/06_model_v2_1_clean/exports/libai_web
"""
from __future__ import annotations

import argparse
import shutil
from pathlib import Path

FACE_TRACK_JS = r"""// Lightweight lazy-loaded MediaPipe Face Landmarker -> P2LPlayer parameter bridge.
// Loads @mediapipe/tasks-vision from jsDelivr only when the user clicks "Camera Tracking".

const MP_BUNDLE = "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.18/vision_bundle.mjs";
const MP_WASM = "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.18/wasm";
const MP_MODEL =
  "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task";

function clamp(v, lo, hi) {
  return Math.max(lo, Math.min(hi, v));
}

function lerp(a, b, t) {
  return a + (b - a) * t;
}

// Extract yaw, pitch, roll (degrees) from MediaPipe 4x4 column-major facialTransformationMatrix.
function matrixToEulerDeg(m) {
  // Column-major 4x4: r00=m[0], r10=m[1], r20=m[2], r01=m[4], r11=m[5], r21=m[6], r02=m[8], r12=m[9], r22=m[10]
  const r00 = m[0], r10 = m[1], r20 = m[2];
  const r11 = m[5], r21 = m[6];
  const r22 = m[10];
  const sy = Math.hypot(r00, r10);
  let pitch, yaw, roll;
  if (sy > 1e-6) {
    pitch = Math.atan2(r21, r22);
    yaw = Math.atan2(-r20, sy);
    roll = Math.atan2(r10, r00);
  } else {
    pitch = Math.atan2(-m[9], r11);
    yaw = Math.atan2(-r20, sy);
    roll = 0;
  }
  const rad2deg = 180 / Math.PI;
  return { yaw: yaw * rad2deg, pitch: pitch * rad2deg, roll: roll * rad2deg };
}

export class WebcamFaceTracker {
  constructor(player, videoEl, onStatus) {
    this.player = player;
    this.video = videoEl;
    this.onStatus = onStatus || (() => {});
    this.landmarker = null;
    this.stream = null;
    this.running = false;
    this.raf = 0;
    this.lastVideoTime = -1;
    this.smooth = {
      ax: 0, ay: 0, az: 0,
      bx: 0, by: 0, bz: 0,
      el: 1, er: 1,
      esl: 0, esr: 0,
      ebx: 0, eby: 0,
      bl: 0, br: 0,
      mo: 0, mf: 0, mx: 0,
      cp: 0,
    };
  }

  async start() {
    if (this.running) return;
    this.onStatus("Loading MediaPipe FaceLandmarker...");
    const vision = await import(MP_BUNDLE);
    const fileset = await vision.FilesetResolver.forVisionTasks(MP_WASM);
    this.landmarker = await vision.FaceLandmarker.createFromOptions(fileset, {
      baseOptions: { modelAssetPath: MP_MODEL, delegate: "GPU" },
      runningMode: "VIDEO",
      numFaces: 1,
      outputFaceBlendshapes: true,
      outputFacialTransformationMatrixes: true,
    });
    this.onStatus("Requesting webcam permission...");
    this.stream = await navigator.mediaDevices.getUserMedia({
      video: { width: { ideal: 640 }, height: { ideal: 480 }, facingMode: "user" },
      audio: false,
    });
    this.video.srcObject = this.stream;
    await this.video.play();
    this.video.hidden = false;
    // Disable built-in auto-blink & mouse-look while webcam tracking drives eyes/head; keep breathing!
    this.player.behaviors(2);
    this.running = true;
    this.onStatus("Webcam Face Tracking: LIVE");
    this._loop();
  }

  stop() {
    this.running = false;
    if (this.raf) cancelAnimationFrame(this.raf);
    this.raf = 0;
    if (this.stream) {
      for (const t of this.stream.getTracks()) t.stop();
      this.stream = null;
    }
    this.video.srcObject = null;
    this.video.hidden = true;
    // Restore default blink + breath + gaze behaviors
    this.player.behaviors(1 | 2 | 4);
    this.onStatus("");
  }

  _loop() {
    if (!this.running) return;
    const now = performance.now();
    if (this.video.readyState >= 2 && this.video.currentTime !== this.lastVideoTime) {
      this.lastVideoTime = this.video.currentTime;
      const res = this.landmarker.detectForVideo(this.video, now);
      if (res && res.faceBlendshapes && res.faceBlendshapes.length > 0) {
        const bs = {};
        for (const cat of res.faceBlendshapes[0].categories) {
          bs[cat.categoryName] = cat.score;
        }
        let yaw = 0, pitch = 0, roll = 0;
        if (res.facialTransformationMatrixes && res.facialTransformationMatrixes.length > 0) {
          const e = matrixToEulerDeg(res.facialTransformationMatrixes[0].data);
          // Mirror X/Z naturally like VTube Studio mirror mode
          yaw = clamp(-e.yaw * 1.25, -30, 30);
          pitch = clamp(e.pitch * 1.2, -30, 30);
          roll = clamp(-e.roll * 1.1, -30, 30);
        }

        const s = this.smooth;
        s.ax = lerp(s.ax, yaw, 0.35);
        s.ay = lerp(s.ay, pitch, 0.35);
        s.az = lerp(s.az, roll, 0.35);
        s.bx = lerp(s.bx, clamp(yaw * 0.32, -10, 10), 0.14);
        s.by = lerp(s.by, clamp(pitch * 0.25, -10, 10), 0.14);
        s.bz = lerp(s.bz, clamp(roll * 0.28, -10, 10), 0.14);

        // Mirror left/right eyes for webcam mirror feel
        const blinkL = bs.eyeBlinkRight ?? 0;
        const blinkR = bs.eyeBlinkLeft ?? 0;
        s.el = lerp(s.el, clamp(1.0 - (blinkL - 0.12) / 0.58, 0, 1), 0.55);
        s.er = lerp(s.er, clamp(1.0 - (blinkR - 0.12) / 0.58, 0, 1), 0.55);

        const smile = 0.5 * ((bs.mouthSmileLeft ?? 0) + (bs.mouthSmileRight ?? 0));
        const frown = 0.5 * ((bs.mouthFrownLeft ?? 0) + (bs.mouthFrownRight ?? 0));
        s.esl = lerp(s.esl, clamp((smile - 0.45) / 0.45, 0, 1), 0.28);
        s.esr = lerp(s.esr, clamp((smile - 0.45) / 0.45, 0, 1), 0.28);

        const gazeX = clamp(((bs.eyeLookOutLeft ?? 0) - (bs.eyeLookInLeft ?? 0)) * 1.4, -1, 1);
        const gazeY = clamp(((bs.eyeLookUpLeft ?? 0) - (bs.eyeLookDownLeft ?? 0)) * 1.4, -1, 1);
        s.ebx = lerp(s.ebx, -gazeX, 0.32);
        s.eby = lerp(s.eby, gazeY, 0.32);

        const browL = clamp((bs.browOuterUpRight ?? 0) + 0.5 * (bs.browInnerUp ?? 0) - (bs.browDownRight ?? 0), -1, 1);
        const browR = clamp((bs.browOuterUpLeft ?? 0) + 0.5 * (bs.browInnerUp ?? 0) - (bs.browDownLeft ?? 0), -1, 1);
        s.bl = lerp(s.bl, browL, 0.30);
        s.br = lerp(s.br, browR, 0.30);

        const jawOpen = clamp((bs.jawOpen ?? 0) * 1.35, 0, 1);
        s.mo = lerp(s.mo, jawOpen, 0.48);
        s.mf = lerp(s.mf, clamp(smile * 1.3 - frown * 1.2, -1, 1), 0.30);
        s.mx = lerp(s.mx, clamp((bs.mouthRight ?? 0) - (bs.mouthLeft ?? 0), -1, 1), 0.32);
        s.cp = lerp(s.cp, clamp(((bs.cheekPuff ?? 0) - 0.08) / 0.72, 0, 1), 0.35);

        const p = this.player;
        p.setParameter("ParamAngleX", s.ax);
        p.setParameter("ParamAngleY", s.ay);
        p.setParameter("ParamAngleZ", s.az);
        p.setParameter("ParamBodyAngleX", s.bx);
        p.setParameter("ParamBodyAngleY", s.by);
        p.setParameter("ParamBodyAngleZ", s.bz);
        p.setParameter("ParamEyeLOpen", s.el);
        p.setParameter("ParamEyeROpen", s.er);
        p.setParameter("ParamEyeLSmile", s.esl);
        p.setParameter("ParamEyeRSmile", s.esr);
        p.setParameter("ParamEyeBallX", s.ebx);
        p.setParameter("ParamEyeBallY", s.eby);
        p.setParameter("ParamBrowLY", s.bl);
        p.setParameter("ParamBrowRY", s.br);
        p.setParameter("ParamMouthOpenY", s.mo);
        p.setParameter("ParamMouthForm", s.mf);
        p.setParameter("ParamMouthX", s.mx);
        p.setParameter("ParamCheekPuff", s.cp);
      }
    }
    this.raf = requestAnimationFrame(() => this._loop());
  }
}
"""

INDEX_HTML_TEMPLATE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__ · Interactive Live2D Stage</title>
<style>
  :root { --bg: #f4f4f6; --bar: #ffffff; --ink: #1d1e22; --muted: #666a73; --accent: #3154d1; --rule: #e0e2e8; }
  html, body { margin: 0; height: 100%; background: var(--bg); font: 13px/1.4 system-ui, -apple-system, sans-serif; color: var(--ink); overflow: hidden; }
  main { display: flex; flex-direction: column; height: 100%; }
  .stage-wrap { position: relative; flex: 1; min-height: 0; width: 100%; background: var(--bg); transition: background .2s; }
  .stage-wrap.dark { background: #14161c; }
  .stage-wrap.chroma { background: #00ff00; }
  #stage, #overlay { position: absolute; inset: 0; width: 100%; height: 100%; display: block; }
  #stage { touch-action: none; cursor: grab; }
  #stage:active { cursor: grabbing; }
  #overlay { pointer-events: none; }
  #cam-pip {
    position: absolute; right: 14px; top: 14px; width: 168px; border-radius: 8px;
    transform: scaleX(-1); border: 2px solid rgba(255,255,255,.85); box-shadow: 0 6px 20px rgba(0,0,0,.22);
    z-index: 6; background: #000;
  }
  .hud {
    position: absolute; left: 14px; top: 12px; z-index: 5; display: flex; gap: 8px; align-items: center;
    pointer-events: none; font: 600 11.5px/1 ui-monospace, SFMono-Regular, Menlo, monospace;
  }
  .pill {
    background: rgba(20,22,28,.72); color: #f4f4f6; padding: 5px 9px; border-radius: 4px;
    backdrop-filter: blur(6px);
  }
  .hint {
    position: absolute; left: 14px; bottom: 10px; z-index: 5; pointer-events: none;
    color: rgba(40,44,54,.65); font-size: 11.5px;
  }
  .stage-wrap.dark .hint { color: rgba(235,238,245,.6); }
  nav {
    display: flex; gap: 10px; align-items: center; padding: 8px 14px; flex-wrap: wrap;
    background: var(--bar); border-top: 1px solid var(--rule); z-index: 10;
  }
  nav label { display: inline-flex; align-items: center; gap: 5px; color: var(--muted); font-weight: 500; }
  select, button {
    font: inherit; padding: 4px 9px; border-radius: 5px; border: 1px solid #cfd3dc;
    background: #fff; color: var(--ink); cursor: pointer;
  }
  button.primary { background: var(--accent); border-color: var(--accent); color: #fff; font-weight: 600; }
  button.active { background: #1d7a46; border-color: #1d7a46; color: #fff; font-weight: 600; }
  button:hover { filter: brightness(.96); }
  #error { color: #c01828; font-weight: 600; }
  #status { color: var(--accent); font-weight: 500; }
</style>
</head>
<body>
<main>
  <div class="stage-wrap" id="stage-wrap">
    <canvas id="stage"></canvas>
    <canvas id="overlay"></canvas>
    <video id="cam-pip" playsinline muted hidden></video>
    <div class="hud">
      <span class="pill" id="fps-badge">-- FPS</span>
      <span class="pill" id="hit-badge" hidden></span>
    </div>
    <div class="hint">移动鼠标：眼神跟随 · 按住拖拽：甩动发丝/衣摆物理 · 点击「摄像头面捕」免安装实时试用</div>
  </div>
  <nav>
    <button id="cam-btn" class="primary">开启摄像头面捕</button>
    <label>表情 <select id="expression"><option value="">(默认)</option></select></label>
    <label>动作 <select id="clip"><option value="">(待机)</option></select></label>
    <label>张嘴 <input id="mouth" type="range" min="0" max="1" step="0.01" value="0" style="width:86px"></label>
    <button id="skel-btn">骨骼线: 关</button>
    <label>背景
      <select id="bg-mode">
        <option value="light">浅灰</option>
        <option value="dark">深色</option>
        <option value="chroma">绿幕 #0F0</option>
      </select>
    </label>
    <button id="reset-btn">复位</button>
    <label id="advanced-label" hidden><input id="advanced" type="checkbox"> 高级物理</label>
    <span id="status"></span>
    <span id="error"></span>
  </nav>
</main>
<script type="module">
import { P2LPlayer } from "./p2l.js";
import { WebcamFaceTracker } from "./face_track.js";

const canvas = document.getElementById("stage");
const overlay = document.getElementById("overlay");
const octx = overlay.getContext("2d");
const stageWrap = document.getElementById("stage-wrap");
const fpsBadge = document.getElementById("fps-badge");
const hitBadge = document.getElementById("hit-badge");
const statusEl = document.getElementById("status");
const errEl = document.getElementById("error");

let showSkeleton = false;
let tracker = null;
let dragging = false;
let lastDragX = 0, lastDragY = 0;
let windX = 0, windY = 0;

window.__p2l = { ready: false, error: "", player: null };

function drawSkeletonOverlay(player) {
  const ratio = window.devicePixelRatio || 1;
  const w = Math.round(overlay.clientWidth * ratio);
  const h = Math.round(overlay.clientHeight * ratio);
  if (overlay.width !== w || overlay.height !== h) {
    overlay.width = w;
    overlay.height = h;
  }
  octx.setTransform(ratio, 0, 0, ratio, 0, 0);
  octx.clearRect(0, 0, overlay.clientWidth, overlay.clientHeight);
  if (!showSkeleton || !player) return;

  const { scale, left, top } = player.layout();
  const toScreen = (x, y) => [x * scale + left, y * scale + top];

  // Draw physics colliders (translucent teal)
  const cols = player.colliders();
  octx.strokeStyle = "rgba(38, 198, 178, 0.72)";
  octx.lineWidth = 1.5;
  for (const [ax, ay, bx, by, ra] of cols) {
    const [sx0, sy0] = toScreen(ax, ay);
    const [sx1, sy1] = toScreen(bx, by);
    octx.beginPath();
    octx.moveTo(sx0, sy0);
    octx.lineTo(sx1, sy1);
    octx.stroke();
    octx.beginPath();
    octx.arc(sx0, sy0, Math.max(2, ra * scale), 0, Math.PI * 2);
    octx.stroke();
  }

  // Draw live bone frames (crimson vectors + white pivot dots)
  const frames = player.boneFrames();
  for (const { m } of frames) {
    const [a, b, , , tx, ty] = m;
    const [sx, sy] = toScreen(tx, ty);
    const [ex, ey] = toScreen(tx + a * 26, ty + b * 26);
    octx.strokeStyle = "rgba(220, 56, 72, 0.85)";
    octx.lineWidth = 1.6;
    octx.beginPath();
    octx.moveTo(sx, sy);
    octx.lineTo(ex, ey);
    octx.stroke();
    octx.fillStyle = "#ffffff";
    octx.strokeStyle = "#d42b3c";
    octx.lineWidth = 1.2;
    octx.beginPath();
    octx.arc(sx, sy, 3.0, 0, Math.PI * 2);
    octx.fill();
    octx.stroke();
  }
}

try {
  const player = await P2LPlayer.create(canvas, "p2l_runtime.wasm", "__P2LRT__");
  window.__p2l.player = player;
  window.__p2l.ready = true;
  window.__p2l.setPose = (params = {}, steps = 8) => {
    player.stop();
    player.behaviors(0);
    player.play(null);
    for (const [k, v] of Object.entries(params)) player.setParameter(k, v);
    for (let i = 0; i < steps; i++) {
      for (const [k, v] of Object.entries(params)) player.setParameter(k, v);
      player.update(1 / 60);
    }
    player.draw();
  };
  window.__p2l.reset = () => {
    player.play(null);
    player.expression(null);
    player.wind(0, 0);
    player.resetSimulation();
    for (const r of player.parameterRanges()) player.setParameter(r.id, r.default);
  };

  const clipSel = document.getElementById("clip");
  for (const id of player.clips) clipSel.add(new Option(id, id));
  clipSel.onchange = () => player.play(clipSel.value || null);

  const expSel = document.getElementById("expression");
  for (const id of player.expressions) expSel.add(new Option(id, id));
  expSel.onchange = () => player.expression(expSel.value || null);

  if (player.advancedFeatures) {
    document.getElementById("advanced-label").hidden = false;
    document.getElementById("advanced").onchange = (e) =>
      player.setAdvanced(e.target.checked ? player.advancedFeatures : 0);
  }

  document.getElementById("mouth").oninput = (e) => player.lipSync(Number(e.target.value));
  document.getElementById("bg-mode").onchange = (e) => {
    stageWrap.classList.remove("dark", "chroma");
    if (e.target.value !== "light") stageWrap.classList.add(e.target.value);
  };

  const skelBtn = document.getElementById("skel-btn");
  skelBtn.onclick = () => {
    showSkeleton = !showSkeleton;
    skelBtn.textContent = showSkeleton ? "骨骼线: 开" : "骨骼线: 关";
    skelBtn.classList.toggle("active", showSkeleton);
    if (!showSkeleton) octx.clearRect(0, 0, overlay.clientWidth, overlay.clientHeight);
  };

  document.getElementById("reset-btn").onclick = () => {
    clipSel.value = "";
    expSel.value = "";
    document.getElementById("mouth").value = "0";
    window.__p2l.reset();
    player.lookAt(0, 0);
  };

  const camBtn = document.getElementById("cam-btn");
  tracker = new WebcamFaceTracker(player, document.getElementById("cam-pip"), (msg) => {
    statusEl.textContent = msg;
  });
  camBtn.onclick = async () => {
    try {
      errEl.textContent = "";
      if (tracker.running) {
        tracker.stop();
        camBtn.textContent = "开启摄像头面捕";
        camBtn.classList.remove("active");
        camBtn.classList.add("primary");
      } else {
        await tracker.start();
        camBtn.textContent = "停止摄像头面捕";
        camBtn.classList.remove("primary");
        camBtn.classList.add("active");
      }
    } catch (e) {
      tracker.stop();
      errEl.textContent = "摄像头/面捕启动失败: " + (e?.message || e);
    }
  };

  // Pointer gaze + drag-to-flick hair/cloth wind physics
  canvas.onpointerdown = (e) => {
    dragging = true;
    lastDragX = e.clientX;
    lastDragY = e.clientY;
    canvas.setPointerCapture(e.pointerId);
    const hit = player.hitTest(e.clientX, e.clientY);
    if (hit) {
      hitBadge.hidden = false;
      hitBadge.textContent = "Hit: " + hit;
      setTimeout(() => { hitBadge.hidden = true; }, 1400);
    }
  };
  canvas.onpointermove = (e) => {
    const r = canvas.getBoundingClientRect();
    if (!tracker || !tracker.running) {
      player.lookAt(((e.clientX - r.left) / r.width) * 2 - 1, 1 - ((e.clientY - r.top) / r.height) * 2);
    }
    if (dragging) {
      const dx = e.clientX - lastDragX;
      const dy = e.clientY - lastDragY;
      lastDragX = e.clientX;
      lastDragY = e.clientY;
      windX = Math.max(-2400, Math.min(2400, windX + dx * 65));
      windY = Math.max(-1600, Math.min(1600, windY + dy * 45));
      player.wind(windX, windY);
    }
  };
  const endDrag = () => { dragging = false; };
  canvas.onpointerup = endDrag;
  canvas.onpointercancel = endDrag;
  canvas.onpointerleave = () => {
    dragging = false;
    if (!tracker || !tracker.running) player.lookAt(0, 0);
  };

  // Light animation monitor for smooth wind decay, skeleton overlay & FPS HUD
  let frames = 0, lastFpsT = performance.now();
  const hudLoop = (now) => {
    frames++;
    if (now - lastFpsT >= 500) {
      fpsBadge.textContent = `${Math.round((frames * 1000) / (now - lastFpsT))} FPS`;
      frames = 0;
      lastFpsT = now;
    }
    if (!dragging && (Math.abs(windX) > 2 || Math.abs(windY) > 2)) {
      windX *= 0.84;
      windY *= 0.84;
      if (Math.abs(windX) <= 2 && Math.abs(windY) <= 2) { windX = 0; windY = 0; }
      player.wind(windX, windY);
    }
    if (showSkeleton) drawSkeletonOverlay(player);
    requestAnimationFrame(hudLoop);
  };
  requestAnimationFrame(hudLoop);
} catch (e) {
  const msg = String(e) + (location.protocol === "file:" ? " (请用本地 HTTP 服务打开本目录)" : "");
  errEl.textContent = msg;
  window.__p2l.error = msg;
}
</script>
</body>
</html>
"""


def enhance_web_stage(web_dir: Path, title: str | None = None) -> Path:
    web_dir = web_dir.resolve()
    p2lrts = sorted(web_dir.glob("*.p2lrt"))
    if not p2lrts:
        raise FileNotFoundError(f"No .p2lrt bundle found in {web_dir}")
    p2lrt_name = p2lrts[0].name
    model_title = title or p2lrts[0].stem

    orig_index = web_dir / "index.html"
    backup_index = web_dir / "index.orig.html"
    if orig_index.exists() and not backup_index.exists():
        shutil.copy2(orig_index, backup_index)

    (web_dir / "face_track.js").write_text(FACE_TRACK_JS.lstrip("\n"), encoding="utf-8")
    html = (
        INDEX_HTML_TEMPLATE.lstrip("\n")
        .replace("__TITLE__", model_title)
        .replace("__P2LRT__", p2lrt_name)
    )
    orig_index.write_text(html, encoding="utf-8")
    print(f"[WEB-STAGE] Enhanced {web_dir} (bundle={p2lrt_name}, webcam face-track + wind drag + skeleton overlay)")
    return orig_index


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Upgrade psd2live *_web/ folder with MediaPipe webcam tracking, wind drag & skeleton overlay.")
    p.add_argument("web_dir", type=Path, help="Path to exported *_web/ directory")
    p.add_argument("--title", default=None, help="Optional display title (defaults to .p2lrt stem)")
    args = p.parse_args()
    enhance_web_stage(args.web_dir, title=args.title)
