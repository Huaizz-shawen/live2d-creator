#!/usr/bin/env python3
"""
Reusable palette-adaptive & size-adaptive BanG-Dream-style open waving palm generator.
Generates a 4x-supersampled cel-shaded anime bishoujo open waving RIGHT hand
(palm facing camera, thumb on right side toward character's cheek) matching any
character's sampled skin/shadow/lineart colors and wrist/hand dimensions.
"""
from pathlib import Path
import cv2
import numpy as np
from PIL import Image


def cubic_bezier(p0, p1, p2, p3, n=32):
    t = np.linspace(0.0, 1.0, n, dtype=np.float32)[:, None]
    p0, p1, p2, p3 = (np.array(p, dtype=np.float32) for p in (p0, p1, p2, p3))
    return ((1 - t) ** 3) * p0 + 3 * ((1 - t) ** 2) * t * p1 + 3 * (1 - t) * (t ** 2) * p2 + (t ** 3) * p3


def chain_beziers(segments, n_per_seg=28):
    pts = []
    for i, seg in enumerate(segments):
        arr = cubic_bezier(*seg, n=n_per_seg)
        pts.append(arr if i == 0 else arr[1:])
    return np.vstack(pts)


def sample_hand_palette(hand_rgba: np.ndarray) -> dict[str, np.ndarray]:
    """Sample skin base, blush, cel shadow, and lineart colors from a character's resting hand RGBA."""
    a = hand_rgba[..., 3] > 180
    if int(a.sum()) < 80:
        return {
            "base":   np.array([255.0, 237.0, 229.0], dtype=np.float32),
            "blush":  np.array([248.0, 204.0, 204.0], dtype=np.float32),
            "mid_sh": np.array([236.0, 192.0, 193.0], dtype=np.float32),
            "line":   np.array([134.0,  96.0, 101.0], dtype=np.float32),
            "crease": np.array([208.0, 160.0, 162.0], dtype=np.float32),
        }
    rgb = hand_rgba[a, :3].astype(np.float32)
    lum = 0.299 * rgb[:, 0] + 0.587 * rgb[:, 1] + 0.114 * rgb[:, 2]

    def med_at(pct: float, fallback: np.ndarray) -> np.ndarray:
        v = float(np.percentile(lum, pct))
        m = np.abs(lum - v) <= 6.0
        return np.median(rgb[m], axis=0).astype(np.float32) if m.any() else fallback

    base = med_at(78, np.array([255.0, 237.0, 229.0], dtype=np.float32))
    mid_sh = med_at(28, base * np.array([0.92, 0.81, 0.84], dtype=np.float32))
    line = med_at(5, np.array([134.0, 96.0, 101.0], dtype=np.float32))
    blush = np.clip(base * np.array([0.97, 0.86, 0.89], dtype=np.float32), 0, 255)
    crease = np.clip(mid_sh * 0.88, 0, 255)
    return {"base": base, "blush": blush, "mid_sh": mid_sh, "line": line, "crease": crease}


