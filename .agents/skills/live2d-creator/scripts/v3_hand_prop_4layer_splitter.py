#!/usr/bin/env python3
"""
Reusable v3.0 Ultimate Asset Prep Toolkit for Live2D Creator:
  1. `matte_white_bg_flood()` — Clean border flood-fill matting on `#FFFFFF` with optional
     translucent glass-dome preservation (for boba/drink cups).
  2. `place_part_unclipped()` — Exact circumscribed-radius pivot-centered rotation & placement
     that NEVER clips off-center fingertips, cup domes, straws, or below-canvas rest-pose props!
  3. `split_shaft_prop_hand_4layer()` — Splits a bare-wrist anime hand holding a shaft prop
     (mic / wand / lightstick) into the 4-layer occlusion stack:
         hand_grip_back < forearm_sleeve_cuff < prop < hand_grip_front
     with automatic occluded-shaft interpolation behind the front fingers.
  4. `split_cup_prop_hand_4layer()` — Splits a bare-wrist anime hand holding a tapered drink cup
     (boba / coffee / mug) into the 4-layer occlusion stack using connected peach-skin fingertip
     flood-fill + soft upper-thumb feathering strictly above the sleeve cuff.
  5. `split_outfit_collar_back_front()` — Splits a collared alternate outfit's `topwear.png` into
     `collar_back.png` (draw_order=45, behind `l05_neck=70`, with warm collarbone skin fill behind
     the lower V-placket) and transparent-neck `topwear.png` (draw_order=125, in front of neck).
  6. `generate_dynamic_neck_shadow()` — Generates a soft V-curved warm rose-plum `Multiply`
     chin-cast neck shadow (`fx_neck_shadow.png`) for `DeformFaceContour` parenting + `ArtMeshNeck`
     clipping.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Iterable

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage


def matte_white_bg_flood(
    im: Image.Image,
    thresh: float = 244.0,
    soft: float = 14.0,
    preserve_dome_mask: np.ndarray | None = None,
) -> Image.Image:
    """Flood-fill exterior near-white background to transparent with clean anti-aliased edges."""
    rgb = np.array(im.convert("RGB"), dtype=np.float32)
    H, W = rgb.shape[:2]
    dist_w = np.sqrt(np.mean((255.0 - rgb) ** 2, axis=2))
    is_bg_cand = dist_w < (255.0 - thresh + 4.0)

    border_seed = np.zeros((H, W), dtype=bool)
    border_seed[0, :] = border_seed[-1, :] = border_seed[:, 0] = border_seed[:, -1] = True
    lbl, _ = ndimage.label(is_bg_cand)
    bg_labels = np.unique(lbl[border_seed & is_bg_cand])
    bg_mask = np.isin(lbl, bg_labels[bg_labels > 0])

    edge = ndimage.binary_dilation(bg_mask, iterations=2) & (~bg_mask)
    alpha = np.where(bg_mask, 0.0, 255.0)
    alpha[edge] = np.clip((dist_w[edge] - 4.0) / max(1.0, soft) * 255.0, 0.0, 255.0)

    if preserve_dome_mask is not None:
        dome_interior = preserve_dome_mask & (~bg_mask)
        is_clear_glass = dome_interior & (dist_w < 16.0)
        glass_a = np.clip(44.0 + dist_w * 5.0, 44.0, 140.0)
        alpha = np.where(is_clear_glass, glass_a, alpha)

    out = np.zeros((H, W, 4), dtype=np.uint8)
    out[..., :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    out[..., 3] = np.clip(alpha, 0, 255).astype(np.uint8)
    return Image.fromarray(out)


def save_canvas_part(canvas: Image.Image, out_dir: Path, filename: str, pad: int = 2) -> dict:
    """Tightly crop a full-canvas RGBA image and return psd2live layout metadata."""
    out_dir.mkdir(parents=True, exist_ok=True)
    arr = np.array(canvas)
    ys, xs = np.where(arr[..., 3] > 2)
    if len(ys) == 0:
        raise RuntimeError(f"Empty part: {filename}")
    y0 = max(0, int(ys.min()) - pad)
    y1 = min(canvas.height, int(ys.max()) + 1 + pad)
    x0 = max(0, int(xs.min()) - pad)
    x1 = min(canvas.width, int(xs.max()) + 1 + pad)
    crop = canvas.crop((x0, y0, x1, y1))
    out_p = out_dir / filename
    crop.save(out_p)
    return {
        "file": f"parts/{filename}",
        "path": str(out_p.resolve()),
        "rect": {"left": x0, "top": y0, "width": x1 - x0, "height": y1 - y0},
        "at": [x0 + (x1 - x0) / 2.0, y0 + (y1 - y0) / 2.0],
    }


def place_part_unclipped(
    part_rgba: Image.Image,
    src_pivot: tuple[float, float],
    scale: float,
    rot_cw_deg: float,
    dst_pivot: tuple[float, float],
    out_dir: Path,
    filename: str,
    pad: int = 2,
) -> dict:
    """
    Scale `part_rgba` around `src_pivot`, rotate CW by `rot_cw_deg`, and compute its exact
    UNCLIPPED canvas-space `rect` and `at` center.

    CRITICAL: Uses exact circumscribed max-corner radius around `src_pivot` and never clamps to
    `[0, 1280]` — preventing sliced fingertips, cup dome lids, or below-canvas rest-pose props.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    sw = max(1, int(round(part_rgba.width * scale)))
    sh = max(1, int(round(part_rgba.height * scale)))
    scaled = part_rgba.resize((sw, sh), Image.Resampling.LANCZOS)
    px, py = src_pivot[0] * scale, src_pivot[1] * scale

    max_r = max(
        math.hypot(px, py),
        math.hypot(sw - px, py),
        math.hypot(px, sh - py),
        math.hypot(sw - px, sh - py),
    )
    R = int(math.ceil(2.0 * max_r)) + 48
    if R % 2 == 1:
        R += 1
    mid = R // 2
    sq = Image.new("RGBA", (R, R), (0, 0, 0, 0))
    sq.alpha_composite(scaled, (int(round(mid - px)), int(round(mid - py))))

    rot = sq.rotate(-rot_cw_deg, resample=Image.Resampling.BICUBIC, expand=False)
    arr = np.array(rot)
    ys, xs = np.where(arr[..., 3] > 2)
    if len(ys) == 0:
        raise RuntimeError(f"Empty part after rotation: {filename}")
    y0 = max(0, int(ys.min()) - pad)
    y1 = min(R, int(ys.max()) + 1 + pad)
    x0 = max(0, int(xs.min()) - pad)
    x1 = min(R, int(xs.max()) + 1 + pad)
    crop = rot.crop((x0, y0, x1, y1))
    out_p = out_dir / filename
    crop.save(out_p)

    canv_left = float(dst_pivot[0] - mid + x0)
    canv_top = float(dst_pivot[1] - mid + y0)
    w, h = x1 - x0, y1 - y0
    return {
        "file": f"parts/{filename}",
        "path": str(out_p.resolve()),
        "rect": {"left": int(round(canv_left)), "top": int(round(canv_top)), "width": w, "height": h},
        "at": [canv_left + w / 2.0, canv_top + h / 2.0],
    }


