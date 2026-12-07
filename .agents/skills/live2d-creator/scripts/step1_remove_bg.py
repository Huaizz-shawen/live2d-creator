#!/usr/bin/env python3
"""
Step 1: Clean anime portrait matting (`step1_remove_bg.py`).

Supports three production paths:
  1. Native transparent RGBA pass-through: if the input PNG already contains an
     authentic alpha channel (e.g. direct transparent-background generation),
     preserves alpha cleanly and strips tiny exterior dust specks.
  2. BiRefNet-HR Neural Matting (`--matte <matte.png>` or `--remote-birefnet`):
     Applies a 2048px `ZhengPeng7/BiRefNet_HR-matting` soft grayscale matte with
     white-background fringe color decontamination (`(C - (1 - a) * 255) / a`),
     preserving flyaway hair, sheer sleeves, and enclosed hair/ribbon/hand pockets
     while keeping interior white clothing, eyewhites, and teeth 100% opaque.
  3. Zero-GPU White-Background Rule Fallback (default when no `--matte` given):
     Border-connected flood fill + smart enclosed hair/arm-gap pocket detection +
     2px boundary anti-aliased alpha decontamination.
"""
from __future__ import annotations

import argparse
import subprocess
from pathlib import Path
import numpy as np
from PIL import Image
from scipy import ndimage


