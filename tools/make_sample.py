"""Write the SYNTHETIC demo pair into samples/. Not real satellite data."""
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin
from scipy import ndimage

SIZE = 384


def scene(water, seed):
    rng = np.random.default_rng(seed)
    fields = np.random.default_rng(1).normal(0, 1, (SIZE, SIZE))
    land = -8 + 12 * ndimage.gaussian_filter(fields, 6)
    db = np.where(water, -21.0, land)
    speckle = rng.gamma(8, 1 / 8, db.shape)  # multi-look radar speckle
    return (db + 10 * np.log10(speckle)).astype("float32")


def masks():
    y, x = np.mgrid[:SIZE, :SIZE]
    river = np.abs(x - (150 + 35 * np.sin(y / 60))) < 9
    flood = (((x - 215) / 70) ** 2 + ((y - 200) / 90) ** 2 < 1) | (((x - 75) / 35) ** 2 + ((y - 300) / 28) ** 2 < 1)
    return river, river | flood


def write(path, data):
    with rasterio.open(path, "w", driver="GTiff", height=SIZE, width=SIZE, count=1, dtype="float32",
                       crs="EPSG:4326", transform=from_origin(92.7, 26.5, 9e-5, 9e-5), compress="deflate",
                       predictor=3) as dst:
        dst.write(data, 1)
        dst.update_tags(data="SYNTHETIC, not a satellite image")


if __name__ == "__main__":
    out = Path(__file__).resolve().parents[1] / "samples"
    out.mkdir(exist_ok=True)
    before, after = masks()
    write(out / "synthetic_before.tif", scene(before, 2))
    write(out / "synthetic_after.tif", scene(after, 3))
