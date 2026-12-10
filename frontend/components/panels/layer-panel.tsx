"use client";

import { Clock } from "lucide-react";
import { useTranslations } from "next-intl";
import { useId, useState } from "react";

import { LayerInfoButton } from "@/components/panels/layer-info";
import { LegendSwatch } from "@/components/panels/legend";
import { Badge } from "@/components/ui/badge";
import { Switch } from "@/components/ui/switch";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import type { MapLayer } from "@/lib/api";
import {
  CLASS_LEGENDS,
  CONTEXT_LAYER_INFO,
  MODULE_CATALOG,
  RAMPS,
  RANGE_LEGENDS,
  type ClassEntry,
  type LayerInfo,
} from "@/lib/catalog";
import { AOI_STYLE, FIRMS_POINT, LIVE_FIRE, sampleRamp } from "@/lib/palettes";
import { formatDate, formatNumber, formatPercent } from "@/lib/format";
import { groupBySlug, pickLayer, yearRange } from "@/lib/layers";
import { PilotWarning } from "@/components/panels/model-brief";
import { useFireStatus, useFireSummary, useLayers, useSummary } from "@/lib/queries";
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
export const LIVE_SLUG = "live-fires";
/** Legend samples of a ramp: enough for a smooth bar, never one DOM node per raster value. */
const MAX_RAMP_SAMPLES = 64;

/** Near-real-time detections: freshness classes, counts and the feed's method note. */
export function LiveFiresDetail() {
  const t = useTranslations();
  const locale = useAppLocale();
  const status = useFireStatus();
  const counts = status.freshCounts;
  return (
    <div className="bg-muted/50 mx-1 mt-1 mb-2 flex flex-col gap-2 rounded-lg border p-2.5 text-xs">
      <ul className="flex flex-col gap-1">
        <li className="flex items-center gap-2 tabular-nums">
          <span className="relative flex size-3 items-center justify-center" aria-hidden>
            <span className="live-ping absolute size-3 rounded-full" style={{ background: LIVE_FIRE.halo }} />
            <span className="relative size-2.5 rounded-full ring-1 ring-white" style={{ background: LIVE_FIRE.fresh }} />
          </span>
          <span className="flex-1">{t("legend.live.new")}</span>
          {counts && <span className="text-muted-foreground">{formatNumber(counts.day_forest, locale)}</span>}
        </li>
        <li className="flex items-center gap-2 tabular-nums">
          <span className="flex size-3 items-center justify-center" aria-hidden>
            <span className="size-2 rounded-full opacity-70 ring-1 ring-white" style={{ background: LIVE_FIRE.color }} />
          </span>
          <span className="flex-1">{t("legend.live.recent")}</span>
          {counts && (
            <span className="text-muted-foreground">{formatNumber(counts.week_forest - counts.day_forest, locale)}</span>
          )}
        </li>
      </ul>
      <p className="text-muted-foreground leading-snug">{t("legend.liveNote")}</p>
      <p className="text-muted-foreground border-t pt-1.5 leading-snug">© NASA FIRMS (LANCE / EOSDIS)</p>
    </div>
  );
}

/** FIRMS detections for the selected year, with method note and attribution. */
export function FiresDetail() {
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
          : summary.data && !summary.isError ? t("legend.firesNone", { year }) : t("landing.unavailable")}
      </p>
      <ul className="flex flex-col gap-1">
        <li className="flex items-center gap-2">
          <span aria-hidden className="size-3 rounded-full border border-white" style={{ background: FIRMS_POINT.color }} />
          {t("landing.fires.legendForest")}
        </li>
        <li className="flex items-center gap-2">
          <span aria-hidden className="size-3 rounded-full border-2" style={{ borderColor: FIRMS_POINT.other }} />
          {t("landing.fires.legendOther")}
        </li>
      </ul>
      <p className="text-muted-foreground leading-snug">{t("legend.firmsNote")}</p>
      <p className="text-muted-foreground border-t pt-1.5 leading-snug">
        © NASA FIRMS (LANCE / EOSDIS) · {summary.data?.sources.join(", ")}
      </p>
    </div>
  );
}

