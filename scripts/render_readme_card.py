"""Render docs/assets/demo-card.svg from the mock broker adapter and the real risk engine.

Pure Python (no browser, no network). The numbers in the README image are therefore
exactly what the analytics engine computes for the fictional demo account:

    python scripts/render_readme_card.py
"""
from __future__ import annotations

import argparse
import html
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "docs" / "assets" / "demo-card.svg"
PALETTE = ["#4c8dff", "#36c2a3", "#f2b84b", "#e86f6f", "#a58cff", "#5cc8ff", "#9aa8bd"]


def esc(value) -> str:
    return html.escape(str(value), quote=True)


def render(account_id: str = "MOCK-001") -> str:
    sys.path.insert(0, str(ROOT / "ai-portfolio-intelligence" / "apps" / "api"))
    from app.services.broker.mock_ibkr import MockIBKRAdapter
    from app.services.risk.portfolio_risk import analyze_portfolio_risk

    adapter = MockIBKRAdapter()
    summary = adapter.get_account_summary(account_id)
    positions = sorted(adapter.get_positions(account_id), key=lambda p: p.market_value, reverse=True)
    risk = analyze_portfolio_risk(summary, positions)

    width, height = 960, 440
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
        'font-family="-apple-system,Segoe UI,Helvetica,Arial,sans-serif" role="img" '
        'aria-label="Portfolio Analyzer demo snapshot generated from fictional fixture data">',
        f'<rect width="{width}" height="{height}" rx="16" fill="#0f1828"/>',
        '<text x="32" y="44" fill="#e6edf7" font-size="22" font-weight="700">Portfolio Analyzer · demo snapshot</text>',
        '<text x="32" y="68" fill="#8ea3bf" font-size="13">Fictional fixture account, computed by the real risk engine. Not a performance claim.</text>',
    ]

    # KPI tiles
    kpis = [
        ("Net liquidation", f"{summary.base_currency} {summary.net_liquidation:,.0f}"),
        ("Unrealized P&L", f"{summary.total_unrealized_pnl:+,.0f}"),
        ("Risk score", f"{risk.risk_score:.0f} / 100"),
        (f"HHI · {risk.herfindahl_concentration_label.split()[0]}", f"{risk.herfindahl_concentration_score:.3f}"),
    ]
    tile_w = (width - 64 - 3 * 16) / 4
    for i, (label, value) in enumerate(kpis):
        x = 32 + i * (tile_w + 16)
        parts.append(f'<rect x="{x:.1f}" y="88" width="{tile_w:.1f}" height="72" rx="10" fill="#17243a" stroke="#2b3d58"/>')
        parts.append(f'<text x="{x + 14:.1f}" y="114" fill="#8ea3bf" font-size="12">{esc(label)}</text>')
        parts.append(f'<text x="{x + 14:.1f}" y="144" fill="#e6edf7" font-size="20" font-weight="700">{esc(value)}</text>')

    # Holdings bars (left)
    parts.append('<text x="32" y="196" fill="#c9d6e8" font-size="14" font-weight="600">Top holdings (invested weight)</text>')
    top = positions[:6]
    max_weight = max((float(p.portfolio_weight) for p in top), default=1.0) or 1.0
    for i, position in enumerate(top):
        y = 212 + i * 30
        bar = 300 * float(position.portfolio_weight) / max_weight
        colour = "#e86f6f" if position.is_speculative else PALETTE[0]
        parts.append(f'<text x="32" y="{y + 15}" fill="#e6edf7" font-size="13">{esc(position.symbol)}</text>')
        parts.append(f'<rect x="96" y="{y + 3}" width="{bar:.1f}" height="16" rx="4" fill="{colour}"/>')
        parts.append(f'<text x="{96 + bar + 8:.1f}" y="{y + 15}" fill="#8ea3bf" font-size="12">{float(position.portfolio_weight):.1f}%</text>')

    # Sector exposure (right)
    parts.append('<text x="500" y="196" fill="#c9d6e8" font-size="14" font-weight="600">Sector exposure (gross)</text>')
    sectors = sorted(risk.sector_exposure.items(), key=lambda item: -item[1])
    x = 500.0
    bar_width = width - 32 - 500
    for i, (_sector, weight) in enumerate(sectors):
        seg = bar_width * weight / 100.0
        parts.append(f'<rect x="{x:.1f}" y="212" width="{max(seg, 0.5):.1f}" height="22" fill="{PALETTE[i % len(PALETTE)]}"/>')
        x += seg
    for i, (sector, weight) in enumerate(sectors[:6]):
        y = 256 + i * 24
        parts.append(f'<rect x="500" y="{y - 11}" width="12" height="12" rx="2" fill="{PALETTE[i % len(PALETTE)]}"/>')
        parts.append(f'<text x="520" y="{y}" fill="#e6edf7" font-size="13">{esc(sector)} · {weight:.1f}%</text>')

    alerts = [a for a in risk.alerts if a.alert_type != "exposure_methodology"]
    parts.append(
        f'<text x="32" y="{height - 22}" fill="#f2b84b" font-size="13">{len(alerts)} policy alerts · '
        'read-only · no order submission · data stays on your device</text>'
    )
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render(), encoding="utf-8")
    print(f"Wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