def split_shaft_prop_hand_4layer(
    hand_prop_rgba: Image.Image,
    shaft_y_top: float,
    shaft_y_bot: float,
    shaft_x_top: tuple[float, float],
    shaft_x_bot: tuple[float, float],
    cuff_safe_y: float,
    wrist_side: str = "right",
    prop_bbox: tuple[int, int, int, int] | None = None,
    exclude_rects: Iterable[tuple[int, int, int, int]] = (),
    min_skin_area: int = 1200,
) -> tuple[Image.Image, Image.Image, Image.Image]:
    """
    Split a bare-wrist anime hand holding a vertical/tilted shaft prop (e.g. microphone, wand)
    into `(back_wrist_palm, prop_complete, front_fingers)` for the 4-layer occlusion stack:
        hand_grip_back < forearm_sleeve_cuff < prop < hand_grip_front

    Args:
        shaft_y_top / shaft_y_bot: Top & bottom y-coords of the gripped shaft section.
        shaft_x_top / shaft_x_bot: `(left_x, right_x)` of the shaft at top and bottom.
        cuff_safe_y: Max y-coord for `front_fingers` (must stay strictly ABOVE sleeve cuff!).
        wrist_side: `"right"` for character's Right Hand (viewer-LEFT, wrist enters from right)
                    or `"left"` for character's Left Hand (viewer-RIGHT, wrist enters from left).
        prop_bbox: Optional `(x0, y0, x1, y1)` bounding envelope of the prop.
        exclude_rects: Optional `(x0, y0, x1, y1)` rectangles on the prop (e.g. gold rings / pink LED)
                       to exclude from warm-skin detection.
    """
    arr = np.array(hand_prop_rgba.convert("RGBA"), dtype=np.float32)
    H, W = arr.shape[:2]
    yy, xx = np.mgrid[0:H, 0:W]
    r, g, b, a = arr[..., 0], arr[..., 1], arr[..., 2], arr[..., 3]
    fg = a > 12

    # Warm anime peach skin + rosy-brown knuckle shadow detector
    is_skin_fill = fg & (yy >= shaft_y_top) & (r > 175) & ((r - b) > 12) & ((r - g) > 4) & (g > 135)
    is_skin_sh = fg & (yy >= shaft_y_top) & (r > 145) & ((r - b) > 16) & (g > 105) & (b < 210)
    skin_core = is_skin_fill | is_skin_sh

    excl = yy < shaft_y_top
    for rx0, ry0, rx1, ry1 in exclude_rects:
        excl |= (xx >= rx0) & (xx <= rx1) & (yy >= ry0) & (yy <= ry1)
    skin_core = skin_core & (~excl)

    skin_closed = ndimage.binary_closing(skin_core, iterations=4)
    lbl, n = ndimage.label(skin_closed)
    sizes = ndimage.sum(skin_closed, lbl, range(1, n + 1)) if n > 0 else []
    keep = np.zeros_like(skin_closed)
    for idx, sz in enumerate(sizes, start=1):
        if sz > min_skin_area:
            keep |= lbl == idx
    skin_with_line = ndimage.binary_dilation(keep, iterations=4) & fg & (~excl)

    t = np.clip((yy - shaft_y_top) / max(1.0, shaft_y_bot - shaft_y_top), 0.0, 1.0)
    shaft_l = shaft_x_top[0] + (shaft_x_bot[0] - shaft_x_top[0]) * t
    shaft_r = shaft_x_top[1] + (shaft_x_bot[1] - shaft_x_top[1]) * t

    if wrist_side == "right":
        # Wrist enters from bottom-right -> back_mask is right-side wrist/palm
        back_mask = skin_with_line & (xx >= (shaft_r - 8.0))
        back_mask |= skin_with_line & (yy >= cuff_safe_y - 25.0) & (xx <= shaft_l + 24.0)
        front_raw = skin_with_line & (yy <= cuff_safe_y) & (xx <= (shaft_r + 36.0))
        t_blend = np.clip(((shaft_r + 34.0) - xx) / 28.0, 0.0, 1.0)
    else:
        # Wrist enters from bottom-left -> back_mask is left-side wrist/palm
        back_mask = skin_with_line & (xx <= (shaft_l + 8.0))
        back_mask |= skin_with_line & (yy >= cuff_safe_y - 25.0) & (xx >= shaft_r - 24.0)
        front_raw = skin_with_line & (yy <= cuff_safe_y) & (xx >= (shaft_l - 36.0))
        t_blend = np.clip((xx - (shaft_l - 34.0)) / 28.0, 0.0, 1.0)

    front_alpha = np.where(front_raw, arr[..., 3] * t_blend, 0.0)

    # Prop layer + smooth linear cross-section interpolation behind fingers
    prop_vis = fg & (~skin_with_line)
    if prop_bbox is not None:
        px0, py0, px1, py1 = prop_bbox
        prop_vis &= (xx >= px0) & (xx <= px1) & (yy >= py0) & (yy <= py1)

    prop_arr = np.zeros((H, W, 4), dtype=np.uint8)
    prop_arr[prop_vis] = np.clip(arr[prop_vis], 0, 255).astype(np.uint8)

    y_sample_top = max(0, min(H - 1, int(round(shaft_y_top)) - 4))
    y_sample_bot = max(0, min(H - 1, int(round(cuff_safe_y)) + 25))
    row_top = arr[y_sample_top, :, :3]
    row_bot = arr[y_sample_bot, :, :3]
    tt_top = np.clip((y_sample_top - shaft_y_top) / max(1.0, shaft_y_bot - shaft_y_top), 0.0, 1.0)
    tt_bot = np.clip((y_sample_bot - shaft_y_top) / max(1.0, shaft_y_bot - shaft_y_top), 0.0, 1.0)
    xlt = shaft_x_top[0] + (shaft_x_bot[0] - shaft_x_top[0]) * tt_top
    xrt = shaft_x_top[1] + (shaft_x_bot[1] - shaft_x_top[1]) * tt_top
    xlb = shaft_x_top[0] + (shaft_x_bot[0] - shaft_x_top[0]) * tt_bot
    xrb = shaft_x_top[1] + (shaft_x_bot[1] - shaft_x_top[1]) * tt_bot

    for y in range(max(0, int(round(shaft_y_top))), min(H, int(round(cuff_safe_y)) + 20)):
        frac = np.clip((y - y_sample_top) / max(1.0, float(y_sample_bot - y_sample_top)), 0.0, 1.0)
        ty = np.clip((y - shaft_y_top) / max(1.0, shaft_y_bot - shaft_y_top), 0.0, 1.0)
        xl = int(round(shaft_x_top[0] + (shaft_x_bot[0] - shaft_x_top[0]) * ty))
        xr = int(round(shaft_x_top[1] + (shaft_x_bot[1] - shaft_x_top[1]) * ty))
        for x in range(max(0, xl), min(W, xr + 1)):
            if prop_arr[y, x, 3] < 200:
                u = (x - xl) / max(1.0, float(xr - xl))
                xt = int(np.clip(round(xlt + u * (xrt - xlt)), 0, W - 1))
                xb = int(np.clip(round(xlb + u * (xrb - xlb)), 0, W - 1))
                c = row_top[xt] * (1.0 - frac) + row_bot[xb] * frac
                prop_arr[y, x, :3] = np.clip(c, 0, 255).astype(np.uint8)
                prop_arr[y, x, 3] = 255

    back_arr = np.zeros((H, W, 4), dtype=np.uint8)
    back_arr[back_mask] = np.clip(arr[back_mask], 0, 255).astype(np.uint8)

    front_arr = np.zeros((H, W, 4), dtype=np.uint8)
    front_arr[..., :3] = np.clip(arr[..., :3], 0, 255).astype(np.uint8)
    front_arr[..., 3] = np.clip(front_alpha, 0, 255).astype(np.uint8)

    return Image.fromarray(back_arr), Image.fromarray(prop_arr), Image.fromarray(front_arr)


