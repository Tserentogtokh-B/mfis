"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, ExternalLink, SkipForward, Undo2 } from "lucide-react";
import dynamic from "next/dynamic";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { toast } from "sonner";

import { SiteHeader } from "@/components/layout/site-header";
import type { ReferenceBasemap } from "@/components/reference/reference-map";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import {
  api,
  type LabelInput,
  type ReferenceAnswer,
  type ReferenceSample,
  type ReferenceSet,
} from "@/lib/api";
import { formatNumber } from "@/lib/format";
import { groupBySlug, pickLayer } from "@/lib/layers";
import {
  CHIP_KINDS,
  type ChipKind,
  chipUrl,
  imageryLinks,
  nextUnlabelled,
  SET_IDS,
  type SetId,
} from "@/lib/reference";
import { useErrorMessage, useLayers } from "@/lib/queries";
import { useAppLocale } from "@/lib/use-app-locale";
import { cn } from "@/lib/utils";

const ReferenceMap = dynamic(() => import("@/components/reference/reference-map"), {
  ssr: false,
  loading: () => <Skeleton className="size-full rounded-none" />,
});

type Interpreter = "a" | "b";
const COVER_STEPS = [0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100] as const;
const FOREST_ANSWERS: ReferenceAnswer[] = ["1", "0", "x"];
const ANSWER_STYLE: Record<ReferenceAnswer, string> = {
  "1": "data-[on=true]:bg-brand data-[on=true]:text-white",
  "0": "data-[on=true]:bg-zinc-700 data-[on=true]:text-white",
  x: "data-[on=true]:bg-amber-700 data-[on=true]:text-white",
  b: "data-[on=true]:bg-red-800 data-[on=true]:text-white",
  n: "data-[on=true]:bg-zinc-700 data-[on=true]:text-white",
  i: "data-[on=true]:bg-sky-800 data-[on=true]:text-white",
};
const ANSWER_KEY: Record<ReferenceAnswer, string> = { "1": "1", "0": "0", x: "X", b: "B", n: "N", i: "I" };
const CELL_STYLE: Record<ReferenceAnswer | "none", string> = {
  "1": "bg-brand",
  "0": "bg-zinc-500",
  x: "bg-amber-500",
  b: "bg-red-700",
  n: "bg-zinc-500",
  i: "bg-sky-700",
  none: "bg-transparent ring-1 ring-inset ring-zinc-300 dark:ring-zinc-600",
};
const KEY_INTERPRETER = "mfis.reference.interpreter";
const KEY_IMAGERY = "mfis.reference.imagery";
const KEY_SET = "mfis.reference.set";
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

function isSetId(value: string): value is SetId {
  return (SET_IDS as readonly string[]).includes(value);
}

function isAnswer(value: unknown, answers: readonly ReferenceAnswer[]): value is ReferenceAnswer {
  return typeof value === "string" && (answers as readonly string[]).includes(value);
}

/** Sentinel-2 chips of a sample with the footprint marked in the middle. */
function Chips({ sample, setId }: { sample: ReferenceSample; setId: SetId }) {
  const t = useTranslations("reference");
  const chips = sample.chips.filter((c): c is { kind: ChipKind; url: string } =>
    (CHIP_KINDS as readonly string[]).includes(c.kind),
  );
  if (chips.length === 0) return null;
  return (
    <section className="flex flex-col gap-2" aria-labelledby="ref-chips">
      <h3 id="ref-chips" className="text-xs font-medium">
        {t("chipsTitle")}
      </h3>
      <div className="grid grid-cols-2 gap-2">
        {chips.map((c) => (
          <figure key={c.kind} className="flex flex-col gap-1">
            <div className="relative aspect-square overflow-hidden rounded-lg border bg-zinc-900">
              {/* eslint-disable-next-line @next/next/no-img-element -- API-served PNG chips */}
              <img
                src={chipUrl(c.url)}
                alt={t(`chips.${c.kind}`)}
                loading="lazy"
                className={cn(
                  "size-full object-cover [image-rendering:pixelated]",
                  // Forest reflectance is low: brighten true colour so crowns and gaps show.
                  c.kind !== "pre" && c.kind !== "post" && "brightness-[1.7] contrast-[1.15]",
                )}
              />
              <span
                aria-hidden
                className={cn(
                  "absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 border-2 border-yellow-300",
                  setId === "m03-fires" ? "size-1/4 rounded-full" : "size-[max(6px,1.6%)]",
                )}
              />
            </div>
            <figcaption className="text-muted-foreground text-[11px] leading-snug">
              {t(`chips.${c.kind}`)}
            </figcaption>
          </figure>
        ))}
      </div>
    </section>
  );
}

type PanelProps = {
  sample: ReferenceSample;
  setId: SetId;
  answers: ReferenceAnswer[];
  treeCover: boolean;
  lastImagery: string;
  onAnswer: (value: ReferenceAnswer, fields: Omit<LabelInput, "label">) => void;
  onClear: () => void;
  onMove: (delta: number) => void;
  onNextOpen: () => void;
};

