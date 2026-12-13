// Lightweight lazy-loaded MediaPipe Face Landmarker -> P2LPlayer parameter bridge.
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
      mo: 0, mf: 0, mx: 0, mf7: 0,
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

        // BV1tjn66jEub 3x3x3 Eyebrow-Driven Cat/Nunu Mouth (`BrowY -> ParamMouthForm7`, with 0.12 deadzone!)
        const browAvg = 0.5 * (s.bl + s.br);
        const mf7Target = browAvg > 0.12
          ? clamp((browAvg - 0.12) / 0.30, 0, 1)
          : (browAvg < -0.12 ? -clamp((-browAvg - 0.12) / 0.30, 0, 1) : 0);
        s.mf7 = lerp(s.mf7, mf7Target, 0.28);
        const cpLinked = Math.max(s.cp, clamp((-s.mf7 - 0.30) / 0.70, 0, 1) * 0.45);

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
        p.setParameter("ParamMouthForm7", s.mf7);
        p.setParameter("ParamMouthX", s.mx);
        p.setParameter("ParamCheekPuff", cpLinked);
      }
    }
    this.raf = requestAnimationFrame(() => this._loop());
  }
}