def split_cup_prop_hand_4layer(
    cup_hand_rgba: Image.Image,
    cup_y_top: float,
    cup_y_bot: float,
    cup_x_top: tuple[float, float],
    cup_x_bot: tuple[float, float],
    lid_bbox: tuple[int, int, int, int],
    finger_y_range: tuple[float, float],
    thumb_y_range: tuple[float, float],
    wrist_side: str = "left",
) -> tuple[Image.Image, Image.Image, Image.Image]:
    """
    Split a bare-wrist anime hand holding a tapered drink cup (e.g. boba milk tea) into
    `(back_wrist_palm, cup_complete, front_fingers_and_thumb)` for 4-layer occlusion.

    Defaults to `wrist_side="left"` (character's Left Hand on viewer-RIGHT: wrist+thumb on left,
    4 curled fingers wrapping around right wall). For `wrist_side="right"`, mirrors the input
    horizontally internally and mirrors the 3 outputs back cleanly!
    """
    if wrist_side == "right":
        flipped = cup_hand_rgba.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        W = flipped.width
        b, p, f = split_cup_prop_hand_4layer(
            flipped,
            cup_y_top=cup_y_top,
            cup_y_bot=cup_y_bot,
            cup_x_top=(W - cup_x_top[1], W - cup_x_top[0]),
            cup_x_bot=(W - cup_x_bot[1], W - cup_x_bot[0]),
            lid_bbox=(W - lid_bbox[2], lid_bbox[1], W - lid_bbox[0], lid_bbox[3]),
            finger_y_range=finger_y_range,
            thumb_y_range=thumb_y_range,
            wrist_side="left",
        )
        return (
            b.transpose(Image.Transpose.FLIP_LEFT_RIGHT),
            p.transpose(Image.Transpose.FLIP_LEFT_RIGHT),
            f.transpose(Image.Transpose.FLIP_LEFT_RIGHT),
        )

    arr = np.array(cup_hand_rgba.convert("RGBA"), dtype=np.float32)
    H, W = arr.shape[:2]
    yy, xx = np.mgrid[0:H, 0:W]
    r, g, b, a = arr[..., 0], arr[..., 1], arr[..., 2], arr[..., 3]
    fg = a > 12

    t_y = np.clip((yy - cup_y_top) / max(1.0, cup_y_bot - cup_y_top), 0.0, 1.0)
    cup_l_x = cup_x_top[0] + (cup_x_bot[0] - cup_x_top[0]) * t_y
    cup_r_x = cup_x_top[1] + (cup_x_bot[1] - cup_x_top[1]) * t_y

    lx0, ly0, lx1, ly1 = lid_bbox
    in_cup_env = (
        ((yy >= ly0) & (yy <= ly1) & (xx >= lx0) & (xx <= lx1))
        | ((yy >= cup_y_top) & (yy <= cup_y_bot + 20) & (xx >= cup_l_x - 3) & (xx <= cup_r_x + 3))
        | ((yy > cup_y_bot + 20) & (yy <= cup_y_bot + 60) & (xx >= cup_x_bot[0]) & (xx <= cup_x_bot[1] + 5))
    )

    # Layer 1: wrist + left palm entering cuff (BEHIND sleeve cuff & cup)
    back_mask = fg & (
        ((yy >= thumb_y_range[0] - 10) & (yy <= cup_y_bot + 40) & (xx <= cup_l_x + 10.0))
        | ((yy >= cup_y_bot + 15) & (xx <= cup_x_bot[0] + 95.0))
    )

    # Layer 3: right 4 curled fingers + upper-left thumb tip wrapping ONTO cup walls
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    peach_skin = fg & (r > 215) & (g > 182) & (b > 164) & ((r - b) > 16) & ((r - b) < 75) & (lum > 188)

    fy0, fy1 = finger_y_range
    right_outside_fingers = fg & (yy >= fy0) & (yy <= fy1) & (xx >= cup_r_x - 2.0) & (xx <= cup_x_top[1] + 80.0)
    right_finger_zone = (yy >= fy0) & (yy <= fy1) & (xx >= cup_x_bot[1] - 60.0) & (xx <= cup_x_top[1] + 80.0)
    seed_r = right_outside_fingers & peach_skin
    cand_r = right_finger_zone & (peach_skin | right_outside_fingers)
    lbl_r, _ = ndimage.label(cand_r)
    touch_r = np.unique(lbl_r[seed_r])
    right_fingers = np.isin(lbl_r, touch_r[touch_r > 0])
    right_fingers = right_fingers | (ndimage.binary_dilation(right_fingers, iterations=4) & fg & right_finger_zone & (lum < 185))
    right_fingers |= right_outside_fingers

    ty0, ty1 = thumb_y_range
    thumb_zone = (yy >= ty0) & (yy <= ty1) & (xx >= cup_x_top[0] - 72.0) & (xx <= cup_x_top[0] + 55.0)
    thumb_seed = fg & thumb_zone & (xx <= cup_l_x - 2.0) & peach_skin
    cand_t = thumb_zone & (peach_skin | (fg & (xx <= cup_l_x)))
    lbl_t, _ = ndimage.label(cand_t)
    touch_t = np.unique(lbl_t[thumb_seed])
    thumb_front = np.isin(lbl_t, touch_t[touch_t > 0])
    thumb_front = thumb_front | (ndimage.binary_dilation(thumb_front, iterations=4) & fg & thumb_zone & (lum < 185))
    t_thumb = np.clip((xx - (cup_x_top[0] - 64.0)) / 36.0, 0.0, 1.0)
    thumb_alpha = np.where(thumb_front, arr[..., 3] * t_thumb, 0.0)

    front_alpha = np.maximum(np.where(right_fingers, arr[..., 3], 0.0), thumb_alpha)

    # Layer 2: complete cup + dome + straw
    cup_mask = fg & in_cup_env
    cup_mask &= ~((yy >= fy0) & (yy <= fy1 + 5) & (xx > cup_r_x + 1.0))
    cup_mask &= ~((yy >= ty0 - 10) & (xx < cup_l_x - 1.0))

    back_arr = np.zeros((H, W, 4), dtype=np.uint8)
    back_arr[back_mask] = np.clip(arr[back_mask], 0, 255).astype(np.uint8)

    cup_arr = np.zeros((H, W, 4), dtype=np.uint8)
    cup_arr[cup_mask] = np.clip(arr[cup_mask], 0, 255).astype(np.uint8)

    front_arr = np.zeros((H, W, 4), dtype=np.uint8)
    front_arr[..., :3] = np.clip(arr[..., :3], 0, 255).astype(np.uint8)
    front_arr[..., 3] = np.clip(front_alpha, 0, 255).astype(np.uint8)

    return Image.fromarray(back_arr), Image.fromarray(cup_arr), Image.fromarray(front_arr)


