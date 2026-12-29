<p align="center"><img src="docs/assets/banner.svg" width="100%" alt="IBKR Portfolio Analyzer"></p>

# IBKR Portfolio Analyzer

[English](README.md) · [简体中文](README.zh-CN.md)

<p align="center">
  <a href="https://github.com/RyanYang053/ibkr-portfolio-analyzer/releases/latest"><img src="https://img.shields.io/github/v/release/RyanYang053/ibkr-portfolio-analyzer?sort=semver" alt="Latest release"></a>
  <a href="https://ryanyang053.github.io/ibkr-portfolio-analyzer/"><img src="https://img.shields.io/badge/live%20demo-open-0969da" alt="Live demo"></a>
</p>

本地优先的多账户投资组合分析桌面应用：持仓、表现、风险与研究。

[快速开始](#快速开始) · [功能与运行平台](docs/PLATFORM_SUPPORT.md) · [路线图](ROADMAP.md) · [参与贡献](CONTRIBUTING.md)

> **在线演示：** [https://ryanyang053.github.io/ibkr-portfolio-analyzer/](https://ryanyang053.github.io/ibkr-portfolio-analyzer/)。由真实计算引擎在合成数据上生成的静态页面（`scripts/build_pages_site.py`），无需账户、API Key 或服务器。

<p align="center"><img src="docs/assets/demo-card.svg" width="92%" alt="演示快照：由虚构演示账户和真实风险引擎生成"></p>

**为盈透（IBKR）账户打造的机构级风险与业绩分析工具。本地优先、只读、数据不离开你的电脑。**

- **只读设计**：券商适配器没有任何下单方法，以 `readonly=True` 连接，从不保存 IBKR 密码。
- **本地优先**：SQLite 存储在本机，API 只监听 127.0.0.1，并使用每次启动生成的会话令牌。
- **数字可信**：缺少历史、现金流或基准数据时返回 `null` 和原因，绝不填充“看起来合理”的默认值。核心风险指标（波动率、夏普、索提诺、回撤、Beta、Alpha、跟踪误差、信息比率、VaR/ES 等）均由测试与 numpy/scipy 独立实现逐项比对，误差小于 1e-9。

## 快速开始

无需真实券商账户、API Key 或 Rust 工具链，以下全部使用虚构演示数据。

```bash
git clone https://github.com/RyanYang053/ibkr-portfolio-analyzer.git
cd ibkr-portfolio-analyzer
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\Activate.ps1
pip install -r ai-portfolio-intelligence/apps/api/requirements.txt
```

**方式 A：在浏览器中运行完整应用**（需要 Node.js 20+，首次运行约两分钟构建界面）：

```bash
python ai-portfolio-intelligence/scripts/run_browser_demo.py
```

在 127.0.0.1 上以演示模式启动分析引擎和仪表盘，使用临时数据目录，并自动打开浏览器。按 `Ctrl+C` 停止。行情和多币种合并等页面需要联网获取公开报价与汇率。

**方式 B：生成单页 HTML 报告**（仅需 Python，可离线）：

```bash
python scripts/demo.py            # 生成 portfolio-demo.html，加 --force 覆盖
```

## 技术文档与限制

[桌面应用](ai-portfolio-intelligence/README.md) · [IBKR 只读配置](ai-portfolio-intelligence/docs/ibkr-readonly-setup.md)

只读模式，不支持下单。可选云端 AI 和数据提供商可能联网。签名安装包尚待安全审计及发布验收。

[常见问题](FAQ.md) · [更新日志](CHANGELOG.md) · [安全说明](SECURITY.md) · [MIT 许可证](LICENSE)。

## 相关项目

- [Atlas Investment OS](https://github.com/RyanYang053/50agent-invest-system)
- [IBKR Agent Harness](https://github.com/RyanYang053/IBKR-Agent-harness)

这些仓库独立维护，并非已经完成端到端技术集成。仅供研究和教育用途，不构成金融建议。
