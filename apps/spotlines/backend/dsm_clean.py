"""The PAT DSM without wire spikes: around every aerial wire way (the linear kinds
of infra.kind: power lines, lifts, telecom, pipes) the DSM within 8 m becomes the
median of the 16 x 16 m square around each pixel. Done once per 500 m sheet; the result is cached in a
directory named after this file's hash, so an edit of the code (RADIUS_M too)
rebuilds the sheets by itself. OSM changes do not: delete the directory.
Display (main._DSM_SOURCES) and analysis (anchors.dsm_surface) read these sheets."""
from __future__ import annotations

import hashlib
import os
import threading
from pathlib import Path

import numpy as np
import rasterio
from rasterio import features
from rasterio.warp import transform, transform_bounds
from numpy.lib.stride_tricks import sliding_window_view
from shapely.geometry import LineString

from mapengine import dem

from . import infra

RADIUS_M = 8.0  # band half-width and window half-side
PCT = 50  # the median
UTM = "EPSG:25832"
VERSION = hashlib.sha1(Path(__file__).read_bytes()).hexdigest()[:8]
DIR = dem.CACHE_DIR / f"pat05_dsm_clean_{VERSION}"
_lock = threading.Lock()


def despike(a, tf, lines, nodata=None, radius=RADIUS_M):
    """a (float32 grid, affine tf) with the pixels within `radius` m of the UTM
    LineStrings `lines` replaced by the PCT percentile of the 2*radius square around them.
    Only the band pixels are computed (~0.1 s per wire on a 1000 px sheet; a full
    percentile_filter is ~8 s)."""
    if not lines:
        return a
    res = abs(tf.a)
    mask = features.rasterize([(ln.buffer(radius), 1) for ln in lines], a.shape, transform=tf,
                              dtype="uint8", all_touched=True).astype(bool)
    r = int(round(radius / res))
    bad = ~np.isfinite(a) if nodata is None else (~np.isfinite(a) | (a == nodata))
    # ponytail: nodata counts as +inf (a high value), so it lifts the percentile a little
    # near sheet holes; per-window valid counts if that matters.
    win = sliding_window_view(np.pad(np.where(bad, np.inf, a), r, mode="edge"), (2 * r + 1,) * 2)
    iy, ix = np.nonzero(mask & ~bad)
    n = (2 * r + 1) ** 2
    k = n * PCT // 100
    out = a.copy()
    for s in range(0, len(iy), 4096):  # chunks: 4096 windows of 33 x 33 floats = 18 MB
        y, x = iy[s:s + 4096], ix[s:s + 4096]
        v = np.partition(win[y, x].reshape(-1, n), k, axis=1)[:, k]
        out[y, x] = np.where(np.isfinite(v), v, a[y, x])
    return out


def _wires(bounds):
    """UTM LineStrings of the aerial wires in a UTM bbox (+ radius)."""
    x0, y0, x1, y1 = bounds[0] - RADIUS_M, bounds[1] - RADIUS_M, bounds[2] + RADIUS_M, bounds[3] + RADIUS_M
    w, s, e, n = transform_bounds(UTM, "EPSG:4326", x0, y0, x1, y1)
    out = []
    for f in infra.fetch(s, w, n, e)["features"]:
        if f["properties"]["kind"] in infra._LINEAR and f["geometry"]["type"] == "LineString":
            xs, ys = transform("EPSG:4326", UTM, *zip(*f["geometry"]["coordinates"]))
            out.append(LineString(list(zip(xs, ys))))
    return out


def sheet(key, download=True):
    """The despiked copy of a raw DSM sheet (built on first use), or None without the raw sheet."""
    raw = dem.pat05_sheet(key, download, dem.PAT05_DSM_URL, "pat05_dsm")
    if not raw:
        return None
    dest = DIR / f"{key[0]}_{key[1]}.tif"
    if dest.exists():
        return dest
    with rasterio.open(raw) as ds:
        prof, a = ds.profile, ds.read(1)
        try:
            lines = _wires(tuple(ds.bounds))
        except Exception as err:  # no OSM now: the raw sheet, not cached, so the next read tries again
            print(f"    dsm_clean: no wires for sheet {key} ({err}), raw sheet used", flush=True)
            return Path(raw)
        a = despike(a, ds.transform, lines, ds.nodata)
    DIR.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(f".{os.getpid()}.{threading.get_ident()}.part")
    with rasterio.open(part, "w", **prof) as out:
        out.write(a, 1)
    part.rename(dest)
    return dest


def paths(bbox, download=True):
    """Despiked DSM sheets touching a WGS84 bbox (dem.pat05_dsm_paths, cleaned)."""
    for key in dem.utm32_keys(bbox, 500, dem.PAT_EXTENT):
        p = sheet(key, download)
        if p:
            yield str(p)


if __name__ == "__main__":
    from rasterio.transform import from_origin
    tf = from_origin(0, 100, 0.5, 0.5)
    a = np.full((200, 200), 10, np.float32)
    a[100, 20:180] = 25  # a wire's spike along y = 50
    a[10, 10] = 30       # a lone tree far from it
    out = despike(a, tf, [LineString([(0, 50), (100, 50)])])
    assert out[100, 20:180].max() == 10 and out[10, 10] == 30
    a[100 - 18, 50] = 25  # 9 m off the line: outside the 8 m band, kept
    assert despike(a, tf, [LineString([(0, 50), (100, 50)])])[82, 50] == 25
    a[90:111, 40:61] = 20  # a 10 m crown under the wire: < 50 % of the window, cut to the ground
    assert despike(a, tf, [LineString([(0, 50), (100, 50)])])[100, 50] == 10
    print("ok")
