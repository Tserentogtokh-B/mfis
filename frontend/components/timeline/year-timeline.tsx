"use client";

import { ChevronLeft, ChevronRight, Pause, Play } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect } from "react";

import { Button } from "@/components/ui/button";
import { Slider } from "@/components/ui/slider";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { YEAR_RANGE } from "@/lib/config";
import { useDashboard } from "@/lib/store";

const TICKS = [2001, 2005, 2010, 2015, 2020, 2025];
const PLAY_INTERVAL_MS = 1100;

/** Bottom year slider 2001–2025 with play button (CLAUDE.md §2 scenario 4, §6.1). */
export function YearTimeline() {
  const t = useTranslations("timeline");
  const year = useDashboard((s) => s.year);
  const setYear = useDashboard((s) => s.setYear);
  const playing = useDashboard((s) => s.playing);
  const setPlaying = useDashboard((s) => s.setPlaying);
  const stepYear = useDashboard((s) => s.stepYear);
  const lossActive = useDashboard((s) => s.activeLayers.includes("loss-year"));
  const ndviActive = useDashboard((s) => s.activeLayers.includes("ndvi-summer"));

  useEffect(() => {
    if (!playing) return;
    const id = window.setInterval(stepYear, PLAY_INTERVAL_MS);
    return () => window.clearInterval(id);
  }, [playing, stepYear]);

  const span = YEAR_RANGE.max - YEAR_RANGE.min;

  return (
    <div className="bg-card relative z-20 flex h-16 shrink-0 items-center gap-2 border-t px-2 sm:gap-4 sm:px-4">
      <div className="flex items-center gap-0.5">
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label={t("prev")}
          onClick={() => setYear(year - 1)}
          disabled={year <= YEAR_RANGE.min}
          className="hidden sm:inline-flex"
        >
          <ChevronLeft aria-hidden />
        </Button>
        <Tooltip>
          <TooltipTrigger asChild>
            <Button
              size="icon"
              variant={playing ? "default" : "outline"}
              aria-label={playing ? t("pause") : t("play")}
              aria-pressed={playing}
              onClick={() => setPlaying(!playing)}
            >
              {playing ? <Pause aria-hidden /> : <Play aria-hidden />}
            </Button>
          </TooltipTrigger>
          <TooltipContent>{playing ? t("pause") : t("play")}</TooltipContent>
        </Tooltip>
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label={t("next")}
          onClick={() => setYear(year + 1)}
          disabled={year >= YEAR_RANGE.max}
          className="hidden sm:inline-flex"
        >
          <ChevronRight aria-hidden />
        </Button>
      </div>

      <div className="flex w-14 flex-col items-center leading-none">
        <span className="text-muted-foreground text-[10px] font-medium">{t("label")}</span>
        <output className="text-lg font-semibold tabular-nums" aria-live="polite">
          {year}
        </output>
      </div>

      <div className="relative min-w-0 flex-1 pb-4">
        <Slider
          min={YEAR_RANGE.min}
          max={YEAR_RANGE.max}
          step={1}
          value={[year]}
          onValueChange={([v]) => setYear(v)}
          aria-label={t("aria")}
        />
        <div aria-hidden className="text-muted-foreground absolute inset-x-0 top-5 h-4 text-[10px] tabular-nums">
          {TICKS.map((tick) => (
            <span
              key={tick}
              className="absolute -translate-x-1/2"
              style={{ left: `${((tick - YEAR_RANGE.min) / span) * 100}%` }}
            >
              {tick}
            </span>
          ))}
        </div>
      </div>

      <p className="text-muted-foreground hidden max-w-56 text-[11px] leading-tight xl:block">
        {ndviActive
          ? t("activeNdvi", { year })
          : lossActive
            ? t("activeLoss", { year })
            : t("noTemporal")}
      </p>
    </div>
  );
}
