"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ChevronLeft, ChevronRight, ExternalLink, SkipForward, Undo2 } from "lucide-react";
import dynamic from "next/dynamic";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { toast } from "sonner";

import { BrandMark } from "@/components/brand";
import type { ReferenceBasemap } from "@/components/reference/reference-map";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Link } from "@/i18n/navigation";
import {
  api,
  type LabelInput,
  type ReferenceAnswer,
  type ReferenceSample,
  type ReferenceSet,
} from "@/lib/api";
import { formatNumber } from "@/lib/format";
import { groupBySlug, pickLayer } from "@/lib/layers";
import { imageryLinks, nextUnlabelled } from "@/lib/reference";
import { useErrorMessage, useLayers } from "@/lib/queries";
import { useAppLocale } from "@/lib/use-app-locale";
import { cn } from "@/lib/utils";

const ReferenceMap = dynamic(() => import("@/components/reference/reference-map"), {
  ssr: false,
  loading: () => <Skeleton className="size-full rounded-none" />,
});

const MODULE = "m01";
type Interpreter = "a" | "b";
const COVER_STEPS = [0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100] as const;
const ANSWERS: { value: ReferenceAnswer; key: string; style: string }[] = [
  { value: "1", key: "1", style: "data-[on=true]:bg-brand data-[on=true]:text-white" },
  { value: "0", key: "0", style: "data-[on=true]:bg-zinc-700 data-[on=true]:text-white" },
  { value: "x", key: "X", style: "data-[on=true]:bg-amber-700 data-[on=true]:text-white" },
];
const CELL_STYLE: Record<ReferenceAnswer | "none", string> = {
  "1": "bg-brand",
  "0": "bg-zinc-500",
  x: "bg-amber-500",
  none: "bg-transparent ring-1 ring-inset ring-zinc-300 dark:ring-zinc-600",
};
const KEY_INTERPRETER = "mfis.reference.interpreter";
const KEY_IMAGERY = "mfis.reference.imagery";
const STORE_EVENT = "mfis-storage";

function subscribe(onChange: () => void): () => void {
  window.addEventListener("storage", onChange);
  window.addEventListener(STORE_EVENT, onChange);
  return () => {
    window.removeEventListener("storage", onChange);
    window.removeEventListener(STORE_EVENT, onChange);
  };
}

/** A localStorage value as React state (empty on the server, no hydration mismatch). */
function useStored(key: string): [string, (value: string) => void] {
  const value = useSyncExternalStore(
    subscribe,
    () => window.localStorage.getItem(key) ?? "",
    () => "",
  );
  const set = useCallback(
    (next: string) => {
      window.localStorage.setItem(key, next);
      window.dispatchEvent(new Event(STORE_EVENT));
    },
    [key],
  );
  return [value, set];
}

type PanelProps = {
  sample: ReferenceSample;
  lastImagery: string;
  onAnswer: (value: ReferenceAnswer, fields: Omit<LabelInput, "label">) => void;
  onClear: () => void;
  onMove: (delta: number) => void;
  onNextOpen: () => void;
};

