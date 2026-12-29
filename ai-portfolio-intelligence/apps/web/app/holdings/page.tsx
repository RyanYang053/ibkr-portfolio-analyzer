import type { Metadata } from "next";

import { HoldingsPage } from "@/components/pages/HoldingsPage";

export const metadata: Metadata = { title: "Holdings" };

export default function Page() {
  return <HoldingsPage />;
}
