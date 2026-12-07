#!/usr/bin/env python3
"""
Step 3: Character-Agnostic Commercial Live2D Layout Builder (`step3_build_layout.py`).
Converts a See-through decomposed PSD directly into a commercial-grade `psd2live-layout` v1
bundle + separately-staged articulated arm/elbow/hand/tongue parts for `layer_import_images`:

  - Auto-fixes stray neck/collar seam on topwear
  - Optional hanging scarf/tie extraction (`--ribbon auto|off`) with smooth blouse inpainting
  - Independent eye highlight separation + iris inpainting (`eye.highlight`)
  - Front hair center / side-l / side-r soft root split + bilateral legwear split
  - 3-layer mouth split (`mouth` cavity + `tongue` + `tooth-t`) + proportional "丁香小舌" petite tongue
  - Auto-detection of BOTH arms' shoulder, elbow, wrist, sleeve radius, sleeve fill/shade/outline colors,
    and hand skin palette (with optional `--joints-override joints.json`)
  - Crisp outlined rounded elbow caps + half-angle inner-crook fold patches + 3-segment right arm
    with BanG-Dream-style palette-matched front-facing open waving palm!
  - Outputs visual QA debug sheets in `<out_dir>/debug/` for quick inspection before rigging.
"""
import argparse
import json
import math
import sys
from pathlib import Path
import cv2
import numpy as np
from PIL import Image, ImageDraw
from psd_tools import PSDImage
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hand_generator import render_waving_hand_r, sample_hand_palette


def flatten_layers(node):
    for layer in node:
        if layer.is_group():
            yield from flatten_layers(layer)
        else:
            yield layer


def clean_alpha_dust(rgba: np.ndarray, min_area: int = 8) -> np.ndarray:
    out = rgba.copy()
    mask = out[..., 3] > 6
    lbl, n = ndimage.label(mask)
    if n > 1:
        counts = np.bincount(lbl.ravel())
        tiny = counts < min_area
        tiny[0] = True
        remove = tiny[lbl]
        out[remove, 3] = 0
        out[remove, :3] = 0
    return out


def tight_crop(full_rgba: np.ndarray, pad: int = 2) -> tuple[np.ndarray, dict] | None:
    h, w = full_rgba.shape[:2]
    ys, xs = np.where(full_rgba[..., 3] > 2)
    if len(ys) == 0:
        return None
    x0 = max(0, int(xs.min()) - pad)
    y0 = max(0, int(ys.min()) - pad)
    x1 = min(w, int(xs.max()) + 1 + pad)
    y1 = min(h, int(ys.max()) + 1 + pad)
    return full_rgba[y0:y1, x0:x1], {"left": x0, "top": y0, "width": x1 - x0, "height": y1 - y0}


def auto_split_topwear_back_collar(
    top_full: np.ndarray, neck_full: np.ndarray
) -> tuple[np.ndarray, np.ndarray | None]:
    """
    Detect and split a See-through baked-in shaded-gray inner back-collar overlapping `neck`
    (common on collared shirts, cardigans, suits, and high cross-collar Guofeng robes).

    Returns `(topwear_front, collar_back_or_None)`:
      - When >= 400 contiguous low-chroma shaded-gray pixels overlap the neck center inside `topwear`,
        extracts them into `collar_back` (to be placed strictly BEHIND `neck`, with warm collarbone
        skin fill below the neck base) and clears the neck hole in `topwear_front` while preserving
        front collar flaps, ties, and red/colored neck cords 100% opaque!
      - Safe no-op (`return top_full, None`) for open-collar outfits where `topwear` is already clear.
    """
    nys, nxs = np.where(neck_full[..., 3] > 40)
    if len(nys) == 0:
        return top_full, None
    h, w = top_full.shape[:2]
    nx0, nx1 = int(nxs.min()), int(nxs.max())
    ny0, ny1 = int(nys.min()), int(nys.max())
    ncx = 0.5 * (nx0 + nx1)
    nw = max(1.0, float(nx1 - nx0))

    yy, xx = np.indices((h, w))
    rgb = top_full[..., :3].astype(np.float32)
    a = top_full[..., 3]
    lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    chroma = rgb.max(axis=2) - rgb.min(axis=2)

    collar_zone = (
        (xx >= nx0 - 16) & (xx <= nx1 + 16) & (yy >= ny0 - 12) & (yy <= ny1 + 14)
    )
    # Shaded inner back-collar is low-chroma mid/light gray (never skin or bright colored cord/tie)
    is_gray_inner = (
        collar_zone & (a > 40) & (lum >= 105.0) & (lum <= 232.0) & (chroma <= 32.0)
    )
    lbl, n = ndimage.label(is_gray_inner)
    if n == 0:
        return top_full, None

    seed_zone = (np.abs(xx - ncx) <= 0.35 * nw) & (yy >= ny0) & (yy <= ny1) & is_gray_inner
    seed_labels = [int(v) for v in np.unique(lbl[seed_zone]) if v > 0]
    back_collar = np.zeros((h, w), dtype=bool)
    for lid in seed_labels:
        comp = lbl == lid
        if int(comp.sum()) >= 400:
            back_collar |= comp
    if int(back_collar.sum()) < 400:
        return top_full, None

    # Expand 2px only into dark inner collar rim / low-chroma border (never eating colored cords!)
    rim_cand = collar_zone & (a > 20) & (chroma <= 40.0) & (lum <= 236.0)
    back_collar_dil = back_collar | (ndimage.binary_dilation(back_collar, iterations=2) & rim_cand)

    collar_back = np.zeros_like(top_full)
    collar_back[back_collar_dil] = top_full[back_collar_dil]

    # Sample warm collarbone skin from lower 25% of neck_full to prevent white gaps on head tilt
    low_neck = (neck_full[..., 3] > 180) & (yy >= ny0 + int(0.70 * (ny1 - ny0))) & (np.abs(xx - ncx) <= 0.30 * nw)
    if low_neck.any():
        skin_rgb = np.median(neck_full[low_neck, :3], axis=0).astype(np.uint8)
        v_fill = (
            (np.abs(xx - ncx) <= 0.38 * nw)
            & (yy >= ny1 - 14)
            & (yy <= min(h - 1, ny1 + 22))
            & (collar_back[..., 3] < 200)
            & (top_full[..., 3] > 20)
        )
        collar_back[v_fill, :3] = skin_rgb
        collar_back[v_fill, 3] = 255

    # Clear the gray back-collar opening + its upper dark rim cleanly from front topwear (keep front flaps & colored cords!)
    front_top = top_full.copy()
    # Include the upper dark inner collar outline (above lower collar V) so no stray dark arch floats across the neck!
    upper_dark_rim = back_collar_dil & (~back_collar) & (yy <= ny0 + int(0.68 * (ny1 - ny0))) & (lum <= 195.0) & (chroma <= 38.0)
    clear_mask = back_collar | upper_dark_rim
    eroded = ndimage.binary_erosion(clear_mask, iterations=1)
    edge = clear_mask & (~eroded)
    front_top[eroded, 3] = 0
    front_top[eroded, :3] = 0
    front_top[edge, 3] = (front_top[edge, 3].astype(np.float32) * 0.15).astype(np.uint8)
    print(f"  [COLLAR] Auto-split gray back-collar ({int(back_collar.sum())} px) behind neck!")
    return front_top, collar_back


def recover_dropped_accessories(
    raw_layers: list[tuple[str, np.ndarray, float]],
    by_name: dict[str, np.ndarray],
    ref_pad: np.ndarray,
    collar_back: np.ndarray | None = None,
) -> None:
    """
    Compare pixel-aligned `ref_pad` against the See-through composite to automatically recover:
      A) Dropped exterior accessories (hairpins, hair ribbons, ahoge, ornaments) -> composited onto `back hair`
         (or `topwear` if below the neck).
      B) Erased saturated torso accessories (e.g. wine gourd upper neck, brooches, badges) that See-through
         painted over with flat white/neutral clothing -> composited onto `topwear`.
    Safe no-op when See-through already preserved all accessories!
    """
    h, w = ref_pad.shape[:2]
    comp = np.zeros((h, w, 4), dtype=np.float32)

    def over(dst: np.ndarray, src_u8: np.ndarray) -> np.ndarray:
        sa = src_u8[..., 3:4].astype(np.float32) / 255.0
        srgb = src_u8[..., :3].astype(np.float32)
        da = dst[..., 3:4]
        oa = sa + da * (1.0 - sa)
        safe_oa = np.maximum(oa, 1e-5)
        orgb = (srgb * sa + dst[..., :3] * da * (1.0 - sa)) / safe_oa
        out = np.concatenate([orgb, oa], axis=2)
        out[oa[..., 0] < 1e-4] = 0.0
        return out

    if collar_back is not None:
        comp = over(comp, collar_back)
    for _, full, _ in raw_layers:
        comp = over(comp, full)

    comp_a = comp[..., 3] * 255.0
    comp_rgb = comp[..., :3]
    ref_rgb = ref_pad[..., :3].astype(np.float32)
    ref_a = ref_pad[..., 3].astype(np.float32)

    # Determine neck vertical split line & arm exclusion masks
    neck_y1 = int(h * 0.35)
    if "neck" in by_name:
        nys = np.where(by_name["neck"][..., 3] > 40)[0]
        if len(nys) > 0:
            neck_y1 = int(nys.max())
    arm_mask = np.zeros((h, w), dtype=bool)
    for ak in ("handwear-l", "handwear-r", "arm-l", "arm-r"):
        if ak in by_name:
            arm_mask |= by_name[ak][..., 3] > 30
    arm_excl = ndimage.binary_dilation(arm_mask, iterations=6)

    def alpha_composite_inplace(target_u8: np.ndarray, patch_mask: np.ndarray, behind: bool = False) -> None:
        m = patch_mask & (ref_pad[..., 3] > 10)
        if not m.any():
            return
        sa = ref_pad[m, 3:4].astype(np.float32) / 255.0
        srgb = ref_pad[m, :3].astype(np.float32)
        da = target_u8[m, 3:4].astype(np.float32) / 255.0
        drgb = target_u8[m, :3].astype(np.float32)
        if behind:
            oa = da + sa * (1.0 - da)
            orgb = (drgb * da + srgb * sa * (1.0 - da)) / np.maximum(oa, 1e-5)
        else:
            oa = sa + da * (1.0 - sa)
            orgb = (srgb * sa + drgb * da * (1.0 - sa)) / np.maximum(oa, 1e-5)
        target_u8[m, :3] = np.clip(np.round(orgb), 0, 255).astype(np.uint8)
        target_u8[m, 3] = np.clip(np.round(oa[..., 0] * 255.0), 0, 255).astype(np.uint8)

    # Pass A: Dropped exterior alpha accessories (hairpin, hair ribbons, silhouette props)
    miss_a = (ref_a > 140.0) & (comp_a < 40.0)
    lbl, n = ndimage.label(miss_a)
    for cid in range(1, n + 1):
        m = lbl == cid
        area = int(m.sum())
        if area < 220:
            continue
        ys, xs = np.where(m)
        bw, bh = int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)
        if max(bw, bh) < 12:
            continue
        cy = float(ys.mean())
        patch = ndimage.binary_dilation(m, iterations=2) & (ref_a > 20.0)
        if cy < neck_y1 + 35 and "back hair" in by_name:
            alpha_composite_inplace(by_name["back hair"], patch, behind=True)
            print(f"  [RECOVER->back hair] exterior accessory area={area}, bbox=({xs.min()},{ys.min()},{xs.max()},{ys.max()})")
        elif cy >= neck_y1 + 35 and "topwear" in by_name and not (m & arm_excl).any():
            alpha_composite_inplace(by_name["topwear"], patch, behind=False)
            print(f"  [RECOVER->topwear] exterior accessory area={area}, bbox=({xs.min()},{ys.min()},{xs.max()},{ys.max()})")

    # Pass B: Erased saturated torso accessories (e.g. wine gourd neck on white robe)
    if "topwear" in by_name:
        top_u8 = by_name["topwear"]
        r_chr = ref_rgb.max(axis=2) - ref_rgb.min(axis=2)
        c_chr = comp_rgb.max(axis=2) - comp_rgb.min(axis=2)
        diff = np.linalg.norm(ref_rgb - comp_rgb, axis=2)
        yy = np.indices((h, w))[0]
        erased = (
            (yy >= neck_y1 + 15)
            & (~arm_excl)
            & (top_u8[..., 3] > 140)
            & (ref_a > 180.0)
            & (diff > 60.0)
            & (r_chr > 38.0)
            & (c_chr < 28.0)
        )
        lbl2, n2 = ndimage.label(erased)
        ref_lum = 0.299 * ref_rgb[..., 0] + 0.587 * ref_rgb[..., 1] + 0.114 * ref_rgb[..., 2]
        for cid in range(1, n2 + 1):
            m = lbl2 == cid
            area = int(m.sum())
            if area < 400:
                continue
            ys, xs = np.where(m)
            # Capture crisp dark outline + interior of the accessory cleanly
            m_fill = ndimage.binary_fill_holes(ndimage.binary_closing(m, iterations=2))
            outline = ndimage.binary_dilation(m_fill, iterations=4) & (ref_a > 40.0) & ((diff > 28.0) | (ref_lum < 125.0))
            patch = (m_fill | outline) & (~arm_excl)
            alpha_composite_inplace(top_u8, patch, behind=False)
            print(f"  [RECOVER->topwear] erased torso accessory area={area}, bbox=({xs.min()},{ys.min()},{xs.max()},{ys.max()})")


