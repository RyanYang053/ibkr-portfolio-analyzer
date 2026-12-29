"use client";

import { withQuery } from "@/lib/api";
import { useApp } from "@/lib/app";
import { useFormat } from "@/lib/format";
import type { Income } from "@/lib/types";
import { useResource } from "@/lib/use-resource";

import { ColumnChart } from "../charts/Bars";
import { Figure } from "../charts/Figure";
import { DataTable } from "../DataTable";
import { Link, securityHref } from "../Link";
import { Badge, Card, Empty, Loaded, PageHeader, Stat } from "../ui";

export function IncomePage() {
  const { account, t } = useApp();
  const report = useResource<Income>(withQuery("/portfolio/income", { account_id: account }));
  return (
    <div className="space-y-4">
      <PageHeader title={t("Income")} note={t("Dividends and interest, from your cash ledger")} />
      <Loaded from={report} height={560}>
        {(data) => (data.monthly.length || data.holdings.length ? <Report data={data} /> : <Card><Empty title={t("No dividends or interest yet")}>{t("Add “Cash Transactions” to your Flex Query and import the period in which you were paid.")}</Empty></Card>)}
      </Loaded>
    </div>
  );
}

function Report({ data }: { data: Income }) {
  const { t } = useApp();
  const fmt = useFormat();
  const { summary, currency } = data;
  const months = data.monthly.slice(-36);
  const years = new Map<string, { dividends: number; interest: number; tax: number }>();
  for (const row of data.monthly) {
    const year = years.get(row.month.slice(0, 4)) ?? { dividends: 0, interest: 0, tax: 0 };
    years.set(row.month.slice(0, 4), { dividends: year.dividends + row.dividends, interest: year.interest + row.interest, tax: year.tax + row.withholding_tax });
  }
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label={t("Dividends, 12 months")} value={fmt.money(summary.dividends_12m, currency)} note={t("{amount} a month", { amount: fmt.money(summary.dividends_12m / 12, currency) })} />
        <Stat label={t("Expected, next 12 months")} value={fmt.money(summary.expected_dividends_12m, currency)} note={t("at last year's rates")} hint={t("Dividends per share of the last 12 months times the shares you hold now.")} />
        <Stat label={t("Yield")} value={fmt.percent(summary.portfolio_yield_percent, { digits: 2 })} note={t("on invested money")} />
        <Stat label={t("Interest and withheld tax")} value={fmt.money(summary.interest_12m, currency, { signed: true })} note={t("{amount} tax withheld", { amount: fmt.money(summary.withholding_12m, currency) })} />
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <Figure title={t("Dividends by month")} className="lg:col-span-2" table={{ head: [t("Month"), t("Dividends"), t("Interest"), t("Withheld tax")], rows: data.monthly.map((row) => [fmt.day(row.month, "month"), fmt.money(row.dividends, currency, { digits: 2 }), fmt.money(row.interest, currency, { digits: 2 }), fmt.money(row.withholding_tax, currency, { digits: 2 })]).reverse() }}>
          <ColumnChart
            name={t("Dividends")}
            label={t("Dividends by month")}
            data={months.map((row) => ({ label: fmt.day(row.month, "month"), value: row.dividends }))}
            format={(value) => fmt.money(value, currency, { digits: 2 })}
            tick={(value) => fmt.money(value, currency, { compact: true })}
          />
        </Figure>
        <Card title={t("By year")} flush>
          <DataTable
            rows={[...years].reverse()}
            rowKey={([year]) => year}
            columns={[
              { key: "year", label: t("Year"), value: ([year]) => year },
              { key: "dividends", label: t("Dividends"), align: "right", value: ([, row]) => row.dividends, render: ([, row]) => fmt.money(row.dividends, currency) },
              { key: "interest", label: t("Interest"), align: "right", value: ([, row]) => row.interest, render: ([, row]) => fmt.money(row.interest, currency) },
              { key: "tax", label: t("Tax"), align: "right", value: ([, row]) => row.tax, render: ([, row]) => fmt.money(row.tax, currency) },
            ]}
          />
        </Card>
      </div>
      <Card title={t("By holding")} flush>
        <DataTable
          rows={data.holdings}
          rowKey={(row, index) => `${row.symbol}${index}`}
          sort="-expected"
          csv="income.csv"
          limit={12}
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
                  {row.basis === "no_longer_held" ? <Badge>{t("sold")}</Badge> : null}
                </span>
              ),
            },
            { key: "expected", label: t("Expected, 12 months"), align: "right", value: (row) => row.expected_12m, render: (row) => fmt.money(row.expected_12m, currency) },
            { key: "received", label: t("Received, 12 months"), align: "right", from: "sm", value: (row) => row.received_12m, render: (row) => fmt.money(row.received_12m, currency) },
            { key: "total", label: t("Received in total"), align: "right", from: "md", value: (row) => row.received_total, render: (row) => fmt.money(row.received_total, currency) },
            { key: "yield", label: t("Yield"), align: "right", value: (row) => row.yield_percent, render: (row) => fmt.percent(row.yield_percent, { digits: 2 }) },
            { key: "cost", label: t("Yield on cost"), align: "right", from: "sm", value: (row) => row.yield_on_cost_percent, render: (row) => fmt.percent(row.yield_on_cost_percent, { digits: 2 }) },
          ]}
        />
      </Card>
      <Card title={t("Latest payments")} flush>
        <DataTable
          rows={data.recent}
          limit={8}
          rowKey={(row, index) => `${row.date}${row.symbol}${index}`}
          columns={[
            { key: "date", label: t("Date"), value: (row) => row.date, render: (row) => fmt.day(row.date) },
            { key: "symbol", label: t("Holding"), value: (row) => row.symbol, render: (row) => <span className="font-medium">{row.symbol}</span> },
            { key: "amount", label: t("Amount"), align: "right", value: (row) => row.amount, render: (row) => fmt.money(row.amount, row.currency, { digits: 2 }) },
          ]}
        />
      </Card>
      <p className="max-w-3xl text-sm text-muted">{data.methodology}</p>
    </div>
  );
}
