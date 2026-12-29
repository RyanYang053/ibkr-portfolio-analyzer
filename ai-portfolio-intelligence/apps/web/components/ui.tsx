"use client";

import { ArrowDownRight, ArrowUpRight, CircleAlert, Info, Loader2, TriangleAlert } from "lucide-react";
import { useId, useState, type ButtonHTMLAttributes, type ReactNode } from "react";

import { ApiError } from "@/lib/api";
import { useApp } from "@/lib/app";
import type { Resource } from "@/lib/use-resource";

export const cx = (...names: (string | false | null | undefined)[]) => names.filter(Boolean).join(" ");

export function PageHeader({ title, note, children }: { title: ReactNode; note?: ReactNode; children?: ReactNode }) {
  return (
    <header className="mb-5 flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
      <div className="min-w-0">
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {note ? <p className="mt-0.5 text-sm text-muted">{note}</p> : null}
      </div>
      {children ? <div className="flex flex-wrap items-center gap-2">{children}</div> : null}
    </header>
  );
}

export function Card({
  title,
  note,
  action,
  className,
  flush,
  children,
}: {
  title?: ReactNode;
  note?: ReactNode;
  action?: ReactNode;
  className?: string;
  /** Content runs to the edges, for tables. */
  flush?: boolean;
  children: ReactNode;
}) {
  return (
    <section className={cx("card min-w-0", !flush && "p-4 sm:p-5", className)}>
      {title ? (
        <div className={cx("flex flex-wrap items-start justify-between gap-x-3 gap-y-2", flush ? "px-4 pt-4 sm:px-5 sm:pt-5" : "mb-3")}>
          <div className="min-w-0">
            <h2 className="font-semibold">{title}</h2>
            {note ? <p className="text-sm text-muted">{note}</p> : null}
          </div>
          {action}
        </div>
      ) : null}
      {children}
    </section>
  );
}

export function Stat({
  label,
  value,
  note,
  hint,
  tone,
}: {
  label: string;
  value: ReactNode;
  note?: ReactNode;
  hint?: string;
  tone?: number | null;
}) {
  return (
    <div className="card px-4 py-3">
      <div className="flex items-center gap-1 text-sm text-muted">
        <span className="truncate">{label}</span>
        {hint ? <Hint text={hint} /> : null}
      </div>
      <div className={cx("mt-0.5 text-xl font-semibold", Math.abs(tone ?? 0) >= 0.05 && toneClass(tone))}>{value}</div>
      {note ? <div className="mt-0.5 text-xs text-muted">{note}</div> : null}
    </div>
  );
}

/** Colour of a gain or loss. Values that print as zero stay neutral. */
export const toneClass = (value: number | null | undefined) => (value && Math.abs(value) >= 0.005 ? (value > 0 ? "text-up" : "text-down") : undefined);

/** Explains a term on hover, focus or tap. Placed by script so it never widens the page. */
export function Hint({ text }: { text: string }) {
  const id = useId();
  const [place, setPlace] = useState<{ left: number; top: number } | null>(null);
  const show = (element: HTMLElement) => {
    const box = element.getBoundingClientRect();
    const half = Math.min(112, window.innerWidth / 2 - 8);
    setPlace({ left: Math.max(half + 8, Math.min(window.innerWidth - half - 8, box.left + box.width / 2)), top: box.top - 6 });
  };
  const hide = () => setPlace(null);
  return (
    <span className="inline-flex">
      <button
        type="button"
        aria-label={text}
        aria-describedby={place ? id : undefined}
        className="rounded-full text-muted/70 hover:text-ink"
        onPointerEnter={(event) => show(event.currentTarget)}
        onPointerLeave={hide}
        onFocus={(event) => show(event.currentTarget)}
        onBlur={hide}
        onClick={(event) => show(event.currentTarget)}
      >
        <Info size={13} aria-hidden />
      </button>
      {place ? (
        <span id={id} role="tooltip" style={place} className="pointer-events-none fixed z-50 w-56 max-w-[calc(100vw-1rem)] -translate-x-1/2 -translate-y-full rounded-lg bg-ink px-3 py-2 text-xs font-normal leading-snug text-page">
          {text}
        </span>
      ) : null}
    </span>
  );
}

/** A signed change. The arrow repeats what the colour says. */
export function Delta({ value, children, className }: { value: number | null | undefined; children: ReactNode; className?: string }) {
  const Icon = !toneClass(value) ? null : (value ?? 0) > 0 ? ArrowUpRight : ArrowDownRight;
  return (
    <span className={cx("num inline-flex items-center gap-0.5 whitespace-nowrap", toneClass(value) ?? "text-muted", className)}>
      {Icon ? <Icon size={14} aria-hidden /> : null}
      {children}
    </span>
  );
}

export function Badge({ children, tone = "plain" }: { children: ReactNode; tone?: "plain" | "accent" | "warn" | "down" }) {
  const tones = {
    plain: "bg-sunken text-muted",
    accent: "bg-accent/10 text-link",
    warn: "bg-warn/10 text-warn",
    down: "bg-down/10 text-down",
  };
  return <span className={cx("inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium", tones[tone])}>{children}</span>;
}