/** Answer buttons and optional fields of one sample (state resets per sample via ``key``). */
function SamplePanel({ sample, lastImagery, onAnswer, onClear, onMove, onNextOpen }: PanelProps) {
  const t = useTranslations("reference");
  const [cover, setCover] = useState<number | null>(sample.tree_cover_pct);
  const [imagery, setImagery] = useState(sample.imagery || lastImagery);
  const [notes, setNotes] = useState(sample.notes);
  const links = imageryLinks(sample);

  const answer = useCallback(
    (value: ReferenceAnswer) => onAnswer(value, { tree_cover_pct: cover, imagery, notes }),
    [onAnswer, cover, imagery, notes],
  );

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const target = e.target as HTMLElement | null;
      if (target && ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName)) return;
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      const k = e.key.toLowerCase();
      if (k === "1") answer("1");
      else if (k === "0") answer("0");
      else if (k === "x") answer("x");
      else if (k === "arrowright" || k === "n") onMove(1);
      else if (k === "arrowleft" || k === "p") onMove(-1);
      else return;
      e.preventDefault();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [answer, onMove]);

  return (
    <>
      <section aria-labelledby="ref-question" className="flex flex-col gap-3">
        <h2 id="ref-question" className="text-[15px] leading-snug font-semibold">
          {t("question")}
        </h2>
        <div className="grid grid-cols-3 gap-2">
          {ANSWERS.map((a) => (
            <Button
              key={a.value}
              variant="outline"
              data-on={sample.label === a.value}
              aria-pressed={sample.label === a.value}
              className={cn("h-14 flex-col gap-0.5 text-[13px] font-semibold", a.style)}
              onClick={() => answer(a.value)}
            >
              {t(`answer.${a.value}`)}
              <kbd className="text-[10px] font-normal opacity-70">{a.key}</kbd>
            </Button>
          ))}
        </div>
        <p className="text-muted-foreground text-xs leading-relaxed">{t("criteria")}</p>
      </section>

      <section className="flex flex-col gap-2" aria-labelledby="ref-cover">
        <h3 id="ref-cover" className="text-xs font-medium">
          {t("cover")}
        </h3>
        <div className="flex flex-wrap gap-1">
          {COVER_STEPS.map((c) => (
            <Button
              key={c}
              type="button"
              size="sm"
              variant={cover === c ? "default" : "outline"}
              className="h-7 min-w-10 px-2 text-xs tabular-nums"
              aria-pressed={cover === c}
              onClick={() => setCover(cover === c ? null : c)}
            >
              {c}%
            </Button>
          ))}
        </div>
        <label className="flex flex-col gap-1 text-xs font-medium">
          {t("imagery")}
          <Input
            value={imagery}
            onChange={(e) => setImagery(e.target.value)}
            placeholder={t("imageryPlaceholder")}
            maxLength={120}
          />
        </label>
        <label className="flex flex-col gap-1 text-xs font-medium">
          {t("notes")}
          <Textarea
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder={t("notesPlaceholder")}
            maxLength={500}
            rows={2}
          />
        </label>
      </section>

      <section className="flex flex-col gap-2" aria-labelledby="ref-imagery">
        <h3 id="ref-imagery" className="text-xs font-medium">
          {t("highres")}
        </h3>
        <div className="flex flex-wrap gap-2">
          <Button asChild variant="outline" size="sm" className="gap-1.5">
            <a href={links.earth} target="_blank" rel="noreferrer">
              <ExternalLink aria-hidden /> Google Earth
            </a>
          </Button>
          <Button asChild variant="outline" size="sm" className="gap-1.5">
            <a href={links.maps} target="_blank" rel="noreferrer">
              <ExternalLink aria-hidden /> Google Maps
            </a>
          </Button>
        </div>
        <p className="text-muted-foreground text-xs leading-relaxed">{t("highresHint")}</p>
      </section>

      <nav className="flex flex-wrap items-center gap-2" aria-label={t("navigation")}>
        <Button variant="outline" size="sm" onClick={() => onMove(-1)} className="gap-1">
          <ChevronLeft aria-hidden /> {t("prev")}
        </Button>
        <Button variant="outline" size="sm" onClick={() => onMove(1)} className="gap-1">
          {t("next")} <ChevronRight aria-hidden />
        </Button>
        <Button variant="ghost" size="sm" className="gap-1" onClick={onNextOpen}>
          <SkipForward aria-hidden /> {t("nextOpen")}
        </Button>
        {sample.label !== null && (
          <Button variant="ghost" size="sm" className="gap-1" onClick={onClear}>
            <Undo2 aria-hidden /> {t("undo")}
          </Button>
        )}
      </nav>
    </>
  );
}

