"""Build the static demo site published to GitHub Pages.

Every figure comes from this checkout's real analytics engine run on the
fictional mock IBKR account and a seeded synthetic return series. No IBKR
account, API key or network request is used, and the output contains no
JavaScript and no external resources.

    python scripts/build_pages_site.py --output _site
"""
from __future__ import annotations

import argparse
import math
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = ROOT / "ai-portfolio-intelligence" / "apps" / "api"
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(API))
from pages_kit import (  # noqa: E402
    bar, build_info, cards, esc, line_chart, money, page, pill, table, write,
)

REPO = "https://github.com/RyanYang053/ibkr-portfolio-analyzer"
RISK_FREE = 0.04
NAV = 1_000_000.0
SEED = 2026


def reference_metrics(portfolio, benchmark):
    """Independent numpy/scipy recomputation, same definitions as tests/test_risk_metrics_reference.py."""
    import numpy as np
    from scipy import stats

    rf_daily = (1.0 + RISK_FREE) ** (1.0 / 252) - 1.0
    excess = portfolio - rf_daily
    active = portfolio - benchmark
    downside = np.minimum(excess, 0.0)
    wealth = np.cumprod(1.0 + portfolio)
    peak = np.maximum.accumulate(np.maximum(wealth, 1.0))
    sigma = portfolio.std(ddof=1)
    z95 = stats.norm.ppf(0.95)
    losses = np.sort(-portfolio)
    var_index = math.ceil(0.95 * len(losses)) - 1
    regression = stats.linregress(benchmark - rf_daily, excess)
    return {
        "volatility": sigma * math.sqrt(252) * 100.0,
        "sharpe_ratio": math.sqrt(252) * excess.mean() / excess.std(ddof=1),
        "sortino_ratio": math.sqrt(252) * excess.mean() / math.sqrt((downside**2).mean()),
        "max_drawdown": ((peak - wealth) / peak).max() * 100.0,
        "portfolio_beta_spy": np.cov(portfolio, benchmark, ddof=1)[0, 1] / benchmark.var(ddof=1),
        "tracking_error": active.std(ddof=1) * math.sqrt(252) * 100.0,
        "information_ratio": math.sqrt(252) * active.mean() / active.std(ddof=1),
        "jensens_alpha": ((1.0 + regression.intercept) ** 252 - 1.0) * 100.0,
        "value_at_risk_95": NAV * max(0.0, z95 * sigma - portfolio.mean()),
        "conditional_var_95": NAV * max(0.0, stats.norm.pdf(z95) / 0.05 * sigma - portfolio.mean()),
        "historical_var_95": NAV * losses[var_index],
        "historical_es_95": NAV * losses[var_index:].mean(),
        "tail_ratio": abs(np.percentile(portfolio, 95)) / abs(np.percentile(portfolio, 5)),
    }


METRIC_LABELS = [
    ("volatility", "Annualized volatility", "%"),
    ("sharpe_ratio", "Sharpe ratio", ""),
    ("sortino_ratio", "Sortino ratio", ""),
    ("max_drawdown", "Max drawdown", "%"),
    ("portfolio_beta_spy", "Beta vs benchmark", ""),
    ("jensens_alpha", "Jensen's alpha (annual)", "%"),
    ("tracking_error", "Tracking error", "%"),
    ("information_ratio", "Information ratio", ""),
    ("value_at_risk_95", "Parametric VaR 95% (1 day, on 1M)", "$"),
    ("conditional_var_95", "Parametric ES 95% (1 day, on 1M)", "$"),
    ("historical_var_95", "Historical VaR 95% (1 day, on 1M)", "$"),
    ("historical_es_95", "Historical ES 95% (1 day, on 1M)", "$"),
    ("tail_ratio", "Tail ratio", ""),
]


def fmt_metric(value, unit):
    if unit == "%":
        return f"{float(value):.2f}%"
    if unit == "$":
        return f"{float(value):,.0f}"
    return f"{float(value):.3f}"


