"use client";

import { useState } from "react";

import { ApiError, request, withQuery } from "@/lib/api";
import { useApp } from "@/lib/app";
import { useFormat } from "@/lib/format";
import type { Policy, Position, Risk, Summary } from "@/lib/types";
import { invalidate, useResource } from "@/lib/use-resource";

import { RankedBars } from "../charts/Bars";
import { Figure } from "../charts/Figure";
import { Correlations } from "../charts/Heatmaps";
import { Link, securityHref } from "../Link";
import { Button, Card, ErrorNotice, Field, Loaded, Notice, PageHeader, Stat } from "../ui";

export function RiskPage() {
  const { account, t } = useApp();
  const fmt = useFormat();
  const scope = { account_id: account };
  const summary = useResource<Summary>(withQuery("/portfolio/summary", scope));
  const risk = useResource<Risk>(withQuery("/portfolio/advanced-risk", scope));
  const positions = useResource<Position[]>(withQuery("/portfolio/positions", scope));
  const currency = summary.data?.summary.base_currency ?? "USD";
  return (
    <div className="space-y-4">
      <PageHeader title={t("Risk")} note={t("What could hurt, and where it comes from")} />
      <Loaded from={summary} height={90}>
        {(data) => <Limits summary={data} />}
      </Loaded>
      <Loaded from={risk} height={620}>
        {(data) => {
          const weights = new Map((positions.data ?? []).map((row) => [row.symbol, row]));
          const shares = Object.entries(data.risk_contribution_pct ?? {}).sort((a, b) => b[1] - a[1]);
          const leading = shares.slice(0, 14).map(([symbol]) => symbol);
          return (
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
                <Stat label={t("Volatility")} value={fmt.percent(data.volatility)} note={t("per year")} hint={t("How much the value typically swings in a year.")} />
                <Stat label={t("Beta to SPY")} value={fmt.ratio(data.portfolio_beta_spy)} hint={t("0.9 means: when the US market falls 1%, the portfolio tends to fall 0.9%.")} />
                <Stat label={t("Bad day")} value={fmt.money(data.historical_var_95 === null ? null : -Math.abs(data.historical_var_95), currency)} note={t("1 day in 20 is worse")} hint={t("Historical value at risk, 95%, one day.")} />
                <Stat label={t("Worst days")} value={fmt.money(data.historical_es_95 === null ? null : -Math.abs(data.historical_es_95), currency)} note={t("average of the worst 5%")} hint={t("Average loss on the worst 5% of days.")} />
                <Stat label={t("Largest drawdown")} value={fmt.percent(data.max_drawdown === null ? null : -Math.abs(data.max_drawdown))} />
                <Stat label={t("Up / down")} value={`${fmt.ratio(data.up_capture)} / ${fmt.ratio(data.down_capture)}`} note={t("capture of SPY")} hint={t("Share of SPY's gains and losses the portfolio took part in. More up than down is good.")} />
              </div>
              <div className="grid gap-4 lg:grid-cols-2">
                <Figure
                  title={t("Who carries the risk")}
                  note={t("Share of total volatility against share of money")}
                  legend={[
                    { label: t("Share of risk"), color: "rgb(var(--accent))", shape: "box" },
                    { label: t("Weight"), color: "rgb(var(--context))", shape: "box" },
                  ]}
                  table={{ head: [t("Holding"), t("Share of risk"), t("Weight")], rows: shares.map(([symbol, value]) => [symbol, fmt.percent(value), fmt.percent(weights.get(symbol)?.portfolio_weight)]) }}
                >
                  <RankedBars
                    label={t("Who carries the risk")}
                    rows={shares.slice(0, 12).map(([symbol, value]) => ({
                      key: symbol,
                      label: <Link href={securityHref(symbol, weights.get(symbol)?.con_id)} className="font-medium hover:underline">{symbol}</Link>,
                      value,
                      text: fmt.percent(value),
                      compare: weights.get(symbol)?.portfolio_weight ?? 0,
                      compareText: fmt.percent(weights.get(symbol)?.portfolio_weight),
                    }))}
                  />
                </Figure>
                <Card title={t("What if")} note={t("Assumed shocks, not forecasts")}>
                  <ul className="space-y-3">
                    {data.stress_tests.map((test) => (
                      <li key={test.name} className="border-b border-line pb-3 last:border-0 last:pb-0">
                        <div className="flex items-baseline justify-between gap-3">
                          <span className="font-medium">{t(test.name)}</span>
                          <span className="num whitespace-nowrap font-semibold">{fmt.percent(test.portfolio_change_pct)}</span>
                        </div>
                        <div className="flex items-baseline justify-between gap-3 text-sm text-muted">
                          <span>{test.description ? t(test.description) : null}</span>
                          {test.estimated_loss !== undefined ? <span className="num whitespace-nowrap">{fmt.money(-Math.abs(test.estimated_loss), currency, { compact: true })}</span> : null}
                        </div>
                      </li>
                    ))}
                  </ul>
                </Card>
              </div>
              <div className="grid gap-4 xl:grid-cols-[auto_1fr]">
                {leading.length > 2 ? (
                  <Card title={t("Which holdings move together")} note={t("Correlation of daily returns: 1 is in step, 0 is unrelated")}>
                    <Correlations symbols={leading} matrix={data.correlation_matrix} />
                  </Card>
                ) : null}
                <Exposure title={t("Sectors")} values={summary.data?.risk.sector_exposure} />
              </div>
              <div className="grid gap-4 lg:grid-cols-2">
                <Exposure title={t("Trading currency")} values={summary.data?.risk.currency_exposure} />
                {Object.keys(data.factor_exposures ?? {}).length ? (
                  <Card title={t("Style")} note={t("Sensitivity to factor funds, from a regression on daily returns")}>
                    <RankedBars label={t("Style")} rows={Object.entries(data.factor_exposures).map(([name, value]) => ({ key: name, label: t(name), value, text: fmt.number(value, { signed: true }) }))} />
                  </Card>
                ) : null}
              </div>
            </div>
          );
        }}
      </Loaded>
    </div>
  );
}

