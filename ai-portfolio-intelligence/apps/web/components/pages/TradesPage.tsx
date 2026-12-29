"use client";

import { useState } from "react";

import { withQuery } from "@/lib/api";
import { useApp } from "@/lib/app";
import { useFormat } from "@/lib/format";
import type { LedgerRow, Trades } from "@/lib/types";
import { useResource } from "@/lib/use-resource";

import { DataTable } from "../DataTable";
import { Link, securityHref } from "../Link";
import { Badge, Card, cx, Empty, Loaded, PageHeader, Segmented, Stat, toneClass } from "../ui";

const KINDS = {
  all: null,
  trades: ["buy", "sell"],
  income: ["dividend", "dividend_reversal", "interest", "interest_reversal", "withholding_tax", "withholding_tax_reversal"],
  cash: ["deposit", "withdrawal", "contribution", "distribution", "transfer", "transfer_in", "transfer_out"],
  fees: ["fee", "fee_reversal"],
} as const;
type Kind = keyof typeof KINDS;

export function TradesPage() {
  const { account, t } = useApp();
  const report = useResource<Trades>(withQuery("/portfolio/trades", { account_id: account }));
  return (
    <div className="space-y-4">
      <PageHeader title={t("Trades")} note={t("Closed trades and everything that moved cash")} />
      <Loaded from={report} height={560}>
        {(data) => (data.transaction_count ? <Report data={data} /> : <Card><Empty title={t("No transactions yet")}>{t("Add “Trades” and “Cash Transactions” to your Flex Query and import it.")}</Empty></Card>)}
      </Loaded>
    </div>
  );
}

function Report({ data }: { data: Trades }) {
  const { t, accounts } = useApp();
  const fmt = useFormat();
  const stats = data.statistics;
  const { currency } = data;
  const names = new Map(accounts.map((item) => [item.id, item.account_alias]));
  return (
    <div className="space-y-4">
      {stats.closed ? (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          <Stat label={t("Realized gain")} tone={stats.total_gain} value={fmt.money(stats.total_gain, currency, { signed: true })} note={t("{n} closed trades", { n: stats.closed })} />
          <Stat label={t("Win rate")} value={fmt.percent(stats.win_rate_percent)} note={t("{wins} won, {losses} lost", { wins: stats.wins, losses: stats.losses })} />
          <Stat label={t("Average win")} value={fmt.money(stats.average_win, currency)} />
          <Stat label={t("Average loss")} value={fmt.money(stats.average_loss, currency)} />
          <Stat label={t("Profit factor")} value={fmt.ratio(stats.profit_factor)} hint={t("Money won divided by money lost. Above 1 is profitable.")} />
          <Stat
            label={t("Days held")}
            value={`${fmt.number(stats.days_held_wins, { digits: 0 })} / ${fmt.number(stats.days_held_losses, { digits: 0 })}`}
            note={t("winners / losers")}
            hint={t("Many investors sell winners early and keep losers. A much larger second number is a sign of that.")}
          />
        </div>
      ) : null}
      <Card title={t("Closed trades")} note={t("Matched first in, first out, after commissions")} flush>
        <DataTable
          rows={data.closed_trades}
          rowKey={(row, index) => `${row.symbol}${row.closed}${index}`}
          limit={10}
          csv="closed-trades.csv"
          empty={<Empty title={t("Nothing sold yet")} />}
          columns={[
            {
              key: "symbol",
              label: t("Holding"),
              value: (row) => row.symbol,
              render: (row) => (
                <span className="flex items-center gap-2">
                  <Link href={securityHref(row.symbol)} className="font-semibold hover:underline">
                    {row.symbol}
                  </Link>
                  {row.side === "short" ? <Badge>{t("short")}</Badge> : null}
                </span>
              ),
            },
            { key: "opened", label: t("Opened"), from: "md", value: (row) => row.opened, render: (row) => fmt.day(row.opened) },
            { key: "closed", label: t("Closed"), value: (row) => row.closed, render: (row) => fmt.day(row.closed) },
            { key: "days", label: t("Days held"), align: "right", from: "sm", value: (row) => row.holding_days },
            { key: "quantity", label: t("Quantity"), align: "right", from: "lg", value: (row) => row.quantity, render: (row) => fmt.shares(row.quantity) },
            { key: "entry", label: t("Entry"), align: "right", from: "lg", value: (row) => row.entry_price, render: (row) => fmt.price(row.entry_price, row.currency) },
            { key: "exit", label: t("Exit"), align: "right", from: "lg", value: (row) => row.exit_price, render: (row) => fmt.price(row.exit_price, row.currency) },
            { key: "return", label: t("Return"), align: "right", value: (row) => row.return_percent, render: (row) => <span className={toneClass(row.gain)}>{fmt.percent(row.return_percent, { signed: true })}</span> },
            { key: "gain", label: t("Gain"), align: "right", value: (row) => row.gain_base, render: (row) => <span className={cx("font-medium", toneClass(row.gain))}>{fmt.money(row.gain_base, currency, { signed: true })}</span> },
          ]}
        />
      </Card>
      <Ledger rows={data.transactions} total={data.transaction_count} names={names} />
      <p className="max-w-3xl text-sm text-muted">{data.methodology}</p>
    </div>
  );
}

