"use client";

import { ChevronDown, ChevronUp, Download } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";

import { saveBlob } from "@/lib/api";
import { useApp } from "@/lib/app";

import { cx } from "./ui";

type Cell = string | number | null | undefined;

export type Column<Row> = {
  key: string;
  label: string;
  /** Raw value, used for sorting and CSV. */
  value: (row: Row) => Cell;
  render?: (row: Row) => ReactNode;
  align?: "left" | "right";
  /** Hidden below this width, so a phone shows the columns that matter. */
  from?: "sm" | "md" | "lg";
  /** No sorting, for sparklines and buttons. */
  fixed?: boolean;
};

const FROM = { sm: "hidden sm:table-cell", md: "hidden md:table-cell", lg: "hidden lg:table-cell" };

/** Quote a value for CSV. A leading = + - @ would run as a formula in a spreadsheet. */
export function csvCell(value: Cell): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "number") return String(value);
  const text = /^[=+\-@\t\r]/.test(value) ? `'${value}` : value;
  return /[",\n\r]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

export function DataTable<Row>({
  rows,
  columns,
  rowKey,
  sort,
  csv,
  limit,
  empty,
}: {
  rows: readonly Row[];
  columns: readonly Column<Row>[];
  rowKey: (row: Row, index: number) => string;
  /** Initial order, e.g. "-weight" for descending. Without it rows keep their order. */
  sort?: string;
  /** File name of the CSV download. */
  csv?: string;
  /** Rows shown before "Show all". */
  limit?: number;
  empty?: ReactNode;
}) {
  const { t } = useApp();
  const [order, setOrder] = useState(sort ?? "");
  const [all, setAll] = useState(false);
  const key = order.replace(/^-/, "");
  const descending = order.startsWith("-");

  const sorted = useMemo(() => {
    const column = columns.find((item) => item.key === key);
    if (!column) return rows;
    const direction = descending ? -1 : 1;
    return [...rows].sort((a, b) => {
      const [left, right] = [column.value(a), column.value(b)];
      // Missing values stay at the end in both directions.
      if (left === null || left === undefined) return right === null || right === undefined ? 0 : 1;
      if (right === null || right === undefined) return -1;
      return (typeof left === "number" && typeof right === "number" ? left - right : String(left).localeCompare(String(right))) * direction;
    });
  }, [rows, columns, key, descending]);

  if (!rows.length) return <>{empty}</>;
  const shown = limit && !all ? sorted.slice(0, limit) : sorted;

  function save() {
    const exported = columns.filter((column) => column.label);
    const lines = [exported.map((column) => csvCell(column.label)), ...sorted.map((row) => exported.map((column) => csvCell(column.value(row))))];
    // The byte order mark makes Excel read UTF-8.
    saveBlob(new Blob(["\ufeff", lines.map((line) => line.join(",")).join("\r\n")], { type: "text/csv;charset=utf-8" }), csv ?? "table.csv");
  }

  return (
    <div>
      <div className="relative overflow-x-auto">
        <table className="num w-full text-sm">
          <thead>
            <tr className="border-b border-line text-muted">
              {columns.map((column) => (
                <th
                  key={column.key}
                  scope="col"
                  aria-sort={column.key === key ? (descending ? "descending" : "ascending") : undefined}
                  className={cx("px-3 py-2 font-medium first:pl-4 last:pr-4 sm:first:pl-5 sm:last:pr-5", column.align === "right" ? "text-right" : "text-left", column.from && FROM[column.from])}
                >
                  {column.fixed ? (
                    column.label || <span className="sr-only">{t("Actions")}</span>
                  ) : (
                    <button
                      type="button"
                      onClick={() => setOrder(column.key === key ? (descending ? column.key : `-${column.key}`) : column.align === "right" ? `-${column.key}` : column.key)}
                      className="inline-flex items-center gap-0.5 whitespace-nowrap hover:text-ink"
                    >
                      {column.label}
                      {column.key === key ? descending ? <ChevronDown size={13} aria-hidden /> : <ChevronUp size={13} aria-hidden /> : null}
                    </button>
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.map((row, index) => (
              <tr key={rowKey(row, index)} className="border-b border-line last:border-0 hover:bg-sunken/60">
                {columns.map((column) => (
                  <td
                    key={column.key}
                    className={cx("whitespace-nowrap px-3 py-2 first:pl-4 last:pr-4 sm:first:pl-5 sm:last:pr-5", column.align === "right" ? "text-right" : "text-left", column.from && FROM[column.from])}
                  >
                    {column.render ? column.render(row) : (column.value(row) ?? "\u2013")}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {csv || (limit && rows.length > limit) ? (
        <div className="no-print flex items-center justify-between gap-3 border-t border-line px-4 py-2 text-sm text-muted sm:px-5">
          {limit && rows.length > limit ? (
            <button type="button" className="font-medium hover:text-ink" onClick={() => setAll(!all)}>
              {all ? t("Show less") : t("Show all {n}", { n: rows.length })}
            </button>
          ) : (
            <span>{t("{n} rows", { n: rows.length })}</span>
          )}
          {csv ? (
            <button type="button" className="inline-flex items-center gap-1 font-medium hover:text-ink" onClick={save}>
              <Download size={14} aria-hidden /> CSV
            </button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
