"""Score the tool against hand labels: python tools/evaluate.py DATA_DIR

The new-water proxy is hand-labelled water after the event outside JRC
permanent water. It does not describe the actual pre-event water extent. Settings are chosen
on every third tile only; the remaining tiles are the reported test set.
"""
import json
import sys
from itertools import product
from pathlib import Path

import numpy as np
import rasterio

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fieldchange import DEFAULTS, NEW_WATER, WATER_BOTH, classify, despeckle, estimate_shift, load_pair  # noqa: E402


def load_tile(folder, name):
    path = {k: folder / f"{name}_{k}.tif" for k in ("pre", "post", "label", "jrc")}
    post, pre, crs, transform, *_ = load_pair(path["post"], path["pre"], band=1, align=True)
    tile = {"pre": pre, "post": post}
    for kind in ("label", "jrc"):
        with rasterio.open(path[kind]) as src:
            offset = ~transform * src.transform
            if (src.crs != crs or src.shape != post.shape
                    or not np.allclose(offset[:6], (1, 0, 0, 0, 1, 0), rtol=0, atol=0.01)):
                raise ValueError(f"{path[kind]} does not match the post-event grid.")
            tile[kind] = src.read(1, masked=True).astype("float64").filled(np.nan)
    return tile


def counts(predicted, truth, valid):
    p, t = predicted[valid], truth[valid]
    return np.array([(p & t).sum(), (p & ~t).sum(), (~p & t).sum()])


def scores(total):
    tp, fp, fn = map(float, total)
    return {"precision": round(tp / max(tp + fp, 1), 3), "recall": round(tp / max(tp + fn, 1), 3),
            "f1": round(2 * tp / max(2 * tp + fp + fn, 1), 3), "iou": round(tp / max(tp + fp + fn, 1), 3)}


def evaluate(tiles, params, shift=0, crop=0):
    total, water, dark = np.zeros(3), np.zeros(3), np.zeros(3)
    for t in tiles.values():
        after = np.roll(t["post"], shift, axis=1)
        valid = np.isfinite(t["pre"]) & np.isfinite(t["post"]) & (t["label"] >= 0)
        valid[:, :crop] = False
        valid &= np.isfinite(after)
        result, _ = classify(t["pre"], after, **params)
        labelled_water = t["label"] == 1
        total += counts(result == NEW_WATER, labelled_water & (t["jrc"] == 0),
                        valid & np.isin(t["jrc"], (0, 1)))
        water += counts(np.isin(result, (NEW_WATER, WATER_BOTH)), labelled_water, valid)
        dark += counts(despeckle(after, params["window"]) < params["water_db"], labelled_water, valid)
    return {"new_water_proxy": scores(total), "change_classes_water_after": scores(water),
            "post_only_dark_baseline": scores(dark)}



if __name__ == "__main__":
    folder = Path(sys.argv[1])
    names = sorted((p.name[:-8] for p in folder.glob("*_jrc.tif")
                    if all((folder / f"{p.name[:-8]}_{k}.tif").exists() for k in ("pre", "post", "label"))), key=int)
    if len(names) < 2:
        sys.exit("At least two complete tile sets are required.")
    tiles = {n: load_tile(folder, n) for n in names}
    tune = {n: tiles[n] for n in names[::3]}
    test = {n: tiles[n] for n in names if n not in tune}
    grid = [dict(water_db=w, change_db=c, window=k, min_pixels=30)
            for w, c, k in product((-17.0, -16.0, -15.0, -14.0, -13.0, -12.0), (1.5, 2.0, 3.0, 4.0), (3, 5, 7))]
    best = max(grid, key=lambda p: evaluate(tune, p)["new_water_proxy"]["f1"])
    report = {"tuning_tiles": len(tune), "test_tiles": len(test), "tile_ids": names, "best_on_tuning": best, "defaults": DEFAULTS,
              "test_defaults": evaluate(test, DEFAULTS),
              "test_tuned": evaluate(test, best),
              "test_no_smoothing_no_size_filter": evaluate(test, DEFAULTS | {"window": 1, "min_pixels": 1}),
              "test_unshifted_comparison": evaluate(test, DEFAULTS, crop=5),
              "test_shifted_5_pixels": evaluate(test, DEFAULTS, crop=5, shift=5)}
    per_tile = sorted((evaluate({n: t}, DEFAULTS)["new_water_proxy"]["f1"], n) for n, t in test.items()
                      if ((t["label"] == 1) & (t["jrc"] == 0)).sum() > 1000)
    if per_tile:
        report["test_tile_f1_min_median_max"] = [per_tile[0], per_tile[len(per_tile) // 2], per_tile[-1]]
    offsets = [estimate_shift(t["pre"], t["post"]) for t in tiles.values()]
    moved = [estimate_shift(t["pre"], np.roll(t["post"], 5, axis=1)) for t in tiles.values()]
    report["offset_check"] = {
        "strength_min_median": [round(float(f([s for _, s in offsets])), 1) for f in (np.min, np.median)],
        "original_flagged": sum(s >= 8 and max(map(abs, o)) >= 2 for o, s in offsets),
        "original_unmeasured": sum(s < 8 for _, s in offsets),
        "shifted_flagged": sum(s >= 8 and max(map(abs, o)) >= 2 for o, s in moved),
        "shifted_unmeasured": sum(s < 8 for _, s in moved), "tiles": len(tiles)}
    already = total = 0
    for t in tiles.values():
        before = despeckle(t["pre"], DEFAULTS["window"])
        flood = (t["label"] == 1) & (t["jrc"] == 0) & np.isfinite(before) & np.isfinite(t["post"])
        total += int(flood.sum())
        already += int((before[flood] < DEFAULTS["water_db"]).sum())
    report["non_permanent_water_already_dark_before"] = round(already / max(total, 1), 3)
    print(json.dumps(report, indent=2))