def build(out: Path) -> None:
    import numpy as np

    from app.services.broker.mock_ibkr import MockIBKRAdapter
    from app.services.risk.advanced_risk import _historical_metrics, _stress_tests
    from app.services.risk.portfolio_risk import analyze_portfolio_risk

    sha, when = build_info(ROOT)
    adapter = MockIBKRAdapter()
    accounts = adapter.get_accounts()
    main_account = accounts[0]
    summary = adapter.get_account_summary(main_account.id)
    positions = sorted(adapter.get_positions(main_account.id), key=lambda p: p.market_value, reverse=True)
    risk = analyze_portfolio_risk(summary, positions)
    scenarios, excluded = _stress_tests(positions, summary, float(summary.net_liquidation))
    ccy = summary.base_currency
    body = ""

    body += '<h2 id="overview">Portfolio at a glance</h2>'
    body += f'<p>The fictional <b>{esc(main_account.account_alias)}</b> from the built-in mock broker, analyzed by the same risk engine the app uses.</p>'
    body += cards([
        ("Net liquidation", money(summary.net_liquidation, ccy, 0), f"{len(positions)} positions"),
        ("Cash", f"{risk.cash_percent:.1f}%", money(summary.cash, ccy, 0)),
        ("Unrealized P&L", money(summary.total_unrealized_pnl, ccy, 0), ""),
        ("Risk score", f"{risk.risk_score:.1f} / 100", "higher = riskier"),
        ("Concentration (HHI)", f"{risk.herfindahl_concentration_score:.3f}", risk.herfindahl_concentration_label),
        ("Top 5 share", f"{risk.top_5_concentration:.1f}%", "of invested value"),
    ])

    body += '<h2 id="holdings">Holdings</h2>'
    top_weight = max((float(p.portfolio_weight) for p in positions), default=1.0) or 1.0
    body += table(
        ["Symbol", "Name", "Quantity", "Value", "Unrealized P&L", "Weight", ""],
        [(p.symbol, p.company_name, f"{p.quantity:g}", money(p.market_value), money(p.unrealized_pnl), f"{p.portfolio_weight:.2f}%", bar(float(p.portfolio_weight) / top_weight))
         for p in positions],
        numeric=(2, 3, 4, 5),
    )

    body += '<h2 id="exposure">Sector exposure and policy alerts</h2>'
    body += table(
        ["Sector", "Gross exposure", ""],
        [(sector, f"{weight:.1f}%", bar(weight / 100)) for sector, weight in sorted(risk.sector_exposure.items(), key=lambda kv: -kv[1])],
        numeric=(1,),
    )
    alerts = [a for a in risk.alerts if a.alert_type != "exposure_methodology"]
    if alerts:
        tone = {"high": "bad", "medium": "warn"}
        body += table(["Severity", "Alert"], [(("html", pill(a.severity, tone.get(a.severity, "good"))), a.message) for a in alerts])

    body += '<h2 id="stress">Stress scenarios</h2><p>Assumption-based shocks applied position by position. They are illustrations, not forecasts or historical replays.</p>'
    body += table(
        ["Scenario", "Assumption", "Portfolio change", "Estimated loss"],
        [(s.name.replace("Illustrative ", "").capitalize(), s.description.split(" Assumption-based")[0], f"{s.portfolio_change_pct:+.1f}%", money(s.estimated_loss, ccy, 0)) for s in scenarios],
        numeric=(2, 3),
    )
    if excluded:
        body += f'<p>Excluded for missing FX: {esc(", ".join(sorted(set(excluded))))}.</p>'

    rng = np.random.default_rng(SEED)
    benchmark = rng.normal(0.0004, 0.010, 252)
    portfolio = 0.0001 + 1.1 * benchmark + rng.normal(0.0, 0.005, 252)
    engine = _historical_metrics(list(portfolio), list(benchmark), RISK_FREE, NAV)
    reference = reference_metrics(portfolio, benchmark)
    rows, worst = [], 0.0
    for key, label, unit in METRIC_LABELS:
        got, want = float(engine[key]), float(reference[key])
        rel = abs(got - want) / max(abs(want), 1e-12)
        worst = max(worst, rel)
        ok = math.isclose(got, want, rel_tol=1e-9, abs_tol=1e-9)
        rows.append((label, fmt_metric(got, unit), fmt_metric(want, unit), f"{rel:.1e}", ("html", pill("match") if ok else pill("mismatch", "bad"))))
        if not ok:
            raise SystemExit(f"{key}: engine {got} differs from the independent reference {want}")
    body += '<h2 id="verified">Verified risk math</h2>'
    body += (f'<p>A seeded synthetic year of daily returns (seed {SEED}) run through the app\'s risk engine, next to an independent '
             'recomputation with numpy and scipy. The build fails if any metric differs by more than one part in a billion. '
             'The test suite runs the same check on every commit.</p>')
    growth, level = [("day 0", 100.0)], 100.0
    for i, r in enumerate(portfolio, start=1):
        level *= 1 + float(r)
        growth.append((f"day {i}", level))
    body += line_chart(growth, label="Growth of 100 on the synthetic series")
    body += table(["Metric", "Analyzer engine", "numpy / scipy", "Relative difference", ""], rows, numeric=(1, 2, 3))
    body += f'<p>Largest relative difference: {esc(f"{worst:.1e}")}.</p>'

    other = [a for a in accounts[1:]]
    if other:
        body += '<h2 id="accounts">Every account, kept in its own currency</h2><p>Accounts are never silently converted. Consolidated USD/CAD totals use live FX in the full app.</p>'
        rows = []
        for account in accounts:
            s = adapter.get_account_summary(account.id)
            r = analyze_portfolio_risk(s, adapter.get_positions(account.id))
            rows.append((account.account_alias, s.base_currency, money(s.net_liquidation), money(s.cash), f"{r.risk_score:.1f}", r.herfindahl_concentration_label))
        body += table(["Account", "Currency", "Net liquidation", "Cash", "Risk score", "Concentration"], rows, numeric=(2, 3, 4))

    body += '<h2 id="try">Run the full app</h2><p>This page is a static slice. The complete dashboard (performance, attribution, tax lots, optimizer, AI research) runs locally in demo mode with one command.</p>'
    body += "<pre><code>" + esc(
        f"git clone {REPO}.git\ncd ibkr-portfolio-analyzer\npython -m venv .venv && source .venv/bin/activate\n"
        "pip install -r ai-portfolio-intelligence/apps/api/requirements.txt\n"
        "python ai-portfolio-intelligence/scripts/run_browser_demo.py   # needs Node.js 20+"
    ) + "</code></pre>"

    with tempfile.TemporaryDirectory(prefix="analyzer-pages-") as tmp:
        report = Path(tmp) / "report.html"
        done = subprocess.run([sys.executable, str(ROOT / "scripts" / "demo.py"), "--output", str(report), "--force"],
                              cwd=ROOT, capture_output=True, text=True, timeout=300)
        if done.returncode != 0:
            raise SystemExit("scripts/demo.py failed:\n" + done.stdout + done.stderr)
        report_html = report.read_text(encoding="utf-8")

    hero = (
        "<h1>IBKR Portfolio Analyzer</h1>"
        '<p class="lead">Institutional-grade risk and performance analytics for your Interactive Brokers portfolio. '
        "Local-first, read-only by design, and every formula is checked against an independent reference.</p>"
        '<div class="actions">'
        f'<a class="btn primary" href="{REPO}">View on GitHub</a>'
        f'<a class="btn" href="{REPO}/releases/latest">Latest release</a>'
        '<a class="btn" href="#try">Run the full app</a>'
        '<a class="btn" href="report.html">One-page report</a></div>'
        '<div class="chips"><span class="chip">Fictional demo account</span><span class="chip">No order methods</span>'
        f'<span class="chip">Built from commit {esc(sha)} on {esc(when)}</span></div>'
    )
    toc = [("overview", "Overview"), ("holdings", "Holdings"), ("exposure", "Exposure"), ("stress", "Stress"),
           ("verified", "Verified math"), ("accounts", "Accounts"), ("try", "Run it")]
    footer = (
        f'<p>Every figure on this page was computed during the build by <a href="{REPO}">this repository</a>\'s analytics engine. '
        "The account and returns are fictional, and nothing here is investment advice.</p>"
        f'<p>MIT License · <a href="{REPO}/issues">Report an issue</a></p>'
    )
    out.mkdir(parents=True, exist_ok=True)
    write(out / "index.html", page(
        title="IBKR Portfolio Analyzer: live demo", description="Local-first, read-only IBKR portfolio analytics. Demo on a fictional account.",
        kicker="LIVE DEMO · FICTIONAL DATA", hero=hero, toc=toc, body=body, footer=footer,
    ))
    write(out / "report.html", report_html)
    (out / ".nojekyll").write_text("", encoding="utf-8")
    print(f"Site: {(out / 'index.html').resolve()}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=Path("_site"), help="directory to write (default: _site)")
    build(parser.parse_args().output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