def split_outfit_collar_back_front(
    topwear_canvas_rgba: Image.Image,
    neck_bbox: tuple[int, int, int, int],
    skin_rgb: tuple[int, int, int] = (248, 214, 202),
    gray_lum_range: tuple[float, float] = (155.0, 232.0),
    max_chroma: float = 28.0,
) -> tuple[Image.Image, Image.Image]:
    """
    Split a collared alternate outfit's full-canvas `topwear` RGBA into:
      1. `collar_back_rgba` (draw_order=45, strictly BEHIND `l05_neck=70`):
         Contains the shaded gray inner back of the shirt collar + warm collarbone skin fill behind
         the lower V-placket slit so tilting the neck never reveals a white gap.
      2. `topwear_front_rgba` (draw_order=125, strictly IN FRONT OF `l05_neck=70`):
         Original topwear with the inner back-collar neck hole cleanly cleared to `alpha = 0` while
         keeping white front collar flaps & bow tie 100% opaque.

    Args:
        topwear_canvas_rgba: Full-canvas (e.g. 1280x1280) RGBA of alternate outfit topwear.
        neck_bbox: `(x0, y0, x1, y1)` bounding box of `l05_neck` on the same canvas.
        skin_rgb: Warm collarbone skin color sampled from lower edge of `l05_neck`.
    """
    arr = np.array(topwear_canvas_rgba.convert("RGBA"), dtype=np.uint8)
    H, W = arr.shape[:2]
    yy, xx = np.mgrid[0:H, 0:W]
    nx0, ny0, nx1, ny1 = neck_bbox
    ncx = 0.5 * (nx0 + nx1)

    rgb = arr[..., :3].astype(np.float32)
    a = arr[..., 3]
    lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    chroma = np.max(rgb, axis=2) - np.min(rgb, axis=2)

    # Inner back-collar is low-chroma shaded gray inside/slightly wider than the neck opening
    collar_zone = (
        (xx >= nx0 - 18) & (xx <= nx1 + 18) & (yy >= ny0 - 20) & (yy <= ny1 + 28)
    )
    is_gray_inner = (
        collar_zone
        & (a > 20)
        & (lum >= gray_lum_range[0])
        & (lum <= gray_lum_range[1])
        & (chroma <= max_chroma)
    )
    # Flood-fill from center of neck opening to isolate ONLY the contiguous back-collar oval
    lbl, _ = ndimage.label(is_gray_inner)
    seed_zone = (np.abs(xx - ncx) <= 22) & (yy >= ny0) & (yy <= ny1) & is_gray_inner
    seed_labels = np.unique(lbl[seed_zone])
    back_collar = np.isin(lbl, seed_labels[seed_labels > 0])
    # Expand 2px to absorb dark-gray inner collar seam cleanly
    back_collar_dil = ndimage.binary_dilation(back_collar, iterations=2) & collar_zone & (a > 20)

    collar_back_arr = np.zeros((H, W, 4), dtype=np.uint8)
    collar_back_arr[back_collar_dil] = arr[back_collar_dil]

    # Paint warm collarbone skin fill behind lower V-placket slit inside collar_back_arr
    v_fill = (
        (np.abs(xx - ncx) <= (nx1 - nx0) * 0.42)
        & (yy >= ny1 - 24)
        & (yy <= ny1 + 36)
        & (collar_back_arr[..., 3] < 200)
    )
    collar_back_arr[v_fill, :3] = np.array(skin_rgb, dtype=np.uint8)
    collar_back_arr[v_fill, 3] = 255

    # Clear inner back-collar opening from front topwear (with 1px soft feather)
    front_arr = arr.copy()
    front_arr[back_collar, 3] = 0
    return Image.fromarray(collar_back_arr), Image.fromarray(front_arr)


