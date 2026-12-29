"use client";

import { request, withQuery } from "@/lib/api";
import { useApp } from "@/lib/app";
import { useFormat } from "@/lib/format";
import type { Profile, TaxAccount } from "@/lib/types";
import { invalidate, useResource } from "@/lib/use-resource";

import { DataTable } from "../DataTable";
import { Badge, Card, Empty, Loaded, Notice, PageHeader, Stat, toneClass } from "../ui";

export function TaxesPage() {
  const { account, t } = useApp();
  const report = useResource<{ accounts: TaxAccount[] }>(withQuery("/portfolio/tax-report", { account_id: account }));
  return (
    <div className="space-y-4">
      <PageHeader title={t("Taxes")} note={t("Realized gains, lots and losses you could use. An estimate, not a tax form.")} />
      <Loaded from={report} height={560}>
        {(data) => (
          <div className="space-y-10">
            {data.accounts.map((item) => (
              <Account key={item.account_id} report={item} titled={data.accounts.length > 1} />
            ))}
          </div>
        )}
      </Loaded>
    </div>
  );
}

const RULES = { US: "US rules: first in, first out; long-term after one year", CA: "Canadian rules: average cost (ACB) in CAD", OTHER: "First in, first out, without holding periods" } as const;

function Residency({ report }: { report: TaxAccount }) {
  const { t, mode } = useApp();
  const path = withQuery("/portfolio/profile", { account_id: report.account_id });
  const profile = useResource<Profile>(mode === "static" ? null : path);
  if (!profile.data) return null;
  return (
    <label className="flex items-center gap-2 text-sm text-muted">
      {t("Tax residency")}
      <select
        className="rounded-lg border border-line bg-card px-2 py-1.5 text-ink"
        value={["US", "Canada"].includes(profile.data.tax_residency) ? profile.data.tax_residency : "Other"}
        onChange={async (event) => {
          await request(path, { method: "POST", json: { ...profile.data, tax_residency: event.target.value } }).catch(() => undefined);
          invalidate();
        }}
      >
        <option value="US">{t("United States")}</option>
        <option value="Canada">{t("Canada")}</option>
        <option value="Other">{t("Other")}</option>
      </select>
    </label>
  );
}

