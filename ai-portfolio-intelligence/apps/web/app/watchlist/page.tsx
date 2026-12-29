import type { Metadata } from "next";

import { WatchlistPage } from "@/components/pages/WatchlistPage";

export const metadata: Metadata = { title: "Watchlist" };

export default function Page() {
  return <WatchlistPage />;
}
