"use client";

import { useMemo, useState } from "react";

import { withQuery } from "@/lib/api";
import { useApp } from "@/lib/app";
import { useFormat } from "@/lib/format";
import type { Position, Trends } from "@/lib/types";
import { useResource } from "@/lib/use-resource";

import { RankedBars } from "../charts/Bars";
import { Sparkline } from "../charts/LineChart";
import { DataTable, type Column } from "../DataTable";
import { Link, securityHref } from "../Link";
import { Card, cx, Empty, Loaded, PageHeader, Segmented, toneClass } from "../ui";
import { trendKey } from "./OverviewPage";

type Row = Position & { gain_percent: number | null; day: number | null; month: number | null; year: number | null; closes: number[] };
type Group = "sector" | "type" | "currency";

export function HoldingsPage() {
  const { account, t } = useApp();
  const fmt = useFormat();
  const [filter, setFilter] = useState("");
  const [group, setGroup] = useState<Group>("sector");
  const [picked, setPicked] = useState<string | null>(null);
  const positions = useResource<Position[]>(withQuery("/portfolio/positions", { account_id: account }));
  const trends = useResource<Trends>(withQuery("/portfolio/price-trends", { account_id: account }));

  const rows = useMemo<Row[]>(() => {
    const moves = new Map((trends.data?.trends ?? []).map((row) => [trendKey(row), row]));
    return (positions.data ?? []).map((row) => {
      const move = moves.get(trendKey(row));
      const cost = Math.abs(row.market_value - row.unrealized_pnl);
      return {
        ...row,
        gain_percent: cost > 0.005 ? (row.unrealized_pnl / cost) * 100 : null,
        day: move?.change_1d ?? null,
        month: move?.change_1m ?? null,
        year: move?.change_1y ?? null,
        closes: move?.closes ?? [],
      };
    });
  }, [positions.data, trends.data]);

  const nameOf = (row: Row) => (group === "sector" ? row.sector || t("Other") : group === "currency" ? (row.trading_currency ?? row.currency) : kind(row));
  function kind(row: Row): string {
    const names: Record<string, string> = { OPT: t("Options"), FOP: t("Options"), FUT: t("Futures"), BOND: t("Bonds"), CASH: t("Currencies") };
    return row.is_etf ? t("Funds") : (names[row.asset_class.toUpperCase()] ?? t("Stocks"));
  }
  const totals = new Map<string, number>();
  for (const row of rows) totals.set(nameOf(row), (totals.get(nameOf(row)) ?? 0) + row.portfolio_weight);
  const groups = [...totals].sort((a, b) => b[1] - a[1]);
  const text = filter.trim().toLowerCase();
  const shown = rows.filter((row) => (!text || `${row.symbol} ${row.company_name} ${row.sector}`.toLowerCase().includes(text)) && (!picked || nameOf(row) === picked));

  const change = (value: number | null) => <span className={toneClass(value)}>{fmt.percent(value, { digits: 2, signed: true })}</span>;
  const columns: Column<Row>[] = [
    {
      key: "symbol",
      label: t("Holding"),
      value: (row) => row.symbol,
      render: (row) => (
        <Link href={securityHref(row.symbol, row.con_id)} className="block max-w-[11rem] truncate hover:underline sm:max-w-[15rem]">
          <span className="font-semibold">{row.symbol}</span>
          <span className="block truncate text-xs text-muted">{row.company_name}</span>
        </Link>
      ),
    },
    { key: "trend", label: t("6 months"), fixed: true, from: "lg", value: () => null, render: (row) => <Sparkline values={row.closes} label={t("Price in the last six months")} /> },
    { key: "price", label: t("Price"), align: "right", from: "sm", value: (row) => row.market_price, render: (row) => fmt.price(row.market_price, row.currency) },
    { key: "day", label: t("Day"), align: "right", value: (row) => row.day, render: (row) => change(row.day) },
    { key: "year", label: t("Year"), align: "right", from: "lg", value: (row) => row.year, render: (row) => change(row.year) },
    { key: "quantity", label: t("Quantity"), align: "right", from: "md", value: (row) => row.quantity, render: (row) => fmt.shares(row.quantity) },
    { key: "value", label: t("Value"), align: "right", value: (row) => row.market_value, render: (row) => fmt.money(row.market_value, row.currency) },
    { key: "weight", label: t("Weight"), align: "right", from: "sm", value: (row) => row.portfolio_weight, render: (row) => fmt.percent(row.portfolio_weight) },
    {
      key: "gain",
      label: t("Gain"),
      align: "right",
      value: (row) => row.unrealized_pnl,
      render: (row) => (
        <span className={toneClass(row.unrealized_pnl)}>
          {fmt.money(row.unrealized_pnl, row.currency, { signed: true })}
          <span className="block text-xs">{fmt.percent(row.gain_percent, { signed: true })}</span>
        </span>
      ),
    },
  ];
  return (
    <div className="space-y-4">
      <PageHeader title={t("Holdings")} note={positions.data ? t("{n} positions", { n: positions.data.length }) : undefined}>
        <input type="search" className="field w-52" placeholder={t("Filter")} aria-label={t("Filter")} value={filter} onChange={(event) => setFilter(event.target.value)} />
      </PageHeader>
      <Loaded from={positions} height={520}>
        {() => (
          <div className="space-y-4">
            <Card
              title={t("Allocation")}
              note={t("Share of account value. Select a group to filter the table.")}
              action={
                <Segmented
                  label={t("Group by")}
                  value={group}
                  onChange={(value) => {
                    setGroup(value);
                    setPicked(null);
                  }}
                  options={[
                    { value: "sector", label: t("Sector") },
                    { value: "type", label: t("Type") },
                    { value: "currency", label: t("Currency") },
                  ]}
                />
              }
            >
              <RankedBars
                wide
                label={t("Allocation")}
                rows={groups.map(([name, weight]) => ({
                  key: name,
                  value: weight,
                  text: fmt.percent(weight),
                  label: (
                    <button type="button" aria-pressed={picked === name} onClick={() => setPicked(picked === name ? null : name)} className={cx("max-w-full truncate hover:underline", picked === name && "font-semibold text-link")}>
                      {t(name)}
                    </button>
                  ),
                }))}
              />
            </Card>
            <Card flush className="pt-1">
              <DataTable rows={shown} columns={columns} rowKey={trendKey} sort="-value" csv="holdings.csv" empty={<Empty title={rows.length ? t("No holding matches") : t("No positions")} />} />
            </Card>
          </div>
        )}
      </Loaded>
      {trends.data?.unavailable.length ? <p className="text-sm text-muted">{t("No price history for: {symbols}", { symbols: trends.data.unavailable.join(", ") })}</p> : null}
    </div>
  );
}