function Account({ report, titled }: { report: TaxAccount; titled: boolean }) {
  const { t } = useApp();
  const fmt = useFormat();
  const { currency } = report;
  const us = report.jurisdiction === "US";
  const signed = (value: number | null) => <span className={toneClass(value)}>{fmt.money(value, currency, { signed: true })}</span>;
  const current = report.years.find((row) => row.year === Number(report.as_of.slice(0, 4)));
  const usable = report.harvest.filter((row) => !row.recently_bought).reduce((sum, row) => sum + row.loss, 0);
  return (
    <section className="space-y-4" aria-label={report.account_name}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          {titled ? <h2 className="text-lg font-semibold">{report.account_name}</h2> : null}
          <p className="text-sm text-muted">{t(RULES[report.jurisdiction])}</p>
        </div>
        <Residency report={report} />
      </div>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label={t("Realized this year")} tone={current?.total ?? 0} value={fmt.money(current ? current.total : 0, currency, { signed: true })} note={us && current ? t("short {short}, long {long}", { short: fmt.money(current.short_term, currency), long: fmt.money(current.long_term, currency) }) : undefined} />
        <Stat label={t("Unrealized gains")} value={fmt.money(report.unrealized_gain, currency)} />
        <Stat label={t("Unrealized losses")} value={fmt.money(report.unrealized_loss, currency)} />
        <Stat label={t("Losses you could use now")} value={fmt.money(usable, currency)} hint={t("Losses on holdings nobody in your accounts bought in the last 30 days.")} />
      </div>
      {report.unmatched_sell_quantity > 0 ? <Notice tone="warn">{t("Some sales have no matching purchase in the imported history, so their gain is incomplete. Import older Flex reports.")}</Notice> : null}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title={t("Losses to harvest")} note={t("Selling at a loss can offset gains. Buying back within 30 days cancels it.")} flush>
          <DataTable
            rows={report.harvest}
            rowKey={(row) => row.symbol}
            limit={8}
            empty={<Empty title={t("No holding is below its cost")} />}
            columns={[
              { key: "symbol", label: t("Holding"), value: (row) => row.symbol, render: (row) => <span className="font-semibold">{row.symbol}</span> },
              { key: "loss", label: t("Loss"), align: "right", value: (row) => row.loss, render: (row) => signed(row.loss) },
              {
                key: "status",
                label: t("30-day rule"),
                value: (row) => (row.recently_bought ? `blocked until ${row.clear_from}` : "clear"),
                render: (row) =>
                  row.recently_bought ? <Badge tone="warn">{t("bought {date}, wait until {clear}", { date: fmt.day(row.last_purchase, "short"), clear: fmt.day(row.clear_from, "short") })}</Badge> : <Badge tone="accent">{t("clear; no rebuy before {date}", { date: fmt.day(row.do_not_rebuy_before, "short") })}</Badge>,
              },
            ]}
          />
        </Card>
        <Card title={t("Realized by year")} flush>
          <DataTable
            rows={report.years}
            rowKey={(row) => String(row.year)}
            empty={<Empty title={t("Nothing sold yet")} />}
            columns={[
              { key: "year", label: t("Year"), value: (row) => row.year },
              ...(us
                ? [
                    { key: "short", label: t("Short-term"), align: "right" as const, value: (row: TaxAccount["years"][number]) => row.short_term, render: (row: TaxAccount["years"][number]) => signed(row.short_term) },
                    { key: "long", label: t("Long-term"), align: "right" as const, value: (row: TaxAccount["years"][number]) => row.long_term, render: (row: TaxAccount["years"][number]) => signed(row.long_term) },
                  ]
                : []),
              { key: "total", label: t("Total"), align: "right", value: (row) => row.total, render: (row) => <b>{signed(row.total)}</b> },
              { key: "proceeds", label: t("Proceeds"), align: "right", from: "sm", value: (row) => row.proceeds, render: (row) => fmt.money(row.proceeds, currency) },
            ]}
          />
        </Card>
      </div>
      <Card title={report.jurisdiction === "CA" ? t("Average cost by holding") : t("Open lots")} flush>
        <DataTable
          rows={report.lots}
          rowKey={(row, index) => `${row.symbol}${row.acquired}${index}`}
          csv={`tax-lots-${report.account_id}.csv`}
          limit={10}
          empty={<Empty title={t("No open lots")} />}
          columns={[
            { key: "symbol", label: t("Holding"), value: (row) => row.symbol, render: (row) => <span className="font-semibold">{row.symbol}</span> },
            ...(report.jurisdiction === "CA" ? [] : [{ key: "acquired", label: t("Bought"), value: (row: TaxAccount["lots"][number]) => row.acquired, render: (row: TaxAccount["lots"][number]) => fmt.day(row.acquired) }]),
            { key: "quantity", label: t("Quantity"), align: "right", from: "sm", value: (row) => row.quantity, render: (row) => fmt.shares(row.quantity) },
            { key: "cost", label: t("Cost per share"), align: "right", from: "md", value: (row) => row.cost_per_share, render: (row) => fmt.price(row.cost_per_share, currency) },
            { key: "gain", label: t("Gain"), align: "right", value: (row) => row.gain, render: (row) => signed(row.gain) },
            { key: "percent", label: "%", align: "right", from: "sm", value: (row) => row.gain_percent, render: (row) => <span className={toneClass(row.gain)}>{fmt.percent(row.gain_percent, { signed: true })}</span> },
            ...(us
              ? [
                  {
                    key: "term",
                    label: t("Term"),
                    value: (row: TaxAccount["lots"][number]) => (row.term === "long" ? "long" : `short, ${row.days_to_long_term} days left`),
                    render: (row: TaxAccount["lots"][number]) => (row.term === "long" ? t("long") : <Badge tone={(row.days_to_long_term ?? 999) <= 60 && row.gain > 0 ? "warn" : "plain"}>{t("long in {n} days", { n: row.days_to_long_term ?? 0 })}</Badge>),
                  },
                ]
              : []),
          ]}
        />
      </Card>
      <details className="text-sm text-muted">
        <summary className="cursor-pointer font-medium">{t("How this is calculated")}</summary>
        <p className="mt-2 max-w-3xl">{report.methodology}</p>
      </details>
    </section>
  );
}
