# How the figures are calculated

One rule comes first: **a figure that cannot be calculated properly is left blank, with the reason.**

## Returns

- **Time-weighted return** links the return of each interval between account values, so deposits do not affect it. A
  deposit inside an interval is weighted by its date (Modified Dietz).
- **Your own return** is the money-weighted return (XIRR): the yearly rate that explains the final value given when you
  added money.
- Returns need the full cash ledger. If your reports do not cover a period, returns for it are withheld, because a
  deposit would look like a gain.
- **Benchmarks** include reinvested dividends. Each account date uses the latest benchmark close on or before it.
- **Checked against IBKR:** when a report contains *Change in NAV* with a time-weighted return, the app calculates the
  same period and shows both.
- **Several accounts** are combined by converting each day's values at that day's exchange rate and adding them up before
  any return is calculated.

## Risk

Daily returns, 252 trading days a year, sample statistics. At least 20 returns are needed.

| Figure | Meaning |
| --- | --- |
| Volatility | Standard deviation of daily returns, per year |
| Sharpe, Sortino | Return above the risk-free rate for each unit of volatility, or of downward volatility. The rate is 0% unless you set `RISK_FREE_RATE_ANNUAL`. |
| Beta | Slope against SPY's total return |
| Bad day | Historical value at risk: 95% of days were better |
| Worst days | Average loss on the worst 5% of days |
| Share of risk | Weight times covariance with the portfolio. Shorts count negatively, so a hedge lowers risk. |
| Style | Regression on growth, value, momentum and low-volatility funds, on top of the market |
| What if | Fixed assumed shocks for each asset type. Not a forecast. |

A fund is not treated as a single stock, so an index fund does not trigger the single-stock limit.

## Income

Received amounts come from the ledger, converted at the exchange rate of the payment date. Expected income is the
dividends per share of the last 12 months times the shares you hold now. It does not predict changes.

## Taxes

An estimate for planning, not a tax form.

- **United States:** lots are matched first in, first out. A lot becomes long-term the day after its first anniversary.
  Wash sales within 30 days defer the matching part of the loss into the replacement lot.
- **Canada:** average cost (ACB) in CAD at the exchange rate of each trade, with the superficial-loss rule.
- **Harvesting:** a loss is marked as blocked if any of your accounts bought the same ticker in the last 30 days. The app
  does not judge whether two different funds are "substantially identical", and it does not see accounts elsewhere.

## Closed trades

Matched first in, first out within each account, after commissions, long and short. Gains are converted at the exchange
rate of the closing date. This view ignores tax rules, so it can differ from the Taxes page.

## Rebalancing

Whole shares at the latest price. Sales come first, then the available cash goes to the holdings furthest below target
until no purchase brings one closer. With *Only buy*, nothing is sold.

## Where data comes from

| Data | Source |
| --- | --- |
| Holdings, values, transactions | Your Flex reports, or IB Gateway |
| Prices, news, fundamentals | Yahoo Finance |
| Exchange rates | Your Flex reports, then Yahoo Finance |
| Sectors and industries | [FinanceDatabase](https://github.com/JerBouma/FinanceDatabase), included with the app |

## Sharing a report

**Performance → Report** saves one HTML file with charts. It opens offline, runs no scripts and requests nothing. With
*Leave out money amounts*, amounts are not in the file at all. You can also make it without opening the app:

```bash
python start.py report flex-2024.xml flex-2025.xml --hide-amounts --open
```

## How this is tested

- [Reference tests](../ai-portfolio-intelligence/apps/api/tests/test_risk_metrics_reference.py) recompute the risk
  figures with separate numpy and scipy code and require agreement to 1e-9.
- [Round-trip tests](../ai-portfolio-intelligence/apps/api/tests/test_flex_statement.py) write a known portfolio as Flex
  files, import them in pieces and out of order, and expect the same figures.
- [Property tests](../ai-portfolio-intelligence/apps/api/tests/test_insight_reports.py) try thousands of generated cases,
  for example that a rebalancing plan never spends more than there is.
- [Regression tests](../ai-portfolio-intelligence/apps/api/tests/test_calculation_regressions.py) keep every calculation
  bug found so far from returning.
