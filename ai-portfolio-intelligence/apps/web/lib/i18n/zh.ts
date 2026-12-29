/** Simplified Chinese. The key is the English text; tests/i18n.test.mjs reports missing ones. */
export const zh: Record<string, string> = {
  // Navigation
  Overview: "总览", Performance: "业绩", Holdings: "持仓", Risk: "风险", Income: "收入", Taxes: "税务", Tools: "工具", Trades: "交易",
  Rebalance: "再平衡", Watchlist: "自选", Assistant: "助手", Settings: "设置", More: "更多", Pages: "页面", "Main pages": "主要页面",
  Page: "页面", Search: "搜索", "Search pages and holdings": "搜索页面和持仓", Results: "结果", "Nothing found": "没有找到",
  "Look up {symbol}": "查看 {symbol}", Ticker: "代码", "Open menu": "打开菜单", "Close menu": "关闭菜单", "Skip to content": "跳到内容",
  "Hide amounts": "隐藏金额", "Switch theme": "切换主题", "Demo data": "演示数据", Account: "账户", "All accounts": "全部账户",
  "Read-only. Cannot place orders.": "只读，无法下单。", Loading: "加载中", "Try again": "重试", Close: "关闭", Cancel: "取消", Save: "保存", Saved: "已保存",
  Delete: "删除", Add: "添加", Send: "发送", Filter: "筛选", All: "全部", Other: "其他", Done: "完成",
  "This page does not exist": "页面不存在", "Back to the overview": "返回总览",
  "Show all {n}": "显示全部 {n} 条", "Show less": "收起", "{n} rows": "{n} 行", "Show as chart": "显示图表", "Show as table": "显示表格", Chart: "图表",

  // Units of time and common labels
  Actions: "操作", Period: "区间", Day: "日", Month: "月", Year: "年", Days: "天数", Date: "日期", Amount: "金额", Total: "合计", Type: "类型", Price: "价格", Value: "市值",
  Weight: "权重", Quantity: "数量", Gain: "盈亏", Loss: "亏损", Return: "收益率", Cash: "现金", Currency: "货币", Sector: "行业", Sectors: "行业",
  Holding: "持仓", "6 months": "近 6 个月", "Price in the last six months": "近六个月价格", "per year": "年化",

  // Overview
  "Portfolio value": "组合价值", "time-weighted": "时间加权", "Against {benchmark}": "相对 {benchmark}",
  "Growth of one unit of money invested for the whole period. Deposits and withdrawals do not affect it.": "整个区间内一单位资金的增长，不受存取款影响。",
  "Your return minus the benchmark's, with its dividends reinvested.": "你的收益率减去基准收益率（基准含股息再投资）。",
  "Unrealized gain": "浮动盈亏", "on open positions": "当前持仓", Volatility: "波动率",
  "How much the value typically swings in a year.": "一年内组合价值通常的波动幅度。",
  "Dividends, 12 months": "近 12 个月股息", "yield {yield}": "股息率 {yield}",
  "Size is weight, colour is price change": "面积为权重，颜色为涨跌", "Change today": "今日涨跌", "Change in a month": "近一个月涨跌", "Change in a year": "近一年涨跌",
  Portfolio: "组合", "Net deposits": "净存入", "Value and deposits": "价值与存入", "The gap between the lines is what the investments earned.": "两条线之间的差距就是投资赚到的钱。",
  "{benchmark} prices are not available right now.": "暂时无法取得 {benchmark} 的价格。",
  "Portfolio value and net deposits over time": "组合价值与净存入随时间变化", "Cumulative return over time": "累计收益率随时间变化",
  "Worth a look": "值得留意", "Nothing exceeds your limits.": "没有超出你设定的限额。", Movers: "今日异动",
  "{amount} of losses in {account} could offset gains.": "{account} 有 {amount} 的浮亏可用于抵扣收益。",
  "{symbols}: lots become long-term within 30 days.": "{symbols}：有批次将在 30 天内转为长期持有。",

  // Performance
  Benchmark: "基准", Report: "报告", "Return per year": "年化收益率", "{total} in total": "累计 {total}", "Your own return": "你的实际收益率", "money-weighted": "资金加权",
  "Counts when you added money. Higher than the time-weighted return means your deposits were well timed.": "考虑了你投入资金的时点。高于时间加权收益率说明入金时机不错。",
  "same period": "同期", "Sharpe ratio": "夏普比率", "Sortino {value}": "索提诺 {value}",
  "Return for each unit of volatility, above a risk-free rate of {rate}. Sortino counts only downward swings.": "每承担一单位波动所获得的收益，已扣除 {rate} 的无风险利率。索提诺只计算下行波动。",
  "Largest drawdown": "最大回撤", "from peak to bottom": "从高点到低点", "Checked against IBKR": "已与 IBKR 核对",
  "{from} to {to}: {ours} here, {theirs} in your statement.": "{from} 至 {to}：本应用 {ours}，IBKR 报表 {theirs}。",
  "Cumulative return": "累计收益率", "{benchmark} with dividends reinvested": "{benchmark} 含股息再投资", Drawdown: "回撤", "Distance below the previous peak": "距前期高点的跌幅",
  "Monthly returns": "月度收益率", "Worst drawdowns": "最大的几次回撤", "The value never fell below an earlier peak.": "价值从未低于前期高点。",
  Depth: "幅度", Start: "开始", Bottom: "最低点", Recovered: "恢复", "not yet": "尚未", End: "结束",
  "Volatility over time": "波动率变化", "Three months at a time, per year": "三个月滚动，年化", "Beta over time": "贝塔变化", Beta: "贝塔",
  "How much the portfolio moves when {benchmark} moves 1%": "{benchmark} 变动 1% 时组合的变动幅度", "How this is calculated": "计算方法",
  "Where the change came from": "价值变化的来源", "Market gains": "市场涨跌", "Dividends and interest": "股息和利息", "Fees and withheld tax": "费用和预扣税",
  Dividends: "股息", Interest: "利息", "Withheld tax": "预扣税", "Commissions and fees": "佣金和费用",
  "Save a one-page report": "保存单页报告", "One HTML file with your returns, risk and holdings. It opens offline and makes no requests.": "一个 HTML 文件，包含收益、风险和持仓。可离线打开，不发送任何请求。",
  "Leave out money amounts": "不包含金额", "Only percentages are written to the file, so it is safe to share.": "文件中只写入百分比，可以放心分享。", "Save report": "保存报告",
  "Returns need more data": "计算收益率需要更多数据", "Import a report": "导入报告",
  "There is less than two days of account value history. Add “Net Asset Value (NAV) in Base” to your Flex Query, export at least a month and import it.": "账户价值历史不足两天。请在 Flex 查询中加入“Net Asset Value (NAV) in Base”，导出至少一个月并导入。",
  "The cash ledger does not cover this period, so a deposit could not be told apart from a gain. Add “Cash Transactions” to your Flex Query, export the whole period and import it.": "现金流水没有覆盖这个区间，无法区分入金和收益。请在 Flex 查询中加入“Cash Transactions”，导出整个区间并导入。",

  // Holdings and one security
  "{n} positions": "{n} 个持仓", Options: "期权", Futures: "期货", Bonds: "债券", Currencies: "外汇", Funds: "基金", Stocks: "股票",
  "No holding matches": "没有匹配的持仓", "No positions": "没有持仓", Allocation: "配置", "Group by": "分组",
  "Share of account value. Select a group to filter the table.": "占账户价值的比例。点选分组可筛选表格。", "No price history for: {symbols}": "没有以下证券的价格历史：{symbols}",
  "Choose a holding": "请选择一个持仓", "{n} shares": "{n} 股", "Average cost": "平均成本", "{n} payments": "{n} 次派息",
  "Below its high": "距高点", "Distance from the highest close of the last 52 weeks.": "距最近 52 周最高收盘价的跌幅。", "Triangles mark your purchases and sales": "三角形标记你的买入和卖出", Bought: "买入", Sold: "卖出", "Price over time": "价格走势",
  "Price history is not available right now.": "暂时无法取得价格历史。", "Your trades": "你的交易", Buy: "买入", Sell: "卖出", "Closed trades": "已平仓交易", Closed: "平仓", "Days held": "持有天数",
  News: "新闻", Fundamentals: "基本面", "reported {date}": "{date} 披露", "No fundamentals for this security.": "没有该证券的基本面数据。",
  "Forward price / earnings": "预期市盈率", "Enterprise value / sales": "企业价值 / 营收", "Revenue growth": "营收增长", "Gross margin": "毛利率", "Operating margin": "营业利润率",
  "Free cash flow yield": "自由现金流收益率", "Free cash flow": "自由现金流", "Total debt": "总负债",
  "Why I own it": "我为什么持有", "saved {date}": "保存于 {date}", "Write it down now, judge it later.": "现在写下，以后检验。",
  "What has to stay true for me to keep it? What would make me sell?": "什么条件成立我才继续持有？什么情况会让我卖出？", "On watchlist": "已在自选", Watch: "加自选",
  "strong uptrend": "强势上涨", uptrend: "上涨", "strong downtrend": "强势下跌", downtrend: "下跌", neutral: "震荡", weakening: "走弱",

  // Risk
  "What could hurt, and where it comes from": "可能的损失及其来源", "Beta to SPY": "对 SPY 的贝塔",
  "0.9 means: when the US market falls 1%, the portfolio tends to fall 0.9%.": "0.9 表示：美股下跌 1% 时，组合通常下跌 0.9%。",
  "Bad day": "糟糕的一天", "1 day in 20 is worse": "20 天中有 1 天更差", "Historical value at risk, 95%, one day.": "历史法在险价值，95%，单日。",
  "Worst days": "最差的日子", "average of the worst 5%": "最差 5% 的平均", "Average loss on the worst 5% of days.": "最差 5% 交易日的平均亏损。",
  "Up / down": "上行 / 下行", "capture of SPY": "对 SPY 的捕获率", "Share of SPY's gains and losses the portfolio took part in. More up than down is good.": "组合参与 SPY 涨跌的比例。上行大于下行更好。",
  "Who carries the risk": "风险来自谁", "Share of total volatility against share of money": "占总波动的比例与占资金的比例", "Share of risk": "风险占比",
  "What if": "如果发生", "Assumed shocks, not forecasts": "假设的冲击，并非预测", "Which holdings move together": "哪些持仓同涨同跌",
  "Correlation of daily returns: 1 is in step, 0 is unrelated": "日收益相关性：1 为同步，0 为无关", "Trading currency": "交易货币", Style: "风格",
  "Sensitivity to factor funds, from a regression on daily returns": "对因子基金的敏感度，由日收益回归得出", "Share of invested money": "占已投资资金的比例",
  "1 limit exceeded": "1 项超出限额", "{n} limits exceeded": "{n} 项超出限额", "Within your limits": "均在限额内", "Edit limits": "修改限额", "No position, sector or cash limit is exceeded.": "单一持仓、行业和现金均未超出限额。",
  "Largest single stock": "单一个股上限", "Largest sector": "单一行业上限", "Speculative holdings": "投机类持仓", "Cash buffer": "现金缓冲",
  "Pandemic-style equity shock": "疫情式股市冲击", "Inflation and rate shock": "通胀与利率冲击", "Technology valuation shock": "科技股估值冲击", "Systemic credit shock": "系统性信用冲击",
  "Broad equities -30%; speculative assets -45%.": "整体股市 −30%；投机资产 −45%。", "Broad equities -20%; technology -33%; speculative assets -55%.": "整体股市 −20%；科技 −33%；投机资产 −55%。",
  "Technology -75%; broad equities -50%; speculative assets -85%.": "科技 −75%；整体股市 −50%；投机资产 −85%。", "Broad equities -45%; speculative assets -65%.": "整体股市 −45%；投机资产 −65%。",
  Market: "市场", Growth: "成长", Momentum: "动量", "Low Volatility": "低波动",
  Diversified: "分散型基金", Technology: "科技", Financials: "金融", "Financial Services": "金融", "Communication Services": "通信服务", "Consumer Cyclical": "可选消费", "Consumer Discretionary": "可选消费",
  "Consumer Defensive": "必需消费", "Consumer Staples": "必需消费", Energy: "能源", Commodities: "大宗商品", "Fixed Income": "固定收益", Industrials: "工业", Healthcare: "医疗保健", "Health Care": "医疗保健",
  "Real Estate": "房地产", Utilities: "公用事业", Materials: "原材料", "Basic Materials": "原材料", Unknown: "未知",

  // Income
  "Dividends and interest, from your cash ledger": "股息和利息，来自你的现金流水", "No dividends or interest yet": "还没有股息或利息",
  "Add “Cash Transactions” to your Flex Query and import the period in which you were paid.": "请在 Flex 查询中加入“Cash Transactions”，并导入有派息的区间。",
  "{amount} a month": "平均每月 {amount}", "Expected, next 12 months": "预计未来 12 个月", "at last year's rates": "按过去一年的派息水平",
  "Dividends per share of the last 12 months times the shares you hold now.": "过去 12 个月每股股息乘以当前持股数。", Yield: "股息率", "on invested money": "相对已投资资金",
  "Interest and withheld tax": "利息与预扣税", "{amount} tax withheld": "预扣税 {amount}", "Dividends by month": "每月股息", "By year": "按年", Tax: "税", "By holding": "按持仓", sold: "已卖出",
  "Expected, 12 months": "预计 12 个月", "Received, 12 months": "近 12 个月已收", "Received in total": "累计已收", "Yield on cost": "成本股息率", "Latest payments": "最近派息",

  // Taxes
  "Realized gains, lots and losses you could use. An estimate, not a tax form.": "已实现盈亏、持仓批次和可利用的亏损。仅为估算，不能用于报税。",
  "US rules: first in, first out; long-term after one year": "美国规则：先进先出；持有超过一年为长期", "Canadian rules: average cost (ACB) in CAD": "加拿大规则：以加元计算的平均成本 (ACB)",
  "First in, first out, without holding periods": "先进先出，不区分持有期", "Tax residency": "税务居民地", "United States": "美国", Canada: "加拿大",
  "Realized this year": "今年已实现", "short {short}, long {long}": "短期 {short}，长期 {long}", "Unrealized gains": "浮盈", "Unrealized losses": "浮亏", "Losses you could use now": "当前可利用的亏损",
  "Losses on holdings nobody in your accounts bought in the last 30 days.": "你所有账户近 30 天内都没有买入过的持仓的亏损。",
  "Some sales have no matching purchase in the imported history, so their gain is incomplete. Import older Flex reports.": "部分卖出在已导入的历史中找不到对应买入，盈亏不完整。请导入更早的 Flex 报告。",
  "Losses to harvest": "可收割的亏损", "Selling at a loss can offset gains. Buying back within 30 days cancels it.": "亏损卖出可抵扣收益；30 天内买回则失效。", "No holding is below its cost": "没有低于成本的持仓",
  "30-day rule": "30 天规则", "bought {date}, wait until {clear}": "{date} 买入过，{clear} 后再卖", "clear; no rebuy before {date}": "可卖；{date} 前勿买回",
  "Realized by year": "各年已实现", "Nothing sold yet": "还没有卖出", "Short-term": "短期", "Long-term": "长期", Proceeds: "卖出金额", "Average cost by holding": "各持仓平均成本", "Open lots": "持仓批次",
  "No open lots": "没有持仓批次", "Cost per share": "每股成本", Term: "期限", long: "长期", "long in {n} days": "{n} 天后转长期",

  // Trades
  "Closed trades and everything that moved cash": "已平仓交易以及所有影响现金的记录", "No transactions yet": "还没有交易记录", "Add “Trades” and “Cash Transactions” to your Flex Query and import it.": "请在 Flex 查询中加入“Trades”和“Cash Transactions”并导入。",
  "Realized gain": "已实现盈亏", "{n} closed trades": "{n} 笔已平仓", "Win rate": "胜率", "{wins} won, {losses} lost": "{wins} 胜 {losses} 负", "Average win": "平均盈利", "Average loss": "平均亏损",
  "Profit factor": "盈亏比", "Money won divided by money lost. Above 1 is profitable.": "总盈利除以总亏损，大于 1 即为盈利。", "winners / losers": "盈利 / 亏损",
  "Many investors sell winners early and keep losers. A much larger second number is a sign of that.": "很多投资者过早卖出盈利股、长期持有亏损股。第二个数字明显更大就是这种迹象。",
  "Matched first in, first out, after commissions": "先进先出匹配，已扣佣金", short: "做空", Opened: "开仓", Entry: "买入价", Exit: "卖出价", "All transactions": "全部流水", "The latest {n}": "最近 {n} 条",
  Deposits: "存取款", Fees: "费用", "No transaction matches": "没有匹配的记录",
  Dividend: "股息", "Dividend reversal": "股息冲销", "Interest reversal": "利息冲销", "Withholding tax": "预扣税", "Withholding tax reversal": "预扣税退回", Deposit: "存入", Withdrawal: "取出", Contribution: "供款", Distribution: "分配",
  Transfer: "转账", "Transfer in": "转入", "Transfer out": "转出", Fee: "费用", "Fee reversal": "费用退回", "Corporate action": "公司行动", "Cash in lieu": "零股现金", Fx: "换汇",

  // Rebalance
  "Set target weights and get a list of whole-share trades. You place them in IBKR yourself.": "设定目标权重，得到整股交易清单。由你自己在 IBKR 下单。", Targets: "目标", "{total} – too much": "{total}，超出", "cash {cash}": "现金 {cash}",
  "Current weights": "当前权重", "Equal weights": "等权", "Save targets": "保存目标", "New money to invest": "新投入资金", "Ignore drift below": "忽略小于此值的偏离", "percentage points; new money is always invested": "百分点；新资金始终会投入", "Only buy": "只买不卖", "No sales, so no taxes": "不卖出，不产生税",
  "Plans are calculated by the app on your computer. Run it with: python start.py --demo": "方案由你电脑上的应用计算。运行：python start.py --demo", "The targets add up to more than 100%.": "目标合计超过 100%。",
  "Off target": "偏离目标", "now {before}": "当前 {before}", "Share of the portfolio that would have to move to match every target exactly.": "要完全符合目标所需调整的组合比例。",
  "realizes about {gain}": "约实现盈亏 {gain}", "Cash after": "交易后现金", "{n} trades": "{n} 笔交易", "Nothing to do": "无需操作", "Every holding is within its target": "所有持仓都在目标范围内", Trade: "交易", "Buy {n}": "买入 {n}", "Sell {n}": "卖出 {n}", "Est. gain": "预计盈亏",
  "This covers all accounts together. Decide yourself in which account to trade.": "这里合并计算所有账户，请自行决定在哪个账户交易。",
  "Whole shares at the latest price, before commissions and taxes. New purchases go first to the holdings furthest below target. Estimated gains use average cost. Nothing is sent to IBKR.": "按最新价格计算整股，未含佣金和税。优先买入低于目标最多的持仓。预计盈亏按平均成本估算。不会向 IBKR 发送任何指令。",

  // Watchlist
  "Prices you are waiting for": "你在等待的价格", "Nothing on the watchlist": "自选为空", "Add a ticker with the price at which you would buy or sell.": "添加代码以及你愿意买入或卖出的价格。", "Buy below": "低于此价买入", "Sell above": "高于此价卖出", "Remove {symbol}": "移除 {symbol}", reached: "已到价", Why: "理由",

  // Assistant
  "Ask about your portfolio. Answers use the figures on the other pages.": "询问你的组合。回答使用其他页面上的数据。", "No AI model is connected, so the app answers from its own calculations.": "尚未连接 AI 模型，应用会用自己的计算结果回答。",
  "Connect Ollama, OpenAI, Claude or Gemini": "连接 Ollama、OpenAI、Claude 或 Gemini", "Your question": "你的问题", "Ask a question": "输入问题", "calculated by the app": "由应用计算",
  "The online demo answers only the suggested questions.": "在线演示只能回答推荐的问题。", "Send money amounts to {provider}": "向 {provider} 发送金额", "Off: only percentages, names and prices leave this computer.": "关闭时，只有百分比、名称和价格会离开这台电脑。",
  "What are my biggest risks?": "我最大的风险是什么？", "Did I beat the S&P 500?": "我跑赢标普 500 了吗？", "How concentrated am I?": "我的持仓有多集中？", "How much dividend income should I expect?": "我预计能收到多少股息？", "Which losses could I harvest for taxes?": "哪些亏损可以用来抵税？",

  // Settings and connection
  "Your data": "你的数据", "AI model": "AI 模型", "Optional. Everything except free-form questions works without one.": "可选。除自由提问外，其他功能都不需要它。", "Not available in the demo.": "演示中不可用。", Display: "显示", Backup: "备份",
  "You are looking at a fictional portfolio.": "你正在查看虚构的组合。", "Leave the demo": "退出演示", "Imported accounts": "已导入的账户", "Delete all imported data": "删除全部已导入数据",
  "Runs on this computer. Nothing leaves it.": "在这台电脑上运行，数据不会离开。", "OpenAI, OpenRouter, DeepSeek, Groq, LM Studio, vLLM and others.": "OpenAI、OpenRouter、DeepSeek、Groq、LM Studio、vLLM 等。", "Anthropic API.": "Anthropic API。", "Google AI Studio API.": "Google AI Studio API。",
  "Connected.": "已连接。", Disconnect: "断开", Model: "模型", Address: "地址", "API key": "API 密钥", "Save and test": "保存并测试", "The key goes to this computer's keychain. Money amounts are sent only if you allow it on the Assistant page.": "密钥存入这台电脑的钥匙串。只有你在助手页面允许后才会发送金额。",
  Theme: "主题", System: "跟随系统", Light: "浅色", Dark: "深色", Language: "语言", "Colour of gains": "上涨颜色", Green: "绿涨", Red: "红涨",
  Passphrase: "密码", "Encrypts the file. It cannot be recovered.": "用于加密文件，无法找回。", "Create backup": "创建备份", "Backup written to": "备份已写入", "Data folder:": "数据目录：", "Not affiliated with Interactive Brokers. Not investment advice.": "与盈透证券无关联。不构成投资建议。",
  "Connect your Interactive Brokers account": "连接你的盈透证券账户", "Your data stays on this computer. The app can only read: it has no code that places orders.": "数据只留在这台电脑上。应用只能读取，代码中没有下单功能。",
  "This is the demo, with a fictional portfolio. To use your own, download the app and run:": "这是使用虚构组合的演示。要使用自己的数据，请下载应用并运行：", "How to create the Flex Query in IBKR, step by step": "如何在 IBKR 创建 Flex 查询（图文步骤）",
  "{account}: {positions} positions, {transactions} transactions, {days} days of value history": "{account}：{positions} 个持仓，{transactions} 条流水，{days} 天价值历史", "Sections missing from the Flex Query: {names}": "Flex 查询缺少以下部分：{names}",
  "Import a Flex report": "导入 Flex 报告", "Easiest. Download an Activity Flex Query from IBKR as XML and drop it here. Import more files to add history.": "最简单。从 IBKR 下载 XML 格式的 Activity Flex 查询并拖到这里。可多次导入以补充历史。",
  "Choose XML files": "选择 XML 文件", "or drop them here": "或拖放到这里", "Sync with the Flex Web Service": "通过 Flex Web Service 同步", "Fetches the same report with one click. The token can only download reports.": "一键获取同样的报告。令牌只能下载报告。",
  Token: "令牌", "A token is saved in this computer's keychain.": "令牌已保存在这台电脑的钥匙串中。", "Kept in this computer's keychain.": "保存在这台电脑的钥匙串中。", "Query ID": "查询 ID", "Sync now": "立即同步",
  "Live prices from IB Gateway or TWS": "从 IB Gateway 或 TWS 获取实时价格", "Start IB Gateway, enable the API and tick “Read-Only API”. History still comes from Flex reports.": "启动 IB Gateway，启用 API 并勾选“Read-Only API”。历史数据仍来自 Flex 报告。",
  Host: "主机", Port: "端口", Connect: "连接", "Look around first": "先看看", "Opens a fictional portfolio with three years of history. You can switch back at any time.": "打开一个有三年历史的虚构组合，随时可以切换回来。", "Open the demo portfolio": "打开演示组合",
  "The local app is not running.": "本地应用没有运行。", "The local app did not answer. Is it still running?": "本地应用没有响应，它还在运行吗？", "This needs the app on your own computer.": "这项功能需要在你自己的电脑上运行应用。",
  "Open Settings and import a Flex report, connect IB Gateway, or switch to demo data.": "请在设置中导入 Flex 报告、连接 IB Gateway，或切换到演示数据。",
};

/** Messages from the API that contain figures. */
export const zhPatterns: [RegExp, string][] = [
  [/^(\S+) is ([\d.]+)% of net liquidation, above the (\d+)% single-stock limit\.$/, "$1 占账户价值 $2%，超过 $3% 的单一个股上限。"],
  [/^(.+) is ([\d.]+)% of invested exposure, above the (\d+)% sector limit\.$/, "$1 占已投资金额 $2%，超过 $3% 的行业上限。"],
  [/^Speculative holdings are ([\d.]+)% of net liquidation, above the (\d+)% limit\.$/, "投机类持仓占账户价值 $1%，超过 $2% 的上限。"],
  [/^Cash is (-?[\d.]+)% of net liquidation, below the (\d+)% buffer\.$/, "现金占账户价值 $1%，低于 $2% 的缓冲。"],
  [/^Initial margin is ([\d.]+)% of net liquidation, above the (\d+)% limit\.$/, "初始保证金占账户价值 $1%，超过 $2% 的上限。"],
  [/^Gross exposure is (\d+)% of net liquidation, above the (\d+)% limit\.$/, "总敞口为账户价值的 $1%，超过 $2% 的上限。"],
  [/^The request failed \((\d+)\)\.$/, "请求失败（$1）。"],
];
