"use strict";

const node = id => document.getElementById(id);
const decode = encoded => Uint8Array.from(atob(encoded), char => char.charCodeAt(0));
const scenes = FIELDCHANGE_CASES.map(scene => ({
  ...scene, before: decode(scene.before), after: decode(scene.after), reference: decode(scene.reference),
}));
const defaults = { threshold: -14, change: 3, minimum: 2, shift: 0 };
const percent = number => number === null ? "—" : `${(number * 100).toFixed(1)}%`;
const palette = {
  new: [255, 161, 92], water: [55, 185, 208], falsePositive: [252, 144, 164],
  missed: [227, 215, 126], matched: [97, 215, 175], excluded: [34, 42, 47],
};
let review;

scenes.forEach((scene, index) => node("scene").add(new Option(scene.title, index)));
for (const [label, color] of [
  ["Newly dark", palette.new], ["Other screened water", palette.water],
  ["Water match", palette.matched], ["False positive", palette.falsePositive],
  ["Missed water", palette.missed], ["Excluded", palette.excluded],
]) {
  const key = document.createElement("span");
  key.style.setProperty("--key", `rgb(${color.join(",")})`);
  key.textContent = label;
  node("legend").append(key);
}

function draw(id, scene, rgbAt) {
  const canvas = node(id);
  canvas.width = scene.width;
  canvas.height = scene.height;
  const context = canvas.getContext("2d");
  const pixels = context.createImageData(scene.width, scene.height);
  for (let index = 0; index < scene.before.length; index++) {
    pixels.data.set([...rgbAt(index), 255], index * 4);
  }
  context.putImageData(pixels, 0, 0);
}

function grey(value, muted = false) {
  if (!value) return palette.excluded;
  const lightness = Math.max(12, Math.min(242, (value - 47) * 2.5));
  const level = muted ? lightness * .42 : lightness;
  return [level, level, level];
}

function refresh() {
  const scene = scenes[Number(node("scene").value)];
  const settings = { mode: node("mode").value };
  for (const key of Object.keys(defaults)) {
    settings[key] = Number(node(key).value);
    node(key + "-out").value = settings[key] + (key === "threshold" || key === "change" ? " dB" : " px");
  }
  const postOnly = settings.mode === "post";
  node("change").disabled = node("minimum").disabled = postOnly;
  const { result, shifted, ...metrics } = Fieldchange.score(scene, settings);
  const valid = index => scene.before[index] && shifted[index];
  const predicted = index => postOnly
    ? (shifted[index] - 160) / 4 < settings.threshold : result[index] > 0;
  draw("before", scene, i => grey(scene.before[i]));
  draw("after", scene, i => grey(shifted[i]));
  draw("result", scene, i => {
    if (!valid(i)) return palette.excluded;
    if (!predicted(i)) return grey(shifted[i], true);
    return !postOnly && result[i] === 2 ? palette.new : palette.water;
  });
  draw("errors", scene, i => {
    if (!valid(i) || !scene.reference[i]) return palette.excluded;
    const actual = scene.reference[i] === 2;
    if (predicted(i)) return actual ? palette.matched : palette.falsePositive;
    return actual ? palette.missed : grey(shifted[i], true);
  });
  node("case-title").textContent = scene.title;
  node("case-meta").textContent = `India tile ${scene.tile} · Sentinel-1 VV · ${scene.width} × ${scene.height} display grid`;
  node("warning").hidden = settings.shift === 0;
  for (const key of ["precision", "recall", "f1"]) node(key).textContent = percent(metrics[key]);
  node("candidates").textContent = postOnly ? "—" : metrics.candidates.toLocaleString();
  node("coverage").textContent = `${metrics.labelled.toLocaleString()} labelled pixels scored · ${metrics.fp.toLocaleString()} false positives · ${metrics.fn.toLocaleString()} missed water pixels`;
  if (postOnly) delete metrics.candidates;
  review = { tile: scene.tile, dataset: "10.5281/zenodo.7946594", grid: [scene.width, scene.height],
    reference: "labelled post-event water", settings, metrics };
}

for (const id of ["scene", "mode", ...Object.keys(defaults)]) node(id).addEventListener("input", refresh);
node("stress").addEventListener("click", () => { node("shift").value = 5; refresh(); });
node("reset").addEventListener("click", () => {
  node("mode").value = "paired";
  for (const [key, value] of Object.entries(defaults)) node(key).value = value;
  refresh();
});
node("export").addEventListener("click", () => {
  const url = URL.createObjectURL(new Blob([JSON.stringify(review, null, 2)], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `fieldchange-${review.tile}.json`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
refresh();
