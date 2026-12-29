<h1 align="center">
  <img src="ai-portfolio-intelligence/apps/web/public/icon.svg" width="72" alt=""><br>
  IBKR Portfolio Analyzer
</h1>

<p align="center">
  <b>你的盈透证券（IBKR）组合，到底表现如何？</b><br>
  收益、风险、股息、税务和再平衡，全部在你自己的电脑上计算。它只能读取，永远不能下单。
</p>

<p align="center">
  <a href="https://ryanyang053.github.io/ibkr-portfolio-analyzer/"><b>在线演示</b></a> ·
  <a href="#两分钟上手">上手</a> ·
  <a href="docs/connect-ibkr.zh-CN.md">连接 IBKR</a> ·
  <a href="docs/ai-and-mcp.md">AI 与 MCP</a> ·
  <a href="docs/calculations.md">计算方法</a> ·
  <a href="README.md">English</a>
</p>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/overview-zh-dark.webp">
  <img src="docs/assets/overview-zh.webp" alt="总览页：组合价值、相对 SPY 的收益、持仓热力图和值得留意的事项">
</picture>

<p align="center"><sub>本页所有图片都是虚构的演示组合。上图使用“红涨绿跌”，可在设置中切换。</sub></p>

## 两分钟上手

需要 [Python](https://www.python.org/downloads/) 3.12 或更新版本，以及 [Node.js](https://nodejs.org) 20 或更新版本。

```bash
git clone https://github.com/RyanYang053/ibkr-portfolio-analyzer.git
```

```bash
cd ibkr-portfolio-analyzer
```

```bash
python start.py --demo
```

浏览器会打开一个可离线使用的虚构组合。想看自己的数据时，运行 `python start.py`，把 IBKR 的报告拖进去即可，
[图文步骤](docs/connect-ibkr.zh-CN.md)大约需要五分钟。

<details>
<summary><b>使用 Docker</b></summary>

```bash
docker compose run --rm --service-ports app --demo
```

使用自己的组合时，启动后打开它打印的链接：

```bash
docker compose up
```

</details>

## 它能回答什么

| | |
| --- | --- |
| **我跑赢大盘了吗？** 时间加权和资金加权收益率，可与任意基准比较；月度收益、回撤，以及变化中有多少来自入金、市场、股息和费用。 | <img src="docs/assets/performance.webp" alt="业绩页" width="520"> |
| **什么会让我亏钱？** 哪些持仓承担的风险超过其权重、糟糕的一天会亏多少、压力情景、相关性，以及按你设定的限额提醒。 | <img src="docs/assets/risk.webp" alt="风险页" width="520"> |
| **税怎么办？** 各年已实现盈亏；可收割的亏损，并跨账户检查 30 天内是否买入；距离转为长期持有还有几天。支持美国批次与洗售规则，或加拿大平均成本法。 | <img src="docs/assets/taxes.webp" alt="税务页" width="520"> |
| **新资金该买什么？** 设定目标权重，得到整股交易清单，可选择只买不卖。由你自己下单。 | <img src="docs/assets/rebalance.webp" alt="再平衡页" width="520"> |

还有：股息收入与成本股息率、已平仓交易的胜率和盈亏比、每个持仓的独立页面（图上标出你的买卖点，并记录持有理由）、
带目标价的自选列表、多账户多币种合并、随处可导出 CSV、深浅色、手机布局、中英文界面。

## 隐私优先

- **它不能交易。** 代码里没有任何下单函数，如果有人加上，测试会失败。
- **无需注册，没有云端，没有追踪。** 数据就是你电脑上的一个文件。应用只监听本机，且只能通过每次启动都会变化的链接打开。
- **永远不需要你的 IBKR 密码。** 你只需导入报告，或使用只能下载报告的令牌。
- **清楚知道什么会发出去。** 股票代码会发送给 Yahoo Finance 以获取价格、新闻和汇率。除非你主动连接 AI 服务，否则不会向其发送任何内容；金额只有在你允许后才会发送。

一键隐藏所有金额；只含百分比的[单页报告](docs/calculations.md#sharing-a-report)可以放心分享。

## 为什么可以相信这些数字

- 如果 Flex 报告中包含 IBKR 自己计算的收益率，应用会把两个数字并排显示。
- 风险指标在测试中用独立的 numpy、scipy 代码重新计算；记账规则用数千个自动生成的案例检验。每次改动都会运行 800 多个测试。
- 缺数据就留空并说明原因，绝不猜测。如果不知道入金情况，就不显示收益率。

## 向你的组合提问

内置助手即使没有 AI 模型，也能用计算结果回答。连接 Ollama 可让一切留在本机，也可以连接 OpenAI、Claude、Gemini 及兼容服务。

它同时是一个只读的 [MCP 服务器](docs/ai-and-mcp.md)，Claude、Cursor 等 AI 应用可以使用同样的数据：

```bash
python start.py mcp --demo
```

## 需要知道的

- 价格和新闻来自 Yahoo Finance 的公开页面，可能延迟或不可用。
- 税务数字用于规划，不能代替报税表或专业顾问。
- 来自引擎的部分说明文字目前只有英文。
- [桌面版](docs/development.md#desktop-app)需自行从源码构建，目前没有已签名的安装包。

## 参与贡献

欢迎提交问题和代码，尤其是导入出错的 Flex 报告（请先替换其中的数字）。见 [CONTRIBUTING.md](CONTRIBUTING.md)。

如果这个项目对你有用，点一个 Star 能帮助更多人发现它。

<sub>[MIT 许可证](LICENSE)。与盈透证券无关联。不构成投资、税务或法律建议。</sub>
