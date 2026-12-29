"use client";

import { useMemo, useState } from "react";

import { poleColor, treemap } from "@/lib/chart";
import { useFormat } from "@/lib/format";

import { Link, securityHref } from "../Link";
import { useWidth } from "./Figure";

export type TreemapItem = { key: string; symbol: string; name: string; conId: number | null; weight: number; change: number | null };

/** Holdings sized by weight and coloured by price change. */
export function HoldingsTreemap({ items, limit, height = 320, changeLabel }: { items: readonly TreemapItem[]; limit: number; height?: number; changeLabel: string }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const fmt = useFormat();
  const [active, setActive] = useState<string | null>(null);
  const tiles = useMemo(() => treemap(items.map((item) => ({ item, value: item.weight })), width, height), [items, width, height]);
  const hovered = items.find((item) => item.key === active);
  return (
    <div>
      <div ref={ref} className="relative overflow-hidden rounded-lg" style={{ height }} onPointerLeave={() => setActive(null)}>
        {tiles.map(({ item, x, y, width: w, height: h }) => {
          const named = w > 26 && h > 16;
          const roomy = w > 44 && h > 34;
          return (
            <Link
              key={item.key}
              href={securityHref(item.symbol, item.conId)}
              onPointerEnter={() => setActive(item.key)}
              onFocus={() => setActive(item.key)}
              className="absolute flex flex-col items-center justify-center overflow-hidden text-center leading-tight transition hover:brightness-95 focus-visible:z-10"
              style={{ left: x + 1, top: y + 1, width: Math.max(0, w - 2), height: Math.max(0, h - 2), borderRadius: 4, background: poleColor(item.change, limit) }}
            >
              {named ? (
                <span className="font-semibold" style={{ fontSize: Math.max(10, Math.min(22, Math.sqrt(w * h) / 6, (w - 6) / (item.symbol.length * 0.68))) }}>
                  {item.symbol}
                </span>
              ) : (
                <span className="sr-only">{item.symbol}</span>
              )}{" "}
              <span className={roomy ? "num text-xs opacity-80" : "sr-only"}>{fmt.percent(item.change, { digits: 1, signed: true })}</span>
              <span className="sr-only">
                {" "}
                {item.name}, {fmt.percent(item.weight)}
              </span>
            </Link>
          );
        })}
      </div>
      <p className="mt-2 h-5 truncate text-sm text-muted" aria-live="polite">
        {hovered ? `${hovered.symbol} · ${hovered.name} · ${fmt.percent(hovered.weight)} · ${fmt.percent(hovered.change, { digits: 2, signed: true })}` : changeLabel}
      </p>
    </div>
  );
}