function Ledger({ rows, total, names }: { rows: LedgerRow[]; total: number; names: Map<string, string> }) {
  const { t } = useApp();
  const fmt = useFormat();
  const [kind, setKind] = useState<Kind>("all");
  const [filter, setFilter] = useState("");
  const text = filter.trim().toLowerCase();
  const actions: readonly string[] | null = KINDS[kind];
  const shown = rows.filter((row) => (!actions || actions.includes(row.action)) && (!text || `${row.symbol} ${row.description ?? ""} ${row.date}`.toLowerCase().includes(text)));
  const label = (action: string) => t(action.replaceAll("_", " ").replace(/^./, (letter) => letter.toUpperCase()));
  return (
    <Card title={t("All transactions")} note={total > rows.length ? t("The latest {n}", { n: rows.length }) : undefined} flush>
      <div className="flex flex-wrap items-center gap-2 px-4 py-3 sm:px-5">
        <Segmented
          label={t("Type")}
          value={kind}
          onChange={setKind}
          options={[
            { value: "all", label: t("All") },
            { value: "trades", label: t("Trades") },
            { value: "income", label: t("Income") },
            { value: "cash", label: t("Deposits") },
            { value: "fees", label: t("Fees") },
          ]}
        />
        <input type="search" className="field w-48" placeholder={t("Filter")} aria-label={t("Filter")} value={filter} onChange={(event) => setFilter(event.target.value)} />
      </div>
      <DataTable
        key={kind}
        rows={shown}
        rowKey={(row, index) => row.id ?? String(index)}
        limit={20}
        csv="transactions.csv"
        empty={<Empty title={t("No transaction matches")} />}
        columns={[
          { key: "date", label: t("Date"), value: (row) => row.date, render: (row) => fmt.day(row.date) },
          { key: "action", label: t("Type"), value: (row) => row.action, render: (row) => label(row.action) },
          { key: "symbol", label: t("Holding"), value: (row) => row.symbol, render: (row) => <span className="font-medium">{row.symbol || "\u2013"}</span> },
          { key: "quantity", label: t("Quantity"), align: "right", from: "sm", value: (row) => row.quantity, render: (row) => fmt.shares(row.quantity) },
          { key: "price", label: t("Price"), align: "right", from: "sm", value: (row) => row.price, render: (row) => fmt.price(row.price, row.currency) },
          { key: "amount", label: t("Cash"), align: "right", value: (row) => row.amount, render: (row) => fmt.money(row.amount, row.currency, { digits: 2, signed: true }) },
          ...(names.size > 1 ? [{ key: "account", label: t("Account"), from: "lg" as const, value: (row: LedgerRow) => names.get(row.account_id) ?? row.account_id }] : []),
        ]}
      />
    </Card>
  );
}
