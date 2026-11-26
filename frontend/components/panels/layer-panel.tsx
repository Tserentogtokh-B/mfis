"use client";

import { Clock, PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { useTranslations } from "next-intl";

import { LegendSwatch } from "@/components/panels/legend";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import type { MapLayer } from "@/lib/api";
import { CLASS_LEGENDS, MODULE_CATALOG, RAMPS, type ClassEntry } from "@/lib/catalog";
import { AOI_STYLE, LOW_CONFIDENCE, sampleRamp } from "@/lib/palettes";
import { formatNumber, formatPercent } from "@/lib/format";
import { groupBySlug, pickLayer, yearRange } from "@/lib/layers";
import { useFireSummary, useLayers } from "@/lib/queries";
import { useDashboard } from "@/lib/store";
import { useAppLocale } from "@/lib/use-app-locale";
import { cn } from "@/lib/utils";

function ModuleNumber({ id, className }: { id: string; className?: string }) {
  return (
    <span
      className={cn(
        "bg-muted text-muted-foreground inline-flex h-5 min-w-7 items-center justify-center rounded-md px-1 text-[11px] font-semibold tabular-nums",
        className,
      )}
    >
      {id.slice(1)}
    </span>
  );
}

/** Basemap-context rasters, bottom to top. */
export const BASE_LAYERS = [
  { slug: "s2-truecolor", swatch: "bg-gradient-to-r from-emerald-900 via-lime-700 to-amber-200" },
  { slug: "hillshade", swatch: "bg-gradient-to-r from-zinc-700 via-zinc-300 to-zinc-500" },
] as const;

export const FIRES_SLUG = "active-fires";

/** FIRMS detections for the selected year, with method note and attribution. */
function FiresDetail() {
  const t = useTranslations();
  const locale = useAppLocale();
  const year = useDashboard((s) => s.year);
  const summary = useFireSummary();
  const counts = summary.data?.by_year[String(year)];
  return (
    <div className="bg-muted/50 mx-1 mt-1 mb-2 flex flex-col gap-2 rounded-lg border p-2.5 text-xs">
      <p className="font-medium tabular-nums">
        {counts
          ? t("legend.firesYear", {
              year,
              all: formatNumber(counts.all, locale),
              forest: formatNumber(counts.forest, locale),
            })
          : t("legend.firesNone", { year })}
      </p>
      <p className="text-muted-foreground leading-snug">{t("legend.firmsNote")}</p>
      <p className="text-muted-foreground border-t pt-1.5 leading-snug">
        © NASA FIRMS (LANCE / EOSDIS) · {summary.data?.sources.join(", ")}
      </p>
    </div>
  );
}

/** Class legend (forest mask, burn severity, susceptibility) with shares and notes. */
function ClassLegendDetail({
  layer,
  classes,
  opacity,
}: {
  layer: MapLayer;
  classes: readonly ClassEntry[];
  opacity: number;
}) {
  const t = useTranslations();
  const locale = useAppLocale();
  const legend = layer.legend_json;
  const shares = legend.class_share;
  const stats = new Map((legend.class_stats ?? []).map((c) => [c.class, c]));
  return (
    <div className="bg-muted/50 mx-1 mt-1 mb-2 flex flex-col gap-2 rounded-lg border p-2.5 text-xs">
      <ul className="flex flex-col gap-1">
        {classes.map((c) => (
          <li key={c.value} className="flex items-center gap-2 tabular-nums">
            <span
              aria-hidden
              className="size-3 shrink-0 rounded-[3px] ring-1 ring-black/10 dark:ring-white/15"
              style={{ background: c.color, opacity }}
            />
            <span className="flex-1">{t(`legend.${c.labelKey as "forest"}`)}</span>
            {shares?.[String(c.value)] !== undefined && (
              <span className="text-muted-foreground">{formatPercent(shares[String(c.value)], locale)}</span>
            )}
            {stats.get(c.value) && (
              <span className="text-muted-foreground text-right">
                {t("legend.forestShare", { share: formatPercent(stats.get(c.value)?.forest_share ?? 0, locale, 0) })}
                {stats.get(c.value)?.holdout_fire_share !== undefined && (
                  <>
                    {" · "}
                    {t("legend.fireShare", {
                      share: formatPercent(stats.get(c.value)?.holdout_fire_share ?? 0, locale, 0),
                    })}
                  </>
                )}
              </span>
            )}
          </li>
        ))}
        {legend.low_confidence_bidx !== undefined && (
          <li className="flex items-center gap-2 tabular-nums">
            <span
              aria-hidden
              className="size-3 shrink-0 rounded-[3px] ring-1 ring-black/10"
              style={{ background: LOW_CONFIDENCE.color, opacity: LOW_CONFIDENCE.opacity }}
            />
            <span className="flex-1">
              {t("legend.lowConfidence", { min: legend.low_confidence_min_obs ?? 3 })}
            </span>
            {legend.low_confidence_share !== undefined && (
              <span className="text-muted-foreground">{formatPercent(legend.low_confidence_share, locale)}</span>
            )}
          </li>
        )}
      </ul>
      {layer.slug === "burn-severity" && layer.year !== null && (
        <p className="font-medium">{t("legend.severityYear", { prev: layer.year - 1, year: layer.year })}</p>
      )}
      {layer.slug === "burn-severity" && (
        <p className="text-muted-foreground leading-snug">{t("legend.severityNote")}</p>
      )}
      {layer.slug === "fire-susceptibility" && (
        <p className="text-muted-foreground leading-snug">
          {t("legend.susceptibilityNote", {
            n: legend.holdout_positives ?? 0,
            from: legend.holdout_years?.[0] ?? "",
            to: legend.holdout_years?.[1] ?? "",
          })}
        </p>
      )}
      {legend.model && <p>{t("legend.model", { model: legend.model })}</p>}
      {layer.slug === "forest-mask" && (
        <p className="text-muted-foreground leading-snug">{t("legend.areaFromReference")}</p>
      )}
      <p className="text-muted-foreground border-t pt-1.5 leading-snug">
        © {layer.source_attribution} · {layer.license}
      </p>
    </div>
  );
}

/** Legend, time filter and attribution for a switched-on layer (§4.3, §6.4). */
function LayerDetail({ layer, years }: { layer: MapLayer | null; years: number[] }) {
  const t = useTranslations();
  const locale = useAppLocale();
  const year = useDashboard((s) => s.year);
  if (!layer) {
    return (
      <p className="bg-muted/50 text-muted-foreground mx-1 mt-1 mb-2 rounded-lg border p-2.5 text-xs" role="status">
        {t("legend.noDataYear", { year, range: yearRange(years) })}
      </p>
    );
  }
  const legend = layer.legend_json;
  const classLegend = CLASS_LEGENDS[layer.slug];
  if (legend.type === "classes" && classLegend) {
    return <ClassLegendDetail layer={layer} classes={classLegend.classes} opacity={classLegend.opacity} />;
  }
  const [min, max] = legend.rescale ?? [0, 1];
  const offset = legend.value_offset ?? 0;
  const ramp = RAMPS[legend.colormap ?? layer.palette] ?? [];
  const colors = ramp.length ? sampleRamp(ramp, Math.max(2, max - min + 1)) : [];
  const cumulative = legend.temporal === "cumulative";
  const visible = cumulative ? year - offset : max;
  return (
    <div className="bg-muted/50 mx-1 mt-1 mb-2 flex flex-col gap-2 rounded-lg border p-2.5 text-xs">
      <div className="flex h-3 overflow-hidden rounded-[3px] ring-1 ring-black/10 dark:ring-white/15" aria-hidden>
        {colors.map((c, i) => (
          <span
            key={c + i}
            className="h-full flex-1"
            style={{ background: c, opacity: min + i <= visible ? 1 : 0.15 }}
          />
        ))}
      </div>
      <div className="text-muted-foreground flex justify-between tabular-nums">
        <span>{legend.label_min ?? min + offset}</span>
        <span>{legend.label_max ?? max + offset}</span>
      </div>
      {legend.temporal === "yearly" && layer.year !== null && (
        <p className="font-medium">{t("legend.yearShown", { year: layer.year })}</p>
      )}
      {legend.source === "landsat8_harmonized" && (
        <p className="border-warning/40 bg-warning/10 rounded-md border px-2 py-1.5 leading-snug" role="note">
          {t("legend.landsatFill")}
          {legend.calibration?.holdout_rmse !== undefined && (
            <>
              {" "}
              {t("legend.calibrationSkill", {
                rmse: formatNumber(legend.calibration.holdout_rmse, locale, 3),
              })}
            </>
          )}
        </p>
      )}
      {legend.low_obs_share !== undefined && (
        <p className="tabular-nums">
          <span className="hatch-low-confidence mr-1.5 inline-block size-2.5 rounded-[2px] align-middle ring-1 ring-black/10" aria-hidden />
          {t("legend.lowObsShare", {
            share: formatPercent(legend.low_obs_share, locale),
            min: legend.min_obs ?? 3,
          })}
        </p>
      )}
      {layer.slug === "ndvi-summer" && (
        <p className="text-muted-foreground leading-snug">
          {t("legend.ndviNote")} {t("legend.lowObs")}
        </p>
      )}
      {cumulative && (
        <p className="font-medium">
          {t(layer.slug === "disturbance-year" ? "legend.disturbanceUpTo" : "legend.lossUpTo", {
            year: Math.min(year, max + offset),
          })}
        </p>
      )}
      {layer.slug === "disturbance-year" && (
        <>
          <p className="text-muted-foreground leading-snug">{t("legend.disturbanceNote")}</p>
          {typeof legend.year_agreement_where_both === "number" && (
            <p className="tabular-nums">
              {t("legend.agreement", { share: formatPercent(legend.year_agreement_where_both, locale) })}
            </p>
          )}
          {typeof legend.landtrendr_pixels_also_hansen === "number" && (
            <p className="tabular-nums">
              {t("legend.alsoHansen", { share: formatPercent(legend.landtrendr_pixels_also_hansen, locale) })}
            </p>
          )}
        </>
      )}
      {layer.slug === "loss-year" && (
        <p className="text-muted-foreground leading-snug">{t("layers.reference")}</p>
      )}
      <p className="text-muted-foreground border-t pt-1.5 leading-snug">
        © {layer.source_attribution} · {layer.license}
      </p>
    </div>
  );
}

/** Body of the layer panel, shared by the desktop sidebar and the mobile sheet. */
export function LayerPanelContent() {
  const t = useTranslations();
  const showBoundaries = useDashboard((s) => s.showBoundaries);
  const setShowBoundaries = useDashboard((s) => s.setShowBoundaries);
  const active = useDashboard((s) => s.activeLayers);
  const toggleLayer = useDashboard((s) => s.toggleLayer);
  const layers = useLayers();
  const fireSummary = useFireSummary();
  const firesReady = (fireSummary.data?.total ?? 0) > 0;
  const year = useDashboard((s) => s.year);
  const available = groupBySlug(layers.data ?? []);

  return (
    <div className="flex flex-col gap-5 p-3">
      <section aria-labelledby="ctx-layers" className="flex flex-col gap-1">
        <h3 id="ctx-layers" className="text-muted-foreground px-1 pb-1 text-[11px] font-semibold tracking-wide uppercase">
          {t("layers.context")}
        </h3>
        <div className="flex items-center gap-3 rounded-lg px-1 py-1.5">
          <span
            aria-hidden
            className="h-2.5 w-12 rounded-[3px] border-2"
            style={{ borderColor: AOI_STYLE.line, background: `${AOI_STYLE.line}12` }}
          />
          <span className="flex-1">{t("layers.aoi")}</span>
          <Switch checked disabled aria-label={t("layers.aoi")} />
        </div>
        <label className="hover:bg-accent flex cursor-pointer items-center gap-3 rounded-lg px-1 py-1.5">
          <span
            aria-hidden
            className="h-0 w-12 border-t border-dashed border-zinc-500 dark:border-zinc-400"
          />
          <span className="flex-1">{t("layers.boundaries")}</span>
          <Switch
            checked={showBoundaries}
            onCheckedChange={setShowBoundaries}
            aria-label={t("layers.boundaries")}
          />
        </label>
        {BASE_LAYERS.map(({ slug, swatch }) => {
          const choice = pickLayer(available.get(slug), year);
          if (!choice.layer) return null;
          const label =
            slug === "s2-truecolor"
              ? t("layers.truecolor", { year: choice.layer.year ?? "" })
              : t("layers.hillshade");
          return (
            <div key={slug} className="flex flex-col">
              <label className="hover:bg-accent flex cursor-pointer items-center gap-3 rounded-lg px-1 py-1.5">
                <span
                  aria-hidden
                  className={cn("h-2.5 w-12 rounded-[3px] ring-1 ring-black/10 dark:ring-white/15", swatch)}
                />
                <span className="flex-1">{label}</span>
                <Switch
                  checked={active.includes(slug)}
                  onCheckedChange={() => toggleLayer(slug)}
                  aria-label={label}
                />
              </label>
              {active.includes(slug) && (
                <p className="text-muted-foreground mx-1 mb-1 text-[11px] leading-snug">
                  © {choice.layer.source_attribution}
                </p>
              )}
            </div>
          );
        })}
      </section>

      {MODULE_CATALOG.filter((m) => m.layers.length > 0).map((module) => {
        const ready = module.layers.some(
          (l) => available.has(l.slug) || (l.slug === FIRES_SLUG && firesReady),
        );
        return (
          <section key={module.id} aria-labelledby={`mod-${module.id}`} className="flex flex-col gap-1">
            <h3 id={`mod-${module.id}`} className="flex items-center gap-2 px-1 pb-1 text-[13px] font-semibold">
              <ModuleNumber id={module.id} />
              <span className="min-w-0 flex-1 truncate">{t(`modules.${module.id}.name`)}</span>
              {!ready && (
                <Badge variant="outline" className="text-muted-foreground h-5 px-1.5 text-[10px] font-medium">
                  {t("layers.notReady")}
                </Badge>
              )}
            </h3>
            <ul className="flex flex-col gap-0.5">
              {module.layers.map((spec) => {
                const records = available.get(spec.slug);
                const choice = pickLayer(records, year);
                const name = t(`layers.items.${spec.slug}`);
                const label = (
                  <>
                    <LegendSwatch spec={spec.legend} />
                    <span className="flex min-w-0 flex-1 items-center gap-1.5">
                      <span className="truncate">{name}</span>
                      {spec.temporal && (
                        <Clock className="text-muted-foreground size-3 shrink-0" aria-label={t("layers.temporal")} />
                      )}
                    </span>
                  </>
                );
                const isFires = spec.slug === FIRES_SLUG;
                if (!records && !(isFires && firesReady)) {
                  return (
                    <li key={spec.slug}>
                      <Tooltip>
                        <TooltipTrigger asChild>
                          <div
                            className="text-foreground/60 focus-visible:ring-ring/50 flex items-center gap-3 rounded-lg px-1 py-1.5 outline-none focus-visible:ring-3"
                            tabIndex={0}
                          >
                            {label}
                          </div>
                        </TooltipTrigger>
                        <TooltipContent side="right" className="max-w-56">
                          {t("layers.notReadyHint")}
                        </TooltipContent>
                      </Tooltip>
                    </li>
                  );
                }
                const on = active.includes(spec.slug);
                return (
                  <li key={spec.slug} className="flex flex-col">
                    <label className="hover:bg-accent flex cursor-pointer items-center gap-3 rounded-lg px-1 py-1.5 font-medium">
                      {label}
                      <Switch checked={on} onCheckedChange={() => toggleLayer(spec.slug)} aria-label={name} />
                    </label>
                    {on &&
                      (isFires ? (
                        <FiresDetail />
                      ) : (
                        <LayerDetail layer={choice.layer} years={choice.years} />
                      ))}
                  </li>
                );
              })}
            </ul>
          </section>
        );
      })}
    </div>
  );
}

/** Collapsible left sidebar (CLAUDE.md §6.1). */
export function LayerPanel() {
  const t = useTranslations();
  const open = useDashboard((s) => s.leftOpen);
  const toggle = useDashboard((s) => s.toggleLeft);

  return (
    <aside
      aria-label={t("layers.title")}
      className={cn(
        "bg-sidebar relative z-10 hidden shrink-0 flex-col border-r transition-[width] duration-200 lg:flex",
        open ? "w-72" : "w-14",
      )}
    >
      <div className={cn("flex h-11 items-center border-b px-2", open ? "justify-between" : "justify-center")}>
        {open && <h2 className="px-1 text-sm font-semibold">{t("layers.title")}</h2>}
        <Tooltip>
          <TooltipTrigger asChild>
            <Button
              variant="ghost"
              size="icon-sm"
              onClick={toggle}
              aria-expanded={open}
              aria-label={open ? t("layers.collapse") : t("layers.expand")}
            >
              {open ? <PanelLeftClose aria-hidden /> : <PanelLeftOpen aria-hidden />}
            </Button>
          </TooltipTrigger>
          <TooltipContent side="right">{open ? t("layers.collapse") : t("layers.expand")}</TooltipContent>
        </Tooltip>
      </div>
      {open ? (
        <div className="scroll-thin min-h-0 flex-1 overflow-y-auto overscroll-contain">
          <LayerPanelContent />
        </div>
      ) : (
        <nav className="flex flex-col items-center gap-2 py-3" aria-label={t("layers.title")}>
          {MODULE_CATALOG.filter((m) => m.layers.length > 0).map((m) => (
            <Tooltip key={m.id}>
              <TooltipTrigger asChild>
                <button
                  type="button"
                  onClick={toggle}
                  className="focus-visible:ring-ring/50 rounded-md outline-none focus-visible:ring-3"
                  aria-label={t(`modules.${m.id}.name`)}
                >
                  <ModuleNumber id={m.id} className="h-7 min-w-8" />
                </button>
              </TooltipTrigger>
              <TooltipContent side="right">{t(`modules.${m.id}.name`)}</TooltipContent>
            </Tooltip>
          ))}
        </nav>
      )}
    </aside>
  );
}
