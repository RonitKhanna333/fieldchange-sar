const assert = require("node:assert/strict");
const vm = require("node:vm");
const { readFileSync } = require("node:fs");
const { score } = require("../web/engine.js");

const sandbox = { window: {} };
vm.runInNewContext(readFileSync(__dirname + "/../web/cases.js", "utf8"), sandbox);
const defaults = { mode: "paired", shift: 0, threshold: -14, change: 3, minimum: 2 };
const pixels = data => Uint8Array.from(Buffer.from(data, "base64"));

assert.equal(sandbox.window.FIELDCHANGE_CASES.length, 3);
for (const source of sandbox.window.FIELDCHANGE_CASES) {
  const scene = { ...source, before: pixels(source.before), after: pixels(source.after),
    reference: pixels(source.reference) };
  for (const key of ["before", "after", "reference"]) {
    assert.equal(scene[key].length, scene.width * scene.height);
  }
  const base = score(scene, defaults);
  const moved = score(scene, { ...defaults, shift: 5 });
  assert.ok(base.labelled > 0);
  assert.ok(moved.labelled < base.labelled);
  assert.deepEqual([...moved.shifted.slice(0, 6)], [0, 0, 0, 0, 0, scene.after[0]]);
  assert.notEqual(moved.f1, base.f1);
}
const scene = { width: 2, height: 2, before: [130, 130, 130, 130],
  after: [80, 130, 130, 80], reference: [2, 1, 0, 2] };
assert.equal(score(scene, defaults).candidates, 0, "diagonal singletons are separate patches");
assert.equal(score(scene, { ...defaults, minimum: 1 }).tp, 2);
assert.equal(score(scene, { ...defaults, mode: "post" }).recall, 1);
console.log("Web checks passed on three real tiles and a connectivity fixture.");
