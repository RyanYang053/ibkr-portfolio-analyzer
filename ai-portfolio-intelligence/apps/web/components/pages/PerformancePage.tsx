"use client";

import { BadgeCheck, FileDown } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { ApiError, download, withQuery } from "@/lib/api";
import { useApp } from "@/lib/app";
import { useFormat } from "@/lib/format";
import type { Performance } from "@/lib/types";
import { useResource } from "@/lib/use-resource";

import { Figure } from "../charts/Figure";
import { MonthlyReturns } from "../charts/Heatmaps";
import { LineChart } from "../charts/LineChart";
import { Waterfall } from "../charts/Bars";
import { DataTable } from "../DataTable";
import { PeriodPicker, type Period } from "../PeriodPicker";
import { ReturnsWithheld } from "../ReturnsWithheld";
import { Button, Card, ErrorNotice, Loaded, Notice, PageHeader, Stat, Switch } from "../ui";

const BENCHMARKS = ["SPY", "VTI", "QQQ", "VT", "XIU.TO"];

export function PerformancePage() {
  const { account, t, mode } = useApp();
  const [period, setPeriod] = useState<Period>("all");
  const [benchmark, setBenchmark] = useState("SPY");
  const report = useResource<Performance>(withQuery("/portfolio/performance/report", { account_id: account, period, benchmark: benchmark === "SPY" ? undefined : benchmark }));
  return (
    <div className="space-y-4">
      <PageHeader title={t("Performance")}>
        <BenchmarkInput value={benchmark} onChange={setBenchmark} disabled={mode === "static"} />
        <PeriodPicker value={period} onChange={setPeriod} />
        <ShareReport benchmark={benchmark} />
      </PageHeader>
      <Loaded from={report} height={560}>
        {(data) => (data.summary && data.series.length > 1 ? <Report data={data} summary={data.summary} /> : <ReturnsWithheld data={data} />)}
      </Loaded>
    </div>
  );
}

function BenchmarkInput({ value, onChange, disabled }: { value: string; onChange: (value: string) => void; disabled: boolean }) {
  const { t } = useApp();
  const [text, setText] = useState(value);
  const commit = () => {
    const symbol = text.trim().toUpperCase();
    if (/^[A-Z0-9^][A-Z0-9.\-^]{0,11}$/.test(symbol)) onChange(symbol);
    else setText(value);
  };
  return (
    <form
      className="flex items-center gap-2 text-sm text-muted"
      onSubmit={(event) => {
        event.preventDefault();
        commit();
      }}
    >
      <label htmlFor="benchmark">{t("Benchmark")}</label>
      <input id="benchmark" list="benchmarks" className="field w-24" value={text} disabled={disabled} onChange={(event) => setText(event.target.value.toUpperCase())} onBlur={commit} />
      <datalist id="benchmarks">
        {BENCHMARKS.map((symbol) => (
          <option key={symbol} value={symbol} />
        ))}
      </datalist>
    </form>
  );
}

function ShareReport({ benchmark }: { benchmark: string }) {
  const { account, t } = useApp();
  const dialog = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false);
  const [hide, setHide] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  useEffect(() => {
    if (open) dialog.current?.showModal();
  }, [open]);
  async function save() {
    setBusy(true);
    setError(null);
    try {
      await download(withQuery("/portfolio/report.html", { account_id: account, hide_amounts: hide, benchmark }), "portfolio-report.html");
      setOpen(false);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason : new ApiError(0, String(reason)));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <Button onClick={() => setOpen(true)}>
        <FileDown size={15} aria-hidden /> {t("Report")}
      </Button>
      {open ? (
        <dialog ref={dialog} onClose={() => setOpen(false)} className="w-[min(26rem,calc(100vw-2rem))] rounded-xl border border-line bg-card p-5 text-ink shadow-pop backdrop:bg-black/40">
          <h2 className="font-semibold">{t("Save a one-page report")}</h2>
          <p className="mb-4 mt-1 text-sm text-muted">{t("One HTML file with your returns, risk and holdings. It opens offline and makes no requests.")}</p>
          <Switch checked={hide} onChange={setHide} label={t("Leave out money amounts")} note={t("Only percentages are written to the file, so it is safe to share.")} />
          {error ? <div className="mt-3"><ErrorNotice error={error} /></div> : null}
          <div className="mt-5 flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setOpen(false)}>
              {t("Cancel")}
            </Button>
            <Button variant="primary" busy={busy} onClick={() => void save()}>
              {t("Save report")}
            </Button>
          </div>
        </dialog>
      ) : null}
    </>
  );
}

