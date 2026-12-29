import {
  BadgePercent, ChartPie, Coins, Eye, History, LayoutDashboard, MessageCircle, Scale, Settings, ShieldAlert, TrendingUp,
  type LucideIcon,
} from "lucide-react";

export type NavItem = { href: string; label: string; icon: LucideIcon; words?: string };

export const NAVIGATION: { title: string | null; items: NavItem[] }[] = [
  {
    title: null,
    items: [
      { href: "/", label: "Overview", icon: LayoutDashboard, words: "home dashboard" },
      { href: "/performance/", label: "Performance", icon: TrendingUp, words: "return benchmark drawdown twr" },
      { href: "/holdings/", label: "Holdings", icon: ChartPie, words: "positions allocation" },
      { href: "/risk/", label: "Risk", icon: ShieldAlert, words: "volatility var beta correlation stress limits" },
      { href: "/income/", label: "Income", icon: Coins, words: "dividends interest yield" },
      { href: "/taxes/", label: "Taxes", icon: BadgePercent, words: "lots harvest wash sale acb" },
    ],
  },
  {
    title: "Tools",
    items: [
      { href: "/trades/", label: "Trades", icon: History, words: "journal win rate transactions ledger" },
      { href: "/rebalance/", label: "Rebalance", icon: Scale, words: "targets drift contribution" },
      { href: "/watchlist/", label: "Watchlist", icon: Eye, words: "quotes targets" },
      { href: "/assistant/", label: "Assistant", icon: MessageCircle, words: "ai chat question" },
    ],
  },
];

export const SETTINGS: NavItem = { href: "/settings/", label: "Settings", icon: Settings, words: "connect import flex theme language ai" };
export const ALL_PAGES = [...NAVIGATION.flatMap((group) => group.items), SETTINGS];
