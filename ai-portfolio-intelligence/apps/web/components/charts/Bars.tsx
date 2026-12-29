"use client";

import { useState, type ReactNode } from "react";

import { niceTicks } from "@/lib/chart";

import { cx } from "../ui";
import { Tooltip, useWidth } from "./Figure";

const MARGIN = { top: 14, right: 8, bottom: 26, left: 56 };

/** A column with rounded ends away from the baseline. */
function column(x: number, width: number, from: number, to: number): string {
  const radius = Math.min(4, width / 2, Math.abs(to - from));
  const up = to < from ? 1 : -1;
  return `M${x},${from}V${to + up * radius}Q${x},${to} ${x + radius},${to}H${x + width - radius}Q${x + width},${to} ${x + width},${to + up * radius}V${from}Z`;
}

export type Column = { label: string; title?: string; value: number; color?: string };

export function ColumnChart({ data, format, tick = format, label, height = 240, name }: { data: readonly Column[]; format: (value: number) => string; tick?: (value: number) => string; label: string; height?: number; name: string }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [active, setActive] = useState<number | null>(null);
  const inner = Math.max(10, width - MARGIN.left - MARGIN.right);
  const ticks = niceTicks(Math.min(0, ...data.map((item) => item.value)), Math.max(0, ...data.map((item) => item.value)));
  const y = (value: number) => MARGIN.top + ((height - MARGIN.top - MARGIN.bottom) * (ticks[ticks.length - 1] - value)) / (ticks[ticks.length - 1] - ticks[0]);
  const band = inner / Math.max(1, data.length);
  const bar = Math.max(2, Math.min(24, band - 2));
  const every = Math.max(1, Math.ceil(56 / band));
  return (
    <div ref={ref} className="relative">
      <svg width={width} height={height} role="group" aria-label={label} className="block" onPointerLeave={() => setActive(null)}>
        {ticks.map((value) => (
          <g key={value}>
            <line x1={MARGIN.left} x2={width - MARGIN.right} y1={y(value)} y2={y(value)} stroke={value === 0 ? "rgb(var(--axis))" : "rgb(var(--line))"} />
            <text x={MARGIN.left - 8} y={y(value) + 4} textAnchor="end" className="num fill-muted text-xs">
              {tick(value)}
            </text>
          </g>
        ))}
        {data.map((item, index) => {
          const x = MARGIN.left + band * index;
          return (
            <g key={index} onPointerMove={() => setActive(index)} onFocus={() => setActive(index)} onBlur={() => setActive(null)} tabIndex={0} role="img" aria-label={`${item.title ?? item.label}: ${format(item.value)}`} className="outline-none">
              <rect x={x} y={MARGIN.top} width={band} height={height - MARGIN.top - MARGIN.bottom} fill="transparent" />
              {item.value ? <path d={column(x + (band - bar) / 2, bar, y(0), y(item.value))} fill={item.color ?? "rgb(var(--accent))"} opacity={active === null || active === index ? 1 : 0.45} /> : null}
              {index % every === 0 ? (
                <text x={x + band / 2} y={height - 7} textAnchor="middle" className="fill-muted text-xs">
                  {item.label}
                </text>
              ) : null}
            </g>
          );
        })}
      </svg>
      {active !== null && data[active] ? (
        <Tooltip x={MARGIN.left + band * (active + 0.5)} width={width} title={data[active].title ?? data[active].label} rows={[{ label: name, value: format(data[active].value) }]} />
      ) : null}
    </div>
  );
}

export type Step = { label: string; value: number; total?: boolean };

/** Opening value, the changes, closing value, all on one scale from zero. */
export function Waterfall({ steps, format, label, height = 260 }: { steps: readonly Step[]; format: (value: number, total: boolean) => string; label: string; height?: number }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  let level = 0;
  const bars = steps.map((step) => {
    const from = step.total ? 0 : level;
    level = step.total ? step.value : level + step.value;
    return { ...step, from, to: level };
  });
  const levels = bars.flatMap((bar) => (bar.total ? [bar.to] : [bar.from, bar.to]));
  const [low, high] = [Math.min(...levels), Math.max(...levels)];
  const floor = Math.min(0, low);
  const y = (value: number) => 24 + ((height - 24 - 44) * (Math.max(0, high) - value)) / (Math.max(0, high) - floor || 1);
  const band = width / bars.length;
  const bar = Math.min(56, band * 0.62);
  return (
    <div ref={ref}>
      <svg width={width} height={height} role="img" aria-label={label} className="block">
        {bars.map((item, index) => {
          const x = band * index + (band - bar) / 2;
          const [top, bottom] = [y(Math.max(item.from, item.to)), y(Math.min(item.from, item.to))];
          const color = item.total ? "rgb(var(--context))" : item.value >= 0 ? "rgb(var(--pos))" : "rgb(var(--neg))";
          return (
            <g key={item.label}>
              <rect x={x} y={top} width={bar} height={Math.max(2, bottom - top)} rx={3} fill={color} />
              {index < bars.length - 1 ? <line x1={x + bar} x2={x + band} y1={y(item.to)} y2={y(item.to)} stroke="rgb(var(--axis))" /> : null}
              <text x={x + bar / 2} y={top - 7} textAnchor="middle" className="num fill-ink text-xs font-medium">
                {format(item.value, Boolean(item.total))}
              </text>
              <foreignObject x={band * index} y={height - 38} width={band} height={38}>
                <div className="px-0.5 text-center text-xs leading-tight text-muted">{item.label}</div>
              </foreignObject>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export type Rank = { key: string; label: ReactNode; value: number; text: string; compare?: number; compareText?: string };

/** Horizontal bars on one baseline. With `compare`, a thinner grey bar shows a second measure. */
export function RankedBars({ rows, label, wide }: { rows: readonly Rank[]; label: string; /** Two columns where there is room. */ wide?: boolean }) {
  const largest = Math.max(1e-9, ...rows.flatMap((row) => [Math.abs(row.value), Math.abs(row.compare ?? 0)]));
  return (
    <ul aria-label={label} className={cx("gap-x-12", wide && "lg:columns-2")}>
      {rows.map((row) => (
        <li key={row.key} className="grid break-inside-avoid grid-cols-[minmax(4.5rem,11rem)_1fr_auto] items-center gap-3 py-[5px] text-sm">
          <span className="truncate">{row.label}</span>
          <span className="space-y-0.5" aria-hidden>
            <span className={cx("block h-2 rounded-r bg-accent", row.value < 0 && "bg-[rgb(var(--context))]")} style={{ width: `${Math.max(0.5, (Math.abs(row.value) / largest) * 100)}%` }} />
            {row.compare !== undefined ? <span className="block h-1 rounded-r bg-[rgb(var(--context))]" style={{ width: `${Math.max(0.5, (Math.abs(row.compare) / largest) * 100)}%` }} /> : null}
          </span>
          <span className="num whitespace-nowrap text-right">
            {row.text}
            {row.compareText ? <span className="ml-2 inline-block w-12 text-muted">{row.compareText}</span> : null}
          </span>
        </li>
      ))}
    </ul>
  );
}
