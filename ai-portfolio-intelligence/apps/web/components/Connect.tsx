"use client";

import { FileUp, KeyRound, MonitorDot, Sparkles } from "lucide-react";
import { useRef, useState, type DragEvent, type ReactNode } from "react";

import { ApiError, request } from "@/lib/api";
import { useApp } from "@/lib/app";
import type { FlexImport, FlexStatus } from "@/lib/types";
import { invalidate, useResource } from "@/lib/use-resource";

import { Button, Card, cx, ErrorNotice, Field, Notice } from "./ui";

const GUIDE = "https://github.com/RyanYang053/ibkr-portfolio-analyzer/blob/main/docs/connect-ibkr.md";

const asError = (reason: unknown) => (reason instanceof ApiError ? reason : new ApiError(0, String(reason)));

/** Ways to bring in an account: a Flex file, the Flex Web Service, IB Gateway or the demo. */
export function Connect({ error, welcome }: { error?: ApiError | null; welcome?: boolean }) {
  const { t, mode, demo } = useApp();
  const locked = mode === "static" || mode === "demo";
  return (
    <div className="space-y-4">
      {welcome ? (
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">{t("Connect your Interactive Brokers account")}</h1>
          <p className="mt-1 max-w-2xl text-muted">{t("Your data stays on this computer. The app can only read: it has no code that places orders.")}</p>
        </div>
      ) : null}
      {error && !["BROKER_NOT_CONFIGURED", undefined].includes(error.code) ? <ErrorNotice error={error} /> : null}
      {locked ? (
        <Notice>
          {t("This is the demo, with a fictional portfolio. To use your own, download the app and run:")} <code className="font-semibold text-ink">python start.py</code>
        </Notice>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          <FlexFile />
          <FlexService />
          <Gateway />
          {demo ? null : <Demo />}
        </div>
      )}
      <p className="text-sm text-muted">
        <a href={GUIDE} target="_blank" rel="noreferrer" className="font-medium text-link underline">
          {t("How to create the Flex Query in IBKR, step by step")}
        </a>
      </p>
    </div>
  );
}

function Option({ icon, title, note, children }: { icon: ReactNode; title: string; note: string; children: ReactNode }) {
  return (
    <Card>
      <div className="mb-3 flex gap-3">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-accent/10 text-link">{icon}</span>
        <div>
          <h2 className="font-semibold">{title}</h2>
          <p className="text-sm text-muted">{note}</p>
        </div>
      </div>
      {children}
    </Card>
  );
}

function ImportResult({ result }: { result: FlexImport }) {
  const { t } = useApp();
  return (
    <div className="mt-3 space-y-2">
      {result.accounts.map((account) => (
        <Notice key={account.account_id} tone={account.missing_sections.length || account.warnings.length ? "warn" : "good"}>
          <p className="font-medium">
            {t("{account}: {positions} positions, {transactions} transactions, {days} days of value history", {
              account: account.alias || account.account_id,
              positions: account.positions,
              transactions: account.transactions,
              days: account.nav_days,
            })}
          </p>
          {account.missing_sections.length ? <p>{t("Sections missing from the Flex Query: {names}", { names: account.missing_sections.join(", ") })}</p> : null}
          {account.warnings.map((warning) => (
            <p key={warning}>{warning}</p>
          ))}
        </Notice>
      ))}
    </div>
  );
}

