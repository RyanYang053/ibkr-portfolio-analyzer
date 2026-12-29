"use client";

import { useApp } from "@/lib/app";

import { Segmented } from "./ui";

export const PERIODS = ["1m", "3m", "6m", "ytd", "1y", "3y", "all"] as const;
export type Period = (typeof PERIODS)[number];

export function PeriodPicker({ value, onChange }: { value: Period; onChange: (value: Period) => void }) {
  const { t } = useApp();
  const names: Record<Period, string> = { "1m": "1M", "3m": "3M", "6m": "6M", ytd: "YTD", "1y": "1Y", "3y": "3Y", all: t("All") };
  return <Segmented label={t("Period")} value={value} onChange={onChange} options={PERIODS.map((period) => ({ value: period, label: names[period] }))} />;
}
