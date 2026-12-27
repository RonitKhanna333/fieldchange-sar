"""Build the small, attributed browser data bundle from complete local tiles."""
import argparse
import base64
import json
from pathlib import Path

import numpy as np

from evaluate import despeckle, load_tile

ROOT = Path(__file__).resolve().parents[1]
CASES = {
    "1018317": "Widespread labelled water",
    "91379": "Missed water",
    "164336": "Sparse water and false positives",
}


def encode(array):
    return base64.b64encode(array.astype(np.uint8).tobytes()).decode()


def encode_db(data):
    valid = np.isfinite(data)
    values = np.where(valid, data, 0)
    return encode(np.where(valid, (values * 4 + 160).round().clip(1, 255), 0))


def export(folder, destination):
    cases = []
    for tile_id, title in CASES.items():
        tile = load_tile(folder, tile_id)
        before, after = (despeckle(tile[key], 5)[::4, ::4] for key in ("pre", "post"))
        label = tile["label"][::4, ::4]
        cases.append({
            "tile": tile_id, "title": title, "width": before.shape[1], "height": before.shape[0],
            "before": encode_db(before), "after": encode_db(after), "reference": encode(label + 1),
        })
    destination.write_text("window.FIELDCHANGE_CASES = " + json.dumps(cases, separators=(",", ":")) + ";\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    args = parser.parse_args()
    export(args.cache, ROOT / "web" / "cases.js")
