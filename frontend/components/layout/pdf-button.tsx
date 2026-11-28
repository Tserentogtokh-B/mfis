"use client";

import { FileDown, Loader2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { usePdfReport, useErrorMessage } from "@/lib/queries";
import { useDashboard } from "@/lib/store";
import { useAppLocale } from "@/lib/use-app-locale";
import { cn } from "@/lib/utils";

/** "Download PDF" (module 07): queues the report, shows progress, downloads when ready. */
export function PdfButton({ className, variant }: { className?: string; variant?: "nav" | "card" }) {
  const t = useTranslations();
  const locale = useAppLocale();
  const aoiId = useDashboard((s) => s.aoiId);
  const report = usePdfReport();
  const errorMessage = useErrorMessage();
  const busy = report.isPending;

  const run = () => {
    if (aoiId === null || busy) return;
    const id = toast.loading(t("report.building"));
    report.mutate(
      { aoiId, locale },
      {
        onSuccess: () => toast.success(t("report.ready"), { id }),
        onError: (err) => toast.error(t("report.failed"), { id, description: errorMessage(err) }),
      },
    );
  };

  const icon = busy ? <Loader2 className="size-4 animate-spin" aria-hidden /> : <FileDown className="size-4" aria-hidden />;
  if (variant === "card") {
    return (
      <Button variant="outline" className={cn("w-full gap-2", className)} disabled={aoiId === null || busy} onClick={run} aria-busy={busy}>
        {icon}
        {busy ? t("report.building") : t("topbar.pdf")}
      </Button>
    );
  }
  return (
    <button
      type="button"
      onClick={run}
      disabled={aoiId === null || busy}
      aria-busy={busy}
      aria-label={t("topbar.pdf")}
      className={className}
    >
      {icon}
      <span className="hidden 2xl:inline">{t("topbar.pdf")}</span>
    </button>
  );
}
