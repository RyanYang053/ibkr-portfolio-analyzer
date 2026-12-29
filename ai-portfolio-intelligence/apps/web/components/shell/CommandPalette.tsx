"use client";

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";

import { withQuery } from "@/lib/api";
import { useApp } from "@/lib/app";
import { useFormat } from "@/lib/format";
import { BASE_PATH, inDesktopShell } from "@/lib/runtime";
import type { Position } from "@/lib/types";
import { useResource } from "@/lib/use-resource";

import { securityHref } from "../Link";
import { cx } from "../ui";
import { ALL_PAGES } from "./navigation";

type Entry = { key: string; label: string; note: string; href: string };

export function CommandPalette({ onClose }: { onClose: () => void }) {
  const { t, account, accounts } = useApp();
  const fmt = useFormat();
  const router = useRouter();
  const dialog = useRef<HTMLDialogElement>(null);
  const [query, setQuery] = useState("");
  const [index, setIndex] = useState(0);
  const positions = useResource<Position[]>(accounts.length ? withQuery("/portfolio/positions", { account_id: account }) : null);

  useEffect(() => dialog.current?.showModal(), []);

  const entries = useMemo<Entry[]>(() => {
    const text = query.trim().toLowerCase();
    const pages = ALL_PAGES.filter((page) => `${page.label} ${t(page.label)} ${page.words ?? ""}`.toLowerCase().includes(text)).map((page) => ({
      key: page.href,
      label: t(page.label),
      note: t("Page"),
      href: page.href,
    }));
    const holdings = (positions.data ?? [])
      .filter((row) => `${row.symbol} ${row.company_name}`.toLowerCase().includes(text))
      .map((row) => ({ key: `${row.symbol}${row.con_id}`, label: `${row.symbol} · ${row.company_name}`, note: fmt.percent(row.portfolio_weight), href: securityHref(row.symbol, row.con_id) }));
    const ticker = query.trim().toUpperCase();
    const other = /^[A-Z][A-Z.\-]{0,9}$/.test(ticker) && !positions.data?.some((row) => row.symbol === ticker) ? [{ key: "other", label: t("Look up {symbol}", { symbol: ticker }), note: t("Ticker"), href: securityHref(ticker) }] : [];
    return [...(text ? holdings.slice(0, 8) : []), ...pages, ...(text ? other : holdings.slice(0, 5))];
  }, [query, positions.data, t, fmt]);
  const active = Math.min(index, entries.length - 1);

  function go(entry: Entry | undefined) {
    if (!entry) return;
    onClose();
    if (inDesktopShell()) window.location.assign(`${BASE_PATH}${entry.href}`);
    else router.push(entry.href);
  }

  return (
    <dialog ref={dialog} onClose={onClose} onClick={(event) => event.target === dialog.current && onClose()} aria-label={t("Search")} className="mt-[12vh] w-[min(34rem,calc(100vw-2rem))] rounded-xl border border-line bg-card p-0 text-ink shadow-pop backdrop:bg-black/40">
      <input
        autoFocus
        role="combobox"
        aria-expanded
        aria-controls="command-list"
        aria-activedescendant={entries[active] ? `command-${active}` : undefined}
        value={query}
        onChange={(event) => {
          setQuery(event.target.value);
          setIndex(0);
        }}
        onKeyDown={(event) => {
          if (event.nativeEvent.isComposing) return;
          if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault();
            setIndex((active + (event.key === "ArrowDown" ? 1 : entries.length - 1)) % Math.max(1, entries.length));
          } else if (event.key === "Enter") go(entries[active]);
        }}
        placeholder={t("Search pages and holdings")}
        className="w-full border-b border-line bg-transparent px-4 py-3 focus:outline-none"
      />
      <ul id="command-list" role="listbox" aria-label={t("Results")} className="max-h-80 overflow-y-auto p-1.5">
        {entries.map((entry, position) => (
          <li
            key={entry.key}
            id={`command-${position}`}
            role="option"
            aria-selected={position === active}
            onPointerMove={() => setIndex(position)}
            onClick={() => go(entry)}
            className={cx("flex cursor-pointer items-center justify-between gap-3 rounded-lg px-3 py-2 text-sm", position === active && "bg-sunken")}
          >
            <span className="truncate">{entry.label}</span>
            <span className="shrink-0 text-muted">{entry.note}</span>
          </li>
        ))}
        {entries.length ? null : <li className="px-3 py-6 text-center text-sm text-muted">{t("Nothing found")}</li>}
      </ul>
    </dialog>
  );
}
