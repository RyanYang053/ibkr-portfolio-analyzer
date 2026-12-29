"""A self-contained one-page HTML report: no scripts, no external requests.

It is made from the same reports the app shows. With ``hide_amounts`` every money figure is
left out of the file (not merely hidden), so the page can be shared.
"""

from __future__ import annotations

import html
import math
from datetime import date
from pathlib import Path
from typing import Any, Iterable, Sequence

PROJECT_URL = "https://github.com/RyanYang053/ibkr-portfolio-analyzer"
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

STYLE = """
:root{color-scheme:light;--page:#f6f8f7;--card:#fff;--ink:#16201e;--muted:#5c6966;--line:#e2e8e6;--axis:#bcc7c4;
--accent:#0d9488;--context:#8a9693;--second:#e8662a;--up:#0b7a4b;--down:#c2332f}
@media(prefers-color-scheme:dark){:root{color-scheme:dark;--page:#0c1110;--card:#141a19;--ink:#e8eeec;--muted:#98a5a2;
--line:#26302e;--axis:#43504d;--accent:#26a69a;--context:#75827f;--second:#e76624;--up:#4cc38a;--down:#f07a72}}
*{box-sizing:border-box}body{margin:0;background:var(--page);color:var(--ink);
font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1080px;margin:0 auto;padding:40px 20px 56px}h1{font-size:26px;margin:0}h2{font-size:16px;margin:0 0 2px}
p{margin:0}.muted{color:var(--muted)}.small{font-size:13px}
.hero{font-size:56px;font-weight:650;letter-spacing:-.02em;line-height:1.1;margin:22px 0 2px}
.grid{display:grid;gap:14px;margin-top:14px;grid-template-columns:repeat(12,1fr)}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px;grid-column:span 12;min-width:0}
.half{grid-column:span 6}.kpis{grid-column:span 12;display:grid;gap:14px;grid-template-columns:repeat(auto-fit,minmax(150px,1fr))}
.kpis .card{grid-column:auto;padding:14px 16px}.kpi{font-size:22px;font-weight:620;margin-top:2px}
.up{color:var(--up)}.down{color:var(--down)}svg{display:block;width:100%;height:auto;margin-top:10px}
svg text{font:12px system-ui,sans-serif;fill:var(--muted)}.grid-line{stroke:var(--line);stroke-width:1}
.base{stroke:var(--axis);stroke-width:1}table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
th,td{padding:7px 8px;text-align:right;border-bottom:1px solid var(--line);white-space:nowrap}
th{font-weight:500;color:var(--muted);font-size:13px}th:first-child,td:first-child{text-align:left}
tr:last-child td{border-bottom:0}.scroll{overflow-x:auto;margin-top:8px}.heat td{text-align:center;padding:7px 4px;
border:2px solid var(--card);border-radius:6px;font-size:13px}.heat th{text-align:center}
.legend{display:flex;gap:16px;margin-top:8px;font-size:13px;color:var(--muted)}
.key{display:inline-block;width:16px;height:0;border-top:2px solid;vertical-align:middle;margin-right:6px}
.bar{height:8px;border-radius:4px;background:var(--accent)}.note{margin-top:20px;font-size:13px;color:var(--muted)}
a{color:var(--accent)}@media(max-width:760px){.half{grid-column:span 12}.hero{font-size:42px}}
@media print{body{background:#fff}.card{break-inside:avoid}}
"""


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def percent(value: float | None, digits: int = 1, *, signed: bool = False) -> str:
    if value is None:
        return "n/a"
    return f"{value:{'+' if signed else ''}.{digits}f}%".replace("-", "\u2212")


def money(value: float | None, currency: str, *, signed: bool = False) -> str:
    if value is None:
        return "n/a"
    sign = "\u2212" if value < 0 else "+" if signed and value > 0 else ""
    return f"{sign}{abs(value):,.0f} {currency}"


def tone(value: float | None) -> str:
    return "" if not value else "up" if value > 0 else "down"


def nice_ticks(low: float, high: float, count: int = 5) -> list[float]:
    if high <= low:
        high = low + 1
    raw = (high - low) / count
    magnitude = 10 ** math.floor(math.log10(raw))
    step = next(size * magnitude for size in (1, 2, 2.5, 5, 10) if size * magnitude >= raw)
    first = math.floor(low / step) * step
    ticks = [first]
    while ticks[-1] < high - step * 1e-9:
        ticks.append(round(ticks[-1] + step, 10))
    return ticks


