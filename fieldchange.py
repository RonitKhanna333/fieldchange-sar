#!/usr/bin/env python3
"""Offline water-change check for two SAR backscatter images (dB) of the same place.

Needs no network at run time. Writes a georeferenced class raster, polygons
and a single-file HTML report. See README.md for accuracy and limits.
"""
import argparse
import base64
import hashlib
import html
import json
import math
import sys
from pathlib import Path

import numpy as np
import rasterio
from rasterio.features import shapes
from rasterio.io import MemoryFile
from rasterio.warp import Resampling, reproject, transform_geom
from scipy import ndimage

VERSION = "0.1"
NODATA, NO_CHANGE, NEW_WATER, WATER_BOTH, WATER_GONE = 255, 0, 1, 2, 3
CLASSES = {
    NEW_WATER: ("Newly dark, likely new water", (217, 72, 15)),
    WATER_BOTH: ("Dark in both images, likely standing water", (43, 108, 176)),
    WATER_GONE: ("No longer dark, likely receded water", (214, 158, 46)),
}
DEFAULTS = {"water_db": -14.0, "change_db": 3.0, "window": 5, "min_pixels": 30}


class InputError(Exception):
    """The image pair cannot be compared safely."""


def despeckle(db, window):
    """Average in linear power, ignoring missing pixels, then return to dB."""
    valid = np.isfinite(db)
    power = np.where(valid, 10 ** (np.where(valid, db, 0) / 10), 0)
    weight = ndimage.uniform_filter(valid.astype("float64"), window)
    mean = ndimage.uniform_filter(power, window) / np.maximum(weight, 1e-9)
    return np.where(valid, 10 * np.log10(np.maximum(mean, 1e-9)), np.nan)


def drop_small(mask, min_pixels):
    labels, count = ndimage.label(mask)
    if not count:
        return mask
    sizes = np.bincount(labels.ravel())
    keep = sizes >= min_pixels
    keep[0] = False
    return keep[labels]


def classify(before, after, water_db, change_db, window, min_pixels):
    a, b = despeckle(before, window), despeckle(after, window)
    valid = np.isfinite(a) & np.isfinite(b)
    a0, b0 = np.where(valid, a, 0), np.where(valid, b, 0)
    drop = a0 - b0
    dark_a, dark_b = valid & (a0 < water_db), valid & (b0 < water_db)
    result = np.full(before.shape, NO_CHANGE, "uint8")
    result[dark_a & dark_b] = WATER_BOTH
    result[drop_small(dark_b & ~dark_a & (drop > change_db), min_pixels)] = NEW_WATER
    result[drop_small(dark_a & ~dark_b & (-drop > change_db), min_pixels)] = WATER_GONE
    result[~valid] = NODATA
    return result, np.where(valid, drop, np.nan)


