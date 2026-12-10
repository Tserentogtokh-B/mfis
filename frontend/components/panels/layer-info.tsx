"use client";

import { CircleHelp, Clock } from "lucide-react";
import { useTranslations } from "next-intl";
import { useRef, useSyncExternalStore, type MouseEvent, type ReactNode } from "react";

import { Badge } from "@/components/ui/badge";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import type { InfoColors, InfoSwatch, LayerInfo } from "@/lib/catalog";
import { formatNumber } from "@/lib/format";
import { useAppLocale } from "@/lib/use-app-locale";
import { cn } from "@/lib/utils";

/** Same badge colours as the analysis cards (metric-value.tsx). */
const CONFIDENCE_STYLE: Record<NonNullable<LayerInfo["confidence"]>, string> = {
  medium: "border-transparent bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-200",
  low: "hatch-low-confidence border-border text-foreground",
};

const WIDE_QUERY = "(min-width: 640px)";

function subscribeWide(onChange: () => void): () => void {
  const mql = window.matchMedia(WIDE_QUERY);
  mql.addEventListener("change", onChange);
  return () => mql.removeEventListener("change", onChange);
}

/** Phones open the description below the row (full width) instead of beside the menu. */
function useWideScreen(): boolean {
  return useSyncExternalStore(subscribeWide, () => window.matchMedia(WIDE_QUERY).matches, () => true);
}

function Swatch({ item }: { item: InfoSwatch }) {
  const shape = item.shape ?? "fill";
  const style = { opacity: item.opacity };
  if (shape === "hatch") {
    return <span aria-hidden className="hatch-low-confidence size-3 shrink-0 rounded-[3px] ring-1 ring-black/10" />;
  }
  if (shape === "line" || shape === "dashed") {
    return (
      <span
        aria-hidden
        className={cn("h-0 w-5 shrink-0 border-t-2", shape === "dashed" && "border-dashed")}
        style={{ borderColor: item.color }}
      />
    );
  }
  if (shape === "outline") {
    return (
      <span
        aria-hidden
        className="h-3 w-5 shrink-0 rounded-[3px] border-2"
        style={{ borderColor: item.color, background: `${item.color}12` }}
      />
    );
  }
  if (shape === "dot" || shape === "ring") {
    return (
      <span className="flex size-3 shrink-0 items-center justify-center" aria-hidden>
        <span
          className={cn("size-2.5 rounded-full", shape === "dot" ? "ring-1 ring-white" : "border-2")}
          style={shape === "dot" ? { background: item.color, ...style } : { borderColor: item.color }}
        />
      </span>
    );
  }
  return (
    <span
      aria-hidden
      className="size-3 shrink-0 rounded-[3px] ring-1 ring-black/10 dark:ring-white/15"
      style={{ background: item.color, ...style }}
    />
  );
}

