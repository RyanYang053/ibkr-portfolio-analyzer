"use client";

import { useEffect, useMemo, useState } from "react";

import { ApiError, request, withQuery } from "@/lib/api";
import { useApp } from "@/lib/app";
import { useFormat } from "@/lib/format";
import type { RebalancePlan, RebalanceState } from "@/lib/types";
import { useResource } from "@/lib/use-resource";

import { DataTable } from "../DataTable";
import { Button, Card, cx, Delta, Empty, ErrorNotice, Field, Loaded, Notice, PageHeader, Stat, Switch } from "../ui";

export function RebalancePage() {
  const { account, t } = useApp();
  const path = withQuery("/portfolio/rebalance-plan", { account_id: account });
  const state = useResource<RebalanceState>(path);
  return (
    <div className="space-y-4">
      <PageHeader title={t("Rebalance")} note={t("Set target weights and get a list of whole-share trades. You place them in IBKR yourself.")} />
      <Loaded from={state} height={560}>
        {(data) => (data.holdings.length ? <Planner key={account} state={data} account={account} /> : <Card><Empty title={t("No positions")} /></Card>)}
      </Loaded>
    </div>
  );
}

const round = (value: number) => Math.round(value * 10) / 10;

function Planner({ state, account }: { state: RebalanceState; account: string }) {
  const { t, mode } = useApp();
  const fmt = useFormat();
  const [targets, setTargets] = useState<Record<string, number>>(() => Object.fromEntries(state.holdings.map((row) => [row.key, row.target_percent ?? round(row.current_percent)])));
  const [contribution, setContribution] = useState("");
  const [sells, setSells] = useState(true);
  const [band, setBand] = useState("0.5");
  const [plan, setPlan] = useState<RebalancePlan | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [saved, setSaved] = useState(state.saved);
  const total = useMemo(() => Object.values(targets).reduce((sum, value) => sum + value, 0), [targets]);
  const query = { account_id: account };

  // The plan follows every edit; an answer that arrives late is dropped.
  useEffect(() => {
    if (total > 100.0001) return;
    let active = true;
    const timer = setTimeout(() => {
      request<RebalancePlan>(withQuery("/portfolio/rebalance-plan", query), { method: "POST", json: { targets, contribution: Number(contribution) || 0, allow_sells: sells, drift_band: Number(band) || 0 } }).then(
        (answer) => active && (setPlan(answer), setError(null)),
        (reason: unknown) => active && setError(reason instanceof ApiError ? reason : new ApiError(0, String(reason))),
      );
    }, 250);
    return () => {
      active = false;
      clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `query` only restates `account`
  }, [targets, contribution, sells, band, total, account]);

  function preset(kind: "current" | "equal") {
    const cash = Math.max(0, round((state.cash / state.total_value) * 100));
    const each = Math.floor(((100 - cash) / state.holdings.length) * 10) / 10;
    setTargets(Object.fromEntries(state.holdings.map((row) => [row.key, kind === "current" ? round(row.current_percent) : each])));
    setSaved(false);
  }
  async function save() {
    try {
      await request(withQuery("/portfolio/rebalance-targets", query), { method: "PUT", json: { targets } });
      setSaved(true);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason : new ApiError(0, String(reason)));
    }
  }
  const trades = plan?.rows.filter((row) => row.trade_quantity !== 0) ?? [];
  const over = total > 100.0001;
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,22rem)_1fr]">
      <Card
        title={t("Targets")}
        className="self-start"
        action={
          <span className={cx("num text-sm font-medium", over ? "text-down" : "text-muted")}>
            {over ? t("{total} – too much", { total: fmt.percent(total) }) : t("cash {cash}", { cash: fmt.percent(100 - total) })}
          </span>
        }
      >
        <div className="mb-3 flex flex-wrap gap-2">
          <Button onClick={() => preset("current")}>{t("Current weights")}</Button>
          <Button onClick={() => preset("equal")}>{t("Equal weights")}</Button>
          {mode === "static" ? null : (
            <Button variant="ghost" onClick={() => void save()} disabled={saved || over}>
              {saved ? t("Saved") : t("Save targets")}
            </Button>
          )}
        </div>
        <ul className="max-h-[30rem] space-y-1.5 overflow-y-auto pr-1">
          {state.holdings.map((row) => (
            <li key={row.key} className="grid grid-cols-[1fr_auto_5.5rem] items-center gap-3 text-sm">
              <label htmlFor={`target-${row.key}`} className="min-w-0 truncate" title={row.name}>
                <span className="font-semibold">{row.symbol}</span> <span className="text-muted">{row.name}</span>
              </label>
              <span className="num text-muted">{fmt.percent(row.current_percent)}</span>
              <input
                id={`target-${row.key}`}
                type="number"
                min={0}
                max={100}
                step={0.5}
                className="field num py-1 text-right"
                value={targets[row.key] ?? 0}
                onChange={(event) => {
                  setTargets({ ...targets, [row.key]: Math.max(0, Number(event.target.value)) });
                  setSaved(false);
                }}
              />
            </li>
          ))}
        </ul>
      </Card>
      <div className="min-w-0 space-y-4">
        <Card>
          <div className="grid gap-4 sm:grid-cols-3">
            <Field label={t("New money to invest")} note={state.currency}>
              <input type="number" min={0} step={100} className="field num" value={contribution} placeholder="0" onChange={(event) => setContribution(event.target.value)} />
            </Field>
            <Field label={t("Ignore drift below")} note={t("percentage points; new money is always invested")}>
              <input type="number" min={0} max={50} step={0.5} className="field num" value={band} onChange={(event) => setBand(event.target.value)} />
            </Field>
            <div className="self-center">
              <Switch checked={!sells} onChange={(value) => setSells(!value)} label={t("Only buy")} note={t("No sales, so no taxes")} />
            </div>
          </div>
        </Card>
        {error ? error.code === "STATIC_DEMO" ? <Notice>{t("Plans are calculated by the app on your computer. Run it with: python start.py --demo")}</Notice> : <ErrorNotice error={error} /> : null}
        {over ? <Notice tone="warn">{t("The targets add up to more than 100%.")}</Notice> : null}
        {plan && !over && !error ? (
          <>
            <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
              <Stat label={t("Off target")} value={fmt.percent(plan.distance_after)} note={t("now {before}", { before: fmt.percent(plan.distance_before) })} hint={t("Share of the portfolio that would have to move to match every target exactly.")} />
              <Stat label={t("Buy")} value={fmt.money(plan.buy_value, plan.currency)} />
              <Stat label={t("Sell")} value={fmt.money(plan.sell_value, plan.currency)} note={plan.sell_value ? t("realizes about {gain}", { gain: fmt.money(plan.estimated_realized_gain, plan.currency, { signed: true }) }) : undefined} />
              <Stat label={t("Cash after")} value={fmt.money(plan.cash_after, plan.currency)} note={fmt.percent(plan.cash_after_percent)} />
            </div>
            <Card title={trades.length ? t("{n} trades", { n: trades.length }) : t("Nothing to do")} flush>
              <DataTable
                rows={trades}
                rowKey={(row) => row.key}
                csv="rebalance.csv"
                sort="-value"
                empty={<Empty title={t("Every holding is within its target")} />}
                columns={[
                  { key: "symbol", label: t("Holding"), value: (row) => row.symbol, render: (row) => <span className="font-semibold">{row.symbol}</span> },
                  { key: "quantity", label: t("Trade"), align: "right", value: (row) => row.trade_quantity, render: (row) => <Delta value={row.trade_quantity}>{row.trade_quantity > 0 ? t("Buy {n}", { n: fmt.shares(row.trade_quantity) }) : t("Sell {n}", { n: fmt.shares(-row.trade_quantity) })}</Delta> },
                  { key: "price", label: t("Price"), align: "right", from: "sm", value: (row) => row.price, render: (row) => fmt.price(row.price, plan.currency) },
                  { key: "value", label: t("Value"), align: "right", value: (row) => row.trade_value, render: (row) => fmt.money(row.trade_value, plan.currency, { signed: true }) },
                  { key: "weights", label: t("Weight"), align: "right", from: "sm", value: (row) => row.after_percent, render: (row) => `${fmt.percent(row.current_percent)} → ${fmt.percent(row.after_percent)}` },
                  { key: "gain", label: t("Est. gain"), align: "right", from: "md", value: (row) => row.estimated_gain, render: (row) => fmt.money(row.estimated_gain, plan.currency, { signed: true }) },
                ]}
              />
            </Card>
            {account === "all" ? <p className="text-sm text-muted">{t("This covers all accounts together. Decide yourself in which account to trade.")}</p> : null}
            <p className="text-sm text-muted">{t(plan.methodology)}</p>
          </>
        ) : null}
      </div>
    </div>
  );
}
