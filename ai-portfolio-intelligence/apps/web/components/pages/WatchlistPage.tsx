"use client";

import { Trash2 } from "lucide-react";
import { useState } from "react";

import { ApiError, request, withQuery } from "@/lib/api";
import { useApp } from "@/lib/app";
import { useFormat } from "@/lib/format";
import type { Trends, WatchItem } from "@/lib/types";
import { invalidate, useResource } from "@/lib/use-resource";

import { Sparkline } from "../charts/LineChart";
import { DataTable } from "../DataTable";
import { Link, securityHref } from "../Link";
import { Badge, Button, Card, Empty, ErrorNotice, Field, Loaded, PageHeader, toneClass } from "../ui";

const fail = (reason: unknown) => (reason instanceof ApiError ? reason : new ApiError(0, String(reason)));

export function WatchlistPage() {
  const { t, mode } = useApp();
  const fmt = useFormat();
  const list = useResource<WatchItem[]>("/watchlist");
  const symbols = (list.data ?? []).map((row) => row.symbol);
  const quotes = useResource<Trends>(symbols.length ? withQuery("/portfolio/quotes", { symbols: symbols.join(",") }) : null);
  const [error, setError] = useState<ApiError | null>(null);
  const moves = new Map((quotes.data?.trends ?? []).map((row) => [row.symbol, row]));
  const editable = mode !== "static";

  async function remove(id: number) {
    try {
      await request(`/watchlist/${id}`, { method: "DELETE" });
      invalidate();
    } catch (reason) {
      setError(fail(reason));
    }
  }
  return (
    <div className="space-y-4">
      <PageHeader title={t("Watchlist")} note={t("Prices you are waiting for")} />
      {editable ? <AddForm onError={setError} /> : null}
      {error ? <ErrorNotice error={error} /> : null}
      <Loaded from={list} height={320}>
        {(items) => (
          <Card flush className="pt-1">
            <DataTable
              rows={items}
              rowKey={(row) => String(row.id)}
              empty={<Empty title={t("Nothing on the watchlist")}>{t("Add a ticker with the price at which you would buy or sell.")}</Empty>}
              columns={[
                {
                  key: "symbol",
                  label: t("Ticker"),
                  value: (row) => row.symbol,
                  render: (row) => (
                    <span className="block max-w-[16rem]">
                      <Link href={securityHref(row.symbol)} className="font-semibold hover:underline">
                        {row.symbol}
                      </Link>
                      {row.reason ? <span className="block truncate text-xs text-muted" title={row.reason}>{row.reason}</span> : null}
                    </span>
                  ),
                },
                { key: "trend", label: t("6 months"), fixed: true, from: "md", value: () => null, render: (row) => <Sparkline values={moves.get(row.symbol)?.closes ?? []} label={t("Price in the last six months")} /> },
                { key: "price", label: t("Price"), align: "right", value: (row) => moves.get(row.symbol)?.price, render: (row) => fmt.price(moves.get(row.symbol)?.price) },
                { key: "day", label: t("Day"), align: "right", from: "sm", value: (row) => moves.get(row.symbol)?.change_1d, render: (row) => <span className={toneClass(moves.get(row.symbol)?.change_1d)}>{fmt.percent(moves.get(row.symbol)?.change_1d, { digits: 2, signed: true })}</span> },
                { key: "buy", label: t("Buy below"), align: "right", value: (row) => row.target_add_price, render: (row) => <Target price={moves.get(row.symbol)?.price} target={row.target_add_price} below /> },
                { key: "sell", label: t("Sell above"), align: "right", value: (row) => row.target_trim_review_price, render: (row) => <Target price={moves.get(row.symbol)?.price} target={row.target_trim_review_price} /> },
                ...(editable
                  ? [{ key: "remove", label: "", fixed: true, align: "right" as const, value: () => null, render: (row: WatchItem) => <button type="button" className="rounded p-1.5 text-muted hover:bg-down/10 hover:text-down" aria-label={t("Remove {symbol}", { symbol: row.symbol })} onClick={() => void remove(row.id)}><Trash2 size={15} aria-hidden /></button> }]
                  : []),
              ]}
            />
          </Card>
        )}
      </Loaded>
    </div>
  );
}

function Target({ price, target, below }: { price?: number; target: number | null; below?: boolean }) {
  const { t } = useApp();
  const fmt = useFormat();
  if (target === null) return <>{"\u2013"}</>;
  const reached = price !== undefined && (below ? price <= target : price >= target);
  return (
    <span className="inline-flex flex-col items-end">
      {fmt.price(target)}
      {reached ? <Badge tone="accent">{t("reached")}</Badge> : price ? <span className="text-xs text-muted">{fmt.percent((target / price - 1) * 100, { signed: true })}</span> : null}
    </span>
  );
}

function AddForm({ onError }: { onError: (error: ApiError | null) => void }) {
  const { t } = useApp();
  const [busy, setBusy] = useState(false);
  return (
    <Card>
      <form
        className="grid items-end gap-3 sm:grid-cols-[7rem_8rem_8rem_1fr_auto]"
        onSubmit={async (event) => {
          event.preventDefault();
          const form = event.currentTarget;
          const values = new FormData(form);
          const price = (name: string) => Number(values.get(name)) || null;
          setBusy(true);
          onError(null);
          try {
            await request("/watchlist", { method: "POST", json: { symbol: values.get("symbol"), reason: values.get("reason"), target_add_price: price("buy"), target_trim_review_price: price("sell") } });
            form.reset();
            invalidate();
          } catch (reason) {
            onError(fail(reason));
          }
          setBusy(false);
        }}
      >
        <Field label={t("Ticker")}>
          <input name="symbol" required maxLength={30} className="field uppercase" autoComplete="off" />
        </Field>
        <Field label={t("Buy below")}>
          <input name="buy" type="number" min={0} step="any" className="field num" />
        </Field>
        <Field label={t("Sell above")}>
          <input name="sell" type="number" min={0} step="any" className="field num" />
        </Field>
        <Field label={t("Why")}>
          <input name="reason" maxLength={2000} className="field" />
        </Field>
        <Button type="submit" variant="primary" busy={busy}>
          {t("Add")}
        </Button>
      </form>
    </Card>
  );
}
