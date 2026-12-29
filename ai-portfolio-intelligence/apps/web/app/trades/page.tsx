import type { Metadata } from "next";

import { TradesPage } from "@/components/pages/TradesPage";

export const metadata: Metadata = { title: "Trades" };

export default function Page() {
  return <TradesPage />;
}
