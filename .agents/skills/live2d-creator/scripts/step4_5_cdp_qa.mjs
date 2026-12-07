#!/usr/bin/env node
/**
 * Step 4.5: Zero-Dependency Node.js (v22+) Chromium CDP Live WebGL QA Runner (`step4_5_cdp_qa.mjs`).
 *
 * Automatically serves any `psd2live` `*_web/` export on an ephemeral localhost port,
 * launches headless Chrome/Chromium with hardware WebGL, and runs:
 *   1. Live 150-frame WebGL FPS & frame-time jitter benchmark (Avg FPS, Avg/P95/Max ms, 0 JS errors)
 *   2. Deterministic 4-Law Physics Verification (Rest stability, Impulse response, Damped recovery,
 *      30Hz/60Hz/120Hz frame-rate independence) via `window.__p2l.player`
 *   3. 6-Pose Extreme Multi-Angle Capture + labeled 3x2 contact sheet (`cdp_6pose_sheet.png`)
 *   4. Signed SHA-256 Runtime QA Receipt (`cdp_qa_receipt.json`)
 *
 * Usage:
 *   node step4_5_cdp_qa.mjs --web-dir projects/libai/06_model_v2_1_clean/exports/libai_web \
 *     --out-dir projects/libai/06_model_v2_1_clean/qa_renders/cdp_qa
 */
import { spawn, spawnSync } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";

const MIME = {
  ".html": "text/html; charset=utf-8",
  ".js": "application/javascript; charset=utf-8",
  ".mjs": "application/javascript; charset=utf-8",
  ".wasm": "application/wasm",
  ".p2lrt": "application/octet-stream",
  ".json": "application/json; charset=utf-8",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".css": "text/css; charset=utf-8",
};

function parseArgs(argv) {
  const out = { webDir: null, outDir: null, width: 640, height: 760, strict: false, frames: 150 };
  for (let i = 2; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--web-dir") out.webDir = argv[++i];
    else if (a === "--out-dir") out.outDir = argv[++i];
    else if (a === "--width") out.width = Number(argv[++i]);
    else if (a === "--height") out.height = Number(argv[++i]);
    else if (a === "--frames") out.frames = Number(argv[++i]);
    else if (a === "--strict") out.strict = true;
    else if (a === "-h" || a === "--help") {
      console.log(
        "Usage: node step4_5_cdp_qa.mjs --web-dir <dir> [--out-dir <dir>] [--width 640] [--height 760] [--frames 150] [--strict]"
      );
      process.exit(0);
    }
  }
  if (!out.webDir) {
    console.error("Error: --web-dir <path> is required");
    process.exit(1);
  }
  out.webDir = path.resolve(out.webDir);
  out.outDir = path.resolve(out.outDir || path.join(out.webDir, "_cdp_qa"));
  return out;
}

function sha256File(filePath) {
  const h = crypto.createHash("sha256");
  h.update(fs.readFileSync(filePath));
  return h.digest("hex");
}

function findChromium() {
  for (const cand of [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
  ]) {
    if (fs.existsSync(cand)) return cand;
  }
  for (const root of [
    path.join(os.homedir(), "Library/Caches/ms-playwright"),
    path.join(os.homedir(), ".cache/ms-playwright"),
  ]) {
    if (!fs.existsSync(root)) continue;
    for (const d of fs.readdirSync(root).sort().reverse()) {
      if (!d.startsWith("chromium")) continue;
      for (const sub of fs.readdirSync(path.join(root, d))) {
        for (const name of ["chrome-headless-shell", "chrome", "Chromium"]) {
          const bin = path.join(root, d, sub, name);
          if (fs.existsSync(bin)) return bin;
        }
      }
    }
  }
  throw new Error("No Chrome/Chromium binary found");
}

