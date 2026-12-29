# 连接你的 IBKR 账户

[English](connect-ibkr.md)

应用读取的是 IBKR 为你生成的 **Activity Flex Query** 报告。只需设置一次，约五分钟。不同地区的菜单名称略有差异，也会不时调整。

## 1. 创建查询

1. 在浏览器登录 IBKR **客户端门户（Client Portal）**。
2. 打开 **Reporting（报告）** 或 **Performance & Reports（业绩与报告）**，选择 **Flex Queries**。
3. 在 **Activity Flex Query** 旁点 **+**，取个名字，例如 `Portfolio Analyzer`。
4. 添加以下部分，每个部分都点 **Select All**，避免漏列。

   | 部分 | 用途 |
   | --- | --- |
   | Account Information | 账户名称和基础货币 |
   | Net Asset Value (NAV) in Base | 价值历史与收益率 |
   | Open Positions | 持仓 |
   | Trades（级别选 Executions） | 批次、税务、已平仓交易 |
   | Cash Transactions（级别选 Detail） | 存取款、股息、利息、预扣税、费用 |
   | Transfers | 券商之间转移的股票或现金 |
   | Corporate Actions | 拆股 |
   | Change in NAV | IBKR 自己计算的收益率，用于核对 |

5. **Delivery configuration：** 格式选 **XML**，区间选 **Last 365 Calendar Days**。
6. **General configuration：** 把 **Include Currency Rates** 设为 **Yes**。
7. 点 **Continue**，再点 **Create**。

如果漏了某个部分，导入时会告诉你缺哪个、影响什么。

## 2. 导入

点查询名称旁的箭头运行，下载 XML 文件。启动应用后把文件拖到页面上：

```bash
python start.py
```

**补充更早的历史：** 一份报告最多覆盖 365 天。请用自定义日期为更早的每一年各运行一次，然后全部导入。顺序无所谓，重复导入也没有影响。

## 3. 可选：一键更新

1. 在 IBKR 的同一页面打开 **Flex Web Service Configuration**，启用并生成令牌，有效期可选 6 小时到 1 年。
2. 点查询旁的 **ⓘ**，复制 **Query ID**。
3. 在应用的 **设置** 中，把两者填入“通过 Flex Web Service 同步”。

令牌只能下载报告，保存在电脑的钥匙串中。没有钥匙串的环境（例如 Docker）请改用环境变量 `IBKR_FLEX_TOKEN` 和 `IBKR_FLEX_QUERY_ID`。

IBKR 每天在美股收盘后更新一次 Flex 数据。

## 4. 可选：从 IB Gateway 或 TWS 获取实时价格

1. 在本机启动 IB Gateway 或 TWS 并登录。
2. 在其设置的 **API → Settings** 中启用 socket 客户端，并保持勾选 **Read-Only API**。
3. 在应用的 **设置** 中连接。端口：Gateway 为 4001，TWS 为 7496，模拟账户为 4002 或 7497。

这会提供当前持仓和价格；收益、收入和税务所需的历史仍来自 Flex 报告。

## 遇到问题

| 提示或现象 | 解决办法 |
| --- | --- |
| “Flex 查询缺少以下部分” | 编辑查询，加入该部分并全选列，然后重新运行。 |
| 不显示收益率 | 文件缺少该区间的 *Cash Transactions* 或 *Net Asset Value*。 |
| “部分卖出找不到对应买入” | 导入当初买入那几年的报告。 |
| 令牌被拒绝 | 已过期或被替换。请生成新的并在设置中保存。 |
| 某持仓没有价格历史 | Yahoo Finance 没有这个代码；IBKR 给出的市值仍然正确。 |

导入有误时欢迎[提交问题](https://github.com/RyanYang053/ibkr-portfolio-analyzer/issues/new/choose)，附件中请先替换账号和金额。