export function Button({
  variant = "plain",
  busy,
  className,
  children,
  disabled,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "plain" | "ghost" | "danger"; busy?: boolean }) {
  const variants = {
    primary: "border-transparent bg-accent text-[rgb(var(--on-accent))] hover:opacity-90",
    plain: "border-line bg-card hover:bg-sunken",
    ghost: "border-transparent text-muted hover:bg-sunken hover:text-ink",
    danger: "border-line bg-card text-down hover:bg-down/10",
  };
  return (
    <button
      type="button"
      disabled={disabled || busy}
      className={cx(
        "inline-flex min-h-9 items-center justify-center gap-1.5 rounded-lg border px-3 py-1.5 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-50",
        variants[variant],
        className,
      )}
      {...rest}
    >
      {busy ? <Loader2 size={15} className="animate-spin" aria-hidden /> : null}
      {children}
    </button>
  );
}

export function Segmented<T extends string>({
  options,
  value,
  onChange,
  label,
}: {
  options: readonly { value: T; label: string }[];
  value: T;
  onChange: (value: T) => void;
  label: string;
}) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex max-w-full overflow-x-auto rounded-lg border border-line bg-sunken p-0.5">
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          role="radio"
          aria-checked={option.value === value}
          onClick={() => onChange(option.value)}
          className={cx(
            "whitespace-nowrap rounded-md px-2.5 py-1 text-sm font-medium transition",
            option.value === value ? "bg-card text-ink shadow-sm" : "text-muted hover:text-ink",
          )}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}

export function Switch({ checked, onChange, label, note }: { checked: boolean; onChange: (value: boolean) => void; label: string; note?: string }) {
  return (
    <label className="flex cursor-pointer items-start gap-3 text-sm">
      <input type="checkbox" className="peer sr-only" checked={checked} onChange={(event) => onChange(event.target.checked)} />
      <span
        aria-hidden
        className="relative mt-0.5 h-5 w-9 shrink-0 rounded-full bg-line transition after:absolute after:left-0.5 after:top-0.5 after:h-4 after:w-4 after:rounded-full after:bg-card after:shadow after:transition peer-checked:bg-accent peer-checked:after:translate-x-4 peer-focus-visible:outline peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-accent"
      />
      <span>
        {label}
        {note ? <span className="block text-muted">{note}</span> : null}
      </span>
    </label>
  );
}

export function Field({ label, note, children }: { label: string; note?: ReactNode; children: ReactNode }) {
  return (
    <label className="block text-sm">
      <span className="mb-1 block font-medium">{label}</span>
      {children}
      {note ? <span className="mt-1 block text-xs text-muted">{note}</span> : null}
    </label>
  );
}

export function Notice({ tone = "info", children }: { tone?: "info" | "warn" | "error" | "good"; children: ReactNode }) {
  const Icon = tone === "info" ? Info : tone === "good" ? Info : tone === "warn" ? TriangleAlert : CircleAlert;
  const tones = {
    info: "border-line bg-card text-muted",
    good: "border-accent/30 bg-accent/10 text-ink",
    warn: "border-warn/30 bg-warn/10 text-warn",
    error: "border-down/30 bg-down/10 text-down",
  };
  return (
    <div role={tone === "error" ? "alert" : "status"} className={cx("flex gap-2 rounded-lg border px-3 py-2 text-sm", tones[tone])}>
      <Icon size={16} className="mt-0.5 shrink-0" aria-hidden />
      <div className="min-w-0">{children}</div>
    </div>
  );
}

export function ErrorNotice({ error, onRetry }: { error: ApiError; onRetry?: () => void }) {
  const { t } = useApp();
  return (
    <Notice tone="error">
      <p>{t(error.message)}</p>
      {error.nextStep ? <p className="text-ink/80">{t(error.nextStep)}</p> : null}
      {onRetry ? (
        <button type="button" onClick={onRetry} className="mt-1 font-medium underline">
          {t("Try again")}
        </button>
      ) : null}
    </Notice>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="px-4 py-10 text-center">
      <p className="font-medium">{title}</p>
      {children ? <div className="mx-auto mt-1 max-w-md text-sm text-muted">{children}</div> : null}
    </div>
  );
}

/** Shows a skeleton first, then the content, which dims while newer data loads. */
export function Loaded<T>({ from, height = 240, children }: { from: Resource<T>; height?: number; children: (data: T) => ReactNode }) {
  const { t } = useApp();
  if (from.error && (from.data === null || !from.stale)) return <ErrorNotice error={from.error} onRetry={from.reload} />;
  if (from.data === null) {
    return (
      <div className="skeleton" style={{ height }}>
        <span className="sr-only">{t("Loading")}</span>
      </div>
    );
  }
  return (
    <div aria-busy={from.stale} className={cx("transition-opacity", from.stale && "opacity-50")}>
      {children(from.data)}
    </div>
  );
}
