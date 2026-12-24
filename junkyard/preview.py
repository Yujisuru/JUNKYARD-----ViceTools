"""Quick pictures of a bake, front and back, drawn as points (no 3D viewer needed)."""
from __future__ import annotations

import numpy as np
from PIL import Image


def splat(points: np.ndarray, rgba: np.ndarray, view: str = "front", size: int = 768,
          base=(150, 150, 150), radius: int = 2) -> Image.Image:
    """Orthographic view with a depth test. glTF axes: +Y up; SixNG garments face -Z, so 'front' is
    seen from -Z. Texels without the print (alpha 0) show in the grey `base`."""
    p = points.astype(np.float64)
    if view == "front":
        x, y, near = p[:, 0], p[:, 1], -p[:, 2]
    elif view == "back":
        x, y, near = -p[:, 0], p[:, 1], p[:, 2]
    elif view == "left":
        x, y, near = p[:, 2], p[:, 1], p[:, 0]
    else:
        x, y, near = -p[:, 2], p[:, 1], -p[:, 0]
    lo = np.array([x.min(), y.min()])
    hi = np.array([x.max(), y.max()])
    span = float(max(hi - lo)) * 1.06 or 1.0
    cx, cy = (lo + hi) / 2
    xi = np.clip(np.round(((x - cx) / span + 0.5) * (size - 1)).astype(int), 0, size - 1)
    yi = np.clip(np.round((0.5 - (y - cy) / span) * (size - 1)).astype(int), 0, size - 1)
    a = rgba[:, 3:4].astype(np.float32) / 255
    col = (rgba[:, :3].astype(np.float32) * a + np.array(base, np.float32) * (1 - a)).astype(np.uint8)
    offs = [(dx, dy) for dx in range(-radius, radius + 1) for dy in range(-radius, radius + 1)]
    zbuf = np.full(size * size, -np.inf)
    for dx, dy in offs:
        k = np.clip(yi + dy, 0, size - 1) * size + np.clip(xi + dx, 0, size - 1)
        np.maximum.at(zbuf, k, near)
    tol = 0.01 * span
    img = np.full((size * size, 3), 255, np.uint8)
    order = np.argsort(near)
    for dx, dy in offs:
        k = np.clip(yi + dy, 0, size - 1) * size + np.clip(xi + dx, 0, size - 1)
        vis = near >= zbuf[k] - tol
        sel = order[vis[order]]
        img[k[sel]] = col[sel]
    return Image.fromarray(img.reshape(size, size, 3))


def sheet(points: np.ndarray, rgba: np.ndarray, size: int = 640) -> Image.Image:
    f = splat(points, rgba, "front", size)
    b = splat(points, rgba, "back", size)
    out = Image.new("RGB", (size * 2 + 20, size + 30), (255, 255, 255))
    out.paste(f, (0, 30))
    out.paste(b, (size + 20, 30))
    try:
        from PIL import ImageDraw
        d = ImageDraw.Draw(out)
        d.text((10, 8), "front", fill=(0, 0, 0))
        d.text((size + 30, 8), "back", fill=(0, 0, 0))
    except Exception:  # noqa: BLE001 - labels are a nicety
        pass
    return out