function Exposure({ title, values }: { title: string; values?: Record<string, number> }) {
  const { t } = useApp();
  const fmt = useFormat();
  if (!values) return null;
  return (
    <Card title={title} note={t("Share of invested money")}>
      <RankedBars label={title} rows={Object.entries(values).sort((a, b) => b[1] - a[1]).map(([name, value]) => ({ key: name, label: t(name), value, text: fmt.percent(value) }))} />
    </Card>
  );
}

const LIMITS = [
  ["max_single_stock_weight", "Largest single stock"],
  ["max_sector_weight", "Largest sector"],
  ["max_speculative_weight", "Speculative holdings"],
  ["max_options_exposure", "Options"],
  ["target_cash_percent", "Cash buffer"],
] as const;

function Limits({ summary }: { summary: Summary }) {
  const { account, t, mode } = useApp();
  const [open, setOpen] = useState(false);
  const alerts = summary.risk.alerts;
  return (
    <Card
      title={alerts.length ? t(alerts.length === 1 ? "1 limit exceeded" : "{n} limits exceeded", { n: alerts.length }) : t("Within your limits")}
      action={mode === "static" ? null : <Button variant="ghost" onClick={() => setOpen(!open)}>{open ? t("Close") : t("Edit limits")}</Button>}
    >
      {alerts.length ? (
        <ul className="space-y-1.5">
          {alerts.map((alert, index) => (
            <li key={index}>
              <Notice tone={alert.severity === "high" ? "error" : "warn"}>{t(alert.message)}</Notice>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted">{t("No position, sector or cash limit is exceeded.")}</p>
      )}
      {open ? <LimitForm account={account} onDone={() => setOpen(false)} /> : null}
    </Card>
  );
}

function LimitForm({ account, onDone }: { account: string; onDone: () => void }) {
  const { t } = useApp();
  const policy = useResource<Policy>(withQuery("/portfolio/policy", { account_id: account }));
  const [changes, setChanges] = useState<Partial<Policy>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  return (
    <div className="mt-4 border-t border-line pt-4">
      <Loaded from={policy} height={80}>
        {(data) => (
          <form
            className="flex flex-wrap items-end gap-3"
            onSubmit={async (event) => {
              event.preventDefault();
              setBusy(true);
              setError(null);
              try {
                await request(withQuery("/portfolio/policy", { account_id: account }), { method: "POST", json: { ...data, ...changes } });
                invalidate();
                onDone();
              } catch (reason) {
                setError(reason instanceof ApiError ? reason : new ApiError(0, String(reason)));
              }
              setBusy(false);
            }}
          >
            {LIMITS.map(([key, label]) => (
              <div key={key} className="w-36">
                <Field label={`${t(label)} %`}>
                  <input type="number" min={0} max={100} step={0.5} required className="field" defaultValue={data[key]} onChange={(event) => setChanges({ ...changes, [key]: Number(event.target.value) })} />
                </Field>
              </div>
            ))}
            <Button type="submit" variant="primary" busy={busy}>
              {t("Save")}
            </Button>
            {error ? <ErrorNotice error={error} /> : null}
          </form>
        )}
      </Loaded>
    </div>
  );
}