def fix_topwear_neck_seam(top_full: np.ndarray, neck_full: np.ndarray) -> np.ndarray:
    out = top_full.copy().astype(np.float32)
    nys, nxs = np.where(neck_full[..., 3] > 40)
    if len(nys) == 0:
        return top_full
    nx0, nx1 = int(nxs.min()), int(nxs.max())
    mid_x0, mid_x1 = nx0 + 4, nx1 - 4
    if mid_x1 <= mid_x0:
        return top_full
    sub_ys = np.where((out[:, mid_x0:mid_x1, 3] > 20).any(axis=1))[0]
    if len(sub_ys) == 0:
        return top_full
    top_y = int(sub_ys.min())
    h, w = out.shape[:2]
    yy, xx = np.indices((h, w))
    hw = np.clip(np.minimum((xx - (nx0 - 2)) / 6.0, ((nx1 + 2) - xx) / 6.0), 0.0, 1.0)
    vw = np.clip(((top_y + 21.0) - yy) / 6.0, 0.0, 1.0)
    out[..., 3] *= (1.0 - hw * vw)
    out[out[..., 3] < 1.0, :3] = 0.0
    return np.round(out).astype(np.uint8)


def extract_hanging_ribbon(top_full: np.ndarray) -> tuple[np.ndarray, np.ndarray | None]:
    """Auto-extract a dark hanging central tie/scarf on a bright blouse (safe no-op otherwise)."""
    ys, xs = np.where(top_full[..., 3] > 20)
    if len(ys) == 0:
        return top_full, None
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    tw = top_full[y0:y1, x0:x1].copy()
    th, tw_w = tw.shape[:2]
    rgb = tw[..., :3]
    a = tw[..., 3]
    luma = rgb.mean(axis=2)

    # Check if surrounding blouse is relatively bright (otherwise skip auto-extraction)
    ry0, ry1 = int(th * 0.488), int(th * 0.96)
    rx0, rx1 = int(tw_w * 0.34), int(tw_w * 0.66)
    side_blouse = (a > 120)
    side_blouse[:, rx0:rx1] = False
    side_blouse[:ry0, :] = False
    if int(side_blouse.sum()) < 500 or float(np.median(luma[side_blouse])) < 200.0:
        return top_full, None

    roi = np.zeros((th, tw_w), dtype=bool)
    roi[ry0:ry1, rx0:rx1] = True
    dark_seed = roi & (a > 120) & (luma < 175)
    lbl, n = ndimage.label(dark_seed)
    if n == 0:
        return top_full, None
    counts = np.bincount(lbl.ravel()); counts[0] = 0
    best = int(counts.argmax())
    if counts[best] < 2000:
        return top_full, None

    scarf_core = ndimage.binary_opening(ndimage.binary_fill_holes(lbl == best), iterations=1)
    scarf_core = ndimage.binary_fill_holes(scarf_core | (ndimage.binary_dilation(scarf_core, iterations=2) & dark_seed))
    scarf_core[: ry0 + 1, :] = False

    dil1 = ndimage.binary_dilation(scarf_core, iterations=1)
    scarf_alpha = np.where(scarf_core, 255.0, 0.0).astype(np.float32)
    fringe = dil1 & (~scarf_core) & roi & (a > 120)
    scarf_alpha[fringe] = np.clip((245.0 - luma[fringe]) / 120.0, 0.0, 1.0) * 255.0
    scarf_alpha[: ry0 + 1, :] = 0.0
    scarf_crop = tw.copy()
    scarf_crop[..., 3] = np.round(scarf_alpha).astype(np.uint8)
    scarf_crop[scarf_crop[..., 3] < 4] = 0

    s_ys, _ = np.where(scarf_core)
    if len(s_ys) == 0:
        return top_full, None
    inpaint_bool = ndimage.binary_dilation(scarf_core, iterations=4)
    for row_y in range(int(s_ys.min()) + 5, min(th - 6, int(s_ys.max()) + 6)):
        row_xs = np.where(scarf_core[row_y])[0]
        if len(row_xs) >= 2:
            xl, xr = int(row_xs.min()), int(row_xs.max())
            inpaint_bool[row_y, max(0, xl - 3) : min(tw_w, xr + 4)] |= (luma[row_y, max(0, xl - 3) : min(tw_w, xr + 4)] < 242)
    inpaint_bool[: ry0 + 2, :] = False
    inpaint_bool &= (a > 20)

    blouse_rgb = rgb.astype(np.float32).copy()
    for row_y in range(ry0 + 2, th - 2):
        mask_row = inpaint_bool[row_y]
        if not mask_row.any():
            continue
        m_xs = np.where(mask_row)[0]
        xl, xr = int(m_xs.min()), int(m_xs.max())
        l_samp = blouse_rgb[row_y, max(0, xl - 10) : max(1, xl - 2)]
        r_samp = blouse_rgb[row_y, min(tw_w - 1, xr + 3) : min(tw_w, xr + 11)]
        if len(l_samp) > 0 and len(r_samp) > 0:
            c_left = np.median(l_samp, axis=0)
            c_right = np.median(r_samp, axis=0)
            t = np.linspace(0.0, 1.0, xr - xl + 1, dtype=np.float32)[:, None]
            blouse_rgb[row_y, xl : xr + 1] = c_left[None, :] * (1.0 - t) + c_right[None, :] * t

    soft_m = cv2.GaussianBlur(inpaint_bool.astype(np.float32), (11, 11), 0)[..., None]
    smooth_rgb = cv2.GaussianBlur(blouse_rgb, (11, 11), 0)
    final_rgb = rgb.astype(np.float32) * (1.0 - soft_m) + smooth_rgb * soft_m
    tw_clean = tw.copy()
    tw_clean[..., :3] = np.clip(np.round(final_rgb), 0, 255).astype(np.uint8)

    top_out = top_full.copy()
    top_out[y0:y1, x0:x1] = tw_clean
    scarf_full = np.zeros_like(top_full)
    scarf_full[y0:y1, x0:x1] = scarf_crop
    return top_out, scarf_full


def extract_eye_highlight(iris_full: np.ndarray) -> tuple[np.ndarray, np.ndarray | None]:
    ys, xs = np.where(iris_full[..., 3] > 20)
    if len(ys) == 0:
        return iris_full, None
    x0, x1 = max(0, int(xs.min()) - 2), min(iris_full.shape[1], int(xs.max()) + 3)
    y0, y1 = max(0, int(ys.min()) - 2), min(iris_full.shape[0], int(ys.max()) + 3)
    ir = iris_full[y0:y1, x0:x1].copy()
    ir_rgb = ir[..., :3].astype(np.float32)
    ir_a = ir[..., 3]

    min_c = ir_rgb.min(axis=2)
    sat = ir_rgb.max(axis=2) - min_c
    hl_mask = (min_c > 175) & (sat < 55) & (ir_a > 120)
    if int(hl_mask.sum()) < 8:
        return iris_full, None

    hl_dil = ndimage.binary_dilation(hl_mask, iterations=1)
    hl_alpha = np.where(hl_mask, 255.0, 0.0).astype(np.float32)
    hl_fringe = hl_dil & (~hl_mask) & (min_c > 130) & (sat < 85) & (ir_a > 100)
    hl_alpha[hl_fringe] = np.clip((min_c[hl_fringe] - 125.0) / 70.0, 0.0, 1.0) * 200.0
    hl_crop = ir.copy()
    hl_crop[..., 3] = np.round(hl_alpha).astype(np.uint8)
    hl_crop[hl_crop[..., 3] < 8] = 0

    imask = ndimage.binary_dilation(hl_mask, iterations=2).astype(np.uint8) * 255
    ir_inp = cv2.inpaint(cv2.cvtColor(ir[..., :3], cv2.COLOR_RGB2BGR), imask, inpaintRadius=5, flags=cv2.INPAINT_TELEA)
    ir_clean = ir.copy()
    ir_clean[..., :3] = cv2.cvtColor(ir_inp, cv2.COLOR_BGR2RGB)

    iris_out = iris_full.copy()
    iris_out[y0:y1, x0:x1] = ir_clean
    hl_full = np.zeros_like(iris_full)
    hl_full[y0:y1, x0:x1] = hl_crop
    return iris_out, hl_full


