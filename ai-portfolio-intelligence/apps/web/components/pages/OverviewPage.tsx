"use client";

import { ArrowRight } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";

import { withQuery } from "@/lib/api";
import { useApp } from "@/lib/app";
import { useFormat } from "@/lib/format";
import type { Income, Performance, Position, Summary, TaxAccount, Trend, Trends } from "@/lib/types";
import { useResource } from "@/lib/use-resource";

import { Figure } from "../charts/Figure";
import { LineChart } from "../charts/LineChart";
import { HoldingsTreemap, type TreemapItem } from "../charts/Treemap";
import { Link, securityHref } from "../Link";
import { PeriodPicker, type Period } from "../PeriodPicker";
import { ReturnsWithheld } from "../ReturnsWithheld";
import { Card, cx, Delta, Loaded, Segmented, Stat, toneClass } from "../ui";

export const trendKey = (row: { symbol: string; con_id: number | null }) => `${row.symbol}:${row.con_id ?? ""}`;

export function OverviewPage() {
  const { account, t } = useApp();
  const fmt = useFormat();
  const [period, setPeriod] = useState<Period>("1y");
  const [view, setView] = useState<"return" | "value">("return");
  const [span, setSpan] = useState<"change_1d" | "change_1m" | "change_1y">("change_1d");
  const scope = { account_id: account };
  const summary = useResource<Summary>(withQuery("/portfolio/summary", scope));
  const performance = useResource<Performance>(withQuery("/portfolio/performance/report", { ...scope, period }));
  const positions = useResource<Position[]>(withQuery("/portfolio/positions", scope));
  const trends = useResource<Trends>(withQuery("/portfolio/price-trends", scope));
  const income = useResource<Income>(withQuery("/portfolio/income", scope));

  const currency = summary.data?.summary.base_currency ?? "USD";
  const measured = performance.data?.summary;
  const latest = measured?.latest_day;
  const items = useMemo<TreemapItem[]>(() => {
    const changes = new Map((trends.data?.trends ?? []).map((row) => [trendKey(row), row]));
    return (positions.data ?? [])
      .filter((row) => row.quantity > 0 && row.market_value > 0)
      .map((row) => ({
        key: trendKey(row),
        symbol: row.symbol,
        name: row.company_name,
        conId: row.con_id,
        weight: row.portfolio_weight,
        change: changes.get(trendKey(row))?.[span] ?? null,
      }));
  }, [positions.data, trends.data, span]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-4 pb-1">
        <div>
          <p className="text-sm text-muted">{t("Portfolio value")}</p>
          <h1 className="text-4xl font-semibold tracking-tight sm:text-5xl">{summary.data ? fmt.money(summary.data.summary.net_liquidation, currency) : <span className="skeleton inline-block h-11 w-56" />}</h1>
          {latest ? (
            <p className="mt-1.5 flex flex-wrap items-center gap-x-2 text-sm">
              <Delta value={latest.return_percent} className="font-medium">
                {fmt.money(latest.value_change, currency, { signed: true })} ({fmt.percent(latest.return_percent, { digits: 2, signed: true })})
              </Delta>
              <span className="text-muted">{fmt.day(latest.date)}</span>
            </p>
          ) : null}
        </div>
        <PeriodPicker value={period} onChange={setPeriod} />
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        <Stat label={t("Return")} value={fmt.percent(measured?.time_weighted_return, { signed: true })} tone={measured?.time_weighted_return} note={t("time-weighted")} hint={t("Growth of one unit of money invested for the whole period. Deposits and withdrawals do not affect it.")} />
        <Stat label={t("Against {benchmark}", { benchmark: performance.data?.benchmark ?? "SPY" })} value={fmt.percent(measured?.excess_return, { signed: true })} tone={measured?.excess_return} note={fmt.percent(measured?.benchmark_return, { signed: true })} hint={t("Your return minus the benchmark's, with its dividends reinvested.")} />
        <Stat label={t("Unrealized gain")} value={fmt.money(summary.data?.summary.total_unrealized_pnl, currency, { compact: true, signed: true })} tone={summary.data?.summary.total_unrealized_pnl} note={t("on open positions")} />
        <Stat label={t("Volatility")} value={fmt.percent(measured?.volatility)} note={t("per year")} hint={t("How much the value typically swings in a year.")} />
        <Stat label={t("Dividends, 12 months")} value={fmt.money(income.data?.summary.dividends_12m, currency)} note={t("yield {yield}", { yield: fmt.percent(income.data?.summary.portfolio_yield_percent) })} />
        <Stat label={t("Cash")} value={fmt.money(summary.data?.summary.cash, currency, { compact: true })} note={fmt.percent(summary.data?.risk.cash_percent)} />
      </div>

      <Loaded from={performance} height={360}>
        {(data) =>
          data.summary && data.series.length > 1 ? (
            <ValueChart data={data} view={view} onView={setView} />
          ) : (
            <ReturnsWithheld data={data} />
          )
        }
      </Loaded>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card
          className="lg:col-span-2"
          title={t("Holdings")}
          note={t("Size is weight, colour is price change")}
          action={
            <Segmented
              label={t("Period")}
              value={span}
              onChange={setSpan}
              options={[
                { value: "change_1d", label: t("Day") },
                { value: "change_1m", label: t("Month") },
                { value: "change_1y", label: t("Year") },
              ]}
            />
          }
        >
          <Loaded from={positions} height={420}>
            {() => <HoldingsTreemap height={400} items={items} limit={{ change_1d: 3, change_1m: 12, change_1y: 50 }[span]} changeLabel={{ change_1d: t("Change today"), change_1m: t("Change in a month"), change_1y: t("Change in a year") }[span]} />}
          </Loaded>
        </Card>
        <div className="space-y-4">
          <Attention summary={summary.data} />
          <Movers trends={trends.data?.trends ?? []} />
        </div>
      </div>
    </div>
  );
}

