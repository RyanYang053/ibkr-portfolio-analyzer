# Connect your IBKR account

[简体中文](connect-ibkr.zh-CN.md)

The app reads **Activity Flex Queries**, reports that IBKR creates for you. Setting one up takes about five minutes, once.
Menu names differ a little between IBKR regions and change now and then.

## 1. Create the query

1. Sign in to the IBKR **Client Portal** in your browser.
2. Open **Reporting** (or **Performance & Reports**) and choose **Flex Queries**.
3. Next to **Activity Flex Query**, press **+**. Give it a name such as `Portfolio Analyzer`.
4. Add these sections. In each one, press **Select All** so no column is missing.

   | Section | Used for |
   | --- | --- |
   | Account Information | Account name and base currency |
   | Net Asset Value (NAV) in Base | Value history and returns |
   | Open Positions | Holdings |
   | Trades (level: Executions) | Lots, taxes, closed trades |
   | Cash Transactions (level: Detail) | Deposits, dividends, interest, withheld tax, fees |
   | Transfers | Shares or cash moved between brokers |
   | Corporate Actions | Splits |
   | Change in NAV | IBKR's own return, to compare with ours |

5. **Delivery configuration:** format **XML**, period **Last 365 Calendar Days**.
6. **General configuration:** set **Include Currency Rates** to **Yes**.
7. Press **Continue**, then **Create**.

If a section is missing, the import says which one and what will not work.

## 2. Import it

Run the query with the arrow next to its name and download the XML file. Start the app and drop the file on the page:

```bash
python start.py
```

**More history:** one report covers up to 365 days. Run the query again with a custom date range for each earlier year and
import every file. The order does not matter, and importing a file twice does no harm.

## 3. Optional: update with one click

1. On the same IBKR page, open **Flex Web Service Configuration**, switch it on and generate a token. It can last from
   6 hours to 1 year.
2. Press the **ⓘ** next to your query and copy the **Query ID**.
3. In the app, open **Settings** and enter both under *Sync with the Flex Web Service*.

The token can download reports and nothing else. It is kept in your computer's keychain. Where there is no keychain, such
as in Docker, set the environment variables `IBKR_FLEX_TOKEN` and `IBKR_FLEX_QUERY_ID` instead.

IBKR updates Flex data once a day, after the US market closes.

## 4. Optional: live prices from IB Gateway or TWS

1. Start IB Gateway or TWS on this computer and sign in.
2. In its settings, open **API → Settings**, enable socket clients and keep **Read-Only API** ticked.
3. In the app, open **Settings** and connect. The port is 4001 for Gateway, 7496 for TWS, and 4002 or 7497 for paper
   trading.

This adds current positions and prices. The history behind returns, income and taxes still comes from Flex reports.

## If something goes wrong

| Message or symptom | What helps |
| --- | --- |
| "Sections missing from the Flex Query" | Edit the query, add the section with all columns, run it again. |
| Returns are withheld | The file has no *Cash Transactions* or no *Net Asset Value* for the period. |
| "Some sales have no matching purchase" | Import the years in which you bought the shares. |
| Token refused | It has expired or was replaced. Generate a new one and save it in Settings. |
| A holding has no price history | Yahoo Finance does not know that ticker. The value from IBKR is still right. |

A report that imports wrongly is worth an [issue](https://github.com/RyanYang053/ibkr-portfolio-analyzer/issues/new/choose).
Please replace account numbers and amounts before you attach anything.