def split_front_hair(fh_full: np.ndarray) -> list[tuple[str, list[str], np.ndarray]]:
    h, w = fh_full.shape[:2]
    ys, xs = np.where(fh_full[..., 3] > 10)
    if len(ys) == 0:
        return [("front hair", ["hair", "front"], fh_full)]
    x_min, x_max = int(xs.min()), int(xs.max())
    y_min, y_max = int(ys.min()), int(ys.max())
    fw, fh = x_max - x_min, y_max - y_min
    if fh < fw * 1.3:
        return [("front hair", ["hair", "front"], fh_full)]

    yy, xx = np.indices((h, w))
    lx = (xx - x_min).astype(np.float32)
    ly = (yy - y_min).astype(np.float32)

    left_cut_top = np.where(
        ly < 0.22 * fh,
        0.34 * fw + (0.175 * fw - 0.34 * fw) * (ly / (0.22 * fh)),
        np.where(ly < 0.38 * fh, 0.175 * fw, 0.38 * fw),
    )
    right_cut_top = np.where(
        ly < 0.22 * fh,
        0.66 * fw + (0.825 * fw - 0.66 * fw) * (ly / (0.22 * fh)),
        np.where(ly < 0.38 * fh, 0.825 * fw, 0.62 * fw),
    )
    feather = 8.0
    w_side_r = np.clip((left_cut_top + 6.0 - lx) / feather, 0.0, 1.0)
    w_side_l = np.clip((lx - (right_cut_top - 6.0)) / feather, 0.0, 1.0)
    w_center_x = np.clip((lx - (left_cut_top - 4.0)) / feather, 0.0, 1.0) * np.clip(((right_cut_top + 4.0) - lx) / feather, 0.0, 1.0)
    w_center = w_center_x * np.clip(((0.40 * fh) - ly) / 8.0, 0.0, 1.0)

    side_r = fh_full.copy().astype(np.float32); side_r[..., 3] *= w_side_r
    side_l = fh_full.copy().astype(np.float32); side_l[..., 3] *= w_side_l
    center = fh_full.copy().astype(np.float32); center[..., 3] *= w_center
    return [
        ("front hair side-r", ["hair", "front", "side", "right"], np.round(side_r).astype(np.uint8)),
        ("front hair side-l", ["hair", "front", "side", "left"], np.round(side_l).astype(np.uint8)),
        ("front hair", ["hair", "front"], np.round(center).astype(np.uint8)),
    ]


def split_bilateral(full_rgba: np.ndarray, base_name: str, base_tags: list[str]) -> list[tuple[str, list[str], np.ndarray]]:
    ys, xs = np.where(full_rgba[..., 3] > 10)
    if len(ys) == 0:
        return [(base_name, base_tags, full_rgba)]
    cx = int(round((xs.min() + xs.max()) / 2.0))
    right_part = full_rgba.copy(); right_part[:, cx:, :] = 0
    left_part = full_rgba.copy(); left_part[:, :cx, :] = 0
    return [
        (f"{base_name}-r", base_tags + ["right"], right_part),
        (f"{base_name}-l", base_tags + ["left"], left_part),
    ]


def strip_mouth_skin_halo(mouth_full: np.ndarray, face_full: np.ndarray | None = None) -> np.ndarray:
    """
    Remove exterior facial skin padding that `See-through` (especially the 2x Head Pass)
    often bakes around the `mouth` layer. Keeping facial skin inside `mouth` causes:
      1. A bright peach donut halo around the mouth whenever `gloom`/`shy`/`angry` tints `face`;
      2. A pale skin smudge leaking into `tooth-t` above the upper lip.

    Preserves 100% of the dark lip outline, warm dark oral cavity, pink tongue, and crisp white
    upper teeth while clearing surrounding flat facial skin pixels to alpha = 0.
    """
    ys, xs = np.where(mouth_full[..., 3] > 20)
    if len(ys) < 25:
        return mouth_full
    h, w = mouth_full.shape[:2]
    x0, x1 = max(0, int(xs.min()) - 2), min(w, int(xs.max()) + 3)
    y0, y1 = max(0, int(ys.min()) - 2), min(h, int(ys.max()) + 3)
    crop = mouth_full[y0:y1, x0:x1].copy()
    ch_c, cw_c = crop.shape[:2]
    rgb = crop[..., :3].astype(np.float32)
    a = crop[..., 3].astype(np.float32)
    lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]

    # Sample surrounding facial skin color from face layer around mouth (or outer 3px ring of mouth crop)
    skin_rgb = None
    if face_full is not None:
        face_crop = face_full[y0:y1, x0:x1]
        fm = face_crop[..., 3] > 180
        if int(fm.sum()) >= 40:
            skin_rgb = np.median(face_crop[fm, :3].astype(np.float32), axis=0)
    if skin_rgb is None:
        solid = a > 120
        ring = solid & (~ndimage.binary_erosion(solid, iterations=3))
        if int(ring.sum()) >= 20:
            skin_rgb = np.median(rgb[ring], axis=0)
        else:
            return mouth_full

    skin_lum = float(0.299 * skin_rgb[0] + 0.587 * skin_rgb[1] + 0.114 * skin_rgb[2])
    skin_rg = float(skin_rgb[0] - skin_rgb[1])
    skin_dist = np.linalg.norm(rgb - skin_rgb[None, None, :], axis=2)

    # True mouth interior & lip outline pixels differ sharply from flat facial skin:
    # - dark lip outline & crimson oral cavity: lum < skin_lum - 18
    # - rosy pink inner tongue: (R - G) > skin_rg + 18 and lum < skin_lum - 8
    # - pure white teeth (much cooler/whiter than warm peach skin): min_c >= 210 and (R - B) <= 20
    rg = rgb[..., 0] - rgb[..., 1]
    rb = rgb[..., 0] - rgb[..., 2]
    min_c = rgb.min(axis=2)
    is_mouth_feat = (a > 60) & (
        (lum < skin_lum - 18.0)
        | ((rg > skin_rg + 18.0) & (lum < skin_lum - 8.0))
        | ((min_c >= 210.0) & (rb <= 20.0) & (skin_dist > 22.0))
        | (skin_dist > 40.0)
    )
    # Remove tiny isolated specks (e.g. bright lower-lip skin specular dot detached from mouth)
    lbl, n = ndimage.label(is_mouth_feat)
    if n == 0:
        return mouth_full
    counts = np.bincount(lbl.ravel()); counts[0] = 0
    best = int(counts.argmax())
    if counts[best] < 35:
        return mouth_full
    core = ndimage.binary_fill_holes(lbl == best)
    # Keep crisp 1px anti-aliased lip transition right on the lip outline, zero exterior skin!
    dil1 = ndimage.binary_dilation(core, iterations=1) & (a > 30)
    clean_a = np.zeros((ch_c, cw_c), dtype=np.float32)
    clean_a[core] = a[core]
    edge = dil1 & (~core)
    # Feather edge proportionally to how non-skin it is (lip anti-alias kept, flat skin dropped)
    edge_w = np.clip((skin_dist[edge] - 10.0) / 28.0, 0.0, 0.75)
    clean_a[edge] = a[edge] * edge_w

    crop[..., 3] = np.round(clean_a).astype(np.uint8)
    crop[crop[..., 3] < 6] = 0
    out = np.zeros_like(mouth_full)
    out[y0:y1, x0:x1] = crop
    trimmed = int((a > 60).sum()) - int((clean_a > 60).sum())
    if trimmed > 20:
        print(f"  [MOUTH-HALO] Trimmed {trimmed}px exterior facial skin halo from mouth layer!")
    return out


