"use client";

import { BarChart, LineChart } from "echarts/charts";
import { GridComponent, MarkAreaComponent, TooltipComponent } from "echarts/components";
import * as echarts from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import ReactEChartsCore from "echarts-for-react/lib/core";
import { useTranslations } from "next-intl";
import { useTheme } from "next-themes";
import { useMemo } from "react";

import type { Metric } from "@/lib/api";
import { formatDate, formatNumber } from "@/lib/format";
import { FWI_CLASSES } from "@/lib/palettes";
import { useAppLocale } from "@/lib/use-app-locale";
import { useReducedMotion } from "@/lib/use-reduced-motion";

echarts.use([BarChart, LineChart, GridComponent, TooltipComponent, MarkAreaComponent, CanvasRenderer]);

type Series = NonNullable<Metric["series"]>;

/** Index of the largest value (the bar the chart highlights, §6.4: one accent colour). */
export function peakIndex(values: readonly (number | null)[]): number {
  let best = -1;
  values.forEach((v, i) => {
    if (v !== null && (best < 0 || v > (values[best] ?? -Infinity))) best = i;
  });
  return best;
}

/**
 * Chart of a metric's series (§6.4): grey bars with the peak in the accent colour (loss by
 * year) or a line with the FWI class bands behind it. Axis labels carry units; the title is
 * the card's sentence.
 */
export function MetricChart({ metricKey, series }: { metricKey: string; series: Series }) {
  const t = useTranslations("chart");
  const locale = useAppLocale();
  const { resolvedTheme } = useTheme();
  const reduced = useReducedMotion();
  const dark = resolvedTheme === "dark";
  const title = metricKey === "fwi_latest" ? t("fwi") : t("loss");

  const option = useMemo(() => {
    const axis = dark ? "#a1a1aa" : "#52525b";
    const grid = dark ? "rgba(255,255,255,0.08)" : "rgba(0,0,0,0.06)";
    const muted = dark ? "#52525b" : "#cbd5e1";
    const accent = dark ? "#4ade80" : "#166534";
    const isBar = series.kind === "bar";
    const peak = peakIndex(series.y);
    const labels = series.x.map((x) => (typeof x === "string" ? formatDate(x, locale) : String(x)));
    const bands =
      series.thresholds && !isBar
        ? [0, ...series.thresholds].map((lo, i, all) => [
            {
              yAxis: lo,
              itemStyle: { color: FWI_CLASSES[i].color, opacity: dark ? 0.12 : 0.22 },
            },
            { yAxis: all[i + 1] ?? lo + 20 },
          ])
        : [];
    return {
      animation: !reduced,
      animationDuration: 700,
      animationEasing: "cubicOut",
      grid: { left: 44, right: 10, top: 12, bottom: 26 },
      tooltip: {
        trigger: "axis",
        valueFormatter: (v: number | null) =>
          v === null || v === undefined ? "—" : `${formatNumber(v, locale, isBar ? 0 : 1)} ${series.unit === "ha" ? (locale === "mn" ? "га" : "ha") : series.unit}`,
      },
      xAxis: {
        type: "category",
        data: labels,
        axisLine: { lineStyle: { color: grid } },
        axisTick: { show: false },
        axisLabel: {
          color: axis,
          fontSize: 10,
          interval: isBar ? 5 : Math.max(0, Math.floor(labels.length / 5) - 1),
          formatter: (v: string) => (isBar ? v : v.replace(/^\d{4} оны /, "")),
        },
      },
      yAxis: {
        type: "value",
        name: isBar ? (locale === "mn" ? "га" : "ha") : "FWI",
        nameTextStyle: { color: axis, fontSize: 10, padding: [0, 0, 0, -24] },
        splitLine: { lineStyle: { color: grid } },
        axisLabel: { color: axis, fontSize: 10, formatter: (v: number) => formatNumber(v, locale) },
      },
      series: [
        isBar
          ? {
              type: "bar",
              data: series.y.map((v, i) => ({
                value: v,
                itemStyle: { color: i === peak ? accent : muted, borderRadius: [2, 2, 0, 0] },
              })),
              barCategoryGap: "25%",
            }
          : {
              type: "line",
              data: series.y,
              connectNulls: false,
              showSymbol: false,
              smooth: 0.25,
              lineStyle: { color: accent, width: 1.6 },
              areaStyle: { color: accent, opacity: 0.08 },
              markArea: bands.length ? { silent: true, data: bands } : undefined,
            },
      ],
    };
  }, [series, dark, locale, reduced]);

  return (
    <figure className="flex flex-col gap-1" aria-label={t("aria", { title })}>
      <figcaption className="text-muted-foreground text-xs font-medium">{title}</figcaption>
      <ReactEChartsCore
        echarts={echarts}
        option={option}
        notMerge
        lazyUpdate
        style={{ height: 150, width: "100%" }}
        opts={{ renderer: "canvas" }}
      />
    </figure>
  );
}