/** The m03 pilot warning next to the susceptibility legend (from the current summary). */
function SusceptibilityWarning() {
  const aoiId = useDashboard((s) => s.aoiId);
  const summary = useSummary(aoiId);
  const warning = summary.data?.modules.find((m) => m.module === "m03")?.model?.pilot_warning;
  return warning ? <PilotWarning warning={warning} /> : null;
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
              className="hatch-low-confidence size-3 shrink-0 rounded-[3px] ring-1 ring-black/10"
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
      {layer.slug === "health-z" && layer.year !== null && (
        <p className="font-medium">
          {t("legend.healthYear", {
            year: layer.year,
            baseline: ((legend.baseline_years as number[] | undefined) ?? []).join("–"),
          })}
        </p>
      )}
      {layer.slug === "health-z" && (
        <p className="text-muted-foreground leading-snug">{t("legend.healthNote")}</p>
      )}
      {layer.slug === "health-trend" && (
        <p className="text-muted-foreground leading-snug">{t("legend.trendNote")}</p>
      )}
      {layer.slug === "fire-susceptibility" && <SusceptibilityWarning />}
      {layer.slug === "fire-susceptibility" && (
        <p className="text-muted-foreground leading-snug">
          {t("legend.susceptibilityNote", {
            n: legend.holdout_positives ?? 0,
            from: legend.holdout_years?.[0] ?? "",
            to: legend.holdout_years?.[1] ?? "",
          })}
        </p>
      )}
      {layer.slug === "fwi-latest" && (
        <p className="text-muted-foreground leading-snug">
          {t("legend.fwiNote", { date: formatDate(String(legend.date ?? ""), locale) })}
        </p>
      )}
      {layer.slug === "fire-danger-daily" && (
        <p className="text-muted-foreground leading-snug">
          {t("legend.dangerNote", { date: formatDate(String(legend.date ?? ""), locale) })}
        </p>
      )}
      {legend.model && <p>{t("legend.model", { model: legend.model })}</p>}
      {layer.slug === "forest-mask" && (
        <p className="text-muted-foreground leading-snug">{t("legend.areaFromReference")}</p>
      )}
      {layer.slug === "national-tree-cover" && (
        <p className="text-muted-foreground leading-snug">{t("legend.treeNote")}</p>
      )}
      <p className="text-muted-foreground border-t pt-1.5 leading-snug">
        © {layer.source_attribution} · {layer.license}
      </p>
    </div>
  );
}

