"""Development only (needs internet): fetch the 68 Indian tiles used in the evaluation.

Usage: python tools/fetch_data.py OUTPUT_DIR
Sources: Zenodo 10.5281/zenodo.7946594 (pre, post, label; CC BY 4.0) and
the public Sen1Floods11 bucket (JRC permanent water).
"""
import io
import re
import sys
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from remotezip import HttpFile

ZENODO = "https://zenodo.org/records/7946594/files/"
ARCHIVES = {
    "pre": "PRE_S1-20230517T191707Z-001.zip",
    "post": "POST_S1-20230517T191716Z-001.zip",
    "label": "Labels-20230517T191741Z-001.zip",
}
JRC = "https://storage.googleapis.com/sen1floods11/v1.1/data/flood_events/HandLabeled/JRCWaterHand/India_{}_JRCWaterHand.tif"
TILE = re.compile(r"/India_(\d+)_\w+\.tif$")


def fetch_archive(kind, out):
    with zipfile.ZipFile(io.BufferedReader(HttpFile(ZENODO + ARCHIVES[kind]), 1 << 20)) as archive:
        for name in archive.namelist():
            match = TILE.search(name)
            if match:
                target = out / f"{match[1]}_{kind}.tif"
                if not target.exists():
                    target.write_bytes(archive.read(name))
    return kind


def fetch_jrc(tile, out):
    target = out / f"{tile}_jrc.tif"
    if not target.exists():
        with urllib.request.urlopen(JRC.format(tile), timeout=60) as r:
            target.write_bytes(r.read())


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(4) as pool:
        for kind in pool.map(lambda k: fetch_archive(k, out), ARCHIVES):
            print("done", kind)
        tiles = sorted(p.name.split("_")[0] for p in out.glob("*_label.tif"))
        list(pool.map(lambda t: fetch_jrc(t, out), tiles))
    print(len(tiles), "tiles")
