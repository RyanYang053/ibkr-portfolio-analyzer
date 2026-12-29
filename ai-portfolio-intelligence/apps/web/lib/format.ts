"use client";

import { useMemo } from "react";

import { useApp } from "./app";

const HIDDEN = "\u2022\u2022\u2022\u2022";
const MISSING = "\u2013";

type Options = { digits?: number; signed?: boolean; compact?: boolean };
type Value = number | null | undefined;

const minus = (text: string) => text.replace("-", "\u2212");

export function useFormat() {
  const { preferences } = useApp();
  const { lang, hideAmounts } = preferences;
  return useMemo(() => {
    const locale = lang === "zh" ? "zh-CN" : "en-US";
    const signDisplay = (signed?: boolean) => (signed ? "exceptZero" : "negative") as Intl.NumberFormatOptions["signDisplay"];

    function money(value: Value, currency: string, { digits = 0, signed, compact }: Options = {}): string {
      if (value === null || value === undefined) return MISSING;
      if (hideAmounts) return HIDDEN;
      const big = compact && Math.abs(value) >= 10_000;
      return minus(
        new Intl.NumberFormat(locale, {
          style: "currency",
          currency,
          notation: big ? "compact" : "standard",
          minimumFractionDigits: big ? 0 : digits,
          maximumFractionDigits: big ? 1 : digits,
          signDisplay: signDisplay(signed),
        }).format(value),
      );
    }
    /** Market prices are public, so they stay visible when amounts are hidden. */
    function price(value: Value, currency?: string | null): string {
      if (value === null || value === undefined) return MISSING;
      const digits = Math.abs(value) < 1 ? 4 : 2;
      return minus(
        new Intl.NumberFormat(locale, {
          ...(currency ? { style: "currency", currency } : {}),
          minimumFractionDigits: 2,
          maximumFractionDigits: digits,
        }).format(value),
      );
    }
    function percent(value: Value, { digits = 1, signed }: Options = {}): string {
      if (value === null || value === undefined) return MISSING;
      const text = new Intl.NumberFormat(locale, {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
        signDisplay: signDisplay(signed),
      }).format(value);
      return `${minus(text)}%`;
    }
    function number(value: Value, { digits = 2, signed }: Options = {}): string {
      if (value === null || value === undefined) return MISSING;
      return minus(new Intl.NumberFormat(locale, { maximumFractionDigits: digits, signDisplay: signDisplay(signed) }).format(value));
    }
    /** Beta, Sharpe and the like: always two decimals, so columns and pairs line up. */
    const ratio = (value: Value) => (value === null || value === undefined ? MISSING : minus(value.toFixed(2)));
    const shares = (value: Value) => (hideAmounts && value !== null && value !== undefined ? HIDDEN : number(value, { digits: 4 }));
    function day(value: string | null | undefined, style: "short" | "month" | "full" = "full"): string {
      if (!value) return MISSING;
      const date = new Date(value.length === 7 ? `${value}-01T00:00:00Z` : `${value.slice(0, 10)}T00:00:00Z`);
      const options: Intl.DateTimeFormatOptions =
        style === "month"
          ? { month: "short", year: "numeric" }
          : style === "short"
            ? { month: "short", day: "numeric" }
            : { month: "short", day: "numeric", year: "numeric" };
      return new Intl.DateTimeFormat(locale, { ...options, timeZone: "UTC" }).format(date);
    }
    return { money, price, percent, number, ratio, shares, day };
  }, [lang, hideAmounts]);
}

export type Format = ReturnType<typeof useFormat>;
