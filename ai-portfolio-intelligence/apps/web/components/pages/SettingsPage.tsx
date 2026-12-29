"use client";

import { useEffect, useState } from "react";

import { ApiError, request } from "@/lib/api";
import { useApp } from "@/lib/app";
import { useFormat } from "@/lib/format";
import type { AIStatus, FlexStatus } from "@/lib/types";
import { invalidate, useResource } from "@/lib/use-resource";

import { Connect } from "../Connect";
import { Badge, Button, Card, ErrorNotice, Field, Notice, PageHeader, Segmented } from "../ui";

const fail = (reason: unknown) => (reason instanceof ApiError ? reason : new ApiError(0, String(reason)));

export function SettingsPage() {
  const { t, mode, demo } = useApp();
  const locked = mode === "static" || mode === "demo";
  useEffect(() => {
    if (window.location.hash) document.querySelector(window.location.hash)?.scrollIntoView();
  }, []);
  return (
    <div className="space-y-10">
      <PageHeader title={t("Settings")} />
      <Section id="data" title={t("Your data")}>
        {demo && !locked ? <LeaveDemo /> : null}
        <Imported />
        <Connect />
      </Section>
      <Section id="ai" title={t("AI model")} note={t("Optional. Everything except free-form questions works without one.")}>
        {locked ? <Notice>{t("Not available in the demo.")}</Notice> : <AISettings />}
      </Section>
      <Section id="display" title={t("Display")}>
        <Display />
      </Section>
      {locked ? null : (
        <Section id="backup" title={t("Backup")}>
          <Backup />
        </Section>
      )}
      <About />
    </div>
  );
}

function Section({ id, title, note, children }: { id: string; title: string; note?: string; children: React.ReactNode }) {
  return (
    <section id={id} className="scroll-mt-20 space-y-3">
      <div>
        <h2 className="text-lg font-semibold">{title}</h2>
        {note ? <p className="text-sm text-muted">{note}</p> : null}
      </div>
      {children}
    </section>
  );
}

function LeaveDemo() {
  const { t } = useApp();
  const [busy, setBusy] = useState(false);
  return (
    <Notice tone="warn">
      {t("You are looking at a fictional portfolio.")}{" "}
      <button
        type="button"
        disabled={busy}
        className="font-medium underline"
        onClick={async () => {
          setBusy(true);
          const status = await request<FlexStatus>("/broker/flex/status").catch(() => null);
          const target = status?.accounts.length ? "flex_readonly" : "ibkr_readonly";
          await request("/broker/configure-readonly", { method: "POST", json: { mode: target, host: "127.0.0.1", port: 4001, client_id: 17 } }).catch(() => undefined);
          invalidate();
          setBusy(false);
        }}
      >
        {t("Leave the demo")}
      </button>
    </Notice>
  );
}

