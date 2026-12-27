# Fieldchange

[Open the live Sentinel-1 review demo](https://fieldchange-sar.vercel.app/).

Offline review of possible open-water change between two calibrated radar images. A field analyst can share one self-contained HTML report and open the georeferenced results in QGIS. The report includes an alignment check, the thresholds used and hashes of the inputs.

## Run the synthetic demo

From `GalaxEye/prototype`, use the existing Python 3.12 environment. Runtime dependencies are NumPy, SciPy and Rasterio. Pytest is used by the quick test.

```sh
../.venv/bin/python fieldchange.py samples/synthetic_before.tif samples/synthetic_after.tif -o out
../.venv/bin/python -m pytest -q -p no:cacheprovider
```

Open [out/report.html](out/report.html) directly in a browser. The demo images are **synthetic** and their area estimates are illustrative. The test suite verifies synthetic overlap (IoU above 0.85), a warning for injected misalignment, rejection of a linear-power input, and the CLI. No server, API key or network connection is required.

- `change_classes.tif` contains newly dark, dark in both, no longer dark, no change and no-data pixels.
- `change_db.tif` contains the smoothed after-minus-before difference in dB.
- `change_polygons.geojson` contains newly dark and no-longer-dark patches in WGS 84.
- `summary.json` records parameters, areas, offset and warnings for handoff or troubleshooting.

## Use a real pair

Supply north-up, calibrated SAR GeoTIFFs in dB for the same area. Use the same polarization, comparable acquisition geometry and preprocessing, and co-register the images to fixed features. Band 1 is the default. Pass `--align` to resample the second image to the first grid when their georeferencing differs. Visual co-registration is still needed if stable features appear displaced. The offset check warns when an offset is suspected or cannot be measured.

The default rule averages backscatter in linear power over a 5×5 window. A new candidate must cross below −14 dB from above that threshold, darken by more than 3 dB and form a patch of at least 30 connected pixels. Radar shadow, smooth dry surfaces, wet soil and changes in acquisition geometry can mislead the rule. Urban or vegetated flooding can be missed. Confirm candidates with additional observations and use the output for analyst triage.

## Check against existing India data

```sh
../.venv/bin/python tools/evaluate.py .cache/india
```

This reads the existing cache only. Evaluated all 30 complete pre/post/label/JRC quartets from the 229 cached files. Numeric tile IDs were sorted, with every third tile used for tuning (10) and the remaining 20 used for testing. This is a single-event comparison, so nearby tiles can share landscape and acquisition characteristics. Inputs are real Sentinel-1 data from [Modified Sen1Floods11](https://zenodo.org/records/7946594) with the JRC reference layer from [Sen1Floods11](https://github.com/cloudtostreet/Sen1Floods11). See [evaluation.json](evaluation.json) for tile IDs and full scores.

| Test comparison | Precision | Recall | F1 |
| --- | ---: | ---: | ---: |
| Newly dark vs. new-water proxy, default settings | 0.887 | 0.040 | 0.077 |
| Newly dark vs. new-water proxy, tuned settings | 0.648 | 0.061 | 0.112 |
| Predicted water after the event from the change classes | 0.889 | 0.631 | 0.738 |
| Post-event darkness alone vs. labelled water after the event | 0.872 | 0.647 | 0.743 |

The new-water proxy is labelled post-event water outside the JRC permanent-water mask. An independently observed pre-event water mask would be needed to measure actual onset recall. Across the 30 complete tiles, 63.3% of valid proxy-positive pixels were already below the default dark threshold in the pre-event radar image. This includes ambiguous radar-dark surfaces and possibly existing seasonal water. The default rule necessarily excludes these pixels from newly dark candidates. Threshold tuning raised proxy recall only to 6.1%, while lowering precision. The post-only baseline also slightly outscored the change classes on post-event water F1 at default settings.

An artificial five-column displacement triggered the alignment warning on 29 of 30 pairs. One offset could not be measured and would require visual review. The original pairs triggered no offset flags, with one unmeasured. This evaluates an injected translation and leaves other forms of misregistration untested.

## Interactive browser review

Open `web/index.html` locally, or serve the `web/` directory with any static host. Choose from three contrasting real India scenes, compare two-date screening with a post-event darkness baseline, adjust thresholds, and inspect pixel-level disagreements. The horizontal shift stress test simulates a registration error. Export review settings and scores as JSON.

Browser scoring uses a 128 × 128 sample grid and post-event water labels. The full-resolution CLI evaluation above includes a separate new-water proxy and should be interpreted on its own terms. Browser images use VV band 1 with a 5×5 linear-power smoothing filter, every fourth row and column, and 0.25 dB quantization. The minimum patch setting is expressed in browser pixels.

The browser bundle adapts imagery and labels from Ritu Yadav (2023), *Modified Sen1Floods11 Dataset for Change Detection*, [Zenodo DOI 10.5281/zenodo.7946594](https://doi.org/10.5281/zenodo.7946594), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Tiles 1018317, 91379 and 164336 are illustrative cases. The bundle contains no JRC raster. Regenerate it from the existing complete tile sets with `python tools/export_web.py .cache/india`. Run browser scoring checks with `node tests/web.test.cjs`.

For a fresh Python environment, the dependency list is `requirements.txt`. Install it and use that environment's Python in the commands above.
