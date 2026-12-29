<h1 align="center">
  <img src="ai-portfolio-intelligence/apps/web/public/icon.svg" width="72" alt=""><br>
  IBKR Portfolio Analyzer
</h1>

<p align="center">
  <b>How is your Interactive Brokers portfolio really doing?</b><br>
  Returns, risk, dividends, taxes and rebalancing, calculated on your own computer. It can read, never trade.
</p>

<p align="center">
  <a href="https://ryanyang053.github.io/ibkr-portfolio-analyzer/"><b>Live demo</b></a> ·
  <a href="#start-in-two-minutes">Start</a> ·
  <a href="docs/connect-ibkr.md">Connect IBKR</a> ·
  <a href="docs/ai-and-mcp.md">AI and MCP</a> ·
  <a href="docs/calculations.md">The maths</a> ·
  <a href="README.zh-CN.md">简体中文</a>
</p>

<p align="center">
  <a href="https://github.com/RyanYang053/ibkr-portfolio-analyzer/actions/workflows/ci.yml"><img src="https://github.com/RyanYang053/ibkr-portfolio-analyzer/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-0d9488" alt="MIT license"></a>
  <img src="https://img.shields.io/badge/python-3.12%20to%203.14-0d9488" alt="Python 3.12 to 3.14">
  <a href="https://github.com/RyanYang053/ibkr-portfolio-analyzer/stargazers"><img src="https://img.shields.io/github/stars/RyanYang053/ibkr-portfolio-analyzer?color=0d9488" alt="GitHub stars"></a>
</p>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/overview-dark.webp">
  <img src="docs/assets/overview-light.webp" alt="Overview page: portfolio value, return against SPY, a map of the holdings and things worth a look">
</picture>

<p align="center"><sub>Every picture on this page shows the fictional demo portfolio.</sub></p>

## Start in two minutes

You need [Python](https://www.python.org/downloads/) 3.12 or newer and [Node.js](https://nodejs.org) 20 or newer.

```bash
git clone https://github.com/RyanYang053/ibkr-portfolio-analyzer.git
```

```bash
cd ibkr-portfolio-analyzer
```

```bash
python start.py --demo
```

Your browser opens with a fictional portfolio that works offline. When you are ready for your own, run `python start.py`
and drop in a report from IBKR. [The guide](docs/connect-ibkr.md) takes about five minutes.

<details>
<summary><b>With Docker</b></summary>

```bash
docker compose run --rm --service-ports app --demo
```

For your own portfolio, start it and open the link it prints:

```bash
docker compose up
```

</details>

## What it answers

| | |
| --- | --- |
| **Am I beating the market?** Time-weighted and money-weighted return against any benchmark, monthly returns, drawdowns, and how much of the change was deposits, markets, dividends or fees. | <img src="docs/assets/performance.webp" alt="Performance page" width="520"> |
| **What could hurt me?** Which holdings carry the risk compared with their weight, what a bad day costs, stress scenarios, correlations, and alerts at limits you set. | <img src="docs/assets/risk.webp" alt="Risk page" width="520"> |
| **What about taxes?** Realized gains by year, losses you could harvest with a 30-day repurchase check across accounts, days until a lot is long-term. US lots with wash sales, or Canadian average cost. | <img src="docs/assets/taxes.webp" alt="Taxes page" width="520"> |
| **What should I buy with new money?** Set target weights and get whole-share trades, with or without selling. You place them yourself. | <img src="docs/assets/rebalance.webp" alt="Rebalance page" width="520"> |

Also: dividend income and yield on cost, win rate and profit factor of closed trades, a page for each holding with your
trades on the chart and your reasons for owning it, a watchlist with target prices, several accounts and currencies in
one view, CSV export everywhere, light and dark mode, a phone layout, English and Chinese.

## Private by design

- **It cannot trade.** The code has no function that places an order, and tests fail if one is added.
- **No account, no cloud, no tracking.** Your data is a file on your computer. The app listens only there and opens only
  with a start link that changes on every launch.
- **Your IBKR password is never needed.** You import a report, or use a token that can only download reports.
- **You see what goes out.** Ticker symbols go to Yahoo Finance for prices, news and exchange rates. Nothing goes to an
  AI service unless you connect one, and money amounts only if you allow it.

One click hides all amounts, and a [one-page report](docs/calculations.md#sharing-a-report) with percentages only is safe to post.

## Why trust the numbers

- When a Flex report contains IBKR's own return, the app shows both figures side by side.
- Risk figures are recomputed in tests with independent numpy and scipy code; accounting rules are tested with thousands
  of generated cases. More than 800 tests run on every change.
- Missing data gives a blank and a reason, never a guess. If deposits are unknown, returns are withheld.

[How each figure is calculated](docs/calculations.md)

## Ask your portfolio

The built-in assistant answers from the calculated figures, even without an AI model. Connect Ollama to keep everything
on your computer, or OpenAI, Claude, Gemini and compatible services.

The app is also an [MCP server](docs/ai-and-mcp.md) with read-only tools, so Claude, Cursor and other AI apps can use the
same figures:

```bash
python start.py mcp --demo
```

## Good to know

- Prices and news come from Yahoo Finance's public pages. They can be delayed or unavailable.
- Tax figures are estimates for planning. They do not replace a tax form or an adviser.
- The [desktop app](docs/development.md#desktop-app) builds from source. There are no signed installers yet.

## Contributing

Bug reports and pull requests are welcome, especially Flex reports that import wrongly (please replace the figures first).
[CONTRIBUTING.md](CONTRIBUTING.md) explains the setup, [docs/development.md](docs/development.md) the code.

If the project is useful to you, a star helps others find it.

<sub>[MIT license](LICENSE). Not affiliated with Interactive Brokers. Not investment, tax or legal advice.</sub>