function FlexFile() {
  const { t } = useApp();
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [result, setResult] = useState<FlexImport | null>(null);

  async function load(files: FileList | null) {
    if (!files?.length) return;
    setBusy(true);
    setError(null);
    try {
      const accounts: FlexImport["accounts"] = [];
      for (const file of files) {
        const answer = await request<FlexImport>("/broker/flex/import", { method: "POST", body: file, headers: { "Content-Type": "application/xml" } });
        accounts.push(...answer.accounts);
      }
      setResult({ accounts });
      invalidate();
    } catch (reason) {
      setError(asError(reason));
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  }
  function drop(event: DragEvent) {
    event.preventDefault();
    setOver(false);
    void load(event.dataTransfer.files);
  }
  return (
    <Option icon={<FileUp size={18} aria-hidden />} title={t("Import a Flex report")} note={t("Easiest. Download an Activity Flex Query from IBKR as XML and drop it here. Import more files to add history.")}>
      <div
        onDragOver={(event) => {
          event.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={drop}
        className={cx("rounded-lg border-2 border-dashed px-4 py-6 text-center text-sm", over ? "border-accent bg-accent/5" : "border-line")}
      >
        <input ref={input} type="file" accept=".xml,text/xml,application/xml" multiple className="sr-only" id="flex-file" onChange={(event) => void load(event.target.files)} />
        <Button variant="primary" busy={busy} onClick={() => input.current?.click()}>
          {t("Choose XML files")}
        </Button>
        <p className="mt-2 text-muted">{t("or drop them here")}</p>
      </div>
      {error ? <div className="mt-3"><ErrorNotice error={error} /></div> : null}
      {result ? <ImportResult result={result} /> : null}
    </Option>
  );
}

function FlexService() {
  const { t } = useApp();
  const status = useResource<FlexStatus>("/broker/flex/status");
  const [token, setToken] = useState("");
  const [query, setQuery] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [result, setResult] = useState<FlexImport | null>(null);
  const saved = Boolean(status.data?.token_configured);
  const queryId = query ?? status.data?.query_id ?? "";

  async function sync() {
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      if (token) await request("/desktop/secrets/flex-token", { method: "PUT", json: { token: token.trim() } });
      if (queryId !== status.data?.query_id) await request("/broker/flex/query-id", { method: "PUT", json: { query_id: queryId.trim() } });
      setToken("");
      setResult(await request<FlexImport>("/broker/flex/sync", { method: "POST" }));
      invalidate();
    } catch (reason) {
      setError(asError(reason));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Option icon={<KeyRound size={18} aria-hidden />} title={t("Sync with the Flex Web Service")} note={t("Fetches the same report with one click. The token can only download reports.")}>
      <form
        className="space-y-3"
        onSubmit={(event) => {
          event.preventDefault();
          void sync();
        }}
      >
        <Field label={t("Token")} note={saved ? t("A token is saved in this computer's keychain.") : t("Kept in this computer's keychain.")}>
          <input type="password" autoComplete="off" className="field" value={token} onChange={(event) => setToken(event.target.value)} placeholder={saved ? t("Saved") : ""} minLength={20} required={!saved} />
        </Field>
        <Field label={t("Query ID")}>
          <input inputMode="numeric" className="field" value={queryId} onChange={(event) => setQuery(event.target.value)} pattern="\d{3,12}" required />
        </Field>
        <Button type="submit" variant="primary" busy={busy}>
          {t("Sync now")}
        </Button>
      </form>
      {error ? <div className="mt-3"><ErrorNotice error={error} /></div> : null}
      {result ? <ImportResult result={result} /> : null}
    </Option>
  );
}

async function configure(mode: string, connection = { host: "127.0.0.1", port: 4001, client_id: 17 }) {
  await request("/broker/configure-readonly", { method: "POST", json: { mode, ...connection } });
  invalidate();
}

function Gateway() {
  const { t } = useApp();
  const [host, setHost] = useState("127.0.0.1");
  const [port, setPort] = useState("4001");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  async function connect() {
    setBusy(true);
    setError(null);
    try {
      await configure("ibkr_readonly", { host, port: Number(port), client_id: 17 });
      await request("/broker/accounts");
    } catch (reason) {
      setError(asError(reason));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Option icon={<MonitorDot size={18} aria-hidden />} title={t("Live prices from IB Gateway or TWS")} note={t("Start IB Gateway, enable the API and tick “Read-Only API”. History still comes from Flex reports.")}>
      <form
        className="space-y-3"
        onSubmit={(event) => {
          event.preventDefault();
          void connect();
        }}
      >
        <div className="grid grid-cols-[1fr_7rem] gap-3">
          <Field label={t("Host")}>
            <input className="field" value={host} onChange={(event) => setHost(event.target.value)} required />
          </Field>
          <Field label={t("Port")}>
            <input className="field" inputMode="numeric" pattern="\d{2,5}" value={port} onChange={(event) => setPort(event.target.value)} list="ib-ports" required />
            <datalist id="ib-ports">
              <option value="4001">Gateway</option>
              <option value="4002">Gateway (paper)</option>
              <option value="7496">TWS</option>
              <option value="7497">TWS (paper)</option>
            </datalist>
          </Field>
        </div>
        <Button type="submit" busy={busy}>
          {t("Connect")}
        </Button>
      </form>
      {error ? <div className="mt-3"><ErrorNotice error={error} /></div> : null}
    </Option>
  );
}

function Demo() {
  const { t } = useApp();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  return (
    <Option icon={<Sparkles size={18} aria-hidden />} title={t("Look around first")} note={t("Opens a fictional portfolio with three years of history. You can switch back at any time.")}>
      <Button
        busy={busy}
        onClick={async () => {
          setBusy(true);
          try {
            await configure("mock_ibkr_readonly");
          } catch (reason) {
            setError(asError(reason));
          }
          setBusy(false);
        }}
      >
        {t("Open the demo portfolio")}
      </Button>
      {error ? <div className="mt-3"><ErrorNotice error={error} /></div> : null}
    </Option>
  );
}
