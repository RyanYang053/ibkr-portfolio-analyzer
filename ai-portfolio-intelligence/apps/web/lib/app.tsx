"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { zh, zhPatterns } from "./i18n/zh";
import { getRuntime, type Mode } from "./runtime";
import { STORAGE_KEY } from "./theme-script";
import type { Account, BrokerStatus } from "./types";
import { useResource } from "./use-resource";
import type { ApiError } from "./api";

export type Preferences = {
  theme: "system" | "light" | "dark";
  lang: "en" | "zh";
  /** Replace money amounts and share counts with dots. */
  hideAmounts: boolean;
  /** Which colour means a gain. */
  gain: "green" | "red";
  account: string;
};

const DEFAULTS: Preferences = { theme: "system", lang: "en", hideAmounts: false, gain: "green", account: "all" };

export type Translate = (text: string, values?: Record<string, string | number>) => string;

type App = {
  mode: Mode;
  demo: boolean;
  preferences: Preferences;
  setPreferences: (change: Partial<Preferences>) => void;
  t: Translate;
  accounts: Account[];
  accountsLoading: boolean;
  accountsError: ApiError | null;
  /** The selected account id, or "all". */
  account: string;
  broker: BrokerStatus | null;
};

const Context = createContext<App | null>(null);

function toChinese(text: string): string {
  if (Object.hasOwn(zh, text)) return zh[text];
  const pattern = zhPatterns.find(([expression]) => expression.test(text));
  return pattern ? text.replace(...pattern) : text;
}

function readPreferences(): Preferences {
  try {
    const stored = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "{}") as Partial<Preferences>;
    const lang = stored.lang ?? (navigator.language.toLowerCase().startsWith("zh") ? "zh" : "en");
    return { ...DEFAULTS, ...stored, lang };
  } catch {
    return DEFAULTS;
  }
}

/** Rendered only in the browser, after the runtime is known. */
export function AppProvider({ children }: { children: ReactNode }) {
  const [preferences, update] = useState(readPreferences);
  const mode = getRuntime()?.mode ?? "standalone";
  const broker = useResource<BrokerStatus>("/broker/status");
  const accounts = useResource<Account[]>("/broker/accounts");

  const setPreferences = useCallback((change: Partial<Preferences>) => {
    update((current) => {
      const next = { ...current, ...change };
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
      } catch {
        // Private mode: the choice lasts until the page closes.
      }
      return next;
    });
  }, []);

  useEffect(() => {
    const root = document.documentElement;
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const apply = () => {
      const dark = preferences.theme === "dark" || (preferences.theme === "system" && media.matches);
      root.dataset.theme = dark ? "dark" : "light";
    };
    apply();
    root.dataset.gain = preferences.gain;
    root.lang = preferences.lang === "zh" ? "zh-CN" : "en";
    media.addEventListener("change", apply);
    return () => media.removeEventListener("change", apply);
  }, [preferences.theme, preferences.gain, preferences.lang]);

  const t = useCallback<Translate>(
    (text, values) => {
      const template = preferences.lang === "zh" ? toChinese(text) : text;
      return values ? template.replace(/\{(\w+)\}/g, (match, name: string) => String(values[name] ?? match)) : template;
    },
    [preferences.lang],
  );

  const list = accounts.data;
  const value = useMemo<App>(
    () => ({
      mode,
      demo: broker.data?.mode === "mock_ibkr_readonly",
      preferences,
      setPreferences,
      t,
      accounts: list ?? [],
      accountsLoading: accounts.loading,
      accountsError: accounts.error,
      account: list?.some((item) => item.id === preferences.account) ? preferences.account : "all",
      broker: broker.data,
    }),
    [mode, broker.data, preferences, setPreferences, t, list, accounts.loading, accounts.error],
  );
  return <Context.Provider value={value}>{children}</Context.Provider>;
}

export function useApp(): App {
  const app = useContext(Context);
  if (!app) throw new Error("useApp must be used inside AppProvider");
  return app;
}
