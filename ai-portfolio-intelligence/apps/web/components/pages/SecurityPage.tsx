"use client";

import { Eye } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";

import { ApiError, request, withQuery } from "@/lib/api";
import { useApp } from "@/lib/app";
import { useFormat } from "@/lib/format";
import type { Security } from "@/lib/types";
import { invalidate, useResource } from "@/lib/use-resource";

import { Figure } from "../charts/Figure";
import { LineChart, type Marker } from "../charts/LineChart";
import { DataTable } from "../DataTable";
import { Link } from "../Link";
import { Badge, Button, Card, Delta, Empty, ErrorNotice, Loaded, PageHeader, Segmented, Stat, toneClass } from "../ui";

const SPANS = { "3m": 92, "1y": 366, "3y": 1100 } as const;

export function SecurityPage() {
  return (
    <Suspense>
      <Content />
    </Suspense>
  );
}

function Content() {
  const { account, t } = useApp();
  const query = useSearchParams();
  const symbol = (query.get("symbol") ?? "").toUpperCase();
  const report = useResource<Security>(symbol ? withQuery("/portfolio/security", { symbol, account_id: account, con_id: query.get("con_id") }) : null);
  if (!symbol) return <Empty title={t("Choose a holding")}><Link href="/holdings/" className="font-medium text-link underline">{t("Holdings")}</Link></Empty>;
  return <Loaded from={report} height={560}>{(data) => <Report key={data.symbol} data={data} />}</Loaded>;
}

