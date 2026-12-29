"use client";

import { ChartLine, Table2 } from "lucide-react";
import { useLayoutEffect, useRef, useState, type ReactNode } from "react";

import { useApp } from "@/lib/app";

import { Card, cx } from "../ui";

/** Measured width of an element, so charts draw at their real size and text keeps its own. */
export function useWidth<T extends HTMLElement>(initial = 640) {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(initial);
  useLayoutEffect(() => {
    const element = ref.current;
    if (!element) return;
    setWidth(Math.max(1, element.clientWidth));
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(1, Math.floor(entry.contentRect.width))));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  return [ref, width] as const;
}

export type TableView = { head: string[]; rows: (string | number)[][] };

/** A chart in a card. The button switches to the same data as a table. */
export function Figure({
  title,
  note,
  action,
  table,
  legend,
  className,
  children,
}: {
  title: string;
  note?: ReactNode;
  action?: ReactNode;
  table?: TableView;
  legend?: { label: string; color: string; shape?: "line" | "box" }[];
  className?: string;
  children: ReactNode;
}) {
  const { t } = useApp();
  const [asTable, setAsTable] = useState(false);
  const Icon = asTable ? ChartLine : Table2;
  return (
    <Card
      title={title}
      note={note}
      className={className}
      action={
        <div className="no-print flex shrink-0 items-center gap-1">
          {action}
          {table ? (
            <button
              type="button"
              onClick={() => setAsTable(!asTable)}
              className="rounded-md p-1.5 text-muted hover:bg-sunken hover:text-ink"
              aria-label={asTable ? t("Show as chart") : t("Show as table")}
              title={asTable ? t("Show as chart") : t("Show as table")}
            >
              <Icon size={16} aria-hidden />
            </button>
          ) : null}
        </div>
      }
    >
      {asTable && table ? (
        <div className="max-h-80 overflow-auto">
          <table className="num w-full text-sm">
            <thead className="sticky top-0 bg-card text-muted">
              <tr>
                {table.head.map((name, index) => (
                  <th key={name} scope="col" className={cx("border-b border-line py-1.5 font-medium", index ? "text-right" : "text-left")}>
                    {name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {table.rows.map((row, index) => (
                <tr key={index} className="border-b border-line last:border-0">
                  {row.map((cell, column) => (
                    <td key={column} className={cx("py-1.5", column ? "text-right" : "text-left")}>
                      {cell}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <>
          {children}
          {legend ? (
            <ul className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted">
              {legend.map((entry) => (
                <li key={entry.label} className="inline-flex items-center gap-1.5">
                  <span
                    aria-hidden
                    className={entry.shape === "box" ? "h-2.5 w-2.5 rounded-sm" : "h-0.5 w-4 rounded"}
                    style={{ background: entry.color }}
                  />
                  {entry.label}
                </li>
              ))}
            </ul>
          ) : null}
        </>
      )}
    </Card>
  );
}

export function Tooltip({ x, y = 0, width, title, rows }: { x: number; y?: number; width: number; title: string; rows: { label: string; value: string; color?: string }[] }) {
  const flip = x > width / 2;
  return (
    <div
      className="pointer-events-none absolute z-20 min-w-36 rounded-lg border border-line bg-card px-3 py-2 text-xs shadow-pop"
      style={{ top: y, left: flip ? undefined : x + 12, right: flip ? width - x + 12 : undefined }}
    >
      <p className="mb-1 text-muted">{title}</p>
      {rows.map((row) => (
        <p key={row.label} className="flex items-center gap-2 whitespace-nowrap">
          {row.color ? <span aria-hidden className="h-0.5 w-3 rounded" style={{ background: row.color }} /> : null}
          <span className="num text-sm font-semibold">{row.value}</span>
          <span className="text-muted">{row.label}</span>
        </p>
      ))}
    </div>
  );
}
