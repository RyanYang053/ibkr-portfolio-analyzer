"use client";

import { poleColor } from "@/lib/chart";
import { useApp } from "@/lib/app";
import { useFormat } from "@/lib/format";
import type { Performance } from "@/lib/types";

import { toneClass } from "../ui";

export function MonthlyReturns({ years, benchmark }: { years: Performance["monthly_returns"]; benchmark: string }) {
  const { preferences, t } = useApp();
  const fmt = useFormat();
  const months = Array.from({ length: 12 }, (_, index) =>
    new Intl.DateTimeFormat(preferences.lang === "zh" ? "zh-CN" : "en-US", { month: "short", timeZone: "UTC" }).format(new Date(Date.UTC(2024, index, 1))),
  );
  const limit = Math.max(1, ...years.flatMap((year) => year.months.map((value) => Math.abs(value ?? 0))));
  return (
    <div className="overflow-x-auto">
      <table className="num w-full min-w-[680px] border-separate text-center text-sm" style={{ borderSpacing: 2 }}>
        <thead className="text-xs text-muted">
          <tr>
            <th scope="col" className="sr-only">
              {t("Year")}
            </th>
            {months.map((month) => (
              <th key={month} scope="col" className="py-1 font-medium">
                {month}
              </th>
            ))}
            <th scope="col" className="px-2 font-medium">
              {t("Year")}
            </th>
            <th scope="col" className="px-2 font-medium">
              {benchmark}
            </th>
          </tr>
        </thead>
        <tbody>
          {years.map((year) => (
            <tr key={year.year}>
              <th scope="row" className="pr-2 text-left font-medium text-muted">
                {year.year}
              </th>
              {year.months.map((value, index) => (
                <td key={index} className="rounded py-2 text-xs" style={value === null ? undefined : { background: poleColor(value, limit) }}>
                  {value === null ? "" : fmt.percent(value, { signed: true })}
                </td>
              ))}
              <td className={`px-2 font-semibold ${toneClass(year.total) ?? ""}`}>{fmt.percent(year.total, { signed: true })}</td>
              <td className="px-2 text-muted">{fmt.percent(year.benchmark, { signed: true })}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Correlations({ symbols, matrix }: { symbols: readonly string[]; matrix: Record<string, Record<string, number | null>> }) {
  return (
    <div className="overflow-x-auto">
      <table className="num border-separate text-center text-xs" style={{ borderSpacing: 2 }}>
        <thead>
          <tr>
            <td />
            {symbols.map((symbol) => (
              <th key={symbol} scope="col" className="h-14 w-9 align-bottom font-medium text-muted">
                <span className="inline-block" style={{ writingMode: "vertical-rl", transform: "rotate(180deg)" }}>
                  {symbol}
                </span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {symbols.map((row, rowIndex) => (
            <tr key={row}>
              <th scope="row" className="pr-2 text-left font-medium text-muted">
                {row}
              </th>
              {symbols.map((column, columnIndex) => {
                const value = matrix[row]?.[column];
                // Each pair once: the lower half.
                if (columnIndex >= rowIndex) return <td key={column} />;
                return (
                  <td key={column} title={`${row} / ${column}: ${value ?? "\u2013"}`} className="h-8 w-9 rounded" style={{ background: poleColor(value, 1) }}>
                    {value === null || value === undefined ? "" : value.toFixed(1).replace("-", "\u2212").replace(/^(\u2212?)0\./, "$1.")}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