function Report({ data, summary }: { data: Performance; summary: NonNullable<Performance["summary"]> }) {
  const { t } = useApp();
  const fmt = useFormat();
  const dates = data.series.map((row) => row.date);
  const long = summary.days >= 365;
  const benchmark = data.series.at(-1)?.benchmark_percent !== null;
  const percent = (value: number) => fmt.percent(value, { digits: 2, signed: true });
  const axis = (value: number) => fmt.percent(value, { digits: 0 });
  const check = data.broker_check;
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        <Stat label={long ? t("Return per year") : t("Return")} tone={summary.time_weighted_return} value={fmt.percent(long ? summary.time_weighted_return_annualized : summary.time_weighted_return, { signed: true })} note={long ? t("{total} in total", { total: fmt.percent(summary.time_weighted_return, { signed: true }) }) : t("time-weighted")} hint={t("Growth of one unit of money invested for the whole period. Deposits and withdrawals do not affect it.")} />
        <Stat label={t("Your own return")} tone={summary.money_weighted_return_annualized} value={fmt.percent(summary.money_weighted_return_annualized, { signed: true })} note={t("money-weighted")} hint={t("Counts when you added money. Higher than the time-weighted return means your deposits were well timed.")} />
        <Stat label={data.benchmark} value={fmt.percent(long ? summary.benchmark_return_annualized : summary.benchmark_return, { signed: true })} tone={summary.benchmark_return} note={long ? t("per year") : t("same period")} />
        <Stat label={t("Volatility")} value={fmt.percent(summary.volatility)} note={t("per year")} hint={t("How much the value typically swings in a year.")} />
        <Stat label={t("Sharpe ratio")} value={fmt.ratio(summary.sharpe_ratio)} note={t("Sortino {value}", { value: fmt.ratio(summary.sortino_ratio) })} hint={t("Return for each unit of volatility, above a risk-free rate of {rate}. Sortino counts only downward swings.", { rate: fmt.percent(summary.risk_free_rate_percent) })} />
        <Stat label={t("Largest drawdown")} value={fmt.percent(summary.max_drawdown === null ? null : -summary.max_drawdown)} note={t("from peak to bottom")} />
      </div>

      {check ? (
        <Notice tone="good">
          <span className="inline-flex items-center gap-1 font-medium">
            <BadgeCheck size={15} aria-hidden /> {t("Checked against IBKR")}
          </span>{" "}
          {t("{from} to {to}: {ours} here, {theirs} in your statement.", { from: fmt.day(check.period_start), to: fmt.day(check.period_end), ours: fmt.percent(check.ours_percent, { digits: 2 }), theirs: fmt.percent(check.ibkr_percent, { digits: 2 }) })}
        </Notice>
      ) : null}

      <Figure
        title={t("Cumulative return")}
        note={benchmark ? t("{benchmark} with dividends reinvested", { benchmark: data.benchmark }) : t("{benchmark} prices are not available right now.", { benchmark: data.benchmark })}
        legend={[{ label: t("Portfolio"), color: "rgb(var(--accent))" }, ...(benchmark ? [{ label: data.benchmark, color: "rgb(var(--context))" }] : [])]}
        table={{ head: [t("Date"), t("Portfolio"), data.benchmark], rows: data.series.map((row) => [fmt.day(row.date), percent(row.return_percent), row.benchmark_percent === null ? "\u2013" : percent(row.benchmark_percent)]).reverse() }}
      >
        <LineChart
          dates={dates}
          height={320}
          series={[...(benchmark ? [{ label: data.benchmark, color: "rgb(var(--context))", values: data.series.map((row) => row.benchmark_percent) }] : []), { label: t("Portfolio"), color: "rgb(var(--accent))", values: data.series.map((row) => row.return_percent) }]}
          format={percent}
          tick={axis}
          label={t("Cumulative return over time")}
        />
      </Figure>

      <Figure title={t("Drawdown")} note={t("Distance below the previous peak")} table={{ head: [t("Date"), t("Drawdown")], rows: data.series.map((row) => [fmt.day(row.date), fmt.percent(row.drawdown_percent, { digits: 2 })]).reverse() }}>
        <LineChart dates={dates} height={170} series={[{ label: t("Drawdown"), color: "rgb(var(--second))", values: data.series.map((row) => row.drawdown_percent), area: true }]} format={(value) => fmt.percent(value, { digits: 2 })} tick={axis} label={t("Distance below the previous peak")} />
      </Figure>

      {data.monthly_returns.length ? (
        <Card title={t("Monthly returns")}>
          <MonthlyReturns years={data.monthly_returns} benchmark={data.benchmark} />
        </Card>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-2">
        {data.value_bridge ? <Bridge bridge={data.value_bridge} currency={data.currency} /> : null}
        <Card title={t("Worst drawdowns")} flush>
          <DataTable
            rows={data.drawdowns}
            rowKey={(row) => row.start}
            empty={<p className="px-5 pb-5 pt-2 text-sm text-muted">{t("The value never fell below an earlier peak.")}</p>}
            columns={[
              { key: "depth", label: t("Depth"), value: (row) => row.depth_percent, render: (row) => <span className="font-medium">{fmt.percent(row.depth_percent)}</span> },
              { key: "start", label: t("Start"), align: "right", value: (row) => row.start, render: (row) => fmt.day(row.start) },
              { key: "bottom", label: t("Bottom"), align: "right", from: "sm", value: (row) => row.bottom, render: (row) => fmt.day(row.bottom) },
              { key: "recovered", label: t("Recovered"), align: "right", value: (row) => row.recovered, render: (row) => (row.recovered ? fmt.day(row.recovered) : t("not yet")) },
              { key: "days", label: t("Days"), align: "right", value: (row) => row.days },
            ]}
          />
        </Card>
      </div>

      {data.rolling.length > 1 ? (
        <div className="grid gap-4 lg:grid-cols-2">
          <Figure title={t("Volatility over time")} note={t("Three months at a time, per year")} table={{ head: [t("Date"), t("Volatility")], rows: data.rolling.map((row) => [fmt.day(row.date), fmt.percent(row.volatility_percent)]).reverse() }}>
            <LineChart dates={data.rolling.map((row) => row.date)} height={190} series={[{ label: t("Volatility"), color: "rgb(var(--accent))", values: data.rolling.map((row) => row.volatility_percent) }]} format={(value) => fmt.percent(value)} tick={axis} label={t("Volatility over time")} />
          </Figure>
          {data.rolling.some((row) => row.beta !== null) ? (
            <Figure title={t("Beta over time")} note={t("How much the portfolio moves when {benchmark} moves 1%", { benchmark: data.benchmark })} table={{ head: [t("Date"), t("Beta")], rows: data.rolling.map((row) => [fmt.day(row.date), fmt.ratio(row.beta)]).reverse() }}>
              <LineChart dates={data.rolling.map((row) => row.date)} height={190} series={[{ label: t("Beta"), color: "rgb(var(--accent))", values: data.rolling.map((row) => row.beta) }]} format={fmt.ratio} tick={(value) => fmt.number(value, { digits: 1 })} label={t("Beta over time")} />
            </Figure>
          ) : null}
        </div>
      ) : null}

      <details className="text-sm text-muted">
        <summary className="cursor-pointer font-medium">{t("How this is calculated")}</summary>
        <p className="mt-2 max-w-3xl">{data.methodology}</p>
      </details>
    </div>
  );
}

function Bridge({ bridge, currency }: { bridge: NonNullable<Performance["value_bridge"]>; currency: string }) {
  const { t } = useApp();
  const fmt = useFormat();
  const costs = bridge.withholding_tax + bridge.fees;
  const steps = [
    { label: t("Start"), value: bridge.start_value, total: true },
    { label: t("Net deposits"), value: bridge.net_contributions },
    { label: t("Market gains"), value: bridge.market_gain },
    { label: t("Dividends and interest"), value: bridge.dividends + bridge.interest },
    { label: t("Fees and withheld tax"), value: costs },
    { label: t("End"), value: bridge.end_value, total: true },
  ];
  const names: [keyof typeof bridge, string][] = [
    ["start_value", t("Start")], ["net_contributions", t("Net deposits")], ["market_gain", t("Market gains")], ["dividends", t("Dividends")],
    ["interest", t("Interest")], ["withholding_tax", t("Withheld tax")], ["fees", t("Commissions and fees")], ["end_value", t("End")],
  ];
  return (
    <Figure title={t("Where the change came from")} table={{ head: ["", t("Amount")], rows: names.map(([key, name]) => [name, fmt.money(bridge[key], currency, { digits: 2 })]) }}>
      <Waterfall steps={steps} label={t("Where the change came from")} format={(value, total) => fmt.money(value, currency, { compact: true, signed: !total })} />
    </Figure>
  );
}
