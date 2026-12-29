/** Geometry shared by the charts. Pure functions, covered by tests/chart.test.mjs. */

export function niceTicks(low: number, high: number, count = 4): number[] {
  if (!(high > low)) high = low + 1;
  const raw = (high - low) / count;
  const magnitude = 10 ** Math.floor(Math.log10(raw));
  const step = ([1, 2, 2.5, 5, 10].find((size) => size * magnitude >= raw * (1 - 1e-9)) ?? 10) * magnitude;
  const ticks: number[] = [];
  for (let index = Math.floor(low / step + 1e-9); ; index += 1) {
    ticks.push(Number((index * step).toPrecision(12)));
    if (index * step >= high - step * 1e-9) return ticks;
  }
}

/** Positions of about `count` first-of-month labels, spread evenly. */
export function monthTicks(dates: readonly string[], count: number): number[] {
  const starts: number[] = [];
  for (let index = 1; index < dates.length; index += 1) {
    if (dates[index].slice(0, 7) !== dates[index - 1].slice(0, 7)) starts.push(index);
  }
  const every = Math.max(1, Math.ceil(starts.length / Math.max(1, count)));
  return starts.filter((_, index) => index % every === 0);
}

export type Tile<T> = { item: T; x: number; y: number; width: number; height: number };

/** Squarified treemap: rows are filled so that tiles stay close to squares. */
export function treemap<T>(items: readonly { item: T; value: number }[], width: number, height: number): Tile<T>[] {
  const queue = items.filter((entry) => entry.value > 0).sort((a, b) => b.value - a.value);
  const total = queue.reduce((sum, entry) => sum + entry.value, 0);
  if (!total || width <= 0 || height <= 0) return [];
  const scale = (width * height) / total;
  const areas = queue.map((entry) => entry.value * scale);
  const tiles: Tile<T>[] = [];
  let [x, y, w, h, start] = [0, 0, width, height, 0];
  const worst = (from: number, to: number, side: number) => {
    let sum = 0;
    for (let index = from; index < to; index += 1) sum += areas[index];
    return Math.max((side * side * areas[from]) / (sum * sum), (sum * sum) / (side * side * areas[to - 1]));
  };
  while (start < areas.length) {
    const side = Math.min(w, h);
    let end = start + 1;
    while (end < areas.length && worst(start, end + 1, side) <= worst(start, end, side)) end += 1;
    const sum = areas.slice(start, end).reduce((a, b) => a + b, 0);
    const depth = sum / side;
    let offset = 0;
    for (let index = start; index < end; index += 1) {
      const length = areas[index] / depth;
      tiles.push(
        w >= h
          ? { item: queue[index].item, x, y: y + offset, width: depth, height: length }
          : { item: queue[index].item, x: x + offset, y, width: length, height: depth },
      );
      offset += length;
    }
    if (w >= h) [x, w] = [x + depth, w - depth];
    else [y, h] = [y + depth, h - depth];
    start = end;
  }
  return tiles;
}

/** Background for a value on a scale with two poles and no colour at zero. */
export function poleColor(value: number | null | undefined, limit: number): string {
  if (!value || !limit) return "rgb(var(--sunken))";
  const share = Math.min(Math.abs(value) / limit, 1);
  return `rgb(var(--${value > 0 ? "pos" : "neg"}) / ${(0.08 + 0.47 * share).toFixed(3)})`;
}