function ValueChart({ data, view, onView }: { data: Performance; view: "return" | "value"; onView: (view: "return" | "value") => void }) {
  const { t } = useApp();
  const fmt = useFormat();
  const dates = data.series.map((row) => row.date);
  const benchmark = data.series.at(-1)?.benchmark_percent !== null;
  const money = view === "value";
  const lines = money
    ? [
        { label: t("Net deposits"), color: "rgb(var(--context))", values: data.series.map((row) => row.net_contributions) },
        { label: t("Portfolio value"), color: "rgb(var(--accent))", values: data.series.map((row) => row.value) },
      ]
    : [
        ...(benchmark ? [{ label: data.benchmark, color: "rgb(var(--context))", values: data.series.map((row) => row.benchmark_percent) }] : []),
        { label: t("Portfolio"), color: "rgb(var(--accent))", values: data.series.map((row) => row.return_percent) },
      ];
  const format = (value: number) => (money ? fmt.money(value, data.currency) : fmt.percent(value, { digits: 2, signed: true }));
  return (
    <Figure
      title={money ? t("Value and deposits") : t("Return")}
      note={money ? t("The gap between the lines is what the investments earned.") : benchmark ? undefined : t("{benchmark} prices are not available right now.", { benchmark: data.benchmark })}
      action={
        <Segmented
          label={t("Chart")}
          value={view}
          onChange={onView}
          options={[
            { value: "return", label: t("Return") },
            { value: "value", label: t("Value") },
          ]}
        />
      }
      legend={lines.map((line) => ({ label: line.label, color: line.color })).reverse()}
      table={{ head: [t("Date"), ...lines.map((line) => line.label)], rows: data.series.map((row, index) => [fmt.day(row.date), ...lines.map((line) => (line.values[index] === null ? "\u2013" : format(line.values[index] as number)))]).reverse() }}
    >
      <LineChart
        dates={dates}
        series={lines}
        zero={!money}
        format={format}
        tick={(value) => (money ? fmt.money(value, data.currency, { compact: true }) : fmt.percent(value, { digits: 0 }))}
        label={money ? t("Portfolio value and net deposits over time") : t("Cumulative return over time")}
      />
    </Figure>
  );
}

function Attention({ summary }: { summary: Summary | null }) {
  const { account, t } = useApp();
  const fmt = useFormat();
  const taxes = useResource<{ accounts: TaxAccount[] }>(withQuery("/portfolio/tax-report", { account_id: account }));
  const notes: { key: string; text: ReactNode; href: string }[] = (summary?.risk.alerts ?? []).slice(0, 4).map((alert, index) => ({ key: `a${index}`, text: t(alert.message), href: "/risk/" }));
  for (const report of taxes.data?.accounts ?? []) {
    const open = report.harvest.filter((row) => !row.recently_bought);
    const total = open.reduce((sum, row) => sum + row.loss, 0);
    if (total < -1) notes.push({ key: `h${report.account_id}`, href: "/taxes/", text: t("{amount} of losses in {account} could offset gains.", { amount: fmt.money(-total, report.currency), account: report.account_name }) });
    const soon = report.lots.filter((lot) => lot.gain > 0 && lot.days_to_long_term !== null && lot.days_to_long_term <= 30);
    if (soon.length) notes.push({ key: `l${report.account_id}`, href: "/taxes/", text: t("{symbols}: lots become long-term within 30 days.", { symbols: [...new Set(soon.map((lot) => lot.symbol))].join(", ") }) });
  }
  return (
    <Card title={t("Worth a look")}>
      {notes.length ? (
        <ul className="-mx-2 space-y-0.5">
          {notes.map((note) => (
            <li key={note.key}>
              <Link href={note.href} className="group flex items-start justify-between gap-2 rounded-lg px-2 py-1.5 text-sm hover:bg-sunken">
                {note.text}
                <ArrowRight size={14} className="mt-1 shrink-0 text-muted group-hover:text-ink" aria-hidden />
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted">{t("Nothing exceeds your limits.")}</p>
      )}
    </Card>
  );
}

function Movers({ trends }: { trends: Trend[] }) {
  const { t } = useApp();
  const fmt = useFormat();
  const known = trends.filter((row) => row.change_1d !== null).sort((a, b) => (b.change_1d ?? 0) - (a.change_1d ?? 0));
  if (known.length < 2) return null;
  const rows = known.length > 6 ? [...known.slice(0, 3), ...known.slice(-3)] : known;
  return (
    <Card title={t("Movers")} note={fmt.day(known[0].as_of)}>
      <ul className="space-y-1.5 text-sm">
        {rows.map((row, index) => (
          <li key={trendKey(row)} className={cx("flex items-center justify-between", index === 3 && known.length > 6 && "border-t border-line pt-1.5")}>
            <Link href={securityHref(row.symbol, row.con_id)} className="font-medium hover:underline">
              {row.symbol}
            </Link>
            <span className={cx("num", toneClass(row.change_1d))}>{fmt.percent(row.change_1d, { digits: 2, signed: true })}</span>
          </li>
        ))}
      </ul>
    </Card>
  );
}