def generate_dynamic_neck_shadow(
    out_dir: Path,
    neck_center_x: float = 640.0,
    chin_y: float = 396.0,
    canvas_size: tuple[int, int] = (1280, 1280),
    shadow_rgba: tuple[int, int, int, int] = (214, 162, 160, 145),
    blur_radius: float = 6.5,
    filename: str = "fx_neck_shadow.png",
) -> dict:
    """
    Generate a soft V-curved warm anime chin-cast neck shadow (`fx_neck_shadow.png`) designed to be
    parented to `DeformFaceContour` and clipped via `masked_by=[ArtMeshNeck]` in `Multiply` mode.
    """
    W, H = canvas_size
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    patch = Image.new("RGBA", (160, 140), (0, 0, 0, 0))
    d = ImageDraw.Draw(patch)
    pts = [
        (10, 10), (150, 10), (150, 62),
        (122, 82), (98, 96), (80, 102), (62, 96), (38, 82),
        (10, 62),
    ]
    d.polygon(pts, fill=shadow_rgba)
    patch = patch.filter(ImageFilter.GaussianBlur(radius=blur_radius))
    canvas.alpha_composite(patch, (int(round(neck_center_x - 80)), int(round(chin_y - 66))))
    return save_canvas_part(canvas, out_dir, filename, pad=2)


def main() -> None:
    ap = argparse.ArgumentParser(description="v3.0 Ultimate 4-layer hand/prop, collar split & neck shadow toolkit")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_sh = sub.add_parser("neck-shadow", help="Generate dynamic chin-cast neck shadow PNG + JSON metadata")
    p_sh.add_argument("--out-dir", type=Path, required=True)
    p_sh.add_argument("--neck-cx", type=float, default=640.0)
    p_sh.add_argument("--chin-y", type=float, default=396.0)
    p_sh.add_argument("--filename", type=str, default="fx_neck_shadow.png")

    args = ap.parse_args()
    if args.cmd == "neck-shadow":
        meta = generate_dynamic_neck_shadow(
            out_dir=args.out_dir,
            neck_center_x=args.neck_cx,
            chin_y=args.chin_y,
            filename=args.filename,
        )
        print(json.dumps(meta, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
