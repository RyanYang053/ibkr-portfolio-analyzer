/** Shapes of the API answers, limited to the fields the UI reads. */

export type Account = { id: string; account_alias: string; account_type: string; base_currency: string; status: string; last_sync_at: string | null };
export type BrokerStatus = { status: string; mode: string };

export type Alert = { alert_type: string; severity: "low" | "medium" | "high"; symbol: string | null; message: string };
export type Position = {
  symbol: string;
  company_name: string;
  asset_class: string;
  quantity: number;
  avg_cost: number;
  market_price: number;
  market_value: number;
  unrealized_pnl: number;
  currency: string;
  trading_currency: string | null;
  exchange: string;
  sector: string;
  industry: string;
  portfolio_weight: number;
  is_etf: boolean;
  con_id: number | null;
  multiplier: number;
};
export type Summary = {
  summary: {
    account_id: string;
    net_liquidation: number;
    cash: number;
    buying_power: number | null;
    margin_requirement: number | null;
    total_unrealized_pnl: number;
    base_currency: string;
    data_timestamp: string;
  };
  risk: {
    cash_percent: number;
    top_5_concentration: number;
    herfindahl_concentration_label: string;
    margin_usage_percent: number | null;
    gross_exposure_percent: number;
    sector_exposure: Record<string, number>;
    currency_exposure: Record<string, number>;
    alerts: Alert[];
  };
};

export type Drawdown = { start: string; bottom: string; recovered: string | null; depth_percent: number; days: number };
export type Performance = {
  currency: string;
  period: string;
  benchmark: string;
  status: string;
  period_start: string | null;
  period_end: string | null;
  data_quality: Record<string, string>;
  methodology: string;
  series: {
    date: string;
    value: number;
    net_contributions: number;
    return_percent: number;
    benchmark_percent: number | null;
    drawdown_percent: number;
  }[];
  summary: {
    days: number;
    start_value: number;
    end_value: number;
    time_weighted_return: number | null;
    time_weighted_return_annualized: number | null;
    money_weighted_return_annualized: number | null;
    benchmark_return: number | null;
    benchmark_return_annualized: number | null;
    excess_return: number | null;
    volatility: number | null;
    risk_free_rate_percent: number;
    sharpe_ratio: number | null;
    sortino_ratio: number | null;
    max_drawdown: number | null;
    positive_days_percent: number | null;
    best_day: { date: string; return_percent: number } | null;
    worst_day: { date: string; return_percent: number } | null;
    latest_day: { date: string; return_percent: number; value_change: number } | null;
  } | null;
  value_bridge: Record<"start_value" | "net_contributions" | "market_gain" | "dividends" | "interest" | "withholding_tax" | "fees" | "end_value", number> | null;
  monthly_returns: { year: number; months: (number | null)[]; total: number | null; benchmark: number | null }[];
  drawdowns: Drawdown[];
  rolling: { date: string; volatility_percent: number | null; beta: number | null }[];
  broker_check: { period_start: string; period_end: string; ours_percent: number; ibkr_percent: number; difference_percent?: number } | null;
};

export type Income = {
  currency: string;
  as_of: string;
  summary: {
    dividends_12m: number;
    withholding_12m: number;
    interest_12m: number;
    net_income_12m: number;
    expected_dividends_12m: number;
    portfolio_yield_percent: number | null;
  };
  monthly: { month: string; dividends: number; withholding_tax: number; interest: number }[];
  holdings: {
    symbol: string;
    name: string;
    received_12m: number;
    withholding_12m: number;
    received_total: number;
    expected_12m: number;
    yield_percent: number | null;
    yield_on_cost_percent: number | null;
    basis: string;
  }[];
  recent: { date: string; symbol: string; amount: number; currency: string; amount_base: number }[];
  methodology: string;
};

export type Risk = {
  max_drawdown: number | null;
  volatility: number | null;
  portfolio_beta_spy: number | null;
  historical_var_95: number | null;
  historical_es_95: number | null;
  sharpe_ratio: number | null;
  sortino_ratio: number | null;
  calmar_ratio: number | null;
  ulcer_index: number | null;
  tracking_error: number | null;
  information_ratio: number | null;
  up_capture: number | null;
  down_capture: number | null;
  risk_contribution_pct: Record<string, number>;
  correlation_matrix: Record<string, Record<string, number | null>>;
  stress_tests: { name: string; description?: string; portfolio_change_pct: number; estimated_loss?: number }[];
  factor_exposures: Record<string, number>;
  methodology?: string;
};

export type Trend = {
  symbol: string;
  con_id: number | null;
  price: number;
  as_of: string;
  change_1d: number | null;
  change_1m: number | null;
  change_1y: number | null;
  below_high_percent: number;
  closes: number[];
};
export type Trends = { trends: Trend[]; unavailable: string[] };

