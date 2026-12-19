#!/usr/bin/env python3
"""生成松烟主题的静态淡墨山水场景位图。

每个明暗模式输出一张 `{mode}-scene.webp`：宣纸底、光晕、远山、中山、近岸、云雾、水下倒影
与深色模式的冷月都在同一张图里。山体由少量主峰的关键点插值后叠加低频起伏，边缘柔化，
不绘制轮廓线、皴线与苔点；倒影由镜像山体压缩、逐行抖动与柔化得到。主题 CSS 直接绘制
这一张场景图，不含动画。山体色与纸底的 CIELAB 明度差控制在 20 以内，山脊最高点位于
画面 40% 高度以下。

重建命令（容器内已安装 numpy 与 Pillow）：
    docker exec ai_group_backend python scripts/generate_ink_theme_art.py
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

BASE_DIR = Path(__file__).resolve().parents[1]
DEFAULT_OUT = BASE_DIR / "plugins" / "skin-ink" / "assets"

SCENE_W, SCENE_H = 1600, 900
WATER_LINE = 0.82
REFLECT_OFFSET = 0.12
REFLECT_COMPRESS = 2.15

PAPER = {"light": (236, 234, 229), "dark": (10, 16, 24)}
MOUNTAIN_DELTA = 19.4

# 山体配置：points 为山脊关键点 (x, y)，坐标按画布宽高比例；base 为山脚所在高度；
# alpha 为该层墨色上限；edge 为山脊羽化宽度（像素）；fade_start 为山脚开始淡出的深度比例；
# swell、roll、rough 为三级山脊起伏幅度（画布高度比例）；waist_* 控制山腰雾带。
MOUNTAINS: dict[str, list[dict[str, object]]] = {
    "far": [
        {"base": 0.63, "alpha": 0.38, "edge": 10.0, "fade_start": 0.34,
         "swell": 0.016, "roll": 0.007, "rough": 0.003,
         "waist_cut": 0.22, "waist_y": 0.550, "waist_h": 0.034,
         "points": [
             (0.000, 0.565), (0.080, 0.555), (0.160, 0.540), (0.240, 0.527),
             (0.320, 0.515), (0.400, 0.503), (0.480, 0.492), (0.560, 0.480),
             (0.630, 0.465), (0.690, 0.450), (0.740, 0.437), (0.790, 0.440),
             (0.840, 0.455), (0.900, 0.468), (0.950, 0.478), (1.000, 0.488),
         ]},
    ],
    "mid": [
        {"base": 0.82, "alpha": 0.84, "edge": 12.0, "fade_start": 0.45,
         "swell": 0.018, "roll": 0.008, "rough": 0.003,
         "waist_cut": 0.50, "waist_y": 0.675, "waist_h": 0.045,
         "points": [
             (0.000, 0.575), (0.080, 0.560), (0.160, 0.545), (0.240, 0.527),
             (0.320, 0.507), (0.400, 0.483), (0.460, 0.457), (0.510, 0.433),
             (0.550, 0.417), (0.590, 0.413), (0.640, 0.427), (0.700, 0.450),
             (0.760, 0.470), (0.820, 0.483), (0.880, 0.490), (0.940, 0.503),
             (1.000, 0.515),
         ]},
    ],
    "near": [
        {"base": 1.30, "alpha": 0.97, "edge": 13.0, "fade_start": 0.92,
         "swell": 0.004, "roll": 0.003, "rough": 0.002,
         "waist_cut": 0.0, "waist_y": 0.80, "waist_h": 0.05,
         "points": [
             (0.000, 0.905), (0.060, 0.895), (0.120, 0.905), (0.180, 0.925),
             (0.220, 0.955), (0.250, 0.990), (0.270, 1.020), (0.285, 1.060),
         ]},
        {"base": 1.30, "alpha": 0.97, "edge": 13.0, "fade_start": 0.92,
         "swell": 0.004, "roll": 0.003, "rough": 0.002,
         "waist_cut": 0.0, "waist_y": 0.80, "waist_h": 0.05,
         "points": [
             (0.715, 1.060), (0.730, 1.020), (0.760, 0.990), (0.800, 0.965),
             (0.850, 0.945), (0.900, 0.930), (0.950, 0.918), (1.000, 0.910),
         ]},
    ],
}

MIST_BANDS = [(0.535, 0.040, 0.45), (0.610, 0.055, 0.90), (0.685, 0.038, 0.60)]


def _rng(seed: int, name: str) -> np.random.Generator:
    return np.random.default_rng([seed, *[ord(ch) for ch in name]])


def smoothstep(edge0: float, edge1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _value_noise(w: int, h: int, cells_x: int, cells_y: int, rng: np.random.Generator) -> np.ndarray:
    grid = rng.random((cells_y + 1, cells_x + 1), dtype=np.float32)
    gy, gx = grid.shape
    ys = np.linspace(0.0, gy - 1.0, h, dtype=np.float32)
    xs = np.linspace(0.0, gx - 1.0, w, dtype=np.float32)
    y0 = np.floor(ys).astype(np.int32)
    x0 = np.floor(xs).astype(np.int32)
    y1 = np.minimum(y0 + 1, gy - 1)
    x1 = np.minimum(x0 + 1, gx - 1)
    fy = (ys - y0)[:, None]
    fx = (xs - x0)[None, :]
    sy = fy * fy * (3.0 - 2.0 * fy)
    sx = fx * fx * (3.0 - 2.0 * fx)
    top = grid[y0][:, x0] * (1.0 - sx) + grid[y0][:, x1] * sx
    bottom = grid[y1][:, x0] * (1.0 - sx) + grid[y1][:, x1] * sx
    return top * (1.0 - sy) + bottom * sy


def _fbm(w: int, h: int, rng: np.random.Generator, *, cells_x: float, cells_y: float,
         octaves: int, gain: float = 0.5) -> np.ndarray:
    total = np.zeros((h, w), dtype=np.float32)
    amplitude = 1.0
    norm = 0.0
    cx, cy = float(cells_x), float(cells_y)
    for _ in range(octaves):
        total += amplitude * _value_noise(w, h, max(1, int(round(cx))), max(1, int(round(cy))), rng)
        norm += amplitude
        amplitude *= gain
        cx *= 2.0
        cy *= 2.0
    return total / norm


def _fbm1d(xs: np.ndarray, rng: np.random.Generator, *, cells: float, octaves: int, gain: float = 0.55) -> np.ndarray:
    total = np.zeros(xs.shape, dtype=np.float32)
    amplitude = 1.0
    norm = 0.0
    c = float(cells)
    for _ in range(octaves):
        n = max(2, int(round(c)))
        pts = rng.random(n + 1, dtype=np.float32)
        t = np.clip(xs, 0.0, 1.0) * n
        i = np.minimum(t.astype(np.int32), n - 1)
        f = t - i
        s = f * f * (3.0 - 2.0 * f)
        total += amplitude * (pts[i] * (1.0 - s) + pts[i + 1] * s)
        norm += amplitude
        amplitude *= gain
        c *= 2.0
    return total / norm


def _blur_alpha(alpha: np.ndarray, radius: float) -> np.ndarray:
    image = Image.fromarray(np.uint8(np.clip(alpha, 0.0, 1.0) * 255.0), "L")
    image = image.filter(ImageFilter.GaussianBlur(radius))
    return np.asarray(image, dtype=np.float32) / 255.0


def _blur_rgba(rgba: np.ndarray, radius: float) -> np.ndarray:
    rgb = Image.fromarray(np.uint8(np.clip(rgba[..., :3], 0.0, 255.0))).filter(ImageFilter.GaussianBlur(radius))
    alpha = Image.fromarray(np.uint8(np.clip(rgba[..., 3], 0.0, 1.0) * 255.0), "L").filter(ImageFilter.GaussianBlur(radius))
    out = np.empty(rgba.shape, dtype=np.float32)
    out[..., :3] = np.asarray(rgb, dtype=np.float32)
    out[..., 3] = np.asarray(alpha, dtype=np.float32) / 255.0
    return out


def _over(dst: np.ndarray, src: np.ndarray) -> np.ndarray:
    """标准 alpha 合成：src 叠在 dst 之上，输入输出均为 RGB 0..255、alpha 0..1。"""
    sa = src[..., 3:4]
    da = dst[..., 3:4]
    out_a = sa + da * (1.0 - sa)
    numerator = src[..., :3] * sa + dst[..., :3] * da * (1.0 - sa)
    out_rgb = np.where(out_a > 1e-6, numerator / np.maximum(out_a, 1e-6), 0.0)
    return np.dstack([out_rgb, out_a]).astype(np.float32)


def _lab_l_array(rgb: np.ndarray) -> np.ndarray:
    """把 sRGB 0..255 数组转换为 CIELAB 明度 L*。"""
    c = np.clip(np.asarray(rgb, dtype=np.float64) / 255.0, 0.0, 1.0)
    linear = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    y = 0.2126 * linear[..., 0] + 0.7152 * linear[..., 1] + 0.0722 * linear[..., 2]
    f = np.where(y > 216.0 / 24389.0, np.cbrt(y), (841.0 / 108.0) * y + 4.0 / 29.0)
    return 116.0 * f - 16.0


def _lab_l(rgb: tuple[float, float, float]) -> float:
    return float(_lab_l_array(np.asarray(rgb, dtype=np.float64)))


def _gray_for_l(target: float) -> tuple[int, int, int]:
    low, high = 0, 255
    while low < high:
        mid = (low + high) // 2
        if _lab_l((mid, mid, mid)) < target:
            low = mid + 1
        else:
            high = mid
    return (low, low, low)


def _palette(mode: str) -> dict[str, tuple[int, int, int]]:
    """按纸底明度标定山、雾与水的纯灰墨色。"""
    base = _lab_l(PAPER[mode])
    if mode == "light":
        return {
            "mountain": _gray_for_l(base - MOUNTAIN_DELTA),
            "mist": _gray_for_l(base + 7.5),
            "water": _gray_for_l(base - 4.5),
        }
    return {
        "mountain": _gray_for_l(base + MOUNTAIN_DELTA),
        "mist": _gray_for_l(base + 13.0),
        "water": _gray_for_l(base + 4.5),
    }


def _ridge_curve(rng: np.random.Generator, cfg: dict[str, object]) -> tuple[np.ndarray, np.ndarray, float, np.ndarray]:
    """把山脊关键点插值并平滑，再叠加三级低频起伏，返回 (xs, ridge_y, base_y, valid)。"""
    xs = np.arange(SCENE_W, dtype=np.float32)
    points = sorted(cfg["points"])  # type: ignore[arg-type]
    px = np.array([float(point[0]) for point in points], dtype=np.float32) * SCENE_W
    py = np.array([float(point[1]) for point in points], dtype=np.float32) * SCENE_H
    ridge = np.interp(xs, px, py).astype(np.float32)
    window = max(1, int(round(SCENE_W * 0.030)))
    kernel = np.ones(2 * window + 1, dtype=np.float32) / (2 * window + 1)
    ridge = np.convolve(np.pad(ridge, window, mode="edge"), kernel, mode="valid").astype(np.float32)
    span = xs / SCENE_W
    ridge += (_fbm1d(span, rng, cells=5, octaves=3, gain=0.55) - 0.5) * float(cfg["swell"]) * SCENE_H
    ridge += (_fbm1d(span, rng, cells=17, octaves=3, gain=0.55) - 0.5) * float(cfg["roll"]) * SCENE_H
    ridge += (_fbm1d(span, rng, cells=60, octaves=2, gain=0.55) - 0.5) * float(cfg["rough"]) * SCENE_H
    base = float(cfg["base"]) * SCENE_H
    ridge = np.clip(ridge, SCENE_H * 0.40, base - 8.0)
    valid = (xs >= px[0] - 0.5) & (xs <= px[-1] + 0.5)
    return xs, ridge, base, valid


def _render_mountain(rng: np.random.Generator, mode: str, palette: dict[str, tuple[int, int, int]],
                     cfg: dict[str, object]) -> np.ndarray:
    """生成一层淡墨山体：柔边色块、纯灰墨色、低频浓淡与山腰雾带。"""
    xs, ridge, base, valid = _ridge_curve(rng, cfg)
    ys = np.arange(SCENE_H, dtype=np.float32)[:, None]
    depth = ys - ridge[None, :]
    edge = float(cfg["edge"])
    top = smoothstep(-0.35 * edge, 0.75 * edge, depth)
    span_px = np.maximum(base - ridge, 1.0)[None, :]
    t = depth / span_px
    profile = 1.0 - smoothstep(float(cfg["fade_start"]), 1.0, t)

    body = 0.86 + 0.14 * (1.0 - smoothstep(0.0, 0.65, t))
    alpha = float(cfg["alpha"]) * top * profile * body
    y_norm = ys / SCENE_H
    cloud_x = 0.35 + 0.65 * smoothstep(
        0.28, 0.72, _fbm1d(xs / SCENE_W, rng, cells=4, octaves=3, gain=0.55)
    )[None, :]
    waist = np.exp(-((y_norm - float(cfg["waist_y"])) / float(cfg["waist_h"])) ** 2)
    alpha *= 1.0 - float(cfg["waist_cut"]) * waist * cloud_x

    wash = _fbm(SCENE_W, SCENE_H, rng, cells_x=3, cells_y=4, octaves=4, gain=0.55)
    alpha *= 0.93 + 0.10 * (wash - 0.5)
    alpha = np.clip(alpha * valid[None, :], 0.0, 0.985)

    rgba = np.empty((SCENE_H, SCENE_W, 4), dtype=np.float32)
    rgba[..., :3] = np.array(palette["mountain"], dtype=np.float32)[None, None, :]
    rgba[..., 3] = alpha
    return rgba


def _paint_layer(rng: np.random.Generator, mode: str, layer: str) -> np.ndarray:
    palette = _palette(mode)
    image = np.zeros((SCENE_H, SCENE_W, 4), dtype=np.float32)
    for cfg in MOUNTAINS[layer]:
        image = _over(image, _render_mountain(rng, mode, palette, cfg))
    return image


def _render_mist(rng: np.random.Generator, mode: str) -> np.ndarray:
    """生成横向山腰云雾：三条柔边云带，云团由低频噪声调制，两端渐隐。"""
    palette = _palette(mode)
    w, h = SCENE_W, SCENE_H
    ys = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    xs = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
    cloud = _fbm(w, h, rng, cells_x=4, cells_y=9, octaves=4, gain=0.56)
    drift = _fbm(w, h, rng, cells_x=2, cells_y=4, octaves=3, gain=0.55)
    density = np.zeros((h, w), dtype=np.float32)
    for center, sigma, strength in MIST_BANDS:
        envelope = np.exp(-((ys - center) / sigma) ** 2)
        x_edge = smoothstep(0.0, 0.16, xs) * (1.0 - smoothstep(0.84, 1.0, xs))
        wisp = 0.35 + 0.65 * smoothstep(0.25, 0.70, cloud * 0.72 + drift * 0.55)
        density = np.maximum(density, strength * envelope * wisp * x_edge)
    alpha = _blur_alpha(np.clip(density * 0.86, 0.0, 0.82), 3.6)
    rgba = np.empty((h, w, 4), dtype=np.float32)
    rgba[..., :3] = np.array(palette["mist"], dtype=np.float32)[None, None, :]
    rgba[..., 3] = alpha
    return rgba


def _offset_rows(source: np.ndarray, offsets: np.ndarray) -> np.ndarray:
    """按行水平平移 RGBA 数组，空出的列保持透明。"""
    h, w = source.shape[:2]
    cols = np.arange(w, dtype=np.int32)[None, :] + offsets[:, None].astype(np.int32)
    valid = (cols >= 0) & (cols < w)
    cols = np.clip(cols, 0, w - 1)
    rows = np.arange(h, dtype=np.int32)[:, None]
    sampled = source[rows, cols]
    sampled[~valid] = 0.0
    return sampled


def _render_water(rng: np.random.Generator, mode: str, palette: dict[str, tuple[int, int, int]],
                  source: np.ndarray) -> np.ndarray:
    """生成静态的水下倒影：镜像山体经压缩、行抖动与柔化后叠在淡灰水色上。"""
    h, w = SCENE_H, SCENE_W
    top = int(round(WATER_LINE * h))
    water_h = h - top
    d = np.arange(water_h, dtype=np.float32)
    d_norm = d / max(water_h - 1, 1)
    rgba = np.zeros((h, w, 4), dtype=np.float32)
    tint = np.array(palette["water"], dtype=np.float32)

    ramp = smoothstep(0.0, 26.0, d) * (0.65 + 0.35 * d_norm)
    rgba[top:, :, :3] = tint
    rgba[top:, :, 3] = (0.46 * ramp)[:, None]

    soft = _blur_rgba(source, 2.2)
    src_y = (WATER_LINE - REFLECT_OFFSET) * h - d * REFLECT_COMPRESS
    valid = (src_y >= 0.0) & (src_y < h)
    row_indices = np.clip(src_y.astype(np.int32), 0, h - 1)
    wave = (
        np.sin(d * 0.16 + 0.7) * 1.2
        + np.sin(d * 0.055 + 2.1) * 2.0
        + (_fbm1d(d_norm, rng, cells=12, octaves=3) - 0.5) * (4.0 + 12.0 * d_norm)
    )
    sampled = _offset_rows(soft[row_indices], wave)
    band = _fbm1d(d_norm, rng, cells=7, octaves=2)
    breakup = (0.62 + 0.38 * smoothstep(0.25, 0.75, band))[:, None]
    fade = (1.0 - 0.30 * d_norm)[:, None]
    entry = smoothstep(0.0, 18.0, d)[:, None]
    reflect_alpha = np.clip(
        sampled[..., 3] * 0.44 * breakup * fade * entry * valid[:, None], 0.0, 0.50
    )
    reflect_rgb = sampled[..., :3] * 0.82 + tint[None, None, :] * 0.18
    reflection = np.dstack([reflect_rgb, reflect_alpha]).astype(np.float32)
    rgba[top:] = _over(rgba[top:], reflection)
    return rgba

def _scene_background(mode: str) -> np.ndarray:
    paper = np.array(PAPER[mode], dtype=np.float32)
    ys = np.linspace(0.0, 1.0, SCENE_H, dtype=np.float32)[:, None]
    xs = np.linspace(0.0, 1.0, SCENE_W, dtype=np.float32)[None, :]
    canvas = np.empty((SCENE_H, SCENE_W, 3), dtype=np.float32)
    canvas[:] = paper[None, None, :]
    if mode == "light":
        glow = np.exp(-(((xs - 0.68) / 0.50) ** 2 + ((ys - 0.06) / 0.36) ** 2))
        canvas += glow[..., None] * np.array([14, 13, 9], dtype=np.float32)
    else:
        top = np.array([20, 32, 46], dtype=np.float32)
        t = smoothstep(0.0, 0.58, ys)
        canvas[:] = top[None, None, :] * (1.0 - t)[..., None] + paper[None, None, :] * t[..., None]
        glow = np.exp(-(((xs - 0.78) / 0.36) ** 2 + ((ys - 0.16) / 0.28) ** 2))
        canvas += glow[..., None] * np.array([10, 16, 22], dtype=np.float32)
        moon = np.exp(-(((xs - 0.78) / 0.020) ** 2 + ((ys - 0.16) / 0.034) ** 2))
        canvas = canvas * (1.0 - 0.86 * moon[..., None]) + np.array([226, 236, 246], dtype=np.float32) * (0.86 * moon[..., None])
    return np.clip(canvas, 0.0, 255.0)


LAYER_ORDER = [
    ("far", 1.0),
    ("mist", 0.82),
    ("mid", 1.0),
    ("water", 1.0),
    ("near", 1.0),
]


def _blend(canvas: np.ndarray, layer: np.ndarray, opacity: float = 1.0) -> None:
    alpha = np.clip(layer[..., 3] * opacity, 0.0, 1.0)[..., None]
    canvas[:] = canvas * (1.0 - alpha) + layer[..., :3] * alpha


def _compose_scene(mode: str, layers: dict[str, np.ndarray]) -> np.ndarray:
    canvas = _scene_background(mode)
    for name, opacity in LAYER_ORDER:
        _blend(canvas, layers[name], opacity)
    return np.clip(canvas, 0.0, 255.0)


def _report_contrast(mode: str, layers: dict[str, np.ndarray]) -> float:
    """把山水层叠到纸底上，返回相对纸底的最大 CIELAB 明度差。"""
    base_l = _lab_l(PAPER[mode])
    canvas = np.empty((SCENE_H, SCENE_W, 3), dtype=np.float32)
    canvas[:] = np.array(PAPER[mode], dtype=np.float32)[None, None, :]
    peak = 0.0
    for name, opacity in LAYER_ORDER:
        _blend(canvas, layers[name], opacity)
        contrast = np.abs(_lab_l_array(canvas) - base_l)
        peak = max(peak, float(contrast.max()))
    return peak


def _write_scene(rgb: np.ndarray, path: Path, quality: int = 84) -> int:
    image = Image.fromarray(np.uint8(np.clip(rgb, 0.0, 255.0)), "RGB")
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, "WEBP", quality=quality, method=5)
    return path.stat().st_size


def build_assets(seed: int, out_dir: Path) -> None:
    for mode in ("light", "dark"):
        far = _paint_layer(_rng(seed, f"{mode}-far"), mode, "far")
        mid = _paint_layer(_rng(seed, f"{mode}-mid"), mode, "mid")
        near = _paint_layer(_rng(seed, f"{mode}-near"), mode, "near")
        combined = _over(_over(far, mid), near)
        palette = _palette(mode)
        layers: dict[str, np.ndarray] = {
            "far": far,
            "mid": mid,
            "near": near,
            "mist": _render_mist(_rng(seed, f"{mode}-mist"), mode),
            "water": _render_water(_rng(seed, f"{mode}-water"), mode, palette, combined),
        }
        contrast = _report_contrast(mode, layers)
        print(f"{mode} 相对纸底最大明度差 ΔL*={contrast:.1f}（上限 20）")
        if contrast > 20.0:
            raise SystemExit(f"{mode} 素材明度差 {contrast:.1f} 超过 20")
        scene = _compose_scene(mode, layers)
        size = _write_scene(scene, out_dir / f"{mode}-scene.webp")
        print(f"{mode}-scene.webp {size // 1024}KB")


def main() -> None:
    parser = argparse.ArgumentParser(description="生成松烟主题的静态淡墨山水场景位图")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="素材输出目录")
    parser.add_argument("--seed", type=int, default=20261218, help="随机种子")
    args = parser.parse_args()
    build_assets(args.seed, Path(args.out))


if __name__ == "__main__":
    main()
