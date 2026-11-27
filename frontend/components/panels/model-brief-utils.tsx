import type { ReactNode } from "react";

import type { ValidationItem } from "@/lib/api";
import { formatNumber, formatPercent, type AppLocale } from "@/lib/format";

/** Accuracy-type keys are shares (shown as %), AUC-type keys are unitless scores. */
function isShare(key: string): boolean {
  return key.startsWith("oa") || key.startsWith("f1") || key.endsWith("coverage");
}

export function formatValidation(item: Pick<ValidationItem, "key" | "value">, locale: AppLocale): string {
  return isShare(item.key) ? formatPercent(item.value, locale) : formatNumber(item.value, locale, 2);
}

export function formatCi(item: ValidationItem, locale: AppLocale): string | null {
  if (!item.ci95) return null;
  const [lo, hi] = item.ci95;
  return isShare(item.key)
    ? `${formatPercent(lo, locale)}–${formatPercent(hi, locale)}`
    : `${formatNumber(lo, locale, 2)}–${formatNumber(hi, locale, 2)}`;
}

/** Minimal Markdown (headings, bullets, paragraphs) for model cards served by the API. */
export function MarkdownLite({ source }: { source: string }) {
  const blocks: ReactNode[] = [];
  let list: string[] = [];
  const flush = () => {
    if (list.length) {
      blocks.push(
        <ul key={`ul-${blocks.length}`} className="ml-4 list-disc space-y-1">
          {list.map((li, i) => (
            <li key={i}>{li}</li>
          ))}
        </ul>,
      );
      list = [];
    }
  };
  for (const raw of source.split("\n")) {
    const line = raw.trimEnd();
    if (line.startsWith("- ")) {
      list.push(line.slice(2));
      continue;
    }
    if (line.startsWith("  ") && list.length) {
      list[list.length - 1] += ` ${line.trim()}`;
      continue;
    }
    flush();
    if (line.startsWith("## ")) {
      blocks.push(
        <h3 key={blocks.length} className="mt-3 text-sm font-semibold">
          {line.slice(3)}
        </h3>,
      );
    } else if (line.startsWith("# ")) {
      // The dialog title already names the model.
    } else if (line.trim()) {
      blocks.push(
        <p key={blocks.length} className="leading-relaxed">
          {line}
        </p>,
      );
    }
  }
  flush();
  return <div className="flex flex-col gap-1.5 text-[13px]">{blocks}</div>;
}