def _save_checkerboard_preview(rgb: np.ndarray, alpha: np.ndarray, preview_path: Path) -> None:
    h, w = alpha.shape
    preview_path.parent.mkdir(parents=True, exist_ok=True)
    cb = np.zeros((h, w, 3), dtype=np.uint8)
    yy, xx = np.indices((h, w))
    odd = ((yy // 24) + (xx // 24)) % 2 == 1
    cb[~odd] = (40, 140, 90)
    cb[odd] = (30, 110, 70)
    a3 = alpha[..., None]
    comp_img = np.round(rgb * a3 + cb.astype(np.float32) * (1.0 - a3)).clip(0, 255).astype(np.uint8)
    Image.fromarray(comp_img, mode="RGB").save(preview_path)
    print(f"Saved QA preview: {preview_path}")


def _decontaminate_white_fringe(
    rgb: np.ndarray,
    alpha: np.ndarray,
    bg_lum_thresh: float = 225.0,
    min_alpha: float = 0.03,
) -> tuple[np.ndarray, np.ndarray]:
    """Un-premultiply semi-transparent exterior fringe pixels blended against white."""
    out_rgb = rgb.astype(np.float32).copy()
    out_a = alpha.astype(np.float32).copy()

    # Zero out near-invisible dust
    dust = out_a < min_alpha
    out_a[dust] = 0.0
    out_rgb[dust] = 0.0

    # Decontaminate semi-transparent transition pixels against pure white (#FFFFFF)
    semi = (out_a >= min_alpha) & (out_a < 0.98)
    if np.any(semi):
        a_s = out_a[semi][..., None]
        c_s = out_rgb[semi]
        # Solve C_obs = a * C_fg + (1 - a) * 255 -> C_fg = (C_obs - (1 - a) * 255) / a
        unmixed = np.clip((c_s - (1.0 - a_s) * 255.0) / np.maximum(a_s, 0.08), 0.0, 255.0)
        # Only pull toward unmixed where pixel is noticeably bright/white-contaminated
        blend_w = np.clip((c_s.min(axis=1, keepdims=True) - (bg_lum_thresh - 80.0)) / 80.0, 0.25, 1.0)
        out_rgb[semi] = c_s * (1.0 - blend_w) + unmixed * blend_w

    # Snap solid core pixels cleanly to 1.0
    out_a[out_a >= 0.985] = 1.0
    return out_rgb, out_a


def _apply_birefnet_matte(
    im_rgb: Image.Image,
    matte_path: Path,
    protect_interior: bool = True,
) -> tuple[np.ndarray, np.ndarray]:
    w, h = im_rgb.size
    rgb = np.array(im_rgb, dtype=np.float32)
    matte_im = Image.open(matte_path).convert("L")
    if matte_im.size != (w, h):
        matte_im = matte_im.resize((w, h), Image.Resampling.LANCZOS)
    alpha = np.array(matte_im, dtype=np.float32) / 255.0

    # Keep only the main character + nearby substantial islands; remove isolated exterior dust (< 80px)
    fg_bin = alpha >= 0.15
    lbl, n_cc = ndimage.label(fg_bin)
    if n_cc > 1:
        counts = np.bincount(lbl.ravel())
        counts[0] = 0
        main_area = int(counts.max())
        keep = counts >= max(80, int(main_area * 0.0005))
        keep[0] = False
        dust_mask = ~keep[lbl]
        alpha[dust_mask] = 0.0

    # Protect deep interior opaque pixels (e.g. pure white uniform / eyewhite / teeth)
    # that are surrounded by confident foreground so neural matting never punches soft holes
    if protect_interior:
        solid = alpha >= 0.85
        filled = ndimage.binary_fill_holes(solid)
        holes = filled & (~solid)
        if np.any(holes):
            hlbl, hn = ndimage.label(holes)
            for cid in range(1, hn + 1):
                comp = hlbl == cid
                area = int(comp.sum())
                # Only auto-heal tiny low-alpha dips inside white clothes/eyes; keep real background pockets (> 60px & alpha < 0.25)
                mean_a = float(alpha[comp].mean())
                if area < 60 or mean_a > 0.45:
                    alpha[comp] = np.maximum(alpha[comp], 0.99)

    rgb_clean, alpha_clean = _decontaminate_white_fringe(rgb, alpha)
    return rgb_clean, alpha_clean


def remove_white_bg(
    img_path: Path,
    out_rgba_path: Path,
    preview_path: Path | None = None,
    bg_threshold: int = 248,
    edge_soft_threshold: int = 230,
    matte_path: Path | None = None,
    remote_birefnet: bool = False,
    birefnet_size: int = 2048,
) -> None:
    src_im = Image.open(img_path)

    # Path 0: Native transparent RGBA input pass-through (if >5% pixels are already transparent)
    if matte_path is None and not remote_birefnet and src_im.mode == "RGBA":
        arr_rgba = np.array(src_im, dtype=np.uint8)
        alpha_raw = arr_rgba[:, :, 3].astype(np.float32) / 255.0
        trans_frac = float((alpha_raw < 0.05).mean())
        if trans_frac >= 0.05:
            rgb = arr_rgba[:, :, :3].astype(np.float32)
            rgb[alpha_raw < 0.02] = 0.0
            alpha_clean = np.where(alpha_raw < 0.02, 0.0, alpha_raw)
            out_rgba_path.parent.mkdir(parents=True, exist_ok=True)
            out = np.dstack([np.round(rgb).astype(np.uint8), np.round(alpha_clean * 255.0).astype(np.uint8)])
            Image.fromarray(out, mode="RGBA").save(out_rgba_path)
            print(
                f"Preserved native RGBA: {out_rgba_path} ({src_im.width}x{src_im.height}), "
                f"bg={trans_frac * 100:.1f}%"
            )
            if preview_path is not None:
                _save_checkerboard_preview(rgb, alpha_clean, preview_path)
            return

    # Optional Path 1: Remote BiRefNet-HR GPU matting
    if remote_birefnet and matte_path is None:
        matte_path = out_rgba_path.with_name(f"{out_rgba_path.stem}_birefnet_matte.png")
        script = Path(__file__).resolve().parent / "step1_birefnet_remote.sh"
        print(f"[Step 1] Invoking remote BiRefNet_HR-matting -> {matte_path} ...")
        subprocess.run(
            ["bash", str(script), str(img_path), str(matte_path), str(birefnet_size)],
            check=True,
        )

    im = src_im.convert("RGB")
    h, w = im.height, im.width

    if matte_path is not None:
        rgb, alpha = _apply_birefnet_matte(im, matte_path)
        out_rgba_path.parent.mkdir(parents=True, exist_ok=True)
        rgba = np.dstack([np.round(rgb).astype(np.uint8), np.round(alpha * 255.0).astype(np.uint8)])
        Image.fromarray(rgba, mode="RGBA").save(out_rgba_path)
        bg_pct = float((alpha < 0.05).mean() * 100.0)
        print(f"Saved BiRefNet-HR RGBA: {out_rgba_path} ({w}x{h}), bg={bg_pct:.1f}%")
        if preview_path is not None:
            _save_checkerboard_preview(rgb, alpha, preview_path)
        return

    # Path 2: Local zero-GPU white-background flood-fill + enclosed pocket detection
    arr = np.array(im, dtype=np.uint8)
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
        _save_checkerboard_preview(rgb, alpha, preview_path)


if __name__ == "__main__":
    p = argparse.ArgumentParser(
        description="Clean anime portrait matting (native RGBA / BiRefNet-HR matte / local white-bg fallback)."
    )
    p.add_argument("input", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--preview", type=Path, default=None)
    p.add_argument("--bg-threshold", type=int, default=248)
    p.add_argument("--matte", type=Path, default=None, help="Optional 8-bit BiRefNet-HR alpha matte PNG")
    p.add_argument(
        "--remote-birefnet",
        action="store_true",
        help="Automatically run step1_birefnet_remote.sh on $LIVE2D_GPU_HOST to generate --matte",
    )
    p.add_argument("--birefnet-size", type=int, default=2048, help="BiRefNet-HR inference size (default 2048)")
    args = p.parse_args()
    remove_white_bg(
        args.input,
        args.output,
        args.preview,
        bg_threshold=args.bg_threshold,
        matte_path=args.matte,
        remote_birefnet=args.remote_birefnet,
        birefnet_size=args.birefnet_size,
    )