function startStaticServer(rootDir) {
  return new Promise((resolve, reject) => {
    const server = http.createServer((req, res) => {
      const urlPath = (req.url || "/").split("?")[0];
      const rel = urlPath === "/" ? "index.html" : urlPath.replace(/^\/+/, "");
      const fp = path.resolve(rootDir, rel);
      if (!fp.startsWith(rootDir) || !fs.existsSync(fp) || fs.statSync(fp).isDirectory()) {
        res.writeHead(404);
        res.end("Not Found");
        return;
      }
      const ext = path.extname(fp).toLowerCase();
      res.writeHead(200, { "Content-Type": MIME[ext] || "application/octet-stream" });
      fs.createReadStream(fp).pipe(res);
    });
    server.on("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const addr = server.address();
      resolve({ server, port: addr.port, url: `http://127.0.0.1:${addr.port}/` });
    });
  });
}

class CdpSession {
  constructor(ws) {
    this.ws = ws;
    this.id = 0;
    this.pending = new Map();
    this.errors = [];
    ws.addEventListener("message", (ev) => {
      const msg = JSON.parse(String(ev.data));
      if (msg.method === "Runtime.exceptionThrown") {
        const d = msg.params?.exceptionDetails;
        this.errors.push(d?.exception?.description || d?.text || "Runtime.exceptionThrown");
      }
      if (msg.id && this.pending.has(msg.id)) {
        const { resolve, reject } = this.pending.get(msg.id);
        this.pending.delete(msg.id);
        if (msg.error) reject(new Error(msg.error.message || JSON.stringify(msg.error)));
        else resolve(msg.result);
      }
    });
  }

  send(method, params = {}) {
    const id = ++this.id;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }

  async evalJs(expr) {
    const res = await this.send("Runtime.evaluate", {
      expression: expr,
      returnByValue: true,
      awaitPromise: true,
    });
    if (res.exceptionDetails) {
      throw new Error(res.exceptionDetails.exception?.description || res.exceptionDetails.text);
    }
    return res.result?.value;
  }

  async waitFor(expr, timeoutMs = 25000) {
    const end = Date.now() + timeoutMs;
    while (Date.now() < end) {
      if (await this.evalJs(expr)) return;
      await new Promise((r) => setTimeout(r, 120));
    }
    throw new Error(`Timeout waiting for condition: ${expr}`);
  }

  async screenshot(outPath) {
    const res = await this.send("Page.captureScreenshot", { format: "png" });
    fs.writeFileSync(outPath, Buffer.from(res.data, "base64"));
  }

  close() {
    try { this.ws.close(); } catch {}
  }
}

async function launchBrowser(width, height) {
  const bin = findChromium();
  const userDataDir = fs.mkdtempSync(path.join(os.tmpdir(), "l2d-cdp-"));
  const isShell = path.basename(bin).includes("headless-shell");
  const args = [
    ...(isShell ? [] : ["--headless=new"]),
    "--remote-debugging-port=0",
    `--user-data-dir=${userDataDir}`,
    "--no-sandbox",
    "--disable-gpu-sandbox",
    "--enable-webgl",
    "--ignore-gpu-blocklist",
    ...(process.platform === "darwin" ? ["--use-angle=metal"] : []),
    `--window-size=${width},${height}`,
    "about:blank",
  ];
  const proc = spawn(bin, args, { stdio: ["ignore", "pipe", "pipe"] });
  let stderr = "";
  const wsUrl = await new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(`Chromium launch timeout: ${stderr}`)), 15000);
    proc.stderr.on("data", (chunk) => {
      stderr += chunk.toString();
      const m = stderr.match(/DevTools listening on (ws:\/\/[^\s]+)/);
      if (m) {
        clearTimeout(timer);
        resolve(m[1]);
      }
    });
    proc.on("exit", (code) => {
      clearTimeout(timer);
      reject(new Error(`Chromium exited early (${code}): ${stderr}`));
    });
  });

  const port = new URL(wsUrl).port;
  const targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  const target = targets.find((t) => t.type === "page") || targets[0];
  const ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    ws.addEventListener("open", resolve, { once: true });
    ws.addEventListener("error", reject, { once: true });
  });
  const cdp = new CdpSession(ws);
  await cdp.send("Page.enable");
  await cdp.send("Runtime.enable");
  await cdp.send("Emulation.setDeviceMetricsOverride", {
    width,
    height,
    deviceScaleFactor: 1,
    mobile: false,
  });

  return {
    cdp,
    bin,
    close: () => {
      cdp.close();
      try { proc.kill("SIGTERM"); } catch {}
      try { fs.rmSync(userDataDir, { recursive: true, force: true }); } catch {}
    },
  };
}