/** Blind reference labelling page (docs/reference_protocol.md, CLAUDE.md §7.8). */
export function Labelling() {
  const t = useTranslations("reference");
  const locale = useAppLocale();
  const errorMessage = useErrorMessage();
  const client = useQueryClient();
  const [storedInterpreter, setStoredInterpreter] = useStored(KEY_INTERPRETER);
  const [lastImagery, setLastImagery] = useStored(KEY_IMAGERY);
  const interpreter: Interpreter | null =
    storedInterpreter === "a" || storedInterpreter === "b" ? storedInterpreter : null;
  const [chosen, setChosen] = useState<number | null>(null);
  const [basemap, setBasemap] = useState<ReferenceBasemap>("s2");
  const [jump, setJump] = useState("");

  const queryKey = useMemo(() => ["reference", MODULE, interpreter] as const, [interpreter]);
  const set = useQuery({
    queryKey,
    queryFn: ({ signal }) => api.referenceSamples(MODULE, interpreter as Interpreter, signal),
    enabled: interpreter !== null,
    staleTime: Number.POSITIVE_INFINITY,
  });
  const samples = useMemo(() => set.data?.samples ?? [], [set.data]);
  const firstOpen = useMemo(() => {
    const i = samples.findIndex((s) => s.label === null);
    return i >= 0 ? i : 0;
  }, [samples]);
  // Until the interpreter picks a sample, show the first unanswered one.
  const index = chosen ?? firstOpen;
  const sample = samples[index] ?? null;

  const layers = useLayers();
  const truecolor = pickLayer(groupBySlug(layers.data ?? []).get("s2-truecolor"), 2025).layer;

  const patch = useCallback(
    (sampleId: string, fields: Partial<ReferenceSample>, progress?: ReferenceSet["progress"]) => {
      client.setQueryData<ReferenceSet>(queryKey, (old) =>
        old
          ? {
              ...old,
              progress: progress ?? old.progress,
              samples: old.samples.map((s) => (s.sample_id === sampleId ? { ...s, ...fields } : s)),
            }
          : old,
      );
    },
    [client, queryKey],
  );

  const save = useMutation({
    mutationFn: ({ id, body }: { id: string; body: LabelInput }) =>
      api.saveReferenceLabel(MODULE, id, interpreter as Interpreter, body),
    onSuccess: (saved) => {
      const { progress, ...fields } = saved;
      patch(saved.sample_id, fields, progress);
    },
    onError: (err) => {
      toast.error(t("saveError", { reason: errorMessage(err) }));
      void client.invalidateQueries({ queryKey });
    },
  });

  const clear = useMutation({
    mutationFn: (id: string) => api.clearReferenceLabel(MODULE, id, interpreter as Interpreter),
    onSuccess: () => void client.invalidateQueries({ queryKey }),
    onError: (err) => toast.error(t("saveError", { reason: errorMessage(err) })),
  });

  const onAnswer = useCallback(
    (value: ReferenceAnswer, fields: Omit<LabelInput, "label">) => {
      if (!sample) return;
      if (fields.imagery) setLastImagery(fields.imagery);
      // Optimistic: move on at once; the cache is corrected when the server answers.
      patch(sample.sample_id, { label: value, ...fields });
      save.mutate({ id: sample.sample_id, body: { label: value, ...fields } });
      const updated = samples.map((s) =>
        s.sample_id === sample.sample_id ? { ...s, label: value } : s,
      );
      const next = nextUnlabelled(updated, index);
      if (next >= 0) setChosen(next);
      else toast.success(t("allDone"));
    },
    [sample, setLastImagery, patch, save, samples, index, t],
  );

  const onMove = useCallback(
    (delta: number) =>
      setChosen(samples.length ? (index + delta + samples.length) % samples.length : 0),
    [index, samples.length],
  );

  function chooseInterpreter(value: string) {
    if (value !== "a" && value !== "b") return;
    setChosen(null);
    setStoredInterpreter(value);
  }

  const done = set.data ? set.data.progress[set.data.interpreter] : 0;
  const total = set.data?.total ?? 0;

  return (
    <div className="flex h-dvh flex-col">
      <header className="bg-card flex h-14 shrink-0 items-center gap-3 border-b px-4">
        <Link href="/" className="flex items-center gap-2.5" aria-label={t("back")}>
          <BrandMark />
          <span className="hidden font-bold tracking-tight sm:inline">MFIS</span>
        </Link>
        <h1 className="min-w-0 flex-1 truncate text-sm font-semibold sm:text-base">{t("title")}</h1>
        <div className="flex items-center gap-2">
          <span className="text-muted-foreground hidden text-xs md:inline">{t("interpreter")}</span>
          <ToggleGroup
            type="single"
            variant="outline"
            size="sm"
            value={interpreter ?? ""}
            onValueChange={chooseInterpreter}
            aria-label={t("interpreter")}
          >
            <ToggleGroupItem value="a" aria-label={t("interpreterA")}>
              A
            </ToggleGroupItem>
            <ToggleGroupItem value="b" aria-label={t("interpreterB")}>
              B
            </ToggleGroupItem>
          </ToggleGroup>
        </div>
        <Button asChild variant="ghost" size="sm" className="gap-1.5">
          <Link href="/">
            <ArrowLeft aria-hidden />
            <span className="hidden sm:inline">{t("back")}</span>
          </Link>
        </Button>
      </header>

      {interpreter === null ? (
        <div className="mx-auto flex max-w-lg flex-col items-center gap-4 p-8 text-center">
          <h2 className="text-lg font-semibold">{t("chooseTitle")}</h2>
          <p className="text-muted-foreground text-sm leading-relaxed">{t("chooseHint")}</p>
          <div className="flex gap-3">
            <Button size="lg" onClick={() => chooseInterpreter("a")}>
              {t("interpreterA")}
            </Button>
            <Button size="lg" variant="outline" onClick={() => chooseInterpreter("b")}>
              {t("interpreterB")}
            </Button>
          </div>
        </div>
      ) : set.isPending ? (
        <div className="flex flex-1 items-center justify-center" aria-busy="true">
          <span className="text-muted-foreground text-sm">{t("loading")}</span>
        </div>
      ) : set.isError ? (
        <div role="alert" className="m-6 rounded-xl border p-4 text-sm">
          {t("loadError", { reason: errorMessage(set.error) })}
        </div>
      ) : sample ? (
        <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
          <div className="relative min-h-[45vh] flex-1">
            <ReferenceMap sample={sample} basemap={basemap} truecolor={truecolor} />
            <div className="bg-card/95 absolute top-3 left-3 flex flex-col gap-1 rounded-lg border px-3 py-2 text-xs shadow-sm">
              <span className="font-mono text-sm font-semibold">{sample.sample_id}</span>
              <span className="text-muted-foreground tabular-nums">
                {sample.lat.toFixed(5)}°N, {sample.lon.toFixed(5)}°E
              </span>
            </div>
            <div className="absolute bottom-8 left-3">
              <ToggleGroup
                type="single"
                variant="outline"
                size="sm"
                value={basemap}
                onValueChange={(v) => v && setBasemap(v as ReferenceBasemap)}
                className="bg-card/95 shadow-sm"
                aria-label={t("basemap")}
              >
                <ToggleGroupItem value="s2" disabled={!truecolor}>
                  {t("basemapS2")}
                </ToggleGroupItem>
                <ToggleGroupItem value="osm">{t("basemapOsm")}</ToggleGroupItem>
              </ToggleGroup>
            </div>
          </div>

          <aside
            className="bg-background flex w-full shrink-0 flex-col gap-4 overflow-y-auto border-l p-4 lg:w-[400px]"
            aria-label={t("panel")}
          >
            <div className="flex flex-col gap-1.5">
              <div className="flex items-center justify-between text-xs">
                <span className="text-muted-foreground">{t("progress")}</span>
                <span className="font-medium tabular-nums">
                  {formatNumber(done, locale)} / {formatNumber(total, locale)}
                </span>
              </div>
              <div
                className="bg-muted h-2 overflow-hidden rounded-full"
                role="progressbar"
                aria-valuemin={0}
                aria-valuemax={total}
                aria-valuenow={done}
                aria-label={t("progress")}
              >
                <div
                  className="bg-brand h-full rounded-full transition-[width]"
                  style={{ width: `${total ? (100 * done) / total : 0}%` }}
                />
              </div>
            </div>

            <SamplePanel
              key={`${interpreter}-${sample.sample_id}`}
              sample={sample}
              lastImagery={lastImagery}
              onAnswer={onAnswer}
              onClear={() => clear.mutate(sample.sample_id)}
              onMove={onMove}
              onNextOpen={() => {
                const n = nextUnlabelled(samples, index);
                if (n >= 0) setChosen(n);
              }}
            />

            <section className="flex flex-col gap-2" aria-labelledby="ref-overview">
              <div className="flex items-center justify-between gap-2">
                <h3 id="ref-overview" className="text-xs font-medium">
                  {t("overview")}
                </h3>
                <form
                  className="flex items-center gap-1"
                  onSubmit={(e) => {
                    e.preventDefault();
                    const n = Number.parseInt(jump, 10);
                    if (n >= 1 && n <= samples.length) setChosen(n - 1);
                  }}
                >
                  <Input
                    value={jump}
                    onChange={(e) => setJump(e.target.value)}
                    inputMode="numeric"
                    className="h-7 w-16 text-xs"
                    aria-label={t("jump")}
                    placeholder="#"
                  />
                  <Button type="submit" size="sm" variant="outline" className="h-7 px-2 text-xs">
                    {t("go")}
                  </Button>
                </form>
              </div>
              <div className="flex flex-wrap gap-[3px]" aria-hidden>
                {samples.map((s, i) => (
                  <button
                    key={s.sample_id}
                    type="button"
                    tabIndex={-1}
                    title={s.sample_id}
                    onClick={() => setChosen(i)}
                    className={cn(
                      "size-2.5 rounded-[2px]",
                      CELL_STYLE[s.label ?? "none"],
                      i === index && "ring-foreground ring-2 ring-offset-1",
                    )}
                  />
                ))}
              </div>
              <div className="text-muted-foreground flex flex-wrap gap-3 text-[11px]">
                {(["1", "0", "x", "none"] as const).map((k) => (
                  <span key={k} className="flex items-center gap-1">
                    <span className={cn("size-2.5 rounded-[2px]", CELL_STYLE[k])} />
                    {t(`legend.${k}`)}
                  </span>
                ))}
              </div>
            </section>

            <p className="text-muted-foreground border-t pt-3 text-[11px] leading-relaxed">
              {t("keys")} ·{" "}
              <Badge variant="outline" className="h-4 text-[10px]">
                {t("blind")}
              </Badge>
            </p>
          </aside>
        </div>
      ) : null}
    </div>
  );
}