def estimate_shift(before, after):
    """Offset (rows, cols) of `after` against `before`, by phase correlation."""
    def prepare(x):
        x = despeckle(x, 3)
        x = np.where(np.isfinite(x), x, np.nanmedian(x))
        x = x - ndimage.gaussian_filter(x, 15)
        return x * np.outer(np.hanning(x.shape[0]), np.hanning(x.shape[1]))

    cross = np.fft.fft2(prepare(after)) * np.conj(np.fft.fft2(prepare(before)))
    surface = np.fft.ifft2(cross / np.maximum(np.abs(cross), 1e-12)).real
    surface = ndimage.gaussian_filter(surface, 1, mode="wrap")
    peak = np.unravel_index(surface.argmax(), surface.shape)
    spread = surface.std()
    if not np.isfinite(spread) or spread == 0:
        return [0, 0], 0.0
    strength = float((surface.max() - surface.mean()) / spread)
    shift = [int(p - n) if p > n // 2 else int(p) for p, n in zip(peak, surface.shape)]
    return shift, strength


def pixel_area_m2(transform, crs, height):
    """Area of one pixel in each row, in square metres."""
    if crs.is_projected:
        factor = crs.linear_units_factor[1]
        return np.full(height, abs(transform.determinant) * factor**2)
    lat = np.radians(transform.f + (np.arange(height) + 0.5) * transform.e)
    a, e2 = 6378137.0, 0.00669437999014
    w = 1 - e2 * np.sin(lat) ** 2
    metres = (a * (1 - e2) / w**1.5) * (a * np.cos(lat) / np.sqrt(w))
    return metres * abs(math.radians(transform.a) * math.radians(transform.e))


def load_pair(before_path, after_path, band, align):
    with rasterio.open(before_path) as src_a, rasterio.open(after_path) as src_b:
        for path, src in ((before_path, src_a), (after_path, src_b)):
            if src.crs is None:
                raise InputError(f"{path} has no coordinate system, so results could not be placed on a map.")
            if band > src.count:
                raise InputError(f"{path} has {src.count} band(s); band {band} was requested.")
            if src.transform.b or src.transform.d:
                raise InputError(f"{path} is rotated. Resample it to a north-up grid first.")
        a = src_a.read(band, masked=True).astype("float64").filled(np.nan)
        b = src_b.read(band, masked=True).astype("float64").filled(np.nan)
        same = (
            src_a.crs == src_b.crs
            and a.shape == b.shape
            and np.allclose(src_a.transform[:6], src_b.transform[:6], rtol=0, atol=abs(src_a.transform.a) * 0.01)
        )
        if not same:
            if not align:
                raise InputError(
                    "The images are on different grids (coordinate system, size or origin). "
                    "Run again with --align to resample the second image onto the first."
                )
            target = np.full(a.shape, np.nan)
            reproject(
                b, target, src_transform=src_b.transform, src_crs=src_b.crs, src_nodata=np.nan,
                dst_transform=src_a.transform, dst_crs=src_a.crs, dst_nodata=np.nan, resampling=Resampling.bilinear,
            )
            b = target
        overlap = float((np.isfinite(a) & np.isfinite(b)).mean())
        if overlap < 0.05:
            raise InputError("The images share almost no valid area.")
        for path, x in ((before_path, a), (after_path, b)):
            if not -60 < np.nanmedian(x) < 0:
                raise InputError(f"{path} does not look like backscatter in dB (median {np.nanmedian(x):.1f}).")
        return a, b, src_a.crs, src_a.transform, overlap, not same


def write_tif(path, data, crs, transform, nodata, colormap=None, **tags):
    with rasterio.open(
        path, "w", driver="GTiff", height=data.shape[0], width=data.shape[1], count=1,
        dtype=data.dtype, crs=crs, transform=transform, nodata=nodata, compress="deflate",
    ) as dst:
        dst.write(data, 1)
        dst.update_tags(**tags)
        if colormap:
            dst.write_colormap(1, colormap)


def write_polygons(path, classes, drop, crs, transform, row_area):
    """GeoJSON in WGS 84. Returns the new-water patches, largest first."""
    features = []
    area = np.broadcast_to(row_area[:, None], classes.shape)
    for value in (NEW_WATER, WATER_GONE):
        labels, _ = ndimage.label(classes == value)
        index = np.arange(1, labels.max() + 1)
        if not len(index):
            continue
        hectares = ndimage.sum(area, labels, index) / 1e4
        change = ndimage.mean(np.nan_to_num(drop), labels, index)
        for geometry, label in shapes(labels.astype("int32"), mask=labels > 0, transform=transform):
            i = int(label) - 1
            features.append({
                "type": "Feature",
                "geometry": transform_geom(crs, "EPSG:4326", geometry, precision=6),
                "properties": {
                    "class": CLASSES[value][0],
                    "hectares": round(float(hectares[i]), 2),
                    "mean_change_db": round(float(-change[i]), 1),
                },
            })
    features.sort(key=lambda f: -f["properties"]["hectares"])
    path.write_text(json.dumps({"type": "FeatureCollection", "features": features}))
    return [f for f in features if f["properties"]["class"] == CLASSES[NEW_WATER][0]]


def png_uri(rgb):
    with MemoryFile() as memory:
        with memory.open(driver="PNG", height=rgb.shape[0], width=rgb.shape[1], count=3, dtype="uint8") as dst:
            dst.write(np.moveaxis(rgb, 2, 0))
        return "data:image/png;base64," + base64.b64encode(memory.read()).decode()


def grey(db):
    scaled = np.clip((np.nan_to_num(db, nan=-25) + 25) / 25, 0, 1) * 255
    return np.repeat(scaled.astype("uint8")[:, :, None], 3, axis=2)


def write_report(path, summary, before, after, classes, patches):
    overlay = (grey(after) * 0.55 + 60).astype("uint8")
    for value, (_, colour) in CLASSES.items():
        overlay[classes == value] = colour
    esc = html.escape
    s, p = summary, summary["parameters"]
    rows = "".join(
        f"<tr><td>{i}</td><td>{f['properties']['hectares']:.1f}</td><td>{f['properties']['mean_change_db']:.1f}</td>"
        f"<td>{f['geometry']['coordinates'][0][0][1]:.4f}, {f['geometry']['coordinates'][0][0][0]:.4f}</td></tr>"
        for i, f in enumerate(patches[:5], 1)
    )
    table = (
        "<h2>Where to look first</h2><table><tr><th>#</th><th>Hectares</th><th>Mean change (dB)</th>"
        f"<th>A point on its edge (lat, lon)</th></tr>{rows}</table>" if rows else ""
    )
    synthetic = "<p><strong>Synthetic demo data. Areas are illustrative.</strong></p>" if s["synthetic_input"] else ""
    warnings = "".join(f"<p class=warn><b>Check before use:</b> {esc(w)}</p>" for w in s["warnings"])
    legend = "".join(
        f"<li><i style='background:rgb{colour}'></i>{name}: {s['hectares'][name]:,.0f} ha</li>"
        for name, colour in CLASSES.values()
    )
    images = "".join(
        f"<figure><img src='{png_uri(x)}' alt='{c}'><figcaption>{c}</figcaption></figure>"
        for x, c in ((grey(before), "Before"), (grey(after), "After"), (overlay, "Result"))
    )
    new = s["hectares"][CLASSES[NEW_WATER][0]]
    path.write_text(f"""<!doctype html><html lang=en><meta charset=utf-8>
<meta name=viewport content="width=device-width"><title>Water change report</title><style>
body{{font:16px/1.5 system-ui,sans-serif;color:#1a202c;max-width:1000px;margin:2rem auto;padding:0 1rem}}
h1{{margin:0;font-size:1.6rem}}h2{{font-size:1.1rem;margin:1.6rem 0 .4rem}}.lead{{font-size:1.25rem;margin:.8rem 0}}
.images{{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:12px}}figure{{margin:0}}
img{{width:100%;display:block}}figcaption,small{{color:#4a5568;font-size:.9rem;overflow-wrap:anywhere}}ul{{list-style:none;padding:0}}
li i{{display:inline-block;width:14px;height:14px;margin-right:8px;vertical-align:-2px}}
table{{border-collapse:collapse;width:100%}}td,th{{text-align:left;padding:4px 8px;border-bottom:1px solid #cbd5e0}}
.warn{{border:1px solid #c05621;background:#fffaf0;padding:.6rem .9rem}}</style>
<h1>Water change report</h1><small>{esc(s['before']['file'])} compared with {esc(s['after']['file'])}</small>
{synthetic}<p class=lead>About <b>{new:,.0f} hectares</b> turned dark in the later radar image, in {len(patches)} patches.
That is {s['new_water_percent']:.1f}% of the area compared, and is a candidate for analyst review.</p>
{warnings}<div class=images>{images}</div><ul>{legend}</ul>{table}
<h2>How to read this</h2><p>Smooth water reflects little radar energy back, so it looks dark. The tool marks places that
were bright before and are dark now. Wet soil, tarmac, radar shadow and freshly smoothed fields can look the same.
Flooding under trees or between buildings can be missed. Treat this as a first look for an analyst to confirm, not as
proof of flooding.</p>
<h2>Settings and traceability</h2><small>Dark below {p['water_db']} dB, change above {p['change_db']} dB,
{p['window']}x{p['window']} smoothing, patches under {p['min_pixels']} pixels dropped. Band {s['band']}.
Valid overlap {s['valid_overlap_percent']:.0f}%. Estimated offset between images: {s['shift_text']}.
fieldchange {VERSION}.<br>Before SHA-256 {s['before']['sha256']}<br>After SHA-256 {s['after']['sha256']}</small></html>
""", encoding="utf-8")


def describe(path):
    with rasterio.open(path) as src:
        synthetic = src.tags().get("data", "").upper().startswith("SYNTHETIC")
    with Path(path).open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    return {"file": Path(path).name, "sha256": digest, "synthetic": synthetic}


def run(before_path, after_path, out_dir, band=1, align=False, **overrides):
    params = DEFAULTS | overrides
    before, after, crs, transform, overlap, resampled = load_pair(before_path, after_path, band, align)
    warnings = []
    shift, strength = estimate_shift(before, after)
    if strength < 8:
        shift_text = "could not be measured"
        warnings.append("Alignment between the images could not be measured. Compare fixed features such as roads by eye.")
    else:
        shift_text = f"{shift[0]} rows, {shift[1]} columns"
        if max(map(abs, shift)) >= 2:
            warnings.append(
                f"The images look offset by {shift_text}. Edges of rivers and fields may show up as false change. "
                "Co-register the images and run again."
            )
    if overlap < 0.8:
        warnings.append(f"Only {overlap:.0%} of the image has data in both dates.")
    if resampled:
        warnings.append("The second image was resampled onto the first image's grid.")

    classes, drop = classify(before, after, **params)
    row_area = pixel_area_m2(transform, crs, classes.shape[0])
    hectares = {name: float(((classes == v).sum(axis=1) * row_area).sum() / 1e4) for v, (name, _) in CLASSES.items()}
    if np.isin(classes, (NEW_WATER, WATER_GONE)).sum() > 0.5 * (classes != NODATA).sum():
        warnings.append("More than half the area changed. Check that both images have the same band and calibration.")

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    colours = {v: (*c, 255) for v, (_, c) in CLASSES.items()} | {NO_CHANGE: (235, 235, 235, 255)}
    write_tif(out / "change_classes.tif", classes, crs, transform, NODATA, colours,
              classes="0 no change, 1 new water, 2 water in both, 3 water gone, 255 no data")
    write_tif(out / "change_db.tif", (-drop).astype("float32"), crs, transform, np.nan, units="dB, after minus before")
    patches = write_polygons(out / "change_polygons.geojson", classes, drop, crs, transform, row_area)
    sources = {"before": describe(before_path), "after": describe(after_path)}
    summary = {
        "version": VERSION, **sources, "band": band,
        "synthetic_input": any(source["synthetic"] for source in sources.values()),
        "parameters": params, "valid_overlap_percent": round(overlap * 100, 1), "shift_pixels": shift,
        "shift_text": shift_text, "hectares": {k: round(v, 1) for k, v in hectares.items()},
        "new_water_percent": round(100 * float((classes == NEW_WATER).sum() / (classes != NODATA).sum()), 2),
        "new_water_patches": len(patches), "warnings": warnings,
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    write_report(out / "report.html", summary, before, after, classes, patches)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("before")
    parser.add_argument("after")
    parser.add_argument("-o", "--out", default="out", help="output folder (default: out)")
    parser.add_argument("--band", type=int, default=1, help="band to compare (default: 1, VV in the samples)")
    parser.add_argument("--align", action="store_true", help="resample the second image onto the first image's grid")
    for name, value in DEFAULTS.items():
        parser.add_argument("--" + name.replace("_", "-"), type=type(value), default=value, help=f"default: {value}")
    args = parser.parse_args()
    try:
        summary = run(args.before, args.after, args.out, args.band, args.align, **{k: getattr(args, k) for k in DEFAULTS})
    except (InputError, rasterio.errors.RasterioIOError) as error:
        sys.exit(f"Cannot compare these images: {error}")
    for name, value in summary["hectares"].items():
        print(f"{value:10,.1f} ha  {name}")
    for warning in summary["warnings"]:
        print("CHECK:", warning)
    print("Report:", Path(args.out, "report.html").resolve())


if __name__ == "__main__":
    main()
