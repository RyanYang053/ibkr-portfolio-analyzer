"use client";

import { Eye, EyeOff, Menu, Moon, Search, Sun, X } from "lucide-react";
import { usePathname } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

import { AppProvider, useApp } from "@/lib/app";
import { request } from "@/lib/api";
import { getRuntime } from "@/lib/runtime";

import { Connect } from "../Connect";
import { Link } from "../Link";
import { Badge, cx } from "../ui";
import { CommandPalette } from "./CommandPalette";
import { NAVIGATION, SETTINGS, type NavItem } from "./navigation";

/**
 * The exported HTML holds only this frame. Pages render once the browser knows where the
 * API is and what the user prefers, so the first client render always matches the HTML.
 */
export function Shell({ children }: { children: ReactNode }) {
  const [state, setState] = useState<"starting" | "ready" | "missing">("starting");
  useEffect(() => {
    const started = Date.now();
    const check = () => {
      if (getRuntime()) setState("ready");
      else if (Date.now() - started > 5000) setState("missing");
      else timer = setTimeout(check, 50);
    };
    let timer = setTimeout(check, 0);
    return () => clearTimeout(timer);
  }, []);
  if (state === "ready") {
    return (
      <AppProvider>
        <Frame>{children}</Frame>
      </AppProvider>
    );
  }
  return (
    <main className="grid min-h-screen place-items-center px-6 text-center text-sm text-muted">
      {state === "starting" ? "Portfolio Analyzer" : "The local app is not running. Start it with: python start.py"}
    </main>
  );
}

function Frame({ children }: { children: ReactNode }) {
  const pathname = usePathname() || "/";
  const { mode, t, accountsLoading, accounts, accountsError } = useApp();
  const [menu, setMenu] = useState(false);
  const [search, setSearch] = useState(false);

  useEffect(() => {
    setMenu(false);
    window.scrollTo(0, 0);
  }, [pathname]);
  useEffect(() => {
    const open = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setSearch((value) => !value);
      }
    };
    window.addEventListener("keydown", open);
    return () => window.removeEventListener("keydown", open);
  }, []);
  useEffect(() => {
    // The desktop shell waits for this before it shows the window.
    if (mode === "desktop") request("/desktop/ui-ready", { method: "POST" }).catch(() => undefined);
  }, [mode]);

  const settings = pathname.startsWith("/settings");
  const connected = accounts.length > 0;
  return (
    <div className="min-h-screen lg:pl-56">
      <a href="#main" className="sr-only z-50 rounded-lg bg-card px-3 py-2 focus:not-sr-only focus:fixed focus:left-3 focus:top-3">
        {t("Skip to content")}
      </a>
      <Sidebar pathname={pathname} open={menu} onClose={() => setMenu(false)} />
      <TopBar onMenu={() => setMenu(true)} onSearch={() => setSearch(true)} />
      <main id="main" className="mx-auto max-w-6xl px-4 pb-24 pt-5 sm:px-6 lg:pb-10">
        {connected || settings ? children : accountsLoading ? <div className="skeleton h-72" /> : <Connect error={accountsError} welcome />}
      </main>
      <TabBar pathname={pathname} onMore={() => setMenu(true)} />
      {search ? <CommandPalette onClose={() => setSearch(false)} /> : null}
    </div>
  );
}

const isActive = (item: NavItem, pathname: string) =>
  item.href === "/" ? pathname === "/" : pathname.startsWith(item.href.replace(/\/$/, "")) || (item.href === "/holdings/" && pathname.startsWith("/security"));

function NavLink({ item, pathname }: { item: NavItem; pathname: string }) {
  const { t } = useApp();
  const active = isActive(item, pathname);
  return (
    <Link
      href={item.href}
      aria-current={active ? "page" : undefined}
      className={cx("flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm font-medium transition", active ? "bg-accent/10 text-link" : "text-muted hover:bg-sunken hover:text-ink")}
    >
      <item.icon size={17} aria-hidden />
      {t(item.label)}
    </Link>
  );
}

function Sidebar({ pathname, open, onClose }: { pathname: string; open: boolean; onClose: () => void }) {
  const { t } = useApp();
  return (
    <>
      {open ? <button type="button" aria-label={t("Close menu")} className="fixed inset-0 z-30 bg-black/40 lg:hidden" onClick={onClose} /> : null}
      <aside
        aria-label="Portfolio Analyzer"
        className={cx("no-print fixed inset-y-0 left-0 z-40 w-56 flex-col overflow-y-auto border-r border-line bg-card px-3 py-4 lg:flex", open ? "flex" : "hidden")}
      >
        <div className="mb-4 flex items-center justify-between px-2">
          <Link href="/" className="flex items-center gap-2 font-semibold tracking-tight">
            <Logo /> Portfolio Analyzer
          </Link>
          <button type="button" className="p-1 text-muted lg:hidden" aria-label={t("Close menu")} onClick={onClose}>
            <X size={18} aria-hidden />
          </button>
        </div>
        <nav aria-label={t("Pages")} className="flex flex-1 flex-col gap-0.5">
          {NAVIGATION.map((group) => (
            <div key={group.title ?? "main"} className="space-y-0.5">
              {group.title ? <p className="px-2.5 pb-1 pt-4 text-xs font-medium text-muted">{t(group.title)}</p> : null}
              {group.items.map((item) => (
                <NavLink key={item.href} item={item} pathname={pathname} />
              ))}
            </div>
          ))}
          <div className="mt-auto pt-4">
            <NavLink item={SETTINGS} pathname={pathname} />
            <p className="px-2.5 pt-3 text-xs text-muted">{t("Read-only. Cannot place orders.")}</p>
          </div>
        </nav>
      </aside>
    </>
  );
}