function Imported() {
  const { t, mode } = useApp();
  const fmt = useFormat();
  const status = useResource<FlexStatus>("/broker/flex/status");
  const [confirm, setConfirm] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  if (!status.data?.accounts.length || mode === "static") return null;
  return (
    <Card
      title={t("Imported accounts")}
      action={
        confirm ? (
          <span className="flex gap-2">
            <Button variant="ghost" onClick={() => setConfirm(false)}>
              {t("Cancel")}
            </Button>
            <Button
              variant="danger"
              onClick={async () => {
                try {
                  await request("/broker/flex/imported", { method: "DELETE" });
                  invalidate();
                } catch (reason) {
                  setError(fail(reason));
                }
                setConfirm(false);
              }}
            >
              {t("Delete all imported data")}
            </Button>
          </span>
        ) : (
          <Button variant="ghost" onClick={() => setConfirm(true)}>
            {t("Delete")}
          </Button>
        )
      }
    >
      {error ? <ErrorNotice error={error} /> : null}
      <ul className="space-y-1 text-sm">
        {status.data.accounts.map((account) => (
          <li key={account.account_id} className="flex justify-between gap-3">
            <span className="font-medium">{account.alias ?? account.account_id}</span>
            <span className="text-right text-muted">
              {account.covered_periods.map(([from, to]) => (
                <span key={from} className="block">
                  {fmt.day(from)} – {fmt.day(to)}
                </span>
              ))}
            </span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

const PROVIDERS: Record<string, { name: string; note: string; key: boolean; url: boolean }> = {
  ollama: { name: "Ollama", note: "Runs on this computer. Nothing leaves it.", key: false, url: true },
  openai: { name: "OpenAI-compatible", note: "OpenAI, OpenRouter, DeepSeek, Groq, LM Studio, vLLM and others.", key: true, url: true },
  anthropic: { name: "Claude", note: "Anthropic API.", key: true, url: false },
  gemini: { name: "Gemini", note: "Google AI Studio API.", key: true, url: false },
};

function AISettings() {
  const { t } = useApp();
  const status = useResource<AIStatus>("/ai/status");
  const [provider, setProvider] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  if (!status.data) return null;
  const { configured, providers } = status.data;
  const current = provider ?? (configured ? status.data.provider : "ollama");
  const details = PROVIDERS[current] ?? PROVIDERS.ollama;
  const defaults = providers.find((item) => item.id === current);
  const active = configured && status.data.provider === current;

  async function save(form: HTMLFormElement) {
    const values = Object.fromEntries(new FormData(form)) as Record<string, string>;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await request("/ai/configure", { method: "POST", json: { provider: current, model: values.model || null, base_url: values.base_url || null, api_key: values.api_key || null } });
      await request("/ai/test", { method: "POST" });
      setMessage(t("Connected."));
      form.reset();
    } catch (reason) {
      setError(fail(reason));
    }
    invalidate();
    setBusy(false);
  }
  return (
    <Card>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <Segmented label={t("AI model")} value={current} onChange={(value) => { setProvider(value); setError(null); setMessage(null); }} options={providers.map((item) => ({ value: item.id, label: PROVIDERS[item.id]?.name ?? item.id }))} />
        {configured ? (
          <span className="flex items-center gap-2">
            <Badge tone="accent">
              {PROVIDERS[status.data.provider]?.name}: {status.data.model}
            </Badge>
            <Button variant="ghost" onClick={async () => { await request("/ai/configure", { method: "DELETE" }).catch(() => undefined); setMessage(null); invalidate(); }}>
              {t("Disconnect")}
            </Button>
          </span>
        ) : null}
      </div>
      <p className="mb-3 text-sm text-muted">{t(details.note)}</p>
      <form
        key={`${current}${active}`}
        className="grid items-end gap-3 md:grid-cols-3"
        onSubmit={(event) => {
          event.preventDefault();
          void save(event.currentTarget);
        }}
      >
        <Field label={t("Model")}>
          <input name="model" className="field" defaultValue={active ? status.data.model : ""} placeholder={defaults?.default_model ?? ""} required={!defaults?.default_model} />
        </Field>
        {details.url ? (
          <Field label={t("Address")}>
            <input name="base_url" type="url" className="field" defaultValue={active ? (status.data.base_url ?? "") : ""} placeholder={defaults?.default_base_url ?? ""} />
          </Field>
        ) : null}
        {details.key ? (
          <Field label={t("API key")}>
            <input name="api_key" type="password" autoComplete="off" className="field" minLength={8} placeholder={active ? t("Saved") : ""} />
          </Field>
        ) : null}
        <Button type="submit" variant="primary" busy={busy}>
          {t("Save and test")}
        </Button>
      </form>
      {details.key ? <p className="mt-2 text-xs text-muted">{t("The key goes to this computer's keychain. Money amounts are sent only if you allow it on the Assistant page.")}</p> : null}
      {message ? <div className="mt-3"><Notice tone="good">{message}</Notice></div> : null}
      {error ? <div className="mt-3"><ErrorNotice error={error} /></div> : null}
    </Card>
  );
}

function Display() {
  const { t, preferences, setPreferences } = useApp();
  const row = "flex flex-wrap items-center justify-between gap-3 py-2.5 first:pt-0 last:pb-0";
  return (
    <Card>
      <div className="divide-y divide-line text-sm">
        <div className={row}>
          <span>{t("Theme")}</span>
          <Segmented label={t("Theme")} value={preferences.theme} onChange={(theme) => setPreferences({ theme })} options={[{ value: "system", label: t("System") }, { value: "light", label: t("Light") }, { value: "dark", label: t("Dark") }]} />
        </div>
        <div className={row}>
          <span>{t("Language")}</span>
          <Segmented label={t("Language")} value={preferences.lang} onChange={(lang) => setPreferences({ lang })} options={[{ value: "en", label: "English" }, { value: "zh", label: "中文" }]} />
        </div>
        <div className={row}>
          <span>{t("Colour of gains")}</span>
          <Segmented label={t("Colour of gains")} value={preferences.gain} onChange={(gain) => setPreferences({ gain })} options={[{ value: "green", label: t("Green") }, { value: "red", label: t("Red") }]} />
        </div>
      </div>
    </Card>
  );
}

function Backup() {
  const { t } = useApp();
  const [result, setResult] = useState<string | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <Card>
      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={async (event) => {
          event.preventDefault();
          const form = event.currentTarget;
          setBusy(true);
          setError(null);
          try {
            const answer = await request<Record<string, unknown>>("/desktop/backup", { method: "POST", json: { passphrase: new FormData(form).get("passphrase") || null } });
            setResult(String(answer.backup_path ?? answer.path ?? answer.archive ?? t("Done")));
            form.reset();
          } catch (reason) {
            setError(fail(reason));
          }
          setBusy(false);
        }}
      >
        <div className="w-64">
          <Field label={t("Passphrase")} note={t("Encrypts the file. It cannot be recovered.")}>
            <input name="passphrase" type="password" autoComplete="new-password" className="field" minLength={8} />
          </Field>
        </div>
        <Button type="submit" busy={busy} className="mb-5">
          {t("Create backup")}
        </Button>
      </form>
      {result ? <Notice tone="good">{t("Backup written to")} <code className="break-all">{result}</code></Notice> : null}
      {error ? <ErrorNotice error={error} /> : null}
    </Card>
  );
}

function About() {
  const { t, mode } = useApp();
  const version = useResource<{ app_version: string }>("/version");
  const place = useResource<{ data_root: string }>(mode === "static" || mode === "demo" ? null : "/desktop/status");
  return (
    <p className="text-sm text-muted">
      Portfolio Analyzer {version.data?.app_version} ·{" "}
      <a className="underline" href="https://github.com/RyanYang053/ibkr-portfolio-analyzer" target="_blank" rel="noreferrer">
        GitHub
      </a>
      {place.data ? <> · {t("Data folder:")} <code className="break-all">{place.data.data_root}</code></> : null}
      <br />
      {t("Not affiliated with Interactive Brokers. Not investment advice.")}
    </p>
  );
}