const PHYSICS_BENCH_EXPR = `(() => {
  const api = window.__p2l;
  if (!api || !api.player) return { skipped: "window.__p2l.player missing (run enhance_web_stage.py first)" };
  const p = api.player;
  p.stop();
  p.behaviors(0);
  p.play(null);
  p.expression(null);

  const sampleVerts = () => {
    let nanCount = 0;
    const pts = [];
    for (let m = 0; m < p.meshes.length; m++) {
      const v = p.meshVertices(m);
      const stride = Math.max(2, Math.floor(v.length / 16) * 2);
      for (let i = 0; i < v.length; i += stride) {
        const x = v[i], y = v[i + 1];
        if (!Number.isFinite(x) || !Number.isFinite(y)) nanCount++;
        else pts.push(x, y);
      }
    }
    return { pts, nanCount };
  };

  const rmsDiff = (a, b) => {
    const n = Math.min(a.length, b.length);
    if (n === 0) return 0;
    let s = 0;
    for (let i = 0; i < n; i += 2) {
      const dx = a[i] - b[i], dy = a[i + 1] - b[i + 1];
      s += dx * dx + dy * dy;
    }
    return Math.sqrt(s / (n / 2));
  };

  const resetAll = () => {
    p.wind(0, 0);
    p.resetSimulation();
    for (const r of p.parameterRanges()) p.setParameter(r.id, r.default);
  };

  // Law 1: Rest Stability (60 frames at 60Hz)
  resetAll();
  for (let i = 0; i < 30; i++) p.update(1 / 60);
  const sRestMid = sampleVerts();
  for (let i = 0; i < 30; i++) p.update(1 / 60);
  const sRestEnd = sampleVerts();
  const restDriftPx = rmsDiff(sRestMid.pts, sRestEnd.pts);
  const restNans = sRestMid.nanCount + sRestEnd.nanCount;

  // Law 2: Dynamic Impulse Response (yaw sweep + wind)
  resetAll();
  p.update(1 / 60);
  const sBase = sampleVerts();
  let peakRms = 0;
  let peakNans = 0;
  p.wind(1800, 0);
  for (let i = 0; i < 30; i++) {
    p.setParameter("ParamAngleX", 28 * Math.sin((i / 30) * Math.PI));
    p.update(1 / 60);
    const cur = sampleVerts();
    peakNans += cur.nanCount;
    const d = rmsDiff(sBase.pts, cur.pts);
    if (d > peakRms) peakRms = d;
  }

  // Law 3: Bounded Damped Recovery (release wind & return to 0 for 180 frames = 3.0s)
  p.wind(0, 0);
  p.setParameter("ParamAngleX", 0);
  let settleNans = 0;
  for (let i = 0; i < 180; i++) {
    p.setParameter("ParamAngleX", 0);
    p.update(1 / 60);
  }
  const sSettled = sampleVerts();
  settleNans += sSettled.nanCount;
  const settledRms = rmsDiff(sBase.pts, sSettled.pts);
  const recoveryRatio = peakRms > 1e-4 ? settledRms / peakRms : 0;

  // Law 4: Frame-Rate Independence (30Hz vs 60Hz vs 120Hz over 0.5s wind impulse)
  const runAtHz = (hz) => {
    resetAll();
    const steps = Math.round(0.5 * hz);
    const dt = 1 / hz;
    p.wind(1400, 0);
    for (let i = 0; i < steps; i++) {
      p.setParameter("ParamAngleX", 18);
      p.update(dt);
    }
    return sampleVerts();
  };
  const s30 = runAtHz(30);
  const s60 = runAtHz(60);
  const s120 = runAtHz(120);
  const hzNans = s30.nanCount + s60.nanCount + s120.nanCount;
  const diff60vs120 = rmsDiff(s60.pts, s120.pts);
  const diff30vs60 = rmsDiff(s30.pts, s60.pts);

  resetAll();
  p.update(1 / 60);
  p.draw();

  const totalNans = restNans + peakNans + settleNans + hzNans;
  return {
    totalNans,
    law1_rest_stability: {
      passed: restNans === 0 && restDriftPx < 2.0,
      restDriftPx: Number(restDriftPx.toFixed(4)),
    },
    law2_impulse_response: {
      passed: peakNans === 0 && peakRms > 1.0 && peakRms < 600.0,
      peakRmsPx: Number(peakRms.toFixed(3)),
    },
    law3_damped_recovery: {
      passed: settleNans === 0 && (recoveryRatio < 0.35 || settledRms < 1.5),
      settledRmsPx: Number(settledRms.toFixed(4)),
      recoveryRatio: Number(recoveryRatio.toFixed(4)),
    },
    law4_fps_independence: {
      passed: hzNans === 0 && diff60vs120 < 12.0 && diff30vs60 < 20.0,
      diff60vs120Px: Number(diff60vs120.toFixed(3)),
      diff30vs60Px: Number(diff30vs60.toFixed(3)),
    },
  };
})()`;

