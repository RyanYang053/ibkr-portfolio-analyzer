"use client";

import { Link } from "@/components/Link";
import { Empty } from "@/components/ui";
import { useApp } from "@/lib/app";

export default function NotFound() {
  const { t } = useApp();
  return (
    <Empty title={t("This page does not exist")}>
      <Link href="/" className="font-medium text-link underline">
        {t("Back to the overview")}
      </Link>
    </Empty>
  );
}