export type ClosedTrade = {
  account_id: string;
  symbol: string;
  side: "long" | "short";
  opened: string | null;
  closed: string;
  quantity: number;
  entry_price: number;
  exit_price: number;
  currency: string;
  gain: number;
  gain_base: number;
  return_percent: number | null;
  holding_days: number;
};
export type LedgerRow = {
  id: string | null;
  account_id: string;
  date: string;
  action: string;
  symbol: string;
  quantity: number | null;
  price: number | null;
  commission: number | null;
  amount: number;
  currency: string;
  description: string | null;
};
export type Trades = {
  currency: string;
  statistics: {
    closed: number;
    wins: number;
    losses: number;
    win_rate_percent: number | null;
    total_gain: number;
    average_win: number | null;
    average_loss: number | null;
    payoff_ratio: number | null;
    profit_factor: number | null;
    days_held_wins: number | null;
    days_held_losses: number | null;
  };
  closed_trades: ClosedTrade[];
  transactions: LedgerRow[];
  transaction_count: number;
  methodology: string;
};

export type TaxAccount = {
  account_id: string;
  account_name: string;
  jurisdiction: "US" | "CA" | "OTHER";
  currency: string;
  as_of: string;
  years: {
    year: number;
    total: number | null;
    short_term: number | null;
    long_term: number | null;
    proceeds: number;
    by_symbol: { symbol: string; gain: number; quantity: number }[];
  }[];
  lots: {
    symbol: string;
    name: string;
    acquired: string | null;
    quantity: number;
    cost_per_share: number;
    price: number;
    gain: number;
    gain_percent: number | null;
    term: "long" | "short" | null;
    days_to_long_term: number | null;
  }[];
  harvest: {
    symbol: string;
    name: string;
    quantity: number;
    loss: number;
    short_term_loss: number | null;
    last_purchase: string | null;
    recently_bought: boolean;
    clear_from: string | null;
    do_not_rebuy_before: string;
  }[];
  unrealized_gain: number;
  unrealized_loss: number;
  unmatched_sell_quantity: number;
  unpriced_symbols: string[];
  wash_sale_adjustments: string | null;
  methodology: string;
};

export type RebalanceState = {
  currency: string;
  total_value: number;
  cash: number;
  saved: boolean;
  holdings: { key: string; symbol: string; name: string; asset_class: string; current_percent: number; target_percent: number | null }[];
};
export type RebalancePlan = {
  currency: string;
  total_value: number;
  rows: {
    key: string;
    symbol: string;
    name: string;
    price: number;
    quantity: number;
    current_percent: number;
    target_percent: number;
    trade_quantity: number;
    trade_value: number;
    after_percent: number;
    estimated_gain: number | null;
  }[];
  buy_value: number;
  sell_value: number;
  cash_after: number;
  cash_after_percent: number;
  estimated_realized_gain: number;
  distance_before: number;
  distance_after: number;
  left_alone_percent: number;
  methodology: string;
};

export type Security = {
  symbol: string;
  name: string;
  sector: string | null;
  industry: string | null;
  exchange: string | null;
  price_currency: string | null;
  base_currency: string;
  held: boolean;
  position: Position | null;
  prices: { date: string; close: number }[];
  trades: { date: string; action: "buy" | "sell"; quantity: number; price: number; currency: string }[];
  splits: { date: string; description: string | null }[];
  dividends: { date: string; amount: number; currency: string }[];
  closed_trades: ClosedTrade[];
  technicals: { rsi_14: number | null; trend_classification: string; drawdown_from_52w_high: number | null } | null;
  fundamentals: Record<string, number | string | null> | null;
  news: { title: string; source: string; link: string; providerPublishTime: number }[];
  note: string;
  note_updated_at: string | null;
};

export type WatchItem = {
  id: number;
  symbol: string;
  reason: string;
  target_add_price: number | null;
  target_trim_review_price: number | null;
};

export type Policy = {
  target_equity_percent: number;
  target_cash_percent: number;
  target_bond_percent: number;
  max_single_stock_weight: number;
  max_speculative_weight: number;
  max_sector_weight: number;
  max_options_exposure: number;
  minimum_cash: number;
  benchmark: string;
  rebalancing_drift_threshold: number;
};
export type Profile = { tax_residency: string } & Record<string, unknown>;

export type AIStatus = {
  provider: string;
  model: string;
  base_url: string | null;
  configured: boolean;
  local: boolean;
  providers: { id: string; default_model: string | null; default_base_url: string | null }[];
};
export type ChatAnswer = { response: string; provider: string | null; amounts_shared: boolean; error: string | null };

export type FlexStatus = {
  token_configured: boolean;
  query_id: string | null;
  accounts: { account_id: string; coverage_start?: string | null; coverage_end?: string | null; [key: string]: unknown }[];
};
export type FlexImport = {
  accounts: {
    account_id: string;
    alias: string | null;
    positions: number;
    transactions: number;
    nav_days: number;
    warnings: string[];
    missing_sections: string[];
  }[];
};
