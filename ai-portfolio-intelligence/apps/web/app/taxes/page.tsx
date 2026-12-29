import type { Metadata } from "next";

import { TaxesPage } from "@/components/pages/TaxesPage";

export const metadata: Metadata = { title: "Taxes" };

export default function Page() {
  return <TaxesPage />;
}
