import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";

import { translatedTexts } from "./source.mjs";

const source = readFileSync(join(import.meta.dirname, "../lib/i18n/zh.ts"), "utf8")
  .replace("zh: Record<string, string>", "zh")
  .replace("zhPatterns: [RegExp, string][]", "zhPatterns");
const { zh, zhPatterns } = await import(`data:text/javascript,${encodeURIComponent(source)}`);

const SAME = new Set(["USD", "CSV"]);

test("every text has a Chinese translation", () => {
  const texts = translatedTexts();
  assert.ok(texts.length > 300, `only ${texts.length} texts were found; the scanner is broken`);
  assert.deepEqual(texts.filter((text) => !(text in zh) && !SAME.has(text)), []);
});

test("translations keep the placeholders of the original", () => {
  const names = (text) => [...text.matchAll(/\{(\w+)\}/g)].map((match) => match[1]).sort().join();
  assert.deepEqual(Object.entries(zh).filter(([english, chinese]) => names(english) !== names(chinese)), []);
});

test("messages with figures are translated", () => {
  const translate = (text) => zhPatterns.reduce((result, [pattern, target]) => result.replace(pattern, target), text);
  assert.equal(translate("Cash is 6.7% of net liquidation, below the 10% buffer."), "现金占账户价值 6.7%，低于 10% 的缓冲。");
  assert.equal(translate("NVDA is 14.2% of net liquidation, above the 12% single-stock limit."), "NVDA 占账户价值 14.2%，超过 12% 的单一个股上限。");
});