/** Legend, time filter and attribution for a switched-on layer (§4.3, §6.4). */
export function LayerDetail({ layer, years }: { layer: MapLayer | null; years: number[] }) {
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
  const ranges = RANGE_LEGENDS[layer.slug];
  if (legend.type === "ranges" && ranges) {
    return (
      <ClassLegendDetail
        layer={layer}
        classes={ranges.map((r) => ({ value: r.min, color: r.color, labelKey: r.labelKey }))}
        opacity={0.8}
      />
    );
  }
  const [min, max] = legend.rescale ?? [0, 1];
  const offset = legend.value_offset ?? 0;
  const ramp = RAMPS[legend.colormap ?? layer.palette] ?? [];
  const steps = Math.min(MAX_RAMP_SAMPLES, Math.max(2, max - min + 1));
  const colors = ramp.length ? sampleRamp(ramp, steps) : [];
  const cumulative = legend.temporal === "cumulative";
  const visible = cumulative ? year - offset : max;
  const stepValue = (i: number) => min + (i * (max - min)) / Math.max(1, steps - 1);
  return (
    <div className="bg-muted/50 mx-1 mt-1 mb-2 flex flex-col gap-2 rounded-lg border p-2.5 text-xs">
      <div className="flex h-3 overflow-hidden rounded-[3px] ring-1 ring-black/10 dark:ring-white/15" aria-hidden>
        {colors.map((c, i) => (
          <span
            key={c + i}
            className="h-full flex-1"
            style={{ background: c, opacity: stepValue(i) <= visible ? 1 : 0.15 }}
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
      {layer.slug === "biomass" && (
        <p className="text-muted-foreground leading-snug">{t("legend.biomassNote")}</p>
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

/**
 * Body of the layer panel: the header's layers menu (``details=false``, legends then live in
 * the map's legend dock) and the mobile sheet (``details=true``).
 */
export function LayerPanelContent({
  details = true,
  className,
}: {
  details?: boolean;
  className?: string;
}) {
  const t = useTranslations();
  const uid = useId();
  const showBoundaries = useDashboard((s) => s.showBoundaries);
  const setShowBoundaries = useDashboard((s) => s.setShowBoundaries);
  const active = useDashboard((s) => s.activeLayers);
  const toggleLayer = useDashboard((s) => s.toggleLayer);
  const layers = useLayers();
  const fireSummary = useFireSummary();
  const firesReady = (fireSummary.data?.total ?? 0) > 0;
  const year = useDashboard((s) => s.year);
  const available = groupBySlug(layers.data ?? []);
  // One description open at a time: opening another closes the previous one.
  const [openInfo, setOpenInfo] = useState<string | null>(null);
  const infoButton = (key: string, name: string, info: LayerInfo) => (
    <LayerInfoButton
      name={name}
      info={info}
      open={openInfo === key}
      onOpenChange={(open) => setOpenInfo((current) => (open ? key : current === key ? null : current))}
    />
  );
  const switchId = (key: string) => `${uid}-layer-${key}`;

  return (
    <div className={cn("flex flex-col gap-5 p-3", className)}>
      <section aria-labelledby="ctx-layers" className="flex flex-col gap-1">
        <h3 id="ctx-layers" className="text-muted-foreground px-1 pb-1 text-[11px] font-semibold tracking-wide uppercase">
          {t("layers.context")}
        </h3>
        <div className="flex items-center gap-1 rounded-lg px-1 py-1">
          <span className="flex flex-1 items-center gap-3 py-0.5">
            <span
              aria-hidden
              className="h-2.5 w-12 rounded-[3px] border-2"
              style={{ borderColor: AOI_STYLE.line, background: `${AOI_STYLE.line}12` }}
            />
            <span className="flex-1">{t("layers.aoi")}</span>
          </span>
          {infoButton("aoi", t("layers.aoi"), CONTEXT_LAYER_INFO.aoi)}
          <Switch checked disabled aria-label={t("layers.aoi")} className="ml-1" />
        </div>
        <div className="hover:bg-accent flex items-center gap-1 rounded-lg px-1 py-1">
          <label htmlFor={switchId("boundaries")} className="flex flex-1 cursor-pointer items-center gap-3 py-0.5">
            <span
              aria-hidden
              className="h-0 w-12 border-t border-dashed border-zinc-500 dark:border-zinc-400"
            />
            <span className="flex-1">{t("layers.boundaries")}</span>
          </label>
          {infoButton("boundaries", t("layers.boundaries"), CONTEXT_LAYER_INFO.boundaries)}
          <Switch
            id={switchId("boundaries")}
            checked={showBoundaries}
            onCheckedChange={setShowBoundaries}
            aria-label={t("layers.boundaries")}
            className="ml-1"
          />
        </div>
        {BASE_LAYERS.map(({ slug, swatch }) => {
          const choice = pickLayer(available.get(slug), year);
          if (!choice.layer) return null;
          const label =
            slug === "s2-truecolor"
              ? t("layers.truecolor", { year: choice.layer.year ?? "" })
              : t("layers.hillshade");
          return (
            <div key={slug} className="flex flex-col">
              <div className="hover:bg-accent flex items-center gap-1 rounded-lg px-1 py-1">
                <label htmlFor={switchId(slug)} className="flex flex-1 cursor-pointer items-center gap-3 py-0.5">
                  <span
                    aria-hidden
                    className={cn("h-2.5 w-12 rounded-[3px] ring-1 ring-black/10 dark:ring-white/15", swatch)}
                  />
                  <span className="flex-1">{label}</span>
                </label>
                {infoButton(slug, label, CONTEXT_LAYER_INFO[slug])}
                <Switch
                  id={switchId(slug)}
                  checked={active.includes(slug)}
                  onCheckedChange={() => toggleLayer(slug)}
                  aria-label={label}
                  className="ml-1"
                />
              </div>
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
          (l) => available.has(l.slug) || (l.slug === FIRES_SLUG && firesReady) || l.slug === LIVE_SLUG,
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
                const isLive = spec.slug === LIVE_SLUG;
                if (!records && !(isFires && firesReady) && !isLive) {
                  return (
                    <li key={spec.slug} className="flex items-center gap-1">
                      <Tooltip>
                        <TooltipTrigger asChild>
                          <div
                            className="text-foreground/60 focus-visible:ring-ring/50 flex min-w-0 flex-1 items-center gap-3 rounded-lg px-1 py-1.5 outline-none focus-visible:ring-3"
                            tabIndex={0}
                          >
                            {label}
                          </div>
                        </TooltipTrigger>
                        <TooltipContent side="right" className="max-w-56">
                          {t("layers.notReadyHint")}
                        </TooltipContent>
                      </Tooltip>
                      {infoButton(spec.slug, name, spec.info)}
                    </li>
                  );
                }
                const on = active.includes(spec.slug);
                return (
                  <li key={spec.slug} className="flex flex-col">
                    <div className="hover:bg-accent flex items-center gap-1 rounded-lg px-1 py-1 font-medium">
                      <label
                        htmlFor={switchId(spec.slug)}
                        className="flex min-w-0 flex-1 cursor-pointer items-center gap-3 py-0.5"
                      >
                        {label}
                      </label>
                      {infoButton(spec.slug, name, spec.info)}
                      <Switch
                        id={switchId(spec.slug)}
                        checked={on}
                        onCheckedChange={() => toggleLayer(spec.slug)}
                        aria-label={name}
                        className="ml-1"
                      />
                    </div>
                    {on &&
                      details &&
                      (isFires ? (
                        <FiresDetail />
                      ) : isLive ? (
                        <LiveFiresDetail />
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