def line_chart(
    dates: Sequence[str],
    lines: Iterable[tuple[str, str, Sequence[float]]],
    *,
    height: int = 260,
    area: bool = False,
    label: str,
) -> str:
    """Lines (or one filled area) over dates. ``lines`` holds (name, css colour, values)."""
    width, left, right, top, bottom = 1040, 52, 12, 10, 26
    series = list(lines)
    values = [value for _, _, points in series for value in points]
    ticks = nice_ticks(min(min(values), 0.0), max(max(values), 0.0), 4)
    low, high = ticks[0], ticks[-1]
    inner_width, inner_height = width - left - right, height - top - bottom

    def x(position: int) -> float:
        return left + inner_width * position / max(len(dates) - 1, 1)

    def y(value: float) -> float:
        return top + inner_height * (high - value) / (high - low)

    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{esc(label)}">']
    for tick in ticks:
        css = "base" if tick == 0 else "grid-line"
        parts.append(f'<line class="{css}" x1="{left}" x2="{width - right}" y1="{y(tick):.1f}" y2="{y(tick):.1f}"/>')
        parts.append(f'<text x="{left - 8}" y="{y(tick) + 4:.1f}" text-anchor="end">{percent(tick, 0)}</text>')
    seen: set[str] = set()
    step = max(1, len({day[:7] for day in dates}) // 7)
    months = sorted({day[:7] for day in dates})[1::step]
    for position, day in enumerate(dates):
        month = day[:7]
        if month in months and month not in seen:
            seen.add(month)
            if x(position) < width - 40:
                text = f"{MONTHS[int(month[5:]) - 1]} {month[:4]}"
                parts.append(f'<text x="{x(position):.1f}" y="{height - 6}" text-anchor="middle">{text}</text>')
    for name, color, points in series:
        path = "M" + "L".join(f"{x(index):.1f},{y(value):.1f}" for index, value in enumerate(points))
        if area:
            parts.append(
                f'<path d="{path}L{x(len(points) - 1):.1f},{y(0):.1f}L{x(0):.1f},{y(0):.1f}Z" fill="{color}" opacity=".12"/>'
            )
        parts.append(
            f'<path d="{path}" fill="none" stroke="{color}" stroke-width="2" stroke-linejoin="round" '
            f'stroke-linecap="round"><title>{esc(name)}</title></path>'
        )
    return "".join(parts) + "</svg>"


def heat_color(value: float, limit: float) -> str:
    """Blue for gains and red for losses, fading to the card at zero (safe for colour blindness)."""
    share = min(abs(value) / limit, 1.0) if limit else 0.0
    base = "37,125,224" if value >= 0 else "220,60,61"
    return f"rgba({base},{0.08 + 0.47 * share:.2f})"


def monthly_table(years: list[dict[str, Any]], benchmark: str) -> str:
    known = [abs(value) for year in years for value in year["months"] if value is not None]
    limit = max(known, default=1.0)
    rows = []
    for year in years:
        cells = "".join(
            f'<td style="background:{heat_color(value, limit)}">{percent(value, 1, signed=True)}</td>'
            if value is not None
            else "<td></td>"
            for value in year["months"]
        )
        rows.append(
            f'<tr><th scope="row">{year["year"]}</th>{cells}<td><b>{percent(year["total"], 1, signed=True)}</b></td>'
            f'<td class="muted">{percent(year["benchmark"], 1, signed=True)}</td></tr>'
        )
    head = "".join(f"<th>{name}</th>" for name in MONTHS)
    return (
        f'<div class="scroll"><table class="heat"><thead><tr><th></th>{head}<th>Year</th><th>{esc(benchmark)}</th></tr>'
        f"</thead><tbody>{''.join(rows)}</tbody></table></div>"
    )


def table(headers: Sequence[str], rows: Iterable[Sequence[str]]) -> str:
    head = "".join(f"<th>{esc(name)}</th>" for name in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def card(title: str, body: str, *, subtitle: str = "", half: bool = False) -> str:
    note = f'<p class="muted small">{subtitle}</p>' if subtitle else ""
    return f'<section class="card{" half" if half else ""}"><h2>{esc(title)}</h2>{note}{body}</section>'


def kpi(label: str, value: str, css: str = "") -> str:
    return f'<div class="card"><p class="muted small">{esc(label)}</p><p class="kpi {css}">{value}</p></div>'


def render_report(
    *,
    title: str,
    subtitle: str,
    performance: dict[str, Any],
    risk: dict[str, Any],
    income: dict[str, Any],
    positions: list[Any],
    sectors: dict[str, float],
    demo: bool,
    hide_amounts: bool,
) -> str:
    currency, summary = performance["currency"], performance.get("summary") or {}
    series = performance["series"]
    measured = performance["status"] == "available"
    benchmark = performance["benchmark"]
    sections: list[str] = []

    headline = summary.get("time_weighted_return")
    if hide_amounts or not summary:
        hero = f'<p class="hero {tone(headline)}">{percent(headline, 1, signed=True)}</p>'
        hero += '<p class="muted">time-weighted return for the period</p>'
    else:
        hero = f'<p class="hero">{money(summary["end_value"], currency)}</p>'
        hero += f'<p class="muted">{percent(headline, 1, signed=True)} time-weighted return for the period</p>'

    tiles = [
        kpi("Return per year", percent(summary.get("time_weighted_return_annualized"), 1, signed=True)),
        kpi(f"{benchmark} per year", percent(summary.get("benchmark_return_annualized"), 1, signed=True)),
        kpi("Volatility", percent(summary.get("volatility"))),
        kpi("Sharpe ratio", "n/a" if summary.get("sharpe_ratio") is None else f"{summary['sharpe_ratio']:.2f}"),
        kpi("Largest drawdown", percent(-summary["max_drawdown"]) if summary.get("max_drawdown") is not None else "n/a"),
        kpi("Dividend yield", percent(income["summary"]["portfolio_yield_percent"])),
    ]
    sections.append(f'<div class="kpis">{"".join(tiles)}</div>')

    if measured:
        dates = [row["date"] for row in series]
        lines = [("Portfolio", "var(--accent)", [row["return_percent"] for row in series])]
        keys = '<span><i class="key" style="color:var(--accent)"></i>Portfolio</span>'
        if series[-1]["benchmark_percent"] is not None:
            lines.insert(0, (benchmark, "var(--context)", [row["benchmark_percent"] for row in series]))
            keys += f'<span><i class="key" style="color:var(--context)"></i>{esc(benchmark)} (dividends reinvested)</span>'
        else:
            keys += f"<span>{esc(benchmark)} prices were not available when this report was made.</span>"
        chart = line_chart(dates, lines, label="Cumulative return") + f'<div class="legend">{keys}</div>'
        sections.append(card("Cumulative return", chart, subtitle="Time-weighted, so deposits and withdrawals have no effect."))
        depth = line_chart(
            dates, [("Drawdown", "var(--second)", [row["drawdown_percent"] for row in series])],
            height=170, area=True, label="Drawdown",
        )
        sections.append(card("Drawdown", depth, subtitle="Distance below the previous peak."))
        sections.append(card("Monthly returns", monthly_table(performance["monthly_returns"], benchmark)))
    else:
        reason = performance["data_quality"].get("ledger_status", "missing")
        sections.append(
            card("Returns are withheld", f"<p>The cash ledger is {esc(reason)}, so deposits cannot be told apart from gains. "
                 "Add the Cash Transactions section to your Flex Query and export the full period.</p>")
        )

    if summary and not hide_amounts:
        bridge = performance["value_bridge"]
        names = (("start_value", "Opening value"), ("net_contributions", "Net deposits"), ("market_gain", "Market gains"),
                 ("dividends", "Dividends"), ("interest", "Interest"), ("withholding_tax", "Withholding tax"),
                 ("fees", "Commissions and fees"), ("end_value", "Closing value"))
        rows = [
            (esc(name), f'<span class="{"" if key.endswith("value") else tone(bridge[key])}">'
             f'{money(bridge[key], currency, signed=not key.endswith("value"))}</span>')
            for key, name in names
        ]
        sections.append(card("Where the change came from", table(("", "Amount"), rows), half=True))

    weights = sorted(positions, key=lambda row: -abs(row.portfolio_weight))[:12]
    shares = risk.get("risk_contribution_pct") or {}
    holding_rows = [
        (f"<b>{esc(row.symbol)}</b>", percent(row.portfolio_weight), percent(shares.get(row.symbol)))
        for row in weights
    ]
    sections.append(
        card("Largest holdings", table(("", "Weight", "Share of risk"), holding_rows), half=True,
             subtitle="A holding whose share of risk exceeds its weight adds more than its size suggests.")
    )
    top = max(sectors.values(), default=1.0)
    sector_rows = [
        (esc(name), f'<div class="bar" style="width:{max(value / top * 100, 1):.0f}%;min-width:4px"></div>', percent(value))
        for name, value in sorted(sectors.items(), key=lambda item: -item[1])
    ]
    body = table(("", "", "Share"), sector_rows).replace("<td><div", '<td style="width:55%"><div')
    sections.append(card("Sectors", body, half=True))

    def ratio(name: str) -> str:
        value = risk.get(name)
        return "n/a" if value is None else f"{value:.2f}"

    risk_rows = [
        ("Beta to SPY", ratio("portfolio_beta_spy")),
        ("Sortino ratio", ratio("sortino_ratio")),
        ("Calmar ratio", ratio("calmar_ratio")),
        ("Tracking error", percent(risk.get("tracking_error"))),
        ("Up / down capture", f"{ratio('up_capture')} / {ratio('down_capture')}"),
        ("Ulcer index", ratio("ulcer_index")),
    ]
    if not hide_amounts:
        risk_rows.append(("One-day 95% value at risk", money(risk.get("historical_var_95"), currency)))
        risk_rows.append(("Expected loss beyond it", money(risk.get("historical_es_95"), currency)))
    sections.append(card("Risk", table(("", "Value"), [(esc(name), value) for name, value in risk_rows]), half=True))

    stress = [(esc(item["name"]), percent(item["portfolio_change_pct"], 0)) for item in risk.get("stress_tests", [])]
    if stress:
        sections.append(card("What if", table(("Assumed scenario", "Effect"), stress), half=True))
    if performance.get("drawdowns"):
        depths = [
            (percent(item["depth_percent"]), item["start"], item["bottom"], item["recovered"] or "not yet", str(item["days"]))
            for item in performance["drawdowns"]
        ]
        sections.append(card("Worst drawdowns", table(("Depth", "Start", "Bottom", "Recovered", "Days"), depths)))

    halves = [index for index, section in enumerate(sections) if section.startswith('<section class="card half">')]
    if len(halves) % 2:
        sections[halves[-1]] = sections[halves[-1]].replace("card half", "card", 1)
    label = "Fictional demo data. " if demo else ""
    check = performance.get("broker_check")
    verified = (
        f"Our return for {check['period_start']} to {check['period_end']} is {check['ours_percent']:.2f}%; "
        f"IBKR's own figure is {check['ibkr_percent']:.2f}%. " if check else ""
    )
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>{esc(title)}</title><style>{STYLE}</style></head><body><main>
<h1>{esc(title)}</h1><p class="muted">{esc(subtitle)}</p>{hero}
<div class="grid">{"".join(sections)}</div>
<p class="note">{label}{verified}{"Money amounts were left out of this file. " if hide_amounts else ""}{esc(performance["methodology"])}</p>
<p class="note">Made with <a href="{PROJECT_URL}">IBKR Portfolio Analyzer</a>, which runs on your own computer.
Not investment advice.</p></main></body></html>"""


def build_report(*, account_id: str = "all", hide_amounts: bool = False, benchmark: str = "SPY") -> str:
    """Render the report for whatever portfolio the app is currently connected to."""
    from fastapi.encoders import jsonable_encoder

    from app.api.auth_deps import get_current_principal
    from app.api.deps import get_broker_adapter
    from app.api.routes.portfolio import (
        _resolve_account_data,
        get_advanced_portfolio_risk,
        income_report,
        performance_report,
    )
    from app.core.config import settings
    from app.services.risk.portfolio_risk import analyze_portfolio_risk

    adapter, principal = get_broker_adapter(), get_current_principal()
    summary, positions = _resolve_account_data(adapter, account_id, principal)
    performance = performance_report(account_id, "all", benchmark, adapter, principal)
    risk = jsonable_encoder(get_advanced_portfolio_risk(account_id, adapter, principal))
    demo = settings.broker_mode == "mock_ibkr_readonly"
    accounts = adapter.get_accounts()
    names = "" if hide_amounts else ", ".join(item.account_alias for item in accounts if account_id in {"all", item.id})
    first, last = performance.get("period_start"), performance.get("period_end")
    span = f"{first} to {last}" if first else date.today().isoformat()
    return render_report(
        title="Portfolio report" + (" (demo)" if demo else ""),
        subtitle=" · ".join(part for part in (names, span) if part),
        performance=performance,
        risk=risk.get("result", risk),
        income=income_report(account_id, adapter, principal),
        positions=positions,
        sectors=analyze_portfolio_risk(summary, positions).sector_exposure,
        demo=demo,
        hide_amounts=hide_amounts,
    )


def write_report(
    *, flex_files: list[Path], output: Path, hide_amounts: bool, overwrite: bool, benchmark: str = "SPY"
) -> Path:
    from app.core.config import settings
    from app.core.desktop_bootstrap import bootstrap_desktop_persistence
    from app.services.broker.flex_statement import FlexParseError
    from app.services.broker.flex_store import import_flex_report

    if output.exists() and not overwrite:
        raise SystemExit(f"{output} already exists. Pass --force to replace it.")
    missing = [str(path) for path in flex_files if not path.is_file()]
    if missing:
        raise SystemExit(f"File not found: {', '.join(missing)}")
    bootstrap_desktop_persistence()
    for path in flex_files:
        try:
            results = import_flex_report(path.read_bytes())
        except FlexParseError as exc:
            raise SystemExit(f"{path}: {exc}") from exc
        for account in results:
            for note in [*account.warnings, *(f"Missing section: {name}" for name in account.missing_sections)]:
                print(f"{account.account_id}: {note}")
    if flex_files:
        settings.broker_mode = "flex_readonly"
    output.write_text(build_report(hide_amounts=hide_amounts, benchmark=benchmark.upper()), encoding="utf-8")
    return output
