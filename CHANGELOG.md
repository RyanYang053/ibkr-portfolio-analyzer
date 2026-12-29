# Changelog

## 1.0.0

The first release. If you ran an earlier copy from source, your data in the desktop data folder is kept.

### New

- **A new app.** Eleven pages replace 33: Overview, Performance, Holdings, Risk, Income, Taxes, Trades, Rebalance,
  Watchlist, Assistant and Settings. Light and dark mode, a phone layout, English and Simplified Chinese, a command
  palette, hidden amounts, CSV export, and charts with tooltips, keyboard access and a table view.
- **One command to start:** `python start.py`, with `--demo` for a fictional portfolio that works offline. Also a container
  image and an installable package.
- **Flex reports import properly:** drop in one or more XML files, or sync with a token. History joins up across files,
  and IBKR's own return is shown next to ours.
- **Performance report** with benchmark, monthly returns, drawdowns, rolling volatility and beta, and where the change came
  from. A one-page HTML report to share, with or without amounts.
- **Taxes:** realized gains by year, lots with days to long-term, losses to harvest with a 30-day check across accounts.
- **Trades:** win rate, profit factor, holding periods and the whole ledger.
- **Rebalance:** whole-share trades for target weights, with new money, without sales, or with a drift band.
- **Income:** monthly dividends, expected income, yield on cost.
- **Assistant** that answers without an AI model, or with Ollama, OpenAI-compatible services, Claude or Gemini. Amounts are
  sent to a cloud model only if you allow it.
- **MCP server** with six read-only tools.
- Encrypted backups, and a command to restore them.
- An online demo that runs the real interface.

### Fixed calculations

- Real Flex XML files were not recognized. Withdrawals counted as deposits, withheld tax as dividends, and interest paid as
  income.
- Risk shares were assigned to the wrong holdings, and short positions counted as added risk.
- The ulcer index was overstated, capture ratios grew with the length of history, recovery time repeated the drawdown
  length, and the "filtered historical" value at risk was not filtered.
- Canadian average cost ignored earlier sales; US wash sales disallowed the whole loss instead of the replaced part.
- Option contracts were valued without their multiplier, and an option probability was made up.
- Every fund was classified as Technology. 14,000 securities now have a sector.
- Toronto listings were priced as US companies with the same ticker.
- The CVaR optimizer stopped before it had solved the problem.
- "All accounts" had no analytics. It now has all of them.

### Fixed elsewhere

- The demo needed the internet and showed errors without it.
- Notes and AI reports were copied into the source folder.
- An encrypted backup left a readable copy next to it.
- File names could be steered outside the data folder by an account id in an imported file or by a backup label.
- Simultaneous first requests could fail; watchlist entries could share an id.
- AI reports could not be saved, and an AI key could not be set in the installed app.
- The installed desktop app lacked the sector data, and on Windows its engine stopped two seconds after the start.

### Removed

- Pages without real data or with duplicate purpose: Markets, Decision Center, Trade Plans, Plan, Monitoring, Screener,
  Methodologies, Audit and others. Their API routes still exist and are experimental.