function Colors({ colors, text }: { colors: InfoColors; text: (key: string) => string }) {
  if (colors.kind === "text") return <p className="leading-snug">{text(colors.key)}</p>;
  const swatches = colors.kind === "swatches" ? colors.items : (colors.extra ?? []);
  return (
    <div className="flex flex-col gap-1.5">
      {colors.kind === "ramp" && (
        <div className="flex flex-col gap-1">
          <div
            aria-hidden
            className="h-2.5 rounded-[3px] ring-1 ring-black/10 dark:ring-white/15"
            style={{ background: `linear-gradient(to right, ${colors.colors.join(", ")})` }}
          />
          <div className="grid grid-cols-2 gap-3 leading-snug">
            <span>{text(colors.lowKey)}</span>
            <span className="text-right">{text(colors.highKey)}</span>
          </div>
        </div>
      )}
      {swatches.length > 0 && (
        <ul className="flex flex-col gap-1">
          {swatches.map((item) => (
            <li key={item.labelKey} className="flex items-center gap-2 leading-snug">
              <Swatch item={item} />
              <span>{text(item.labelKey)}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-1">
      <h4 className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">{title}</h4>
      {children}
    </section>
  );
}

/** The description itself (§9.1): what, colours, source, resolution / confidence / years. */
export function LayerInfoBody({ name, info }: { name: string; info: LayerInfo }) {
  const t = useTranslations();
  const locale = useAppLocale();
  // Keys come from the typed catalogue; tests check that every one exists in both languages.
  const text = (key: string) => t(key as never);
  const resolution =
    info.resolution === undefined
      ? null
      : info.resolution >= 1000
        ? t("layerInfo.km", { value: formatNumber(info.resolution / 1000, locale), approx: info.approx ? "yes" : "no" })
        : t("layerInfo.metres", { value: formatNumber(info.resolution, locale), approx: info.approx ? "yes" : "no" });
  return (
    <div className="flex flex-col gap-3 text-xs">
      <div className="flex items-start gap-2">
        <p className="flex-1 text-sm leading-snug font-semibold">{name}</p>
        {info.pending && (
          <Badge variant="outline" className="text-muted-foreground h-5 shrink-0 text-[10px]">
            {t("layerInfo.pending")}
          </Badge>
        )}
      </div>
      <Section title={t("layerInfo.what")}>
        <p className="leading-snug">{text(info.what)}</p>
      </Section>
      <Section title={t("layerInfo.colors")}>
        <Colors colors={info.colors} text={text} />
      </Section>
      <Section title={t("layerInfo.source")}>
        <div className="flex flex-col items-start gap-1">
          <Badge
            variant="outline"
            className={cn(
              "h-5 text-[11px]",
              info.sourceType === "own" ? "bg-brand-soft text-brand border-transparent" : "text-foreground",
            )}
          >
            {t(info.sourceType === "own" ? "layerInfo.own" : "layerInfo.ready")}
          </Badge>
          <p className="leading-snug">{text(info.source)}</p>
        </div>
      </Section>
      {(resolution || info.confidence || info.years) && (
        <dl className="grid grid-cols-[auto_1fr] items-center gap-x-3 gap-y-1">
          {resolution && (
            <>
              <dt className="text-muted-foreground">{t("layerInfo.resolution")}</dt>
              <dd className="tabular-nums">{resolution}</dd>
            </>
          )}
          {info.confidence && (
            <>
              <dt className="text-muted-foreground">{t("confidence.label")}</dt>
              <dd>
                <Badge variant="outline" className={cn("h-5 text-[11px]", CONFIDENCE_STYLE[info.confidence])}>
                  {t(`confidence.${info.confidence}`)}
                </Badge>
              </dd>
            </>
          )}
          {info.years && (
            <>
              <dt className="text-muted-foreground">{t("layerInfo.years")}</dt>
              <dd className="tabular-nums">{info.years}</dd>
            </>
          )}
        </dl>
      )}
      {info.timeline && (
        <p className="flex items-start gap-1.5 leading-snug font-medium">
          <Clock className="mt-0.5 size-3 shrink-0" aria-hidden />
          <span>{t(info.timeline === "year" ? "layerInfo.timelineYear" : "layerInfo.timelineUpTo")}</span>
        </p>
      )}
      {info.note && <p className="text-muted-foreground border-t pt-2 leading-snug">{text(info.note)}</p>}
    </div>
  );
}

/**
 * "?" button beside a layer name: opens the layer's description in a popover. ``open`` is
 * controlled by the menu so only one description is open at a time; the click never reaches
 * the row, so it does not switch the layer on or off.
 */
export function LayerInfoButton({
  name,
  info,
  open,
  onOpenChange,
}: {
  name: string;
  info: LayerInfo;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations();
  const wide = useWideScreen();
  // When another "?" opens, this one closes through the shared state and Radix would pull
  // focus back to this trigger, which closes the new description at once (focus outside).
  // Keep focus where the user moved it; Esc (focus still inside) returns it to the trigger.
  const contentRef = useRef<HTMLDivElement>(null);
  const stop = (event: MouseEvent) => event.stopPropagation();
  return (
    <Popover open={open} onOpenChange={onOpenChange}>
      <PopoverTrigger asChild>
        <button
          type="button"
          onClick={stop}
          aria-label={t("layerInfo.button", { name })}
          className="text-muted-foreground hover:bg-accent hover:text-foreground focus-visible:ring-ring/50 data-[state=open]:bg-accent data-[state=open]:text-foreground inline-flex size-7 shrink-0 items-center justify-center rounded-full outline-none focus-visible:ring-3"
        >
          <CircleHelp className="size-4" aria-hidden />
        </button>
      </PopoverTrigger>
      <PopoverContent
        side={wide ? "right" : "bottom"}
        align={wide ? "start" : "center"}
        sideOffset={wide ? 10 : 6}
        collisionPadding={12}
        aria-label={t("layerInfo.button", { name })}
        className="max-h-(--radix-popover-content-available-height) w-[min(20rem,calc(100vw-1.5rem))] overflow-y-auto p-3"
        ref={contentRef}
        onClick={stop}
        onCloseAutoFocus={(event) => {
          const active = document.activeElement;
          const movedAway = active && active !== document.body && !contentRef.current?.contains(active);
          if (movedAway) event.preventDefault();
        }}
      >
        <LayerInfoBody name={name} info={info} />
      </PopoverContent>
    </Popover>
  );
}