function Report({ data }: { data: Security }) {
  const { t } = useApp();
  const fmt = useFormat();
  // Start with a range that shows the trades.
  const [span, setSpan] = useState<keyof typeof SPANS>(() => {
    const yearAgo = new Date(Date.now() - SPANS["1y"] * 86_400_000).toISOString().slice(0, 10);
    return data.trades.length && !data.trades.some((trade) => trade.date >= yearAgo) ? "3y" : "1y";
  });
  const position = data.position;
  const latest = data.prices.at(-1);
  const previous = data.prices.at(-2);
  const day = latest && previous ? (latest.close / previous.close - 1) * 100 : null;
  const visible = useMemo(() => {
    const last = data.prices.at(-1);
    if (!last) return [];
    const start = new Date(Date.parse(last.date) - SPANS[span] * 86_400_000).toISOString().slice(0, 10);
    return data.prices.filter((row) => row.date >= start);
  }, [data.prices, span]);
  const markers = useMemo<Marker[]>(
    () =>
      data.trades.flatMap((trade) => {
        const index = visible.findIndex((row) => row.date >= trade.date);
        if (index < 0 || trade.date < visible[0].date) return [];
        const verb = trade.action === "buy" ? t("Bought") : t("Sold");
        return [{ index, kind: trade.action, value: visible[index].close, label: `${verb} ${fmt.shares(Math.abs(trade.quantity))} @ ${fmt.price(trade.price)}` }];
      }),
    [data.trades, visible, fmt, t],
  );
  const currency = data.price_currency ?? undefined;
  const cost = position ? position.market_value - position.unrealized_pnl : 0;
  const received = data.dividends.reduce((sum, row) => sum + row.amount, 0);
  return (
    <div className="space-y-4">
      <PageHeader title={data.symbol} note={[data.name, data.industry ?? data.sector].filter(Boolean).join(" · ")}>
        {latest ? (
          <span className="flex items-baseline gap-2">
            <span className="text-2xl font-semibold">{fmt.price(latest.close, currency)}</span>
            <Delta value={day}>{fmt.percent(day, { digits: 2, signed: true })}</Delta>
          </span>
        ) : null}
        <WatchButton symbol={data.symbol} />
      </PageHeader>

      {position ? (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          <Stat label={t("Value")} value={fmt.money(position.market_value, position.currency)} note={t("{n} shares", { n: fmt.shares(position.quantity) })} />
          <Stat label={t("Weight")} value={fmt.percent(position.portfolio_weight)} />
          <Stat label={t("Gain")} tone={position.unrealized_pnl} value={fmt.money(position.unrealized_pnl, position.currency, { signed: true })} note={cost > 0 ? fmt.percent((position.unrealized_pnl / cost) * 100, { signed: true }) : undefined} />
          <Stat label={t("Average cost")} value={fmt.price(position.avg_cost, position.currency)} />
          <Stat label={t("Dividends")} value={fmt.money(received, data.dividends[0]?.currency ?? position.currency)} note={t("{n} payments", { n: data.dividends.length })} />
          <Stat label={t("Below its high")} hint={t("Distance from the highest close of the last 52 weeks.")} value={fmt.percent(data.technicals?.drawdown_from_52w_high == null ? null : Math.abs(data.technicals.drawdown_from_52w_high))} note={data.technicals ? t(data.technicals.trend_classification) : undefined} />
        </div>
      ) : null}

      {visible.length > 1 ? (
        <Figure
          title={t("Price")}
          note={markers.length ? t("Triangles mark your purchases and sales") : undefined}
          action={<Segmented label={t("Period")} value={span} onChange={setSpan} options={[{ value: "3m", label: "3M" }, { value: "1y", label: "1Y" }, { value: "3y", label: "3Y" }]} />}
          table={{ head: [t("Date"), t("Price")], rows: visible.map((row) => [fmt.day(row.date), fmt.price(row.close)]).reverse() }}
          legend={markers.length ? [{ label: t("Price"), color: "rgb(var(--accent))" }, { label: `▲ ${t("Bought")}`, color: "rgb(var(--third))", shape: "box" }, { label: `▼ ${t("Sold")}`, color: "rgb(var(--second))", shape: "box" }] : undefined}
        >
          <LineChart dates={visible.map((row) => row.date)} zero={false} height={300} series={[{ label: t("Price"), color: "rgb(var(--accent))", values: visible.map((row) => row.close) }]} markers={markers} format={(value) => fmt.price(value, currency)} tick={(value) => fmt.number(value)} label={t("Price over time")} />
        </Figure>
      ) : (
        <Card title={t("Price")}><p className="text-sm text-muted">{t("Price history is not available right now.")}</p></Card>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <Fundamentals data={data} />
        <Notes data={data} />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        {data.trades.length ? (
          <Card title={t("Your trades")} flush>
            <DataTable
              rows={[...data.trades].reverse()}
              limit={8}
              csv={`${data.symbol}-trades.csv`}
              rowKey={(row, index) => `${row.date}${index}`}
              columns={[
                { key: "date", label: t("Date"), value: (row) => row.date, render: (row) => fmt.day(row.date) },
                { key: "action", label: t("Type"), value: (row) => row.action, render: (row) => (row.action === "buy" ? t("Buy") : t("Sell")) },
                { key: "quantity", label: t("Quantity"), align: "right", value: (row) => row.quantity, render: (row) => fmt.shares(Math.abs(row.quantity)) },
                { key: "price", label: t("Price"), align: "right", value: (row) => row.price, render: (row) => fmt.price(row.price, row.currency) },
              ]}
            />
          </Card>
        ) : null}
        {data.closed_trades.length ? (
          <Card title={t("Closed trades")} flush>
            <DataTable
              rows={data.closed_trades}
              limit={8}
              rowKey={(row, index) => `${row.closed}${index}`}
              columns={[
                { key: "closed", label: t("Closed"), value: (row) => row.closed, render: (row) => fmt.day(row.closed) },
                { key: "days", label: t("Days held"), align: "right", value: (row) => row.holding_days },
                { key: "return", label: t("Return"), align: "right", value: (row) => row.return_percent, render: (row) => <span className={toneClass(row.gain)}>{fmt.percent(row.return_percent, { signed: true })}</span> },
                { key: "gain", label: t("Gain"), align: "right", value: (row) => row.gain, render: (row) => <span className={toneClass(row.gain)}>{fmt.money(row.gain, row.currency, { signed: true })}</span> },
              ]}
            />
          </Card>
        ) : null}
        {data.news.length ? (
          <Card title={t("News")}>
            <ul className="space-y-2.5 text-sm">
              {data.news.map((item, index) => (
                <li key={index}>
                  {/^https:\/\//.test(item.link) ? (
                    <a href={item.link} target="_blank" rel="noreferrer" className="font-medium hover:underline">
                      {item.title}
                    </a>
                  ) : (
                    <span className="font-medium">{item.title}</span>
                  )}
                  <span className="block text-xs text-muted">
                    {item.source === "mock_news" ? t("Demo data") : item.source}
                    {item.providerPublishTime ? ` · ${fmt.day(new Date(item.providerPublishTime * 1000).toISOString())}` : ""}
                  </span>
                </li>
              ))}
            </ul>
          </Card>
        ) : null}
      </div>
    </div>
  );
}

function Fundamentals({ data }: { data: Security }) {
  const { t } = useApp();
  const fmt = useFormat();
  const facts = data.fundamentals;
  const share = (name: string) => (typeof facts?.[name] === "number" ? fmt.percent((facts[name] as number) * 100) : null);
  const ratio = (name: string) => (typeof facts?.[name] === "number" ? fmt.number(facts[name] as number, { digits: 1 }) : null);
  const amount = (name: string) =>
    typeof facts?.[name] === "number" ? new Intl.NumberFormat(undefined, { style: "currency", currency: String(facts.currency ?? "USD"), notation: "compact", maximumFractionDigits: 1 }).format(facts[name] as number) : null;
  const rows = [
    [t("Forward price / earnings"), ratio("pe_forward")],
    [t("Enterprise value / sales"), ratio("ev_sales")],
    [t("Revenue growth"), share("revenue_growth_yoy")],
    [t("Gross margin"), share("gross_margin")],
    [t("Operating margin"), share("operating_margin")],
    [t("Free cash flow yield"), share("fcf_yield")],
    [t("Free cash flow"), amount("free_cash_flow")],
    [t("Cash"), amount("cash")],
    [t("Total debt"), amount("total_debt")],
  ].filter((row): row is [string, string] => row[1] !== null);
  return (
    <Card title={t("Fundamentals")} note={typeof facts?.report_date === "string" ? t("reported {date}", { date: fmt.day(facts.report_date) }) : undefined}>
      {rows.length ? (
        <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm">
          {rows.map(([label, value]) => (
            <div key={label} className="flex justify-between gap-3 border-b border-line pb-1.5">
              <dt className="text-muted">{label}</dt>
              <dd className="num font-medium">{value}</dd>
            </div>
          ))}
        </dl>
      ) : (
        <p className="text-sm text-muted">{t("No fundamentals for this security.")}</p>
      )}
    </Card>
  );
}

function Notes({ data }: { data: Security }) {
  const { t, mode } = useApp();
  const fmt = useFormat();
  const [text, setText] = useState(data.note);
  const [saved, setSaved] = useState(data.note);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  async function save() {
    setBusy(true);
    setError(null);
    try {
      await request(`/ai/thesis/${encodeURIComponent(data.symbol)}`, { method: "PUT", json: { thesis: text } });
      setSaved(text);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason : new ApiError(0, String(reason)));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Card title={t("Why I own it")} note={data.note_updated_at ? t("saved {date}", { date: fmt.day(data.note_updated_at) }) : t("Write it down now, judge it later.")}>
      <textarea className="field min-h-28 resize-y" aria-label={t("Why I own it")} maxLength={10_000} value={text} disabled={mode === "static"} onChange={(event) => setText(event.target.value)} placeholder={t("What has to stay true for me to keep it? What would make me sell?")} />
      <div className="mt-2 flex items-center justify-between gap-3">
        <span>{error ? <ErrorNotice error={error} /> : null}</span>
        <Button busy={busy} disabled={text === saved} onClick={() => void save()}>
          {t("Save")}
        </Button>
      </div>
    </Card>
  );
}

function WatchButton({ symbol }: { symbol: string }) {
  const { t, mode } = useApp();
  const list = useResource<{ symbol: string }[]>("/watchlist");
  const watched = list.data?.some((row) => row.symbol === symbol);
  if (mode === "static" || !list.data) return null;
  if (watched) return <Badge><Eye size={12} aria-hidden /> {t("On watchlist")}</Badge>;
  return (
    <Button
      onClick={async () => {
        await request("/watchlist", { method: "POST", json: { symbol } }).catch(() => undefined);
        invalidate();
      }}
    >
      <Eye size={15} aria-hidden /> {t("Watch")}
    </Button>
  );
}
