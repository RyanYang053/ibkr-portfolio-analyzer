"use client";

import { SendHorizontal } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { ApiError, request, withQuery } from "@/lib/api";
import { useApp } from "@/lib/app";
import { Markdown } from "@/lib/markdown";
import type { AIStatus, ChatAnswer } from "@/lib/types";
import { useResource } from "@/lib/use-resource";

import { Link } from "../Link";
import { Button, Card, cx, Notice, PageHeader, Switch } from "../ui";

type Message = { role: "user" | "model"; content: string; source?: string; error?: string | null };

const SUGGESTIONS = ["What are my biggest risks?", "Did I beat the S&P 500?", "How concentrated am I?", "How much dividend income should I expect?", "Which losses could I harvest for taxes?"];

export function AssistantPage() {
  const { account, t, mode } = useApp();
  const status = useResource<AIStatus>("/ai/status");
  const [messages, setMessages] = useState<Message[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [amounts, setAmounts] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  const cloud = Boolean(status.data?.configured && !status.data.local);

  useEffect(() => {
    if (messages.length) end.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [messages, busy]);

  async function ask(question: string) {
    const message = question.trim();
    if (!message || busy) return;
    const history = messages.map(({ role, content }) => ({ role, content }));
    setMessages([...messages, { role: "user", content: message }]);
    setText("");
    setBusy(true);
    let reply: Message;
    try {
      const answer =
        mode === "static"
          ? await request<ChatAnswer>(withQuery("/ai/chat", { q: message }))
          : await request<ChatAnswer>(withQuery("/ai/chat", { account_id: account }), { method: "POST", json: { message, history: history.slice(-20), share_amounts: cloud ? amounts : null } });
      reply = { role: "model", content: answer.response, source: answer.provider ?? t("calculated by the app"), error: answer.error };
    } catch (reason) {
      const failed = mode === "static" ? t("The online demo answers only the suggested questions.") : reason instanceof ApiError ? t(reason.message) : String(reason);
      reply = { role: "model", content: "", error: failed };
    }
    setMessages((current) => [...current, reply]);
    setBusy(false);
  }

  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <PageHeader title={t("Assistant")} note={t("Ask about your portfolio. Answers use the figures on the other pages.")} />
      {status.data && !status.data.configured ? (
        <Notice>
          {t("No AI model is connected, so the app answers from its own calculations.")}{" "}
          <Link href="/settings/#ai" className="font-medium text-link underline">
            {t("Connect Ollama, OpenAI, Claude or Gemini")}
          </Link>
        </Notice>
      ) : null}
      {messages.length ? (
        <ol className="space-y-3" aria-live="polite">
          {messages.map((message, index) => (
            <li key={index} className={cx("flex", message.role === "user" && "justify-end")}>
              <div className={cx("max-w-full rounded-2xl px-4 py-2.5 text-[15px]", message.role === "user" ? "max-w-[85%] bg-accent text-[rgb(var(--on-accent))]" : "w-full border border-line bg-card")}>
                {message.error ? <div className={cx(message.content && "mb-3")}><Notice tone="warn">{message.error}</Notice></div> : null}
                {message.role === "user" ? message.content : <Markdown text={message.content} />}
                {message.source ? <p className="mt-2 text-xs text-muted">{message.source}</p> : null}
              </div>
            </li>
          ))}
          {busy ? <li className="skeleton h-16" aria-label={t("Loading")} /> : null}
        </ol>
      ) : (
        <Card>
          <ul className="flex flex-wrap gap-2">
            {SUGGESTIONS.map((question) => (
              <li key={question}>
                <Button onClick={() => void ask(t(question))}>{t(question)}</Button>
              </li>
            ))}
          </ul>
        </Card>
      )}
      <div ref={end} />
      <form
        className="sticky bottom-20 lg:bottom-4"
        onSubmit={(event) => {
          event.preventDefault();
          void ask(text);
        }}
      >
        <div className="flex items-end gap-2 rounded-2xl border border-line bg-card p-2 shadow-pop">
          <textarea
            rows={1}
            aria-label={t("Your question")}
            className="max-h-40 min-h-9 flex-1 resize-none bg-transparent px-2 py-1.5 focus:outline-none"
            placeholder={t("Ask a question")}
            maxLength={4000}
            value={text}
            onChange={(event) => setText(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault();
                void ask(text);
              }
            }}
          />
          <Button type="submit" variant="primary" disabled={!text.trim()} busy={busy} aria-label={t("Send")}>
            {busy ? null : <SendHorizontal size={16} aria-hidden />}
          </Button>
        </div>
        {cloud ? (
          <div className="mt-2 px-2">
            <Switch checked={amounts} onChange={setAmounts} label={t("Send money amounts to {provider}", { provider: status.data?.provider ?? "" })} note={t("Off: only percentages, names and prices leave this computer.")} />
          </div>
        ) : null}
      </form>
    </div>
  );
}
