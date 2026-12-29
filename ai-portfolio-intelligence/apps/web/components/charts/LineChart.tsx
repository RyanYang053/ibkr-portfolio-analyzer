"use client";

import { useMemo, useState, type KeyboardEvent, type PointerEvent } from "react";

import { useFormat } from "@/lib/format";
import { monthTicks, niceTicks } from "@/lib/chart";

import { Tooltip, useWidth } from "./Figure";

export type Series = { label: string; color: string; values: readonly (number | null)[]; area?: boolean };
export type Marker = { index: number; value: number; kind: "buy" | "sell"; label: string };

const MARGIN = { top: 10, right: 12, bottom: 24, left: 52 };

export function LineChart({
  dates,
  series,
  format,
  tick = format,
  label,
  height = 280,
  zero = true,
  markers = [],
}: {
  dates: readonly string[];
  series: readonly Series[];
  format: (value: number) => string;
  /** Shorter format for the axis. */
  tick?: (value: number) => string;
  /** What the chart shows, for screen readers. */
  label: string;
  height?: number;
  /** Include zero in the scale. */
  zero?: boolean;
  markers?: readonly Marker[];
}) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const fmt = useFormat();
  const [active, setActive] = useState<number | null>(null);
  const last = dates.length - 1;
  const inner = { width: Math.max(10, width - MARGIN.left - MARGIN.right), height: height - MARGIN.top - MARGIN.bottom };

  const { ticks, x, y } = useMemo(() => {
    let [low, high] = zero ? [0, 0] : [Infinity, -Infinity];
    for (const line of series) {
      for (const value of line.values) {
        if (value === null) continue;
        if (value < low) low = value;
        if (value > high) high = value;
      }
    }
    if (!Number.isFinite(low)) [low, high] = [0, 1];
    const scale = niceTicks(low, high, height < 200 ? 3 : 4);
    const [bottom, top] = [scale[0], scale[scale.length - 1]];
    return {
      ticks: scale,
      x: (index: number) => MARGIN.left + (last ? (inner.width * index) / last : inner.width / 2),
      y: (value: number) => MARGIN.top + (inner.height * (top - value)) / (top - bottom),
    };
  }, [series, zero, height, last, inner.width, inner.height]);

  const paths = useMemo(
    () =>
      series.map((line) => {
        let path = "";
        let first = -1;
        let end = -1;
        line.values.forEach((value, index) => {
          if (value === null) return;
          path += `${path && line.values[index - 1] !== null ? "L" : "M"}${x(index).toFixed(1)},${y(value).toFixed(1)}`;
          if (first < 0) first = index;
          end = index;
        });
        const base = y(Math.max(ticks[0], Math.min(0, ticks[ticks.length - 1])));
        return { path, area: line.area && end >= 0 ? `${path}L${x(end).toFixed(1)},${base}L${x(first).toFixed(1)},${base}Z` : null };
      }),
    [series, x, y, ticks],
  );

  function move(event: PointerEvent<SVGSVGElement>) {
    const position = event.clientX - event.currentTarget.getBoundingClientRect().left - MARGIN.left;
    setActive(Math.max(0, Math.min(last, Math.round((position / inner.width) * last))));
  }
  function key(event: KeyboardEvent) {
    const step = event.key === "ArrowLeft" ? -1 : event.key === "ArrowRight" ? 1 : 0;
    if (!step) return;
    event.preventDefault();
    const stride = event.shiftKey ? 21 : 1;
    setActive((current) => Math.max(0, Math.min(last, (current ?? last) + step * stride)));
  }

  const point = active !== null && active <= last ? active : null;
  const nearby = point === null ? [] : markers.filter((marker) => marker.index === point);
  return (
    <div ref={ref} className="relative">
      <svg
        width={width}
        height={height}
        role="img"
        aria-label={label}
        tabIndex={0}
        className="block touch-pan-y"
        onPointerMove={move}
        onPointerLeave={() => setActive(null)}
        onBlur={() => setActive(null)}
        onKeyDown={key}
      >
        {ticks.map((value) => (
          <g key={value}>
            <line x1={MARGIN.left} x2={width - MARGIN.right} y1={y(value)} y2={y(value)} stroke={value === 0 && zero ? "rgb(var(--axis))" : "rgb(var(--line))"} />
            <text x={MARGIN.left - 8} y={y(value) + 4} textAnchor="end" className="num fill-muted text-xs">
              {tick(value)}
            </text>
          </g>
        ))}
        {monthTicks(dates, Math.floor(inner.width / 90)).map((index) =>
          x(index) > width - 40 ? null : (
            <text key={index} x={x(index)} y={height - 6} textAnchor="middle" className="fill-muted text-xs">
              {fmt.day(dates[index], "month")}
            </text>
          ),
        )}
        {series.map((line, index) => (
          <g key={line.label}>
            {paths[index].area ? <path d={paths[index].area ?? ""} fill={line.color} opacity={0.12} /> : null}
            <path d={paths[index].path} fill="none" stroke={line.color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
          </g>
        ))}
        {markers.map((marker, index) => (
          <path
            key={index}
            d={marker.kind === "buy" ? "M0,-5L5,4L-5,4Z" : "M0,5L5,-4L-5,-4Z"}
            transform={`translate(${x(marker.index)},${y(marker.value) + (marker.kind === "buy" ? 10 : -10)})`}
            fill={marker.kind === "buy" ? "rgb(var(--third))" : "rgb(var(--second))"}
            stroke="rgb(var(--card))"
            strokeWidth={1.5}
            paintOrder="stroke"
          />
        ))}
        {point !== null ? (
          <g>
            <line x1={x(point)} x2={x(point)} y1={MARGIN.top} y2={height - MARGIN.bottom} stroke="rgb(var(--axis))" />
            {series.map((line) => {
              const value = line.values[point];
              return value === null || value === undefined ? null : (
                <circle key={line.label} cx={x(point)} cy={y(value)} r={4.5} fill={line.color} stroke="rgb(var(--card))" strokeWidth={2} />
              );
            })}
          </g>
        ) : null}
      </svg>
      {point !== null ? (
        <Tooltip
          x={x(point)}
          width={width}
          title={fmt.day(dates[point])}
          rows={[
            ...series.map((line) => {
              const value = line.values[point];
              return { label: line.label, color: line.color, value: value === null || value === undefined ? "\u2013" : format(value) };
            }),
            ...nearby.map((marker) => ({ label: "", value: marker.label })),
          ]}
        />
      ) : null}
    </div>
  );
}

export function Sparkline({ values, width = 88, height = 26, label }: { values: readonly number[]; width?: number; height?: number; label: string }) {
  if (values.length < 2) return null;
  const [low, high] = [Math.min(...values), Math.max(...values)];
  const x = (index: number) => 2 + ((width - 7) * index) / (values.length - 1);
  const y = (value: number) => 3 + ((height - 6) * (high - value)) / (high - low || 1);
  const rising = values[values.length - 1] >= values[0];
  return (
    <svg width={width} height={height} role="img" aria-label={label} className="inline-block align-middle">
      <path d={`M${values.map((value, index) => `${x(index).toFixed(1)},${y(value).toFixed(1)}`).join("L")}`} fill="none" stroke="rgb(var(--context))" strokeWidth={1.5} strokeLinejoin="round" />
      <circle cx={x(values.length - 1)} cy={y(values[values.length - 1])} r={2.5} fill={rising ? "rgb(var(--up))" : "rgb(var(--down))"} />
    </svg>
  );
}
