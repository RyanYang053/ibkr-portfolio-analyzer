import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";

import ts from "typescript";

const load = (path) => import(`data:text/javascript,${encodeURIComponent(ts.transpile(readFileSync(join(import.meta.dirname, path), "utf8"), { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 }))}`);
const { monthTicks, niceTicks, poleColor, treemap } = await load("../lib/chart.ts");

test("ticks are round, cover the data and include zero when it is inside", () => {
  assert.deepEqual(niceTicks(0, 47.9), [0, 20, 40, 60]);
  assert.deepEqual(niceTicks(-13.9, 0, 3), [-15, -10, -5, 0]);
  for (const [low, high] of [[3, 3], [-0.004, 0.003], [171_692, 366_067], [-1e6, 5]]) {
    const ticks = niceTicks(low, high);
    assert.ok(ticks[0] <= low && ticks.at(-1) >= high && ticks.length <= 8, `${low}..${high}: ${ticks}`);
  }
});

test("month labels are spread evenly", () => {
  const dates = Array.from({ length: 730 }, (_, day) => new Date(Date.UTC(2024, 0, 1 + day)).toISOString().slice(0, 10));
  const ticks = monthTicks(dates, 6);
  assert.ok(ticks.length <= 6 && ticks.length >= 5);
  assert.ok(ticks.every((index) => dates[index].endsWith("-01")));
  assert.deepEqual(monthTicks([], 4), []);
});

test("treemap tiles fill the area in proportion to their value", () => {
  const items = [40, 25, 12, 9, 7, 4, 2, 1, 0].map((value) => ({ item: value, value }));
  const tiles = treemap(items, 600, 300);
  assert.equal(tiles.length, 8);
  for (const tile of tiles) {
    assert.ok(Math.abs(tile.width * tile.height - tile.item * 1800) < 1);
    assert.ok(tile.x >= -1e-6 && tile.y >= -1e-6 && tile.x + tile.width <= 600.001 && tile.y + tile.height <= 300.001);
  }
  assert.deepEqual(treemap([], 100, 100), []);
});

test("colour grows with the value and is absent at zero", () => {
  assert.equal(poleColor(0, 3), poleColor(null, 3));
  assert.match(poleColor(9, 3), /--pos\) \/ 0\.550/);
  assert.match(poleColor(-1.5, 3), /--neg\) \/ 0\.315/);
});
