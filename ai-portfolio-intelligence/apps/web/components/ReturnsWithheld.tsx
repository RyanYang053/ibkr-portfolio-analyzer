"use client";

import { useApp } from "@/lib/app";
import type { Performance } from "@/lib/types";

import { Link } from "./Link";
import { Card } from "./ui";

/** Shown instead of a return that would mix deposits with gains. */
export function ReturnsWithheld({ data }: { data: Performance }) {
  const { t } = useApp();
  const history = Number(data.data_quality.raw_history_observations ?? 0);
  return (
    <Card title={t("Returns need more data")}>
      <p className="max-w-2xl text-sm text-muted">
        {history < 2
          ? t("There is less than two days of account value history. Add “Net Asset Value (NAV) in Base” to your Flex Query, export at least a month and import it.")
          : t("The cash ledger does not cover this period, so a deposit could not be told apart from a gain. Add “Cash Transactions” to your Flex Query, export the whole period and import it.")}
      </p>
      <Link href="/settings/" className="mt-2 inline-block text-sm font-medium text-link underline">
        {t("Import a report")}
      </Link>
    </Card>
  );
}