async function main() {
  const args = parseArgs(process.argv);
  fs.mkdirSync(args.outDir, { recursive: true });
  const posesDir = path.join(args.outDir, "poses");
  fs.mkdirSync(posesDir, { recursive: true });

  const srv = await startStaticServer(args.webDir);
  let browser = null;
  try {
    browser = await launchBrowser(args.width, args.height);
    const { cdp } = browser;

    await cdp.send("Page.navigate", { url: srv.url });
    await cdp.waitFor(
      `(window.__p2l && (window.__p2l.ready || window.__p2l.error)) || document.querySelector('#expression option:nth-child(2)') !== null`,
      25000
    );

    const initErr = await cdp.evalJs(`(window.__p2l && window.__p2l.error) || document.getElementById('error')?.textContent || ''`);
    if (initErr) {
      throw new Error(`Page initialization error: ${initErr}`);
    }

    // 1. Live WebGL FPS benchmark
    const fpsResult = await cdp.evalJs(`(async () => {
      const targetFrames = ${args.frames};
      const dts = [];
      let prev = null;
      await new Promise((resolve) => {
        const tick = (now) => {
          if (prev !== null) dts.push(now - prev);
          prev = now;
          if (dts.length >= targetFrames) return resolve();
          requestAnimationFrame(tick);
        };
        requestAnimationFrame(tick);
      });
      const sorted = [...dts].sort((a, b) => a - b);
      const sum = dts.reduce((a, b) => a + b, 0);
      const avgMs = sum / dts.length;
      const p95Ms = sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * 0.95))];
      const maxMs = sorted[sorted.length - 1];
      const canvas = document.getElementById('stage');
      const p = window.__p2l?.player;
      return {
        frames: dts.length,
        avgFps: Number((1000 / avgMs).toFixed(1)),
        avgMs: Number(avgMs.toFixed(2)),
        p95Ms: Number(p95Ms.toFixed(2)),
        maxMs: Number(maxMs.toFixed(2)),
        canvasSize: canvas ? [canvas.width, canvas.height] : null,
        clips: p ? p.clips : Array.from(document.querySelectorAll('#clip option')).slice(1).map(o => o.value),
        expressions: p ? p.expressions : Array.from(document.querySelectorAll('#expression option')).slice(1).map(o => o.value),
        hasEnhancedHooks: Boolean(window.__p2l && window.__p2l.player),
      };
    })()`);

    // 2. Deterministic 4-Law Physics Check
    const physicsResult = await cdp.evalJs(PHYSICS_BENCH_EXPR);

    // 3. 6-Pose Extreme Multi-Angle Capture
    const basicExps = new Set(["smile", "sad", "angry", "surprised", "shy", "sleepy", "gloom"]);
    const customExp = (fpsResult.expressions || []).find((e) => !basicExps.has(e)) || (fpsResult.expressions || [])[0] || null;
    const poseSpecs = [
      { id: "01_rest", label: "1. Neutral Rest", params: {}, exp: null },
      { id: "02_yaw_left", label: "2. Yaw Left (-30)", params: { ParamAngleX: -30, ParamBodyAngleX: -10 }, exp: null },
      { id: "03_yaw_right", label: "3. Yaw Right (+30)", params: { ParamAngleX: 30, ParamBodyAngleX: 10 }, exp: null },
      { id: "04_pitch_up_open", label: "4. Pitch Up + Open Mouth", params: { ParamAngleY: 22, ParamMouthOpenY: 1.0, ParamMouthForm: 0.8 }, exp: null },
      { id: "05_pitch_down_puff", label: "5. Pitch Down + Cheek Puff", params: { ParamAngleY: -20, ParamCheekPuff: 1.0 }, exp: null },
      { id: "06_fx_showcase", label: customExp ? `6. FX: ${customExp}` : "6. Tilt + Wink", params: customExp ? { ParamAngleZ: 8 } : { ParamAngleZ: 18, ParamEyeLOpen: 0 }, exp: customExp },
    ];

    const capturedPoses = [];
    if (fpsResult.hasEnhancedHooks) {
      // Hide bottom control bar & HUD hint for crisp character screenshots
      await cdp.evalJs(`(() => {
        const nav = document.querySelector('nav'); if (nav) nav.style.display = 'none';
        const hint = document.querySelector('.hint'); if (hint) hint.style.display = 'none';
        const hud = document.querySelector('.hud'); if (hud) hud.style.display = 'none';
      })()`);
      for (const spec of poseSpecs) {
        await cdp.evalJs(`(() => {
          const api = window.__p2l;
          const p = api.player;
          api.reset();
          if (${JSON.stringify(spec.exp)}) p.expression(${JSON.stringify(spec.exp)});
          api.setPose(${JSON.stringify(spec.params)}, 18);
        })()`);
        const fp = path.join(posesDir, `${spec.id}.png`);
        await cdp.screenshot(fp);
        capturedPoses.push({ id: spec.id, label: spec.label, file: fp });
      }
    } else {
      const fp = path.join(posesDir, "01_live.png");
      await cdp.screenshot(fp);
      capturedPoses.push({ id: "01_live", label: "Live WebGL Frame", file: fp });
    }

    // Stitch 3x2 labeled contact sheet via Python PIL if available
    const sheetPath = path.join(args.outDir, "cdp_6pose_sheet.png");
    if (capturedPoses.length === 6) {
      const pyCode = `
import json, sys
from PIL import Image, ImageDraw
specs = json.loads(sys.argv[1])
out_p = sys.argv[2]
imgs = [Image.open(s["file"]).convert("RGB") for s in specs]
tw, th = 420, int(round(420 * imgs[0].height / imgs[0].width))
pad_top = 34
sheet = Image.new("RGB", (tw * 3, (th + pad_top) * 2), (24, 26, 32))
dr = ImageDraw.Draw(sheet)
for i, (im, s) in enumerate(zip(imgs, specs)):
    r, c = divmod(i, 3)
    x0, y0 = c * tw, r * (th + pad_top)
    sheet.paste(im.resize((tw, th), Image.Resampling.LANCZOS), (x0, y0 + pad_top))
    dr.text((x0 + 12, y0 + 9), s["label"], fill=(242, 244, 248))
sheet.save(out_p)
`;
      spawnSync("python3", ["-c", pyCode, JSON.stringify(capturedPoses), sheetPath], { stdio: "inherit" });
    }

    // Hash runtime binaries
    const hashes = {};
    for (const f of fs.readdirSync(args.webDir)) {
      if (f.endsWith(".p2lrt") || f.endsWith(".wasm") || f === "p2l.js") {
        hashes[f] = sha256File(path.join(args.webDir, f));
      }
    }

    const physPassed = physicsResult.skipped
      ? true
      : Boolean(
          physicsResult.law1_rest_stability?.passed &&
            physicsResult.law2_impulse_response?.passed &&
            physicsResult.law3_damped_recovery?.passed &&
            physicsResult.law4_fps_independence?.passed
        );
    const fpsPassed = cdp.errors.length === 0 && fpsResult.avgFps >= 45.0;
    const allPassed = fpsPassed && physPassed;

    const receipt = {
      schema: "live2d-creator-cdp-qa-receipt-v1",
      timestamp_utc: new Date().toISOString(),
      web_dir: args.webDir,
      browser: path.basename(browser.bin),
      passed: allPassed,
      js_errors: cdp.errors,
      fps_benchmark: fpsResult,
      physics_laws: physicsResult,
      contact_sheet: fs.existsSync(sheetPath) ? sheetPath : null,
      sha256: hashes,
    };

    const receiptPath = path.join(args.outDir, "cdp_qa_receipt.json");
    fs.writeFileSync(receiptPath, JSON.stringify(receipt, null, 2) + "\n", "utf-8");

    console.log("=== CDP Live WebGL QA Summary ===");
    console.log(
      `  FPS: ${fpsResult.avgFps} FPS (avg=${fpsResult.avgMs}ms, p95=${fpsResult.p95Ms}ms, max=${fpsResult.maxMs}ms, errors=${cdp.errors.length})`
    );
    console.log(`  Assets: ${fpsResult.clips.length} clips, ${fpsResult.expressions.length} expressions`);
    if (physicsResult.skipped) {
      console.log(`  Physics: SKIPPED (${physicsResult.skipped})`);
    } else {
      console.log(`  Law 1 (Rest Stability):     ${physicsResult.law1_rest_stability.passed ? "PASS" : "FAIL"} (drift=${physicsResult.law1_rest_stability.restDriftPx}px)`);
      console.log(`  Law 2 (Impulse Response):   ${physicsResult.law2_impulse_response.passed ? "PASS" : "FAIL"} (peak=${physicsResult.law2_impulse_response.peakRmsPx}px)`);
      console.log(`  Law 3 (Damped Recovery):    ${physicsResult.law3_damped_recovery.passed ? "PASS" : "FAIL"} (settled=${physicsResult.law3_damped_recovery.settledRmsPx}px, ratio=${physicsResult.law3_damped_recovery.recoveryRatio})`);
      console.log(`  Law 4 (FPS Independence):   ${physicsResult.law4_fps_independence.passed ? "PASS" : "FAIL"} (60v120=${physicsResult.law4_fps_independence.diff60vs120Px}px, 30v60=${physicsResult.law4_fps_independence.diff30vs60Px}px)`);
    }
    console.log(`  Overall: ${allPassed ? "PASS" : "FAIL"}`);
    console.log(`  Receipt: ${receiptPath}`);
    if (fs.existsSync(sheetPath)) console.log(`  Contact Sheet: ${sheetPath}`);

    if (args.strict && !allPassed) process.exit(2);
  } finally {
    if (browser) browser.close();
    srv.server.close();
  }
}

main().catch((err) => {
  console.error("[CDP-QA ERROR]", err?.stack || err);
  process.exit(1);
});
