(function (root) {
  "use strict";

  function score(scene, settings) {
    const { width, height, before, after, reference } = scene;
    const result = new Uint8Array(width * height);
    const shifted = new Uint8Array(result.length);
    const visited = new Uint8Array(result.length);
    const { shift, change, threshold, minimum } = settings;

    for (let index = 0; index < result.length; index++) {
      const column = index % width;
      const offset = column - shift;
      shifted[index] = offset >= 0 && offset < width ? after[index - shift] : 0;
      if (!before[index] || !shifted[index]) continue;
      const previous = (before[index] - 160) / 4;
      const current = (shifted[index] - 160) / 4;
      if (current < threshold) {
        if (previous < threshold) result[index] = 1;
        else if (previous - current > change) result[index] = 2;
      }
    }

    for (let start = 0; start < result.length; start++) {
      if (result[start] !== 2 || visited[start]) continue;
      const patch = [start];
      visited[start] = 1;
      for (let cursor = 0; cursor < patch.length; cursor++) {
        const index = patch[cursor];
        const col = index % width;
        const neighbors = [index - width, index + width];
        if (col > 0) neighbors.push(index - 1);
        if (col < width - 1) neighbors.push(index + 1);
        for (const neighbor of neighbors) {
          if (result[neighbor] !== 2 || visited[neighbor]) continue;
          visited[neighbor] = 1;
          patch.push(neighbor);
        }
      }
      if (patch.length < minimum) for (const index of patch) result[index] = 0;
    }

    let tp = 0, fp = 0, fn = 0, candidates = 0, labelled = 0;
    for (let index = 0; index < result.length; index++) {
      if (!before[index] || !shifted[index]) continue;
      if (result[index] === 2) candidates++;
      if (!reference[index]) continue;
      labelled++;
      const predicted = settings.mode === "post"
        ? (shifted[index] - 160) / 4 < threshold : result[index] > 0;
      const actual = reference[index] === 2;
      if (predicted && actual) tp++;
      if (predicted && !actual) fp++;
      if (!predicted && actual) fn++;
    }
    return {
      result, shifted, tp, fp, fn, candidates, labelled,
      precision: tp + fp ? tp / (tp + fp) : null,
      recall: tp + fn ? tp / (tp + fn) : null,
      f1: tp + fp + fn ? 2 * tp / (2 * tp + fp + fn) : null,
    };
  }
  if (typeof module !== "undefined") module.exports = { score };
  else root.Fieldchange = { score };
})(globalThis);