/** Answer buttons and optional fields of one sample (state resets per sample via ``key``). */
function SamplePanel({
  sample,
  setId,
  answers,
  treeCover,
  lastImagery,
  onAnswer,
  onClear,
  onMove,
  onNextOpen,
}: PanelProps) {
  const t = useTranslations("reference");
  const locale = useAppLocale();
  const [cover, setCover] = useState<number | null>(sample.tree_cover_pct);
  const [imagery, setImagery] = useState(sample.imagery || lastImagery);
  const [notes, setNotes] = useState(sample.notes);
  const links = imageryLinks(sample);

  const answer = useCallback(
    (value: ReferenceAnswer) =>
      onAnswer(value, { tree_cover_pct: treeCover ? cover : null, imagery, notes }),
    [onAnswer, treeCover, cover, imagery, notes],
  );

  useEffect(() => {
    // "n"/"p" move between samples unless "n" is an answer of this set (fire audit).
    const letterNav = !answers.includes("n");
    function onKey(e: KeyboardEvent) {
      const target = e.target as HTMLElement | null;
      if (target && ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName)) return;
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      const k = e.key.toLowerCase();
      const hit = answers.find((a) => a === k);
      if (hit) answer(hit);
      else if (k === "arrowright" || (letterNav && k === "n")) onMove(1);
      else if (k === "arrowleft" || (letterNav && k === "p")) onMove(-1);
      else return;
      e.preventDefault();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [answer, answers, onMove]);

  const first = sample.info.first;
  const last = sample.info.last;
  const detections = sample.info.detections;
  // Resolve set only: both blind answers, shown so the two interpreters can decide together.
  const answerA = sample.info.a;
  const answerB = sample.info.b;

  return (
    <>
      <section aria-labelledby="ref-question" className="flex flex-col gap-3">
        <h2 id="ref-question" className="text-[15px] leading-snug font-semibold">
          {t(`sets.${setId}.question`)}
        </h2>
        {first !== undefined && (
          <p className="bg-muted rounded-md px-2.5 py-1.5 text-xs tabular-nums">
            {t("eventInfo", {
              first: String(first),
              last: String(last ?? first),
              n: formatNumber(Number(detections ?? 0), locale),
            })}
          </p>
        )}
        {isAnswer(answerA, answers) && isAnswer(answerB, answers) && (
          <p className="bg-muted rounded-md px-2.5 py-1.5 text-xs">
            {t("resolveInfo", { a: t(`answer.${answerA}`), b: t(`answer.${answerB}`) })}
          </p>
        )}
        <div className={cn("grid gap-2", answers.length === 4 ? "grid-cols-2" : "grid-cols-3")}>
          {answers.map((a) => (
            <Button
              key={a}
              variant="outline"
              data-on={sample.label === a}
              aria-pressed={sample.label === a}
              className={cn("h-14 flex-col gap-0.5 text-[13px] font-semibold", ANSWER_STYLE[a])}
              onClick={() => answer(a)}
            >
              {t(`answer.${a}`)}
              <kbd className="text-[10px] font-normal opacity-70">{ANSWER_KEY[a]}</kbd>
            </Button>
          ))}
        </div>
        <p className="text-muted-foreground text-xs leading-relaxed">{t(`sets.${setId}.criteria`)}</p>
      </section>

      <Chips sample={sample} setId={setId} />

      <section className="flex flex-col gap-2" aria-labelledby="ref-cover">
        {treeCover && (
          <>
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
          </>
        )}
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
  const [storedSet, setStoredSet] = useStored(KEY_SET);
  const interpreter: Interpreter | null =
    storedInterpreter === "a" || storedInterpreter === "b" ? storedInterpreter : null;
  const [chosen, setChosen] = useState<number | null>(null);
  const [basemapChoice, setBasemap] = useState<ReferenceBasemap | null>(null);
  const [jump, setJump] = useState("");

  const sets = useQuery({
    queryKey: ["reference-sets"],
    queryFn: ({ signal }) => api.referenceSets(signal),
    staleTime: 60_000,
  });
  const loadedSets = useMemo(
    () => (sets.data?.sets ?? []).filter((s) => s.total > 0 && isSetId(s.id)),
    [sets.data],
  );
  const setId: SetId = isSetId(storedSet) && loadedSets.some((s) => s.id === storedSet)
    ? storedSet
    : ((loadedSets[0]?.id as SetId | undefined) ?? "m01");
  const basemap: ReferenceBasemap =
    basemapChoice ?? (setId === "m01" || setId === "m01-resolve" ? "s2" : "imagery");

  const queryKey = useMemo(() => ["reference", setId, interpreter] as const, [setId, interpreter]);
  const set = useQuery({
    queryKey,
    queryFn: ({ signal }) => api.referenceSamples(setId, interpreter as Interpreter, signal),
    enabled: interpreter !== null,
    staleTime: Number.POSITIVE_INFINITY,
  });
  const samples = useMemo(() => set.data?.samples ?? [], [set.data]);
  const answers = set.data?.set?.answers ?? FOREST_ANSWERS;
  const treeCover = set.data?.set?.tree_cover ?? true;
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
      api.saveReferenceLabel(setId, id, interpreter as Interpreter, body),
    onSuccess: (saved) => {
      const { progress, ...fields } = saved;
      patch(saved.sample_id, fields, progress);
      void client.invalidateQueries({ queryKey: ["reference-sets"] });
    },
    onError: (err) => {
      toast.error(t("saveError", { reason: errorMessage(err) }));
      void client.invalidateQueries({ queryKey });
    },
  });

  const clear = useMutation({
    mutationFn: (id: string) => api.clearReferenceLabel(setId, id, interpreter as Interpreter),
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

  function chooseSet(value: string) {
    if (!isSetId(value)) return;
    setChosen(null);
    setBasemap(null);
    setStoredSet(value);
  }

  const done = set.data ? set.data.progress[set.data.interpreter] : 0;
  const total = set.data?.total ?? 0;

  return (
    <div className="flex h-dvh flex-col overflow-hidden">
      <SiteHeader
        active="reference"
        stripRight={t("title")}
        actions={
          <ToggleGroup
            type="single"
            value={interpreter ?? ""}
            onValueChange={chooseInterpreter}
            aria-label={t("interpreter")}
            className="rounded-full border border-[var(--nav-border)] p-0.5"
          >
            <ToggleGroupItem
              value="a"
              aria-label={t("interpreterA")}
              className="h-9 rounded-full px-3 text-[var(--nav-muted)] hover:bg-[var(--nav-hover)] hover:text-[var(--nav-foreground)] data-[state=on]:bg-emerald-400 data-[state=on]:text-emerald-950"
            >
              A
            </ToggleGroupItem>
            <ToggleGroupItem
              value="b"
              aria-label={t("interpreterB")}
              className="h-9 rounded-full px-3 text-[var(--nav-muted)] hover:bg-[var(--nav-hover)] hover:text-[var(--nav-foreground)] data-[state=on]:bg-emerald-400 data-[state=on]:text-emerald-950"
            >
              B
            </ToggleGroupItem>
          </ToggleGroup>
        }
      />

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
        <div className="flex min-h-0 flex-1 flex-col gap-3 px-3 pb-3 sm:px-4 lg:flex-row">
          <div className="relative min-h-[45vh] flex-1 overflow-hidden rounded-3xl border shadow-sm">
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
                <ToggleGroupItem value="imagery">{t("basemapImagery")}</ToggleGroupItem>
                <ToggleGroupItem value="s2" disabled={!truecolor}>
                  {t("basemapS2")}
                </ToggleGroupItem>
                <ToggleGroupItem value="osm">{t("basemapOsm")}</ToggleGroupItem>
              </ToggleGroup>
            </div>
          </div>

          <aside
            className="bg-card flex w-full shrink-0 flex-col gap-4 overflow-y-auto rounded-3xl border p-4 shadow-sm lg:w-[420px]"
            aria-label={t("panel")}
          >
            {loadedSets.length > 1 && (
              <section className="flex flex-col gap-1.5" aria-labelledby="ref-sets">
                <h3 id="ref-sets" className="text-xs font-medium">
                  {t("setLabel")}
                </h3>
                <ToggleGroup
                  type="single"
                  variant="outline"
                  size="sm"
                  value={setId}
                  onValueChange={chooseSet}
                  className="grid w-full grid-cols-2 items-stretch"
                  aria-label={t("setLabel")}
                >
                  {loadedSets.map((s) => (
                    <ToggleGroupItem
                      key={s.id}
                      value={s.id}
                      className="h-auto min-w-0 flex-col gap-0 px-2 py-1 text-[11px] whitespace-normal"
                    >
                      <span className="text-center leading-tight font-medium">
                        {t(`sets.${s.id as SetId}.name`)}
                      </span>
                      <span className="text-muted-foreground tabular-nums">
                        {formatNumber(s.progress[interpreter], locale)} / {formatNumber(s.total, locale)}
                      </span>
                    </ToggleGroupItem>
                  ))}
                </ToggleGroup>
              </section>
            )}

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
              key={`${setId}-${interpreter}-${sample.sample_id}`}
              sample={sample}
              setId={setId}
              answers={answers}
              treeCover={treeCover}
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
                {[...answers, "none" as const].map((k) => (
                  <span key={k} className="flex items-center gap-1">
                    <span className={cn("size-2.5 rounded-[2px]", CELL_STYLE[k])} />
                    {t(`legend.${k}`)}
                  </span>
                ))}
              </div>
            </section>

            <p className="text-muted-foreground border-t pt-3 text-[11px] leading-relaxed">
              {t(`sets.${setId}.keys`)} ·{" "}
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
