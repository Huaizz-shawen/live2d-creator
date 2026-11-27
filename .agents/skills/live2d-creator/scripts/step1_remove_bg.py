#!/usr/bin/env python3
"""
Step 1: Clean anime white-background matting (`step1_remove_bg.py`).
Uses border-connected flood fill + smart enclosed hair/arm-gap pocket detection
+ 2px boundary anti-aliased alpha decontamination so interior white clothing
(e.g. white sailor uniform, eyewhite, teeth) stays 100% opaque.
"""
import argparse
from pathlib import Path
import numpy as np
from PIL import Image
from scipy import ndimage


def remove_white_bg(
    img_path: Path,
    out_rgba_path: Path,
    preview_path: Path | None = None,
    bg_threshold: int = 248,
    edge_soft_threshold: int = 230,
) -> None:
    im = Image.open(img_path).convert("RGB")
    arr = np.array(im, dtype=np.uint8)
    h, w, _ = arr.shape

    min_ch = arr.min(axis=2)
    is_near_white = min_ch >= bg_threshold

    # 1. Border-connected flood fill
    lbl, _ = ndimage.label(is_near_white)
    border_labels = set(lbl[0, :]) | set(lbl[-1, :]) | set(lbl[:, 0]) | set(lbl[:, -1])
    border_labels.discard(0)
    bg_mask = np.isin(lbl, list(border_labels))

    # 2. Smart enclosed pure-white pocket removal (hair/ribbon gaps & cupped-hand gaps; never white clothes or eyes/teeth!)
    pw = min_ch >= 250
    pw_lbl, pw_n = ndimage.label(pw & (~bg_mask))
    if pw_n > 0:
        luma = arr.mean(axis=2)
        struct = ndimage.generate_binary_structure(2, 2)
        for comp_id in range(1, pw_n + 1):
            comp = pw_lbl == comp_id
            area = int(comp.sum())
            if area < 25 or area > 20000:
                continue
            ys, xs = np.where(comp)
            y0, y1 = max(0, ys.min() - 6), min(h, ys.max() + 7)
            x0, x1 = max(0, xs.min() - 6), min(w, xs.max() + 7)
            sub_comp = comp[y0:y1, x0:x1]
            sub_ring = ndimage.binary_dilation(sub_comp, structure=struct, iterations=5) & (~sub_comp)
            sub_luma = luma[y0:y1, x0:x1]
            sub_rgb = arr[y0:y1, x0:x1]
            ring_luma = sub_luma[sub_ring]
            non_white = ring_luma < 238
            if non_white.sum() < 10:
                continue
            dark_frac = float((ring_luma[non_white] < 145).mean())
            ring_rgb = sub_rgb[sub_ring][non_white]
            has_dark_border = float((ring_luma[non_white] < 130).mean())
            cy, cx = float(ys.mean()), float(xs.mean())
            in_face_features = (0.16 * h < cy < 0.30 * h) and (0.40 * w < cx < 0.60 * w)
            in_upper_hair_zone = (cy < 0.38 * h) and (not in_face_features)
            in_hand_zone = (cy > 0.72 * h) and (cx < 0.34 * w or cx > 0.66 * w)
            rr = ring_rgb[:, 0].astype(np.float32)
            gg = ring_rgb[:, 1].astype(np.float32)
            bb = ring_rgb[:, 2].astype(np.float32)
            skin_frac = float(((rr > 175) & (gg > 130) & ((rr - bb) >= 14) & ((rr - bb) <= 75)).mean())
            warm_or_dark_frac = float((((rr - bb) >= 12) | (ring_luma[non_white] < 145)).mean())
            if not in_face_features and (
                (area >= 400 and dark_frac >= 0.60)
                or (dark_frac >= 0.85 and has_dark_border >= 0.65)
                or (in_upper_hair_zone and area >= 45 and dark_frac >= 0.45 and warm_or_dark_frac >= 0.85)
                or (in_hand_zone and 30 <= area <= 5000 and skin_frac >= 0.25 and (skin_frac + dark_frac) >= 0.78)
            ):
                bg_mask |= comp
                bg_mask |= ndimage.binary_dilation(comp, iterations=2) & is_near_white
                print(f"  Removed enclosed pocket: area={area}, bbox=({xs.min()},{ys.min()},{xs.max()},{ys.max()})")

    alpha = np.where(bg_mask, 0.0, 1.0).astype(np.float32)

    # 3. 2px anti-aliased fringe decontamination
    dil = ndimage.binary_dilation(bg_mask, structure=ndimage.generate_binary_structure(2, 2), iterations=2)
    fringe = dil & (~bg_mask)
    rgb = arr.astype(np.float32)
    for y, x in zip(*np.where(fringe)):
        c = rgb[y, x]
        mc = float(c.min())
        if mc > edge_soft_threshold:
            a = float(np.clip((255.0 - mc) / (255.0 - edge_soft_threshold), 0.0, 1.0))
            alpha[y, x] = a
            if a > 0.05:
                rgb[y, x] = np.clip((c - (1.0 - a) * 255.0) / a, 0, 255)
            else:
                alpha[y, x] = 0.0
                rgb[y, x] = 0.0

    rgb[alpha == 0.0] = 0.0
    out_rgba_path.parent.mkdir(parents=True, exist_ok=True)
    rgba = np.dstack([np.round(rgb).astype(np.uint8), np.round(alpha * 255.0).astype(np.uint8)])
    Image.fromarray(rgba, mode="RGBA").save(out_rgba_path)
    print(f"Saved RGBA: {out_rgba_path} ({w}x{h}), bg={bg_mask.mean()*100:.1f}%")

    if preview_path is not None:
        preview_path.parent.mkdir(parents=True, exist_ok=True)
        cb = np.zeros((h, w, 3), dtype=np.uint8)
        yy, xx = np.indices((h, w))
        odd = ((yy // 24) + (xx // 24)) % 2 == 1
        cb[~odd] = (40, 140, 90)
        cb[odd] = (30, 110, 70)
        a3 = alpha[..., None]
        comp_img = np.round(rgb * a3 + cb.astype(np.float32) * (1.0 - a3)).astype(np.uint8)
        Image.fromarray(comp_img, mode="RGB").save(preview_path)
        print(f"Saved QA preview: {preview_path}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Remove white background from anime front portrait.")
    p.add_argument("input", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--preview", type=Path, default=None)
    p.add_argument("--bg-threshold", type=int, default=248)
    args = p.parse_args()
    remove_white_bg(args.input, args.output, args.preview, bg_threshold=args.bg_threshold)
