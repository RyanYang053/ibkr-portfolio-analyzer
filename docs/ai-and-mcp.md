# AI: the assistant and the MCP server

Both are optional. Every figure in the app is calculated without AI.

## The assistant

Without a model, the assistant recognizes the topic of a question (performance, risk, allocation, income, taxes or a
holding) and answers from the calculated figures. With a model you can ask anything about them.

Connect one under **Settings → AI model**:

| Provider | Where your data goes |
| --- | --- |
| Ollama, LM Studio, vLLM | Stays on your computer or network |
| OpenAI and compatible services (OpenRouter, DeepSeek, Groq and others) | That service |
| Claude | Anthropic |
| Gemini | Google |

A cloud model receives percentages, ratios, names and market prices. **Money amounts and share counts are left out** unless
you turn them on for the conversation. A model on your own computer or network receives them by default. Accounts
appear as "Account 1", "Account 2". The API key is kept in your computer's keychain.

Every service has its own rules for keeping what it receives. The suggested Claude model requires that Anthropic may keep
requests for 30 days; organizations with zero data retention need to enter another model.

For Ollama, install it, download a model and press *Save and test*:

```bash
ollama pull llama3.2
```

## The MCP server

[MCP](https://modelcontextprotocol.io) lets AI apps use tools on your computer. This one offers six, all read-only:

`get_portfolio_overview` · `get_positions` · `get_performance` · `get_risk` · `get_income` · `get_tax_lots`

Run `python start.py` once first, so everything is installed. Then use the full path to your copy.

**Claude Code**

```bash
claude mcp add portfolio -- python /path/to/ibkr-portfolio-analyzer/start.py mcp
```

**Claude Desktop, Cursor and others** use a JSON file:

```json
{
  "mcpServers": {
    "portfolio": {
      "command": "python",
      "args": ["/path/to/ibkr-portfolio-analyzer/start.py", "mcp"]
    }
  }
}
```

Options go after `mcp`:

- `--hide-amounts` removes every money amount and share count from the answers.
- `--demo` serves the fictional portfolio.

The AI app sends what it reads to its model, including the account ids that the tools need. Use `--hide-amounts` if that
model runs in the cloud and you would rather not share amounts.
