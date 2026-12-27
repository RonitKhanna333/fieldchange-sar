"""Quick tests on SYNTHETIC data: python -m pytest -q"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import rasterio

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import fieldchange  # noqa: E402
import make_sample  # noqa: E402


@pytest.fixture
def pair(tmp_path):
    before, after = make_sample.masks()
    make_sample.write(tmp_path / "a.tif", make_sample.scene(before, 2))
    make_sample.write(tmp_path / "b.tif", make_sample.scene(after, 3))
    return tmp_path / "a.tif", tmp_path / "b.tif", after & ~before


def test_finds_the_synthetic_flood(pair, tmp_path):
    a, b, truth = pair
    summary = fieldchange.run(a, b, tmp_path / "out")
    with rasterio.open(tmp_path / "out" / "change_classes.tif") as src:
        found = src.read(1) == fieldchange.NEW_WATER
    assert (found & truth).sum() / (found | truth).sum() > 0.85
    assert summary["warnings"] == []
    assert json.loads((tmp_path / "out" / "change_polygons.geojson").read_text())["features"]
    assert "hectares" in (tmp_path / "out" / "report.html").read_text()


def test_warns_about_offset_images(pair, tmp_path):
    a, b, _ = pair
    with rasterio.open(b) as src:
        make_sample.write(tmp_path / "moved.tif", np.roll(src.read(1), 6, axis=1))
    summary = fieldchange.run(a, tmp_path / "moved.tif", tmp_path / "out")
    assert any("offset" in w for w in summary["warnings"])


def test_refuses_non_db_input(pair, tmp_path):
    a, _, _ = pair
    make_sample.write(tmp_path / "linear.tif", np.full((384, 384), 0.2, "float32"))
    with pytest.raises(fieldchange.InputError, match="dB"):
        fieldchange.run(a, tmp_path / "linear.tif", tmp_path / "out")


def test_command_line(pair, tmp_path):
    a, b, _ = pair
    done = subprocess.run([sys.executable, str(ROOT / "fieldchange.py"), str(a), str(b), "-o", str(tmp_path / "cli")],
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert (tmp_path / "cli" / "report.html").exists()