def split_mouth_three_layers(mouth_rgba: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Split skin-halo-free open mouth crop into (cavity, teeth, inner_tongue, sampled_tongue_pink)."""
    h, w = mouth_rgba.shape[:2]
    rgb = mouth_rgba[..., :3].astype(np.float32)
    a = mouth_rgba[..., 3].astype(np.float32)
    yy, xx = np.indices((h, w))
    lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    rb = rgb[..., 0] - rgb[..., 2]

    # 1. Upper teeth (top 38% strictly pure-white teeth band inside mouth; never peach skin!)
    min_c = rgb.min(axis=2)
    t_y0, t_y1 = max(0, int(h * 0.04)), max(4, int(h * 0.38))
    teeth_raw = (yy >= t_y0) & (yy <= t_y1) & (min_c >= 198) & (rb <= 26.0) & (a > 120)
    lbl, n = ndimage.label(teeth_raw)
    if n > 0:
        counts = np.bincount(lbl.ravel()); counts[0] = 0
        teeth_core = lbl == counts.argmax()
    else:
        teeth_core = teeth_raw
    teeth_soft = (yy >= t_y0) & (yy <= t_y1 + 2) & (min_c >= 165) & (rb <= 34.0) & (a > 80) & ndimage.binary_dilation(teeth_core, iterations=1)
    teeth_a = np.zeros((h, w), dtype=np.float32)
    teeth_a[teeth_core] = a[teeth_core]
    fringe = teeth_soft & (~teeth_core)
    teeth_a[fringe] = np.clip((min_c[fringe] - 160.0) / 45.0, 0.0, 1.0) * a[fringe]
    teeth_rgba = np.zeros_like(mouth_rgba)
    teeth_rgba[..., :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    teeth_rgba[teeth_a > 10, :3] = np.clip(rgb[teeth_a > 10] * 1.03, 0, 255).astype(np.uint8)
    teeth_rgba[..., 3] = np.round(teeth_a).astype(np.uint8)

    # 2. Inner mouth tongue (proportional ellipse in lower half, clipped to mouth silhouette!)
    center_sample = (yy >= int(h * 0.42)) & (yy <= int(h * 0.82)) & (xx >= int(w * 0.25)) & (xx <= int(w * 0.75)) & (a > 160) & (lum > 110.0) & (rb >= 22.0)
    t_col = np.median(rgb[center_sample], axis=0) if center_sample.any() else np.array([232.0, 146.0, 148.0], dtype=np.float32)
    t_top_col = t_col * 0.84
    t_edge_col = np.clip(t_col * np.array([0.72, 0.54, 0.56], dtype=np.float32), 0, 255)
    cx, cy = w * 0.5, h * 0.68
    rx, ry = w * 0.36, h * 0.34
    dist = np.sqrt(((xx - cx) / max(rx, 1.0)) ** 2 + ((yy - cy) / max(ry, 1.0)) ** 2)
    t_alpha = np.clip((1.05 - dist) / 0.14, 0.0, 1.0) * a
    grad = np.clip((yy - (cy - ry)) / max(1.0, 2.0 * ry), 0.0, 1.0)[..., None]
    t_rgb = t_top_col[None, None, :] * (1.0 - grad) + t_col[None, None, :] * grad
    rim = np.clip((dist - 0.84) / 0.18, 0.0, 1.0)[..., None]
    t_rgb = t_rgb * (1.0 - 0.45 * rim) + t_edge_col[None, None, :] * (0.45 * rim)
    tongue_rgba = np.zeros_like(mouth_rgba)
    tongue_rgba[..., :3] = np.clip(np.round(t_rgb), 0, 255).astype(np.uint8)
    tongue_rgba[..., 3] = np.round(t_alpha).astype(np.uint8)
    tongue_rgba[tongue_rgba[..., 3] < 4] = 0

    # 3. Clean warm dark-crimson oral cavity background (NEVER sample pale facial skin!)
    opaque_m = a > 150
    if opaque_m.any():
        dark_thresh = float(np.percentile(lum[opaque_m], 30))
        cav_sample = opaque_m & (lum <= min(dark_thresh + 8.0, 145.0)) & (lum >= 35.0)
    else:
        cav_sample = np.zeros((h, w), dtype=bool)
    if cav_sample.any():
        cav_col = np.median(rgb[cav_sample], axis=0)
        # Ensure oral cavity stays genuinely dark warm crimson (never bright beige/skin)
        c_lum = float(0.299 * cav_col[0] + 0.587 * cav_col[1] + 0.114 * cav_col[2])
        if c_lum > 125.0:
            cav_col = cav_col * (110.0 / c_lum)
    else:
        cav_col = np.array([128.0, 62.0, 62.0], dtype=np.float32)

    inner_mask = ndimage.binary_erosion(a > 100, iterations=2)
    v_grad = np.clip((yy - 3.0) / max(1.0, h - 6.0), 0.0, 1.0)[..., None]
    cav_fill = (cav_col * 0.78)[None, None, :] * (1.0 - v_grad) + (cav_col * 1.12)[None, None, :] * v_grad
    soft_inner = cv2.GaussianBlur(inner_mask.astype(np.float32), (5, 5), 0)[..., None]
    cavity_rgba = mouth_rgba.copy()
    # Also darken any residual bright teeth/skin inside cavity_rgba so cavity stays uniformly rich
    cavity_rgba[..., :3] = np.clip(np.round(rgb * (1.0 - soft_inner) + cav_fill * soft_inner), 0, 255).astype(np.uint8)
    return cavity_rgba, teeth_rgba, tongue_rgba, t_col


def make_dingxiang_tongue_full(cw: int, ch: int, mouth_rect: dict, sampled_pink: np.ndarray | None = None) -> tuple[np.ndarray, dict]:
    """Proportional delicate bishoujo '丁香小舌' (width ~1/3 mouth, peeks ~11% mouth height past lower lip)."""
    mw, mh = float(mouth_rect["width"]), float(mouth_rect["height"])
    base_pink = np.array([246.0, 168.0, 170.0], dtype=np.float32)
    if sampled_pink is not None:
        base_pink = np.clip(0.55 * base_pink + 0.45 * sampled_pink * 1.06, 0, 255)
    tip_pink = np.clip(base_pink * np.array([1.03, 1.13, 1.14]), 0, 255)
    root_sh  = np.clip(base_pink * np.array([0.80, 0.70, 0.72]), 0, 255)
    cleft_c  = np.clip(base_pink * np.array([0.87, 0.80, 0.81]), 0, 255)
    outline  = np.array([150.0, 82.0, 86.0], dtype=np.float32)
    gloss    = np.array([255.0, 238.0, 240.0], dtype=np.float32)

    cx = mouth_rect["left"] + mw * 0.5 + mw * 0.039
    top_y = mouth_rect["top"] + mh * 0.455
    bot_y = mouth_rect["top"] + mh + mh * 0.082
    cy = 0.5 * (top_y + bot_y)
    ry = max(8.0, 0.5 * (bot_y - top_y))
    rx_base = max(7.0, mw * 0.168)
    tilt_rad = np.deg2rad(-7.0)

    ss = 4
    px0 = max(0, int(np.floor(cx - rx_base - 8)))
    py0 = max(0, int(np.floor(top_y - 6)))
    pw = min(cw - px0, int(np.ceil((rx_base + 8) * 2)))
    ph = min(ch - py0, int(np.ceil((bot_y - top_y) + 12)))

    yy, xx = np.indices((ph * ss, pw * ss), dtype=np.float32)
    gx = px0 + (xx + 0.5) / ss - cx
    gy = py0 + (yy + 0.5) / ss - cy
    lx = gx * np.cos(tilt_rad) - gy * np.sin(tilt_rad)
    ly = gx * np.sin(tilt_rad) + gy * np.cos(tilt_rad)
    ny = ly / ry
    taper = 1.0 - 0.25 * np.clip(ny, 0.0, 1.0) ** 1.55
    nx = lx / (rx_base * taper)
    dist = np.sqrt(nx ** 2 + ny ** 2)

    alpha = np.clip((1.0 - dist) / 0.075, 0.0, 1.0) * np.clip((ny + 0.96) / 0.34, 0.0, 1.0)
    v_t = np.clip((ny + 0.85) / 1.70, 0.0, 1.0)
    col = root_sh[None, None, :] * (1.0 - v_t[..., None]) + base_pink[None, None, :] * v_t[..., None]
    tip_t = np.clip((ny - 0.15) / 0.85, 0.0, 1.0)
    col = col * (1.0 - 0.44 * tip_t[..., None]) + tip_pink[None, None, :] * (0.44 * tip_t[..., None])
    cleft = np.exp(-((nx / 0.12) ** 2)) * np.clip((0.22 - ny) / 0.48, 0.0, 1.0) * np.clip((ny + 0.72) / 0.34, 0.0, 1.0)
    col = col * (1.0 - 0.22 * cleft[..., None]) + cleft_c[None, None, :] * (0.22 * cleft[..., None])
    hl = np.exp(-(((nx + 0.24) / 0.22) ** 2 + ((ny - 0.32) / 0.18) ** 2)) * 0.55
    col = col * (1.0 - hl[..., None]) + gloss[None, None, :] * hl[..., None]
    rim = np.clip((dist - 0.86) / 0.10, 0.0, 1.0) * np.clip((ny + 0.22) / 0.38, 0.0, 1.0)
    col = col * (1.0 - 0.72 * rim[..., None]) + outline[None, None, :] * (0.72 * rim[..., None])

    hi = np.zeros((ph * ss, pw * ss, 4), dtype=np.float32)
    hi[..., :3] = col * alpha[..., None]
    hi[..., 3] = alpha * 255.0
    lo = hi.reshape(ph, ss, pw, ss, 4).mean(axis=(1, 3))
    a_lo = np.clip(lo[..., 3], 0.0, 255.0)
    out_p = np.zeros((ph, pw, 4), dtype=np.uint8)
    nz = a_lo > 2.0
    out_p[nz, :3] = np.clip(np.round(lo[nz, :3] / (a_lo[nz, None] / 255.0)), 0, 255).astype(np.uint8)
    out_p[nz, 3] = np.round(a_lo[nz]).astype(np.uint8)

    full = np.zeros((ch, cw, 4), dtype=np.uint8)
    full[py0 : py0 + ph, px0 : px0 + pw] = out_p
    cropped = tight_crop(full, pad=0)
    assert cropped is not None
    return cropped


def auto_detect_arm_geometry(arm_full: np.ndarray, is_right: bool) -> dict:
    """
    Auto-detect shoulder, elbow, wrist, sleeve radius (R_up, R_fo), wrist width,
    hand length, forearm rest angle, and sleeve colors from any See-through arm layer!
    """
    ys, xs = np.where(arm_full[..., 3] > 30)
    y_top, y_bot = int(ys.min()), int(ys.max())
    H = max(1, y_bot - y_top)

    def row_span(y: int) -> tuple[float, float, float] | None:
        y = max(0, min(arm_full.shape[0] - 1, int(y)))
        rxs = np.where(arm_full[y, :, 3] > 30)[0]
        if len(rxs) < 4:
            return None
        return float(rxs.min()), float(rxs.max()), float(rxs.max() - rxs.min() + 1)

    # Shoulder: ~7.5% below top of arm
    y_sh = int(round(y_top + 0.075 * H))
    sp_sh = row_span(y_sh) or (float(xs.mean()) - 30, float(xs.mean()) + 30, 60.0)
    x_sh = 0.5 * (sp_sh[0] + sp_sh[1])

    # Elbow: ~37.5% down the arm (anatomical half-body elbow ratio!)
    y_el = int(round(y_top + 0.375 * H))
    sp_el = row_span(y_el) or sp_sh
    x_el = 0.5 * (sp_el[0] + sp_el[1])
    R_up = max(24.0, round(0.5 * sp_el[2], 1))
    R_fo = max(21.0, round(R_up - 3.5, 1))

    # Wrist: scan y in 66%..86% of arm to find either skin start (for sleeved arms) or narrowest waist!
    best_y_wr = int(round(y_top + 0.783 * H))
    skin_rows = []
    min_w, min_w_y = 1e9, best_y_wr
    for y in range(int(y_top + 0.66 * H), int(y_top + 0.87 * H), 2):
        rxs = np.where(arm_full[y, :, 3] > 40)[0]
        if len(rxs) < 6:
            continue
        w_cur = float(rxs.max() - rxs.min() + 1)
        if w_cur < min_w:
            min_w, min_w_y = w_cur, y
        rgb_row = arm_full[y, rxs, :3].astype(np.float32)
        # Anime peach skin heuristic: high R, warm R > G > B-8, moderate saturation
        is_skin = (rgb_row[:, 0] > 205) & (rgb_row[:, 1] > 155) & (rgb_row[:, 0] - rgb_row[:, 2] >= 12) & (rgb_row[:, 0] - rgb_row[:, 2] <= 65)
        if float(is_skin.mean()) > 0.45:
            skin_rows.append(y)
    # If sleeve transitions to skin (typical anime long sleeve), wrist is just above first sustained skin row!
    if len(skin_rows) >= 4:
        best_y_wr = max(int(y_top + 0.68 * H), skin_rows[0] - 4)
    else:
        best_y_wr = min_w_y

    sp_wr = row_span(best_y_wr) or (x_el, x_el + 40, 48.0)
    x_wr = 0.5 * (sp_wr[0] + sp_wr[1])
    w_wr = sp_wr[2]
    hand_len = max(80.0, float(y_bot - best_y_wr))

    # Sample sleeve interior light/shade & border outline colors around elbow!
    band = arm_full[max(0, y_el - 15) : min(arm_full.shape[0], y_el + 16), :, :]
    ba = band[..., 3] > 180
    if int(ba.sum()) > 100:
        brgb = band[ba, :3].astype(np.float32)
        blum = 0.299 * brgb[:, 0] + 0.587 * brgb[:, 1] + 0.114 * brgb[:, 2]
        p75 = np.percentile(blum, 75)
        p25 = np.percentile(blum, 25)
        p3  = np.percentile(blum, 3)
        cloth_light = np.median(brgb[np.abs(blum - p75) <= 8], axis=0).tolist() if (np.abs(blum - p75) <= 8).any() else [250.0, 248.0, 254.0]
        cloth_shade = np.median(brgb[np.abs(blum - p25) <= 8], axis=0).tolist() if (np.abs(blum - p25) <= 8).any() else [214.0, 212.0, 234.0]
        outline_col = np.median(brgb[blum <= p3 + 6], axis=0).tolist() if (blum <= p3 + 6).any() else [62.0, 60.0, 76.0]
    else:
        cloth_light, cloth_shade, outline_col = [250.0, 248.0, 254.0], [214.0, 212.0, 234.0], [62.0, 60.0, 76.0]

    # Rest forearm angle CW from UP (0, -1) -> used to align upright waving hand cleanly!
    fvx, fvy = x_wr - x_el, best_y_wr - y_el
    # Vector (0, -1) rotated CW by theta gives (sin(theta), -cos(theta))
    forearm_cw_from_up = math.degrees(math.atan2(fvx, -fvy))
    if forearm_cw_from_up < 0:
        forearm_cw_from_up += 360.0

    return {
        "shoulder": [round(x_sh, 1), round(float(y_sh), 1)],
        "elbow": [round(x_el, 1), round(float(y_el), 1)],
        "wrist": [round(x_wr, 1), round(float(best_y_wr), 1)],
        "R_up": R_up,
        "R_fo": R_fo,
        "wrist_width": round(w_wr, 1),
        "hand_length": round(hand_len, 1),
        "forearm_cw_from_up": round(forearm_cw_from_up, 2),
        "cloth_light": [round(v, 1) for v in cloth_light],
        "cloth_shade": [round(v, 1) for v in cloth_shade],
        "outline_col": [round(v, 1) for v in outline_col],
    }


def split_commercial_arm(arm_full: np.ndarray, geom: dict, split_wrist: bool, is_right: bool):
    h, w = arm_full.shape[:2]
    yy, xx = np.indices((h, w), dtype=np.float32)
    sx, sy = geom["shoulder"]
    ex, ey = geom["elbow"]
    R_up, R_fo = float(geom["R_up"]), float(geom["R_fo"])

    vx, vy = sx - ex, sy - ey
    vlen = max(1e-5, float(np.hypot(vx, vy)))
    ux, uy = vx / vlen, vy / vlen
    px, py = -uy, ux

    proj = (xx - ex) * ux + (yy - ey) * uy
    perp = (xx - ex) * px + (yy - ey) * py
    dist = np.hypot(xx - ex, yy - ey)

    above_mask = np.clip((proj + 1.5) / 3.0, 0.0, 1.0)
    dome_alpha = np.clip((R_up - dist) / 1.8, 0.0, 1.0)

    t_side = np.clip((perp / max(R_up, 1.0) + 0.85) / 1.7, 0.0, 1.0)
    if not is_right:
        t_side = 1.0 - t_side
    cloth_light = np.array(geom["cloth_light"], dtype=np.float32)
    cloth_shade = np.array(geom["cloth_shade"], dtype=np.float32)
    outline_col = np.array(geom["outline_col"], dtype=np.float32)

    dome_rgb = cloth_light[None, None, :] * (1.0 - t_side[..., None]) + cloth_shade[None, None, :] * t_side[..., None]
    ring = np.clip((dist - (R_up - 3.2)) / 1.2, 0.0, 1.0) * np.clip((R_up + 0.5 - dist) / 1.2, 0.0, 1.0)
    ring_w = ring * np.clip((2.0 - proj) / 5.0, 0.0, 1.0)

    orig_rgb = arm_full[..., :3].astype(np.float32)
    orig_a = arm_full[..., 3].astype(np.float32) / 255.0
    use_orig = np.clip((proj + 10.0) / 14.0, 0.0, 1.0) * (orig_a > 0.5).astype(np.float32)
    u_rgb = dome_rgb * (1.0 - use_orig[..., None]) + orig_rgb * use_orig[..., None]
    u_rgb = u_rgb * (1.0 - 0.92 * ring_w[..., None]) + outline_col[None, None, :] * (0.92 * ring_w[..., None])
    u_a = np.where(proj >= 0.0, orig_a, np.maximum(orig_a * above_mask, dome_alpha))

    upper = np.zeros((h, w, 4), dtype=np.float32)
    upper[..., :3] = u_rgb
    upper[..., 3] = np.clip(u_a * 255.0, 0, 255)
    upper[upper[..., 3] < 2.0] = 0

    fore_below = np.clip((-proj + 2.0) / 5.0, 0.0, 1.0)
    fore_cap = np.clip((R_fo - dist) / 3.0, 0.0, 1.0) * np.clip((26.0 - proj) / 14.0, 0.0, 1.0)
    w_fore = np.maximum(fore_below, fore_cap)

    hand_rest_out = None
    if split_wrist:
        wx, wy = geom["wrist"]
        fvx, fvy = wx - ex, wy - ey
        flen = max(1e-5, float(np.hypot(fvx, fvy)))
        fux, fuy = fvx / flen, fvy / flen
        proj_w = (xx - wx) * fux + (yy - wy) * fuy
        w_fore = w_fore * np.clip((2.0 - proj_w) / 3.0, 0.0, 1.0)
        hand_rest = arm_full.copy().astype(np.float32)
        hand_rest[..., 3] *= np.clip((proj_w + 10.0) / 5.0, 0.0, 1.0)
        hand_rest[hand_rest[..., 3] < 2.0] = 0
        hand_rest_out = np.round(hand_rest).astype(np.uint8)

    fore = arm_full.copy().astype(np.float32)
    fore[..., 3] *= w_fore
    fore[fore[..., 3] < 2.0] = 0

    # Inner V-crook elbow fold compensation patch (rotates at 0.5x elbow angle)
    inner_dir = -1.0 if is_right else 1.0
    ip = perp * inner_dir
    sh_g = np.exp(-(((ip - R_up * 0.44) / (R_up * 0.30)) ** 2 + (proj / (R_up * 0.26)) ** 2))
    crease1 = np.exp(-(((proj - 0.16 * (ip - 10.0)) / 1.3) ** 2)) * np.clip((ip - 8.0) / 7.0, 0.0, 1.0) * np.clip((R_up * 0.80 - ip) / 7.0, 0.0, 1.0)
    crease2 = np.exp(-(((proj + 6.0 + 0.14 * (ip - 12.0)) / 1.2) ** 2)) * np.clip((ip - 12.0) / 7.0, 0.0, 1.0) * np.clip((R_up * 0.72 - ip) / 7.0, 0.0, 1.0)
    crease = np.clip(crease1 + 0.65 * crease2, 0.0, 1.0)
    in_sleeve = np.clip((R_up - 4.0 - dist) / 4.0, 0.0, 1.0)
    p_alpha = np.clip((sh_g * 0.36 + crease * 0.65) * in_sleeve, 0.0, 1.0)
    fold_shade = np.clip(cloth_shade * 0.94, 0, 255)
    fold_line  = np.clip(0.55 * outline_col + 0.45 * cloth_shade, 0, 255)
    w_line = np.clip(crease * 1.1, 0.0, 1.0)
    patch = np.zeros((h, w, 4), dtype=np.float32)
    patch[..., :3] = fold_shade[None, None, :] * (1.0 - w_line[..., None]) + fold_line[None, None, :] * w_line[..., None]
    patch[..., 3] = p_alpha * 255.0
    patch[patch[..., 3] < 2.0] = 0

    return (
        np.round(upper).astype(np.uint8),
        np.round(fore).astype(np.uint8),
        hand_rest_out,
        np.round(patch).astype(np.uint8),
    )


def map_tags(name: str) -> tuple[list[str], str]:
    n = name.strip().lower()
    side = []
    if n.endswith("-l") or n.endswith("_l"):
        side = ["left"]; core = n[:-2].strip()
    elif n.endswith("-r") or n.endswith("_r"):
        side = ["right"]; core = n[:-2].strip()
    else:
        core = n
    table = {
        "back hair": (["hair", "back"], "hair"),
        "front hair": (["hair", "front"], "hair"),
        "headwear": (["headwear"], "head"),
        "face": (["face"], "head"),
        "nose": (["nose"], "head"),
        "ears": (["ear"], "head"),
        "earwear": (["ear", "accessory"], "head"),
        "eyebrow": (["brow"], "head/brows"),
        "eyewhite": (["eye", "white"], "head/eyes"),
        "irides": (["eye", "iris"], "head/eyes"),
        "eyelash": (["eye", "lash"], "head/eyes"),
        "eyewear": (["eyewear"], "head"),
        "mouth": (["mouth"], "head/mouth"),
        "neck": (["neck"], "body"),
        "neckwear": (["neck", "accessory", "ribbon"], "body"),
        "topwear": (["top"], "body"),
        "handwear": (["arm"], "body"),
        "bottomwear": (["bottom"], "body"),
        "legwear": (["leg"], "body"),
        "footwear": (["foot"], "body"),
        "tail": (["tail"], "body"),
        "wings": (["wings"], "body"),
        "objects": (["object"], "body"),
    }
    tags, grp = table.get(core, ([], ""))
    return tags + side, grp


# Universal anatomical Z-order priority for facial layers (overrides occasional Marigold depth inversions
# where thin flat features like `eyebrow-l`, `irides-l`, or `eyelash-l` get sorted behind `face` or `eyewhite`).
ANATOMICAL_FACE_PRIORITY: dict[str, int] = {
    "face": 10,
    "nose": 20,
    "mouth": 30,
    "eyewhite-r": 40,
    "eyewhite-l": 41,
    "eyewhite": 42,
    "irides-r": 50,
    "irides-l": 51,
    "irides": 52,
    "eyelash-r": 60,
    "eyelash-l": 61,
    "eyelash": 62,
    "eyebrow-r": 70,
    "eyebrow-l": 71,
    "eyebrow": 72,
    "eyewear": 75,
    "ears-r": 80,
    "ears-l": 81,
    "ears": 82,
    "earwear-r": 84,
    "earwear-l": 85,
    "earwear": 86,
    "front hair": 90,
}


def enforce_anatomical_layer_order(raw_layers: list[tuple[str, np.ndarray, float]]) -> None:
    """
    Re-order ONLY facial anatomy layers in-place into guaranteed anatomically valid Z-order
    (face < nose < mouth < eyewhite < irides < eyelash < eyebrow < ears < front hair)
    while keeping all body/background layers in their original relative positions.
    """
    face_indices = [
        i for i, (name, _, _) in enumerate(raw_layers)
        if name.strip().lower() in ANATOMICAL_FACE_PRIORITY
    ]
    if len(face_indices) < 2:
        return
    face_items = [raw_layers[i] for i in face_indices]
    sorted_items = sorted(
        face_items,
        key=lambda item: ANATOMICAL_FACE_PRIORITY[item[0].strip().lower()],
    )
    moved = sum(1 for a, b in zip(face_items, sorted_items) if a[0] != b[0])
    if moved > 0:
        for idx_pos, item in zip(face_indices, sorted_items):
            raw_layers[idx_pos] = item
        print(f"  [Z-ORDER] Fixed {moved} Marigold depth-inverted facial layers into anatomical order.")


OPTIONAL_HALLUCINATION_PRONE_KEYS = {"headwear", "objects", "eyewear", "tail", "wings"}


def prune_occluded_hallucinated_layers(
    raw_layers: list[tuple[str, np.ndarray, float]],
    by_name: dict[str, np.ndarray],
) -> int:
    """
    Remove completely occluded optional layers (e.g. a featureless gray `headwear` blob
    hallucinated by `See-through` behind `back hair` on characters with no hat) that have
    >= 97% of their opaque pixels hidden behind layers above them at rest — preventing
    phantom gray silhouettes from peeking out during +-30 deg Yaw/Pitch head turns.
    """
    if not raw_layers:
        return 0
    h, w = raw_layers[0][1].shape[:2]
    above_mask = np.zeros((h, w), dtype=bool)
    keep_flags = [True] * len(raw_layers)
    removed = 0
    # Walk top-to-bottom so `above_mask` is the exact union of all layers drawn in front
    for idx_r in range(len(raw_layers) - 1, -1, -1):
        lname, arr, _ = raw_layers[idx_r]
        k = lname.strip().lower()
        cur_m = arr[..., 3] > 30
        area = int(cur_m.sum())
        if k in OPTIONAL_HALLUCINATION_PRONE_KEYS and area > 0:
            visible_px = int((cur_m & (~above_mask)).sum())
            vis_frac = visible_px / float(area)
            if vis_frac < 0.03:
                keep_flags[idx_r] = False
                removed += 1
                print(
                    f"  [PRUNE] Dropped completely occluded hallucinated `{lname}` "
                    f"(visible={visible_px}/{area} px = {vis_frac * 100:.1f}%)"
                )
                continue
        above_mask |= cur_m
    if removed > 0:
        raw_layers[:] = [item for item, keep in zip(raw_layers, keep_flags) if keep]
        by_name.clear()
        for lname, arr, _ in raw_layers:
            by_name[lname.strip().lower()] = arr
    return removed


def split_bottomwear_behind_legs(
    bottom_full: np.ndarray,
    leg_full: np.ndarray,
    ref_full: np.ndarray | None,
) -> tuple[np.ndarray, np.ndarray | None]:
    """
    For idol dresses / high-low skirts / kimono linings where `See-through` merges both the
    front skirt hem AND long back skirt tails into `bottomwear`: detect pixels where `legwear`
    actually occludes `bottomwear` in `reference.png`, and split those back-tail regions cleanly
    into `bottomwear_back` placed strictly BEHIND `legwear`.
    """
    if ref_full is None:
        return bottom_full, None
    overlap = (bottom_full[..., 3] > 60) & (leg_full[..., 3] > 60) & (ref_full[..., 3] > 60)
    if int(overlap.sum()) < 400:
        return bottom_full, None

    ref_rgb = ref_full[..., :3].astype(np.float32)
    leg_rgb = leg_full[..., :3].astype(np.float32)
    bot_rgb = bottom_full[..., :3].astype(np.float32)
    d_leg = np.abs(ref_rgb - leg_rgb).mean(axis=2)
    d_bot = np.abs(ref_rgb - bot_rgb).mean(axis=2)

    # Pixels where reference matches legwear noticeably better than bottomwear => leg is in front!
    leg_in_front = overlap & ((d_leg + 9.0) < d_bot)
    leg_in_front = ndimage.binary_opening(leg_in_front, iterations=1)
    if int(leg_in_front.sum()) < 500:
        return bottom_full, None

    # Fill interior pale-vs-pale spots inside the leg-in-front mask (a thigh cannot jump behind a flat back tail!)
    leg_in_front = ndimage.binary_closing(leg_in_front, iterations=5) & overlap
    leg_in_front = ndimage.binary_fill_holes(leg_in_front) & overlap
    # Expand 2px into anti-aliased leg edge so zero faint seam remains over thighs
    cut_mask = ndimage.binary_dilation(leg_in_front, iterations=2) & (bottom_full[..., 3] > 10)
    bot_back = np.zeros_like(bottom_full)
    # Keep full back-tail continuity in bot_back (dilate slightly under legs so legs never show gaps)
    back_region = ndimage.binary_dilation(cut_mask, iterations=4) & (bottom_full[..., 3] > 10)
    bot_back[back_region] = bottom_full[back_region]

    bot_front = bottom_full.copy()
    eroded = ndimage.binary_erosion(cut_mask, iterations=1)
    edge = cut_mask & (~eroded)
    bot_front[eroded, 3] = 0
    bot_front[eroded, :3] = 0
    bot_front[edge, 3] = (bot_front[edge, 3].astype(np.float32) * 0.2).astype(np.uint8)
    print(f"  [SKIRT-BACK] Auto-split back skirt tail ({int(cut_mask.sum())} px) behind legwear!")
    return bot_front, bot_back


HEAD_PASS_UPGRADE_KEYS = {
    "eyewhite-l", "eyewhite-r", "eyewhite",
    "irides-l", "irides-r", "irides",
    "eyelash-l", "eyelash-r", "eyelash",
    "eyebrow-l", "eyebrow-r", "eyebrow",
    "mouth", "nose",
    "earwear-l", "earwear-r", "earwear",
}


def merge_head_pass_layers(
    raw_layers: list[tuple[str, np.ndarray, float]],
    by_name: dict[str, np.ndarray],
    head_psd_path: Path,
    head_meta_path: Path | None,
    cw: int,
    ch: int,
) -> int:
    """
    Upgrade high-detail facial layers (eyelashes, irises, eyewhites, eyebrows, mouth,
    nose, earrings) from a 2x face-anchored See-through Head Pass PSD.
    """
    if head_meta_path is None:
        cand = head_psd_path.parent / "head_crop_meta.json"
        if cand.exists():
            head_meta_path = cand
    if head_meta_path is None or not head_meta_path.exists():
        print("  [HEAD-2X] Warning: head_crop_meta.json not found; skipping 2x head merge.")
        return 0

    meta = json.loads(head_meta_path.read_text(encoding="utf-8"))
    bx0, by0, bx1, by1 = [int(v) for v in meta["box"]]
    pw, ph = [int(v) for v in meta.get("psd_size", [cw, ch])]
    if pw != cw or ph != ch:
        sx, sy = cw / float(pw), ch / float(ph)
        bx0, bx1 = int(round(bx0 * sx)), int(round(bx1 * sx))
        by0, by1 = int(round(by0 * sy)), int(round(by1 * sy))
    bw, bh = max(1, bx1 - bx0), max(1, by1 - by0)

    head_psd = PSDImage.open(head_psd_path)
    hw, hh = head_psd.width, head_psd.height
    head_map: dict[str, np.ndarray] = {}
    for layer in flatten_layers(head_psd):
        if not layer.visible:
            continue
        key = layer.name.strip().lower()
        if key not in HEAD_PASS_UPGRADE_KEYS:
            continue
        pil = layer.topil()
        if pil is None:
            continue
        pil = pil.convert("RGBA")
        hl, ht, _, _ = layer.bbox
        hfull = np.zeros((hh, hw, 4), dtype=np.uint8)
        harr = np.array(pil)
        hx0, hy0 = max(0, hl), max(0, ht)
        hx1, hy1 = min(hw, hl + pil.width), min(hh, ht + pil.height)
        hfull[hy0:hy1, hx0:hx1] = harr[hy0 - ht : hy1 - ht, hx0 - hl : hx1 - hl]
        # Feather outer 6px of head crop box so no hard rectangular border ever leaks in
        edge_pad = min(6, hw // 32, hh // 32)
        if edge_pad > 0:
            ramp = np.linspace(0.0, 1.0, edge_pad, dtype=np.float32)
            a_f = hfull[..., 3].astype(np.float32)
            a_f[:edge_pad, :] *= ramp[:, None]
            a_f[-edge_pad:, :] *= ramp[::-1, None]
            a_f[:, :edge_pad] *= ramp[None, :]
            a_f[:, -edge_pad:] *= ramp[None, ::-1]
            hfull[..., 3] = np.round(a_f).astype(np.uint8)
        resized = np.array(
            Image.fromarray(hfull, mode="RGBA").resize((bw, bh), Image.Resampling.LANCZOS),
            dtype=np.uint8,
        )
        placed = np.zeros((ch, cw, 4), dtype=np.uint8)
        placed[by0:by1, bx0:bx1] = resized
        placed = clean_alpha_dust(placed, min_area=6)
        if (placed[..., 3] > 20).sum() >= 20:
            head_map[key] = placed

    upgraded = 0
    for idx_r, (lname, orig_arr, op) in enumerate(raw_layers):
        k = lname.strip().lower()
        if k not in head_map:
            continue
        cand = head_map[k]
        orig_px = int((orig_arr[..., 3] > 20).sum())
        cand_px = int((cand[..., 3] > 20).sum())
        # Guard against degenerate head-pass collapse (< 35% of full-body layer area)
        if orig_px > 0 and cand_px < int(orig_px * 0.35):
            continue
        raw_layers[idx_r] = (lname, cand, op)
        by_name[k] = cand
        upgraded += 1

    print(f"  [HEAD-2X] Upgraded {upgraded} facial detail layers from {head_psd_path.name} (box={bx0},{by0},{bx1},{by1})")
    return upgraded


def apply_back_hair_inpaint(
    raw_layers: list[tuple[str, np.ndarray, float]],
    by_name: dict[str, np.ndarray],
    inpaint_path: Path,
    cw: int,
    ch: int,
) -> bool:
    """
    Replace Telea/blurred `back hair` with a full-texture AI-inpainted back hair RGBA
    aligned cleanly to the PSD canvas.
    """
    im = Image.open(inpaint_path).convert("RGBA")
    if im.size != (cw, ch):
        scale_r = min(cw / im.width, ch / im.height)
        nw_r, nh_r = int(round(im.width * scale_r)), int(round(im.height * scale_r))
        pad_im = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        pad_im.paste(im.resize((nw_r, nh_r), Image.Resampling.LANCZOS), ((cw - nw_r) // 2, (ch - nh_r) // 2))
        arr = np.array(pad_im, dtype=np.uint8)
    else:
        arr = np.array(im, dtype=np.uint8)
    arr = clean_alpha_dust(arr, min_area=12)
    if (arr[..., 3] > 20).sum() < 500:
        print(f"  [BACK-HAIR] Warning: {inpaint_path} has too few opaque pixels; ignoring.")
        return False

    for idx_r, (lname, _, op) in enumerate(raw_layers):
        if lname.strip().lower() == "back hair":
            raw_layers[idx_r] = (lname, arr, op)
            by_name["back hair"] = arr
            print(f"  [BACK-HAIR] Replaced `back hair` with AI-inpainted texture ({inpaint_path.name})")
            return True
    raw_layers.insert(0, ("back hair", arr, 1.0))
    by_name["back hair"] = arr
    print(f"  [BACK-HAIR] Inserted AI-inpainted `back hair` ({inpaint_path.name})")
    return True


def build_commercial_layout(
    psd_path: Path,
    out_dir: Path,
    character_name: str,
    ref_img_path: Path | None = None,
    extract_ribbon: bool = True,
    split_eye_highlights: bool = True,
    joints_override_path: Path | None = None,
    head_psd_path: Path | None = None,
    head_meta_path: Path | None = None,
    back_hair_inpaint_path: Path | None = None,
) -> Path:
    out_dir = out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    parts_dir = out_dir / "parts"
    parts_dir.mkdir(exist_ok=True)
    dbg_dir = out_dir / "debug"
    dbg_dir.mkdir(exist_ok=True)

    override = json.loads(joints_override_path.read_text(encoding="utf-8")) if joints_override_path and joints_override_path.exists() else {}

    psd = PSDImage.open(psd_path)
    cw, ch = psd.width, psd.height

    raw_layers: list[tuple[str, np.ndarray, float]] = []
    by_name: dict[str, np.ndarray] = {}
    for layer in flatten_layers(psd):
        if not layer.visible:
            continue
        pil = layer.topil()
        if pil is None:
            continue
        pil = pil.convert("RGBA")
        l, t, _, _ = layer.bbox
        full = np.zeros((ch, cw, 4), dtype=np.uint8)
        arr = np.array(pil)
        x0, y0 = max(0, l), max(0, t)
        x1, y1 = min(cw, l + pil.width), min(ch, t + pil.height)
        full[y0:y1, x0:x1] = arr[y0 - t : y1 - t, x0 - l : x1 - l]
        full = clean_alpha_dust(full, min_area=8)
        if (full[..., 3] > 6).sum() < 15:
            continue
        raw_layers.append((layer.name, full, round(layer.opacity / 255.0, 3)))
        by_name[layer.name.strip().lower()] = full

    # Enforce guaranteed anatomical facial Z-order (fixes Marigold depth inversions on eyes/brows!)
    enforce_anatomical_layer_order(raw_layers)

    # Prune completely occluded hallucinated optional layers (e.g. phantom gray headwear behind hair)
    prune_occluded_hallucinated_layers(raw_layers, by_name)

    # Optional 2x Face-Anchored Head Pass merge (upgrades eyes/eyelashes/brows/mouth/earrings)
    if head_psd_path is None:
        auto_head = psd_path.with_name(f"{psd_path.stem}_head.psd")
        if auto_head.exists():
            head_psd_path = auto_head
    if head_psd_path is not None and head_psd_path.exists():
        merge_head_pass_layers(raw_layers, by_name, head_psd_path, head_meta_path, cw, ch)

    # Optional AI-inpainted back hair (replaces flat/smeared Telea back-hair occlusion fill)
    if back_hair_inpaint_path is not None and back_hair_inpaint_path.exists():
        apply_back_hair_inpaint(raw_layers, by_name, back_hair_inpaint_path, cw, ch)

    # Prepare aligned reference canvas early so we can auto-recover any See-through dropped accessories
    ref_pad_arr = None
    if ref_img_path is not None and ref_img_path.exists():
        ref_im = Image.open(ref_img_path).convert("RGBA")
        scale_r = min(cw / ref_im.width, ch / ref_im.height)
        nw_r, nh_r = int(round(ref_im.width * scale_r)), int(round(ref_im.height * scale_r))
        ref_pad_im = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        ref_pad_im.paste(ref_im.resize((nw_r, nh_r), Image.Resampling.LANCZOS), ((cw - nw_r) // 2, (ch - nh_r) // 2))
        ref_pad_im.save(out_dir / "reference.png")
        ref_pad_arr = np.array(ref_pad_im, dtype=np.uint8)

    # Auto-split gray inner back-collar on topwear BEFORE accessory diff recovery!
    collar_back_full = None
    if "topwear" in by_name and "neck" in by_name:
        top_clean, collar_back_full = auto_split_topwear_back_collar(by_name["topwear"], by_name["neck"])
        by_name["topwear"][:] = top_clean
        if collar_back_full is None:
            by_name["topwear"][:] = fix_topwear_neck_seam(by_name["topwear"], by_name["neck"])

    if ref_pad_arr is not None:
        recover_dropped_accessories(raw_layers, by_name, ref_pad_arr, collar_back=collar_back_full)

    # Auto-split long back skirt tails behind legwear when high-low idol skirts overlap thighs
    bottomwear_back_full = None
    if "bottomwear" in by_name and "legwear" in by_name and ref_pad_arr is not None:
        bot_front, bottomwear_back_full = split_bottomwear_behind_legs(
            by_name["bottomwear"], by_name["legwear"], ref_pad_arr
        )
        by_name["bottomwear"][:] = bot_front

    arm_meta: dict = {"right": {}, "left": {}, "imported_parts": {}, "role_layers": {}}
    base_layers_spec: list[tuple[str, str, list[str], str, np.ndarray, float]] = []

    def save_imported_part(key: str, file_stem: str, full_rgba: np.ndarray) -> dict:
        cropped = tight_crop(full_rgba, pad=0)
        assert cropped is not None, f"Empty imported part {file_stem}"
        crop_arr, rect = cropped
        rel = f"parts/{file_stem}.png"
        Image.fromarray(crop_arr, mode="RGBA").save(out_dir / rel)
        meta = {
            "path": str((out_dir / rel).resolve()),
            "rect": rect,
            "at": [rect["left"] + rect["width"] * 0.5, rect["top"] + rect["height"] * 0.5],
        }
        arm_meta["imported_parts"][key] = meta
        return meta

    idx = 0
    def next_id(name_str: str) -> str:
        nonlocal idx
        safe = f"l{idx:02d}_" + "".join(ch_ if ch_.isalnum() or ch_ in "_-" else "_" for ch_ in name_str.lower())
        idx += 1
        return safe

    for name, full, opacity in raw_layers:
        key = name.strip().lower()

        # Arms are omitted from base manifest (zero m1 conflict) and staged for layer_import_images!
        if key in ("handwear-l", "arm-l"):
            geom = auto_detect_arm_geometry(full, is_right=False)
            geom.update(override.get("left", {}))
            arm_meta["left"] = geom
            up, fo, _, ep = split_commercial_arm(full, geom, split_wrist=False, is_right=False)
            save_imported_part("arm_upper_l", "imp_arm_upper-l", up)
            save_imported_part("arm_fore_l", "imp_arm_fore-l", fo)
            save_imported_part("arm_elbow_l", "imp_arm_elbow-l", ep)
            print(f"  [ARM-L] auto shoulder={geom['shoulder']} elbow={geom['elbow']} R_up={geom['R_up']}")
            continue

        if key in ("handwear-r", "arm-r"):
            geom = auto_detect_arm_geometry(full, is_right=True)
            geom.update(override.get("right", {}))
            arm_meta["right"] = geom
            up, fo, hand_rest, ep = split_commercial_arm(full, geom, split_wrist=True, is_right=True)
            save_imported_part("arm_upper_r", "imp_arm_upper-r", up)
            save_imported_part("arm_fore_r", "imp_arm_fore-r", fo)
            save_imported_part("arm_elbow_r", "imp_arm_elbow-r", ep)
            assert hand_rest is not None
            save_imported_part("hand_rest_r", "imp_hand_rest-r", hand_rest)

            # Measure exact perpendicular forearm width right at the wrist so waving hand plugs 1:1 with zero overhang!
            el_pt, wr_pt = geom["elbow"], geom["wrist"]
            dx_fw, dy_fw = el_pt[0] - wr_pt[0], el_pt[1] - wr_pt[1]
            L_fw = max(1.0, math.hypot(dx_fw, dy_fw))
            ux_fw, uy_fw = dx_fw / L_fw, dy_fw / L_fw
            px_fw, py_fw = -uy_fw, ux_fw
            ts_fw = np.linspace(-60.0, 60.0, 241)
            cx_fw, cy_fw = wr_pt[0] + ux_fw * 6.0, wr_pt[1] + uy_fw * 6.0
            xs_fw = np.round(cx_fw + px_fw * ts_fw).astype(int)
            ys_fw = np.round(cy_fw + py_fw * ts_fw).astype(int)
            ok_fw = (xs_fw >= 0) & (xs_fw < cw) & (ys_fw >= 0) & (ys_fw < ch)
            hit_fw = np.zeros_like(ok_fw)
            hit_fw[ok_fw] = fo[ys_fw[ok_fw], xs_fw[ok_fw], 3] > 60
            wrist_w_perp = float(ts_fw[hit_fw].max() - ts_fw[hit_fw].min()) if hit_fw.any() else float(geom["wrist_width"])
            geom["wrist_width_perp"] = round(wrist_w_perp, 1)

            # Generate palette-matched & 1:1 wrist-width-locked BanG-Dream-style open waving RIGHT palm!
            pal = sample_hand_palette(hand_rest)
            hand_scale = float(np.clip(geom["hand_length"] / 162.0, 0.65, 1.45))
            hand_arr, (wcx, wcy) = render_waving_hand_r(
                dbg_dir / "hand_wave_r_upright.png",
                palette=pal,
                scale=hand_scale,
                wrist_width=wrist_w_perp,
            )
            wr = tuple(geom["wrist"])
            hand_canvas = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            hand_canvas.alpha_composite(Image.fromarray(hand_arr, "RGBA"), (int(round(wr[0] - wcx)), int(round(wr[1] - wcy))))
            rot_deg = -float(geom["forearm_cw_from_up"])
            hand_wave_rest = np.array(hand_canvas.rotate(rot_deg, resample=Image.Resampling.BICUBIC, center=wr))
            save_imported_part("hand_wave_r", "imp_hand_wave-r", hand_wave_rest)
            print(f"  [ARM-R] auto shoulder={geom['shoulder']} elbow={geom['elbow']} wrist={geom['wrist']} R_up={geom['R_up']} wrist_w={wrist_w_perp:.1f}px hand_scale={hand_scale:.2f}")

            # Debug visualization: elbow bent 120° + waving palm on white background!
            el = tuple(geom["elbow"])
            c_bg = Image.new("RGBA", (cw, ch), (244, 246, 250, 255))
            c_bg.alpha_composite(Image.fromarray(up, "RGBA"))
            c_bg.alpha_composite(Image.fromarray(hand_wave_rest, "RGBA").rotate(-120.0, resample=Image.Resampling.BICUBIC, center=el))
            c_bg.alpha_composite(Image.fromarray(fo, "RGBA").rotate(-120.0, resample=Image.Resampling.BICUBIC, center=el))
            c_bg.alpha_composite(Image.fromarray(ep, "RGBA").rotate(-60.0, resample=Image.Resampling.BICUBIC, center=el))
            bx0, by0 = max(0, int(el[0] - 340)), max(0, int(el[1] - 320))
            bx1, by1 = min(cw, int(el[0] + 140)), min(ch, int(el[1] + 200))
            c_bg.crop((bx0, by0, bx1, by1)).convert("RGB").save(dbg_dir / "elbow_bend_check.png")
            continue

        if key == "neck":
            if collar_back_full is not None:
                lid_cb = next_id("topwear collar back")
                base_layers_spec.append((lid_cb, "topwear collar back", ["top"], "body", collar_back_full, opacity))
                arm_meta["role_layers"]["collar_back"] = lid_cb
            tags, grp = map_tags(name)
            lid_nk = next_id(name)
            base_layers_spec.append((lid_nk, name, tags, grp, full, opacity))
            arm_meta["role_layers"]["neck"] = lid_nk

        elif key == "topwear":
            scarf_full = None
            if extract_ribbon:
                full, scarf_full = extract_hanging_ribbon(full)
            lid_top = next_id(name)
            tags, grp = map_tags(name)
            base_layers_spec.append((lid_top, name, tags, grp, full, opacity))
            arm_meta["role_layers"]["topwear"] = lid_top
            if scarf_full is not None:
                lid_rib = next_id("neckwear ribbon")
                base_layers_spec.append((lid_rib, "neckwear ribbon", ["neck", "accessory", "ribbon"], "body", scarf_full, opacity))
                arm_meta["role_layers"]["ribbon"] = lid_rib

        elif key == "bottomwear":
            lid_bot = next_id(name)
            tags, grp = map_tags(name)
            base_layers_spec.append((lid_bot, name, tags, grp, full, opacity))
            arm_meta["role_layers"]["bottomwear"] = lid_bot

        elif key in ("irides-l", "irides-r") and split_eye_highlights:
            iris_clean, hl_full = extract_eye_highlight(full)
            tags, grp = map_tags(name)
            base_layers_spec.append((next_id(name), name, tags, grp, iris_clean, opacity))
            if hl_full is not None:
                side = "left" if key.endswith("-l") else "right"
                suf = "l" if side == "left" else "r"
                lid_hl = next_id(f"irides highlight-{suf}")
                base_layers_spec.append((lid_hl, f"irides highlight-{suf}", ["eye", "iris", "highlight", side], "head/eyes", hl_full, opacity))
                arm_meta["role_layers"][f"highlight_{suf}"] = lid_hl

        elif key == "front hair":
            for sub_name, sub_tags, sub_full in split_front_hair(full):
                lid_fh = next_id(sub_name)
                base_layers_spec.append((lid_fh, sub_name, sub_tags, "hair", sub_full, opacity))
                if sub_name.endswith("-r"):
                    arm_meta["role_layers"]["front_hair_side_r"] = lid_fh
                elif sub_name.endswith("-l"):
                    arm_meta["role_layers"]["front_hair_side_l"] = lid_fh

        elif key == "legwear":
            if bottomwear_back_full is not None:
                lid_bb = next_id("bottomwear back")
                base_layers_spec.append((lid_bb, "bottomwear back", ["bottom"], "body", bottomwear_back_full, opacity))
                arm_meta["role_layers"]["bottomwear_back"] = lid_bb
            for sub_name, sub_tags, sub_full in split_bilateral(full, "legwear", ["leg"]):
                base_layers_spec.append((next_id(sub_name), sub_name, sub_tags, "body", sub_full, opacity))

        elif key == "mouth":
            # Strip exterior facial skin padding so gloom/shy/angry face tints NEVER leave a glowing peach halo!
            full_clean = strip_mouth_skin_halo(full, face_full=by_name.get("face"))
            mc = tight_crop(full_clean, pad=1)
            if mc is None:
                continue
            m_crop, m_rect = mc
            cav, teeth, tongue, sampled_pink = split_mouth_three_layers(m_crop)

            def place_m(sub_arr):
                f = np.zeros((ch, cw, 4), dtype=np.uint8)
                f[m_rect["top"] : m_rect["top"] + m_rect["height"], m_rect["left"] : m_rect["left"] + m_rect["width"]] = sub_arr
                return f

            lid_m = next_id("mouth")
            lid_t = next_id("tongue")
            lid_th = next_id("tooth-t")
            base_layers_spec.append((lid_m, "mouth", ["mouth"], "head/mouth", place_m(cav), opacity))
            base_layers_spec.append((lid_t, "tongue", ["tongue"], "head/mouth", place_m(tongue), opacity))
            base_layers_spec.append((lid_th, "tooth-t", ["teeth", "upper"], "head/mouth", place_m(teeth), opacity))
            arm_meta["role_layers"]["mouth"] = lid_m
            arm_meta["role_layers"]["tongue"] = lid_t
            arm_meta["role_layers"]["tooth_t"] = lid_th

            tout_arr, tout_rect = make_dingxiang_tongue_full(cw, ch, m_rect, sampled_pink)
            tout_rel = "parts/imp_tongue_out.png"
            Image.fromarray(tout_arr, mode="RGBA").save(out_dir / tout_rel)
            arm_meta["imported_parts"]["tongue_out"] = {
                "path": str((out_dir / tout_rel).resolve()),
                "rect": tout_rect,
                "at": [tout_rect["left"] + tout_rect["width"] * 0.5, tout_rect["top"] + tout_rect["height"] * 0.5],
            }
            print(f"  [MOUTH] 3-layer split + Dingxiang petite tongue rect={tout_rect}")

        else:
            tags, grp = map_tags(name)
            lid_o = next_id(name)
            base_layers_spec.append((lid_o, name, tags, grp, full, opacity))
            if key == "face":
                arm_meta["role_layers"]["face"] = lid_o
            elif key == "neckwear":
                arm_meta["role_layers"].setdefault("ribbon", lid_o)

    manifest_layers = []
    if ref_pad_arr is not None:
        manifest_layers.append({
            "id": "ref_source", "name": "reference",
            "image": {"path": "reference.png", "width": cw, "height": ch},
            "rect": {"left": 0, "top": 0, "width": cw, "height": ch},
            "reference": True, "visible": False, "opacity": 0.5,
        })

    for lid, name, tags, grp, full, opacity in base_layers_spec:
        cropped = tight_crop(full, pad=2)
        if cropped is None:
            continue
        crop_arr, rect = cropped
        rel = f"parts/{lid}.png"
        Image.fromarray(crop_arr, mode="RGBA").save(out_dir / rel)
        ent = {
            "id": lid, "name": name,
            "image": {"path": rel, "width": int(crop_arr.shape[1]), "height": int(crop_arr.shape[0])},
            "rect": rect, "tags": tags, "visible": True, "opacity": opacity,
        }
        if grp:
            ent["group"] = grp
        manifest_layers.append(ent)

    manifest = {
        "format": "psd2live-layout", "version": 1, "name": character_name,
        "canvas": {"width": cw, "height": ch}, "layers": manifest_layers,
    }
    manifest_path = out_dir / f"{character_name}.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "arm_joints.json").write_text(json.dumps(arm_meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote commercial layout: {manifest_path} ({len(manifest_layers)} base layers + {len(arm_meta['imported_parts'])} imported parts)")
    return manifest_path


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Build character-agnostic commercial Live2D layout from See-through PSD.")
    p.add_argument("psd", type=Path, help="Decomposed PSD from See-through (--tblr_split)")
    p.add_argument("out_dir", type=Path, help="Output layout directory")
    p.add_argument("--name", required=True, help="Character slug (used for exported filenames)")
    p.add_argument("--ref", type=Path, default=None, help="Optional RGBA portrait reference image")
    p.add_argument("--no-ribbon", action="store_true", help="Disable auto hanging scarf/tie extraction")
    p.add_argument("--no-eye-highlights", action="store_true", help="Disable eye highlight separation")
    p.add_argument("--joints-override", type=Path, default=None, help="Optional JSON overriding shoulder/elbow/wrist coords")
    p.add_argument("--head-psd", type=Path, default=None, help="Optional 2x Face-Pass See-through PSD (auto-detected if <stem>_head.psd exists)")
    p.add_argument("--head-meta", type=Path, default=None, help="Optional head_crop_meta.json matching --head-psd")
    p.add_argument("--back-hair-inpaint", type=Path, default=None, help="Optional AI-inpainted back hair RGBA replacing blurred occlusion fill")
    args = p.parse_args()
    build_commercial_layout(
        args.psd, args.out_dir, args.name, args.ref,
        extract_ribbon=not args.no_ribbon,
        split_eye_highlights=not args.no_eye_highlights,
        joints_override_path=args.joints_override,
        head_psd_path=args.head_psd,
        head_meta_path=args.head_meta,
        back_hair_inpaint_path=args.back_hair_inpaint,
    )
