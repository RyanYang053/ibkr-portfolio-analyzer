# Contributing

Thank you for helping. Small, focused changes are the easiest to review.

**Good first contributions**

- A Flex report that imports wrongly: the smallest XML that shows it, with invented figures.
- An exchange whose prices are missing (`services/market_data/symbols.py`).
- A translation, or a better word in an existing one.
- A clearer explanation where the app confused you.

**How to**

1. Fork the repository and create a branch.
2. Set up as described in [docs/development.md](docs/development.md).
3. Add a test. For a calculation, write down the expected figure and how you got it.
4. Run the checks listed there and open a pull request that says what changed and why.

For a new feature, please open an issue first.

**Never** add order functions, real account data, tokens or statements. By contributing you agree to the
[MIT license](LICENSE) and the [code of conduct](CODE_OF_CONDUCT.md).