function Logo() {
  return (
    <svg width="22" height="22" viewBox="0 0 64 64" aria-hidden>
      <rect width="64" height="64" rx="15" fill="rgb(var(--accent))" />
      <path d="M13 43 25 30l9 8 17-20" fill="none" stroke="rgb(var(--on-accent))" strokeWidth="6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function TopBar({ onMenu, onSearch }: { onMenu: () => void; onSearch: () => void }) {
  const { t, demo, mode, preferences, setPreferences, accounts, account } = useApp();
  const dark = typeof document !== "undefined" && document.documentElement.dataset.theme === "dark";
  const icon = "rounded-lg p-2 text-muted hover:bg-sunken hover:text-ink";
  return (
    <header className="no-print sticky top-0 z-20 border-b border-line bg-page/85 backdrop-blur">
      <div className="mx-auto flex h-14 max-w-6xl items-center gap-1.5 px-3 sm:px-6">
        <button type="button" className={cx(icon, "lg:hidden")} aria-label={t("Open menu")} onClick={onMenu}>
          <Menu size={18} aria-hidden />
        </button>
        {accounts.length > 1 ? (
          <select
            aria-label={t("Account")}
            value={account}
            onChange={(event) => setPreferences({ account: event.target.value })}
            className="min-w-0 max-w-44 truncate rounded-lg border border-line bg-card px-2 py-1.5 text-sm font-medium sm:max-w-64"
          >
            <option value="all">{t("All accounts")}</option>
            {accounts.map((item) => (
              <option key={item.id} value={item.id}>
                {item.account_alias} · {item.base_currency}
              </option>
            ))}
          </select>
        ) : accounts.length === 1 ? (
          <span className="truncate text-sm font-medium">{accounts[0].account_alias}</span>
        ) : null}
        {demo || mode === "static" ? (
          <Link href="/settings/" className="hidden sm:block">
            <Badge tone="warn">{t("Demo data")}</Badge>
          </Link>
        ) : null}
        <div className="ml-auto flex items-center">
          <button type="button" onClick={onSearch} className="mr-1 hidden items-center gap-2 rounded-lg border border-line bg-card px-2.5 py-1.5 text-sm text-muted hover:text-ink sm:flex">
            <Search size={14} aria-hidden /> {t("Search")} <kbd className="rounded bg-sunken px-1 font-sans text-xs">⌘K</kbd>
          </button>
          <button type="button" className={cx(icon, "sm:hidden")} aria-label={t("Search")} onClick={onSearch}>
            <Search size={17} aria-hidden />
          </button>
          <button
            type="button"
            className={icon}
            aria-pressed={preferences.hideAmounts}
            aria-label={t("Hide amounts")}
            title={t("Hide amounts")}
            onClick={() => setPreferences({ hideAmounts: !preferences.hideAmounts })}
          >
            {preferences.hideAmounts ? <EyeOff size={17} aria-hidden /> : <Eye size={17} aria-hidden />}
          </button>
          <button type="button" className={icon} aria-label={t("Switch theme")} title={t("Switch theme")} onClick={() => setPreferences({ theme: dark ? "light" : "dark" })}>
            {dark ? <Sun size={17} aria-hidden /> : <Moon size={17} aria-hidden />}
          </button>
          <button
            type="button"
            className={cx(icon, "text-sm font-medium")}
            aria-label={preferences.lang === "zh" ? "Switch to English" : "切换到中文"}
            onClick={() => setPreferences({ lang: preferences.lang === "zh" ? "en" : "zh" })}
          >
            {preferences.lang === "zh" ? "EN" : "中文"}
          </button>
        </div>
      </div>
    </header>
  );
}

function TabBar({ pathname, onMore }: { pathname: string; onMore: () => void }) {
  const { t } = useApp();
  const items = NAVIGATION[0].items.slice(0, 4);
  return (
    <nav aria-label={t("Main pages")} className="no-print fixed inset-x-0 bottom-0 z-20 grid grid-cols-5 border-t border-line bg-card pb-[env(safe-area-inset-bottom)] lg:hidden">
      {items.map((item) => (
        <Link key={item.href} href={item.href} aria-current={isActive(item, pathname) ? "page" : undefined} className={cx("flex flex-col items-center gap-0.5 py-2 text-[11px] font-medium", isActive(item, pathname) ? "text-link" : "text-muted")}>
          <item.icon size={18} aria-hidden />
          {t(item.label)}
        </Link>
      ))}
      <button type="button" onClick={onMore} className="flex flex-col items-center gap-0.5 py-2 text-[11px] font-medium text-muted">
        <Menu size={18} aria-hidden />
        {t("More")}
      </button>
    </nav>
  );
}