def render_waving_hand_r(
    out_path: Path | None = None,
    palette: dict[str, np.ndarray] | None = None,
    scale: float = 1.0,
    ss: int = 4,
    wrist_width: float | None = None,
) -> tuple[np.ndarray, tuple[float, float]]:
    """
    Render upright waving RIGHT hand RGBA (palm facing camera, thumb on right).
    `scale` scales overall hand proportions (default 1.0 -> wrist ~42.5px, length ~157px).
    When `wrist_width` (exact perpendicular forearm width at wrist in px) is provided:
      1. Caps overall scale proportionally so slender-wristed/gloved characters never get giant palms;
      2. Smoothly tapers the lower wrist stem (y <= 32) so the wrist base matches `wrist_width` 1:1
         with a clean tucked fade inside the forearm sleeve/glove cuff (zero overhang or width step!).
    Returns (rgba_uint8, (wrist_cx, wrist_cy)).
    """
    pal = palette or sample_hand_palette(np.zeros((1, 1, 4), dtype=np.uint8))
    if wrist_width is not None and wrist_width > 8.0:
        # Proportionally cap palm scale to wrist thickness so fingers never overwhelm slender wrists
        scale = float(min(scale, (wrist_width / 42.5) * 1.15))
        scale = float(np.clip(scale, 0.52, 1.45))
        # Exact X-compression factor at y <= 0 so base wrist width == wrist_width * 0.96 (tucks cleanly inside cuff!)
        wrist_x_ratio = float(np.clip((wrist_width * 0.96) / (42.5 * scale), 0.55, 1.20))
    else:
        wrist_x_ratio = 1.0

    W = int(round(190 * scale))
    H = int(round(216 * scale))
    cx0, cy0 = 92.0 * scale, 186.0 * scale

    def _taper_x(pts_xy: np.ndarray) -> np.ndarray:
        if abs(wrist_x_ratio - 1.0) < 1e-3:
            return pts_xy
        p = pts_xy.copy()
        # Smoothstep blend from wrist_x_ratio at y <= 0 to 1.0 at y >= 38
        t = np.clip(p[:, 1] / 38.0, 0.0, 1.0)
        s = t * t * (3.0 - 2.0 * t)
        p[:, 0] *= wrist_x_ratio * (1.0 - s) + 1.0 * s
        return p

    def to_hi(pts_xy):
        p = _taper_x(pts_xy)
        out = np.empty_like(p, dtype=np.float32)
        out[:, 0] = (cx0 + p[:, 0] * scale) * ss
        out[:, 1] = (cy0 - p[:, 1] * scale) * ss
        return out

    # BanG Dream! inspired graceful tapered fanning bishoujo right palm
    outline_segs = [
        ((-21.0, -18), (-21.5, -4), (-24.5, 16), (-28.5, 38)),
        ((-28.5, 38), (-31.5, 52), (-33.0, 62), (-33.5, 70)),
        # Pinky
        ((-33.5, 70), (-39.5, 86), (-47.0, 102), (-50.5, 113)),
        ((-50.5, 113), (-52.2, 118.5), (-46.5, 121.0), (-43.2, 116.0)),
        ((-43.2, 116.0), (-37.5, 104), (-30.5, 89), (-24.5, 75)),
        ((-24.5, 75), (-23.2, 72.5), (-21.2, 73.0), (-20.8, 76.0)),
        # Ring
        ((-20.8, 76.0), (-24.5, 98), (-29.0, 123), (-30.2, 138)),
        ((-30.2, 138), (-30.8, 144.8), (-23.5, 146.2), (-21.8, 139.5)),
        ((-21.8, 139.5), (-18.2, 122), (-14.0, 99), (-10.5, 80)),
        ((-10.5, 80), (-9.2, 77.2), (-7.0, 77.2), (-6.2, 80.5)),
        # Middle
        ((-6.2, 80.5), (-6.5, 105), (-6.0, 133), (-4.5, 150)),
        ((-4.5, 150), (-3.8, 157.0), (3.6, 157.2), (4.5, 150.2)),
        ((4.5, 150.2), (5.8, 131), (6.5, 104), (7.5, 80.5)),
        ((7.5, 80.5), (8.5, 77.5), (10.8, 77.8), (11.8, 80.8)),
        # Index
        ((11.8, 80.8), (16.0, 102), (21.5, 125), (24.5, 139)),
        ((24.5, 139), (26.2, 145.8), (33.4, 143.8), (32.5, 136.8)),
        ((32.5, 136.8), (29.8, 117), (26.5, 93), (24.5, 70)),
        ((24.5, 70), (24.8, 60), (28.5, 56), (34.0, 60)),
        # Thumb (right side toward face)
        ((34.0, 60), (41.0, 65), (50.0, 72), (56.5, 78)),
        ((56.5, 78), (61.5, 82.5), (65.5, 76.5), (61.0, 70.0)),
        ((61.0, 70.0), (54.5, 61), (46.5, 49), (39.0, 36)),
        ((39.0, 36), (33.5, 24), (27.5, 12), (23.5, 0)),
        ((23.5, 0), (22.5, -6), (22.0, -12), (21.5, -18)),
        ((21.5, -18), (7.0, -20), (-7.0, -20), (-21.0, -18)),
    ]

    poly = chain_beziers(outline_segs, n_per_seg=28)
    poly_hi = to_hi(poly)

    mask_hi = np.zeros((H * ss, W * ss), dtype=np.uint8)
    cv2.fillPoly(mask_hi, [np.round(poly_hi).astype(np.int32)], 255, lineType=cv2.LINE_AA)
    alpha_f = cv2.GaussianBlur(mask_hi.astype(np.float32) / 255.0, (3, 3), 0.7)

    c_base, c_blush, c_mid_sh, c_line, c_crease = (
        pal["base"], pal["blush"], pal["mid_sh"], pal["line"], pal["crease"]
    )
    yy, xx = np.indices((H * ss, W * ss), dtype=np.float32)
    mx = (xx / ss - cx0) / max(scale, 1e-4)
    my = (cy0 - yy / ss) / max(scale, 1e-4)

    rgb = np.broadcast_to(c_base, (H * ss, W * ss, 3)).copy()

    # 1. Cuff cast shadow
    cuff_sh = np.clip((13.0 - my) / 15.0, 0.0, 1.0)
    rgb = rgb * (1.0 - 0.54 * cuff_sh[..., None]) + c_mid_sh * (0.54 * cuff_sh[..., None])

    # 2. Fingertip & palm pad sakura blush
    b_map = np.zeros((H * ss, W * ss), dtype=np.float32)
    for bx, by, rx, ry, st in [
        (-47.0, 114.0, 8.0, 12.0, 0.56), (-26.5, 139.0, 8.5, 14.0, 0.56),
        (  0.0, 151.0, 8.5, 15.0, 0.56), ( 28.5, 137.0, 8.5, 14.0, 0.56),
        ( 58.0,  75.0, 9.5, 12.0, 0.52), (-22.0,  46.0, 14.0, 20.0, 0.30),
        ( 22.0,  34.0, 15.0, 20.0, 0.30),
    ]:
        b_map = np.maximum(b_map, np.exp(-(((mx - bx) / rx) ** 2 + ((my - by) / ry) ** 2)) * st)
    rgb = rgb * (1.0 - b_map[..., None]) + c_blush * b_map[..., None]

    # 3. Soft palm hollow & webbing shading
    hollow = np.exp(-(((mx - 0.0) / 16.0) ** 2 + ((my - 50.0) / 15.0) ** 2)) * 0.30
    web_sh = (
        np.exp(-(((mx + 22.5) / 5.5) ** 2 + ((my - 74.0) / 6.5) ** 2)) +
        np.exp(-(((mx +  8.5) / 5.5) ** 2 + ((my - 78.5) / 6.5) ** 2)) +
        np.exp(-(((mx -  9.5) / 5.5) ** 2 + ((my - 78.5) / 6.5) ** 2)) +
        np.exp(-(((mx - 27.5) / 8.5) ** 2 + ((my - 58.0) / 9.5) ** 2))
    ) * 0.44
    dist_in = cv2.distanceTransform(mask_hi, cv2.DIST_L2, 5) / float(ss * max(scale, 1e-4))
    edge_sh = np.clip((3.2 - dist_in) / 3.2, 0.0, 1.0) * 0.18
    sh_total = np.clip(hollow + web_sh + edge_sh, 0.0, 0.65)
    rgb = rgb * (1.0 - sh_total[..., None]) + c_mid_sh * sh_total[..., None]

    hi_pad = np.exp(-(((mx - 20.0) / 11.0) ** 2 + ((my - 28.0) / 14.0) ** 2)) * 0.45
    hi_col = np.clip(c_base * 1.04, 0, 255)
    rgb = rgb * (1.0 - hi_pad[..., None]) + hi_col * hi_pad[..., None]

    # 4. Minimal curved palm accents
    crease_layer = np.zeros((H * ss, W * ss), dtype=np.float32)
    for pts_m, thick, strength in [
        (cubic_bezier((11, 28), (14, 42), (20, 50), (30, 55), n=28), 1.1, 0.52),
        (cubic_bezier((-14, 56), (-4, 59), (5, 59), (14, 57), n=24), 0.9, 0.36),
    ]:
        tmp = np.zeros((H * ss, W * ss), dtype=np.uint8)
        cv2.polylines(tmp, [np.round(to_hi(pts_m)).astype(np.int32)], False, 255,
                      max(1, int(round(thick * scale * ss))), lineType=cv2.LINE_AA)
        crease_layer = np.maximum(crease_layer, cv2.GaussianBlur(tmp.astype(np.float32) / 255.0, (5, 5), 1.0) * strength)
    crease_layer *= alpha_f
    rgb = rgb * (1.0 - crease_layer[..., None]) + c_crease * crease_layer[..., None]

    # 5. Whisper-crisp anime outer lineart
    line_mask = np.zeros((H * ss, W * ss), dtype=np.uint8)
    outer_pts = chain_beziers(outline_segs[:-1], n_per_seg=28)
    cv2.polylines(line_mask, [np.round(to_hi(outer_pts)).astype(np.int32)], False, 255,
                  max(2, int(round(1.12 * scale * ss))), lineType=cv2.LINE_AA)
    line_f = cv2.GaussianBlur(line_mask.astype(np.float32) / 255.0, (3, 3), 0.55)
    # Soft bottom-edge alpha feather over y = -19..-10 so wrist tucks seamlessly inside forearm cuff
    wrist_fade = np.clip((my + 19.0) / 8.0, 0.0, 1.0)
    final_a = np.clip(np.maximum(alpha_f, line_f * 0.90), 0.0, 1.0) * wrist_fade
    rgb = rgb * (1.0 - 0.86 * line_f[..., None]) + c_line * (0.86 * line_f[..., None])

    hi = np.zeros((H * ss, W * ss, 4), dtype=np.float32)
    hi[..., :3] = rgb * final_a[..., None]
    hi[..., 3] = final_a * 255.0
    lo = hi.reshape(H, ss, W, ss, 4).mean(axis=(1, 3))
    a_lo = np.clip(lo[..., 3], 0.0, 255.0)
    out = np.zeros((H, W, 4), dtype=np.uint8)
    nz = a_lo > 2.0
    out[nz, :3] = np.clip(np.round(lo[nz, :3] / (a_lo[nz, None] / 255.0)), 0, 255).astype(np.uint8)
    out[nz, 3] = np.round(a_lo[nz]).astype(np.uint8)

    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(out, "RGBA").save(out_path)
    return out, (cx0, cy0)
