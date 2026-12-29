import type { Metadata } from "next";

import { RebalancePage } from "@/components/pages/RebalancePage";

export const metadata: Metadata = { title: "Rebalance" };

export default function Page() {
  return <RebalancePage />;
}
