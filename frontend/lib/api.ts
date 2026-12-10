/**
 * Typed client for the MFIS REST API (CLAUDE.md §10). Responses are validated with zod so a
 * contract drift fails loudly instead of rendering wrong numbers.
 */
import { z } from "zod";

import { API_URL } from "./config";
import { filenameFromDisposition } from "./download";

// ------------------------------------------------------------------ schemas

export const ConfidenceSchema = z.enum(["high", "medium", "low"]);

export const MetricSchema = z.object({
  key: z.string(),
  value: z.number(),
  unit: z.string(),
  ci95: z.tuple([z.number(), z.number()]).nullable(),
  /** A non-CI interval, e.g. a 90 % interval of an area mean (module 06). */
  interval: z
    .object({ level: z.number(), bounds: z.tuple([z.number(), z.number()]), kind: z.string() })
    .nullish(),
  confidence: ConfidenceSchema,
  as_of: z.string(),
  method: z.string(),
  sources: z.array(z.string()).min(1),
  explanation_mn: z.string().optional(),
  explanation_en: z.string().optional(),
  /** Share of the AOI covered by the layer, present when below 0.99. */
  coverage: z.number().optional(),
  /** Chart data (e.g. loss by year). */
  series: z
    .object({
      x: z.array(z.union([z.number(), z.string()])),
      y: z.array(z.number().nullable()),
      unit: z.string(),
      kind: z.enum(["bar", "line"]),
      thresholds: z.array(z.number()).optional(),
    })
    .nullish(),
});
export type Metric = z.infer<typeof MetricSchema>;

const Position = z.array(z.number());
const MultiPolygonSchema = z.object({
  type: z.literal("MultiPolygon"),
  coordinates: z.array(z.array(z.array(Position))),
});

const PilotSumSchema = z.object({
  code: z.string(),
  name_mn: z.string(),
  name_en: z.string(),
  area_km2: z.number(),
  forest_fraction: z.number(),
});

export const AoiFeatureSchema = z.object({
  type: z.literal("Feature"),
  id: z.number(),
  bbox: z.tuple([z.number(), z.number(), z.number(), z.number()]),
  geometry: MultiPolygonSchema,
  properties: z.object({
    key: z.string().nullable(),
    name_mn: z.string(),
    source: z.enum(["admin", "drawn", "upload"]),
    is_pilot: z.boolean(),
    admin_unit: z.number().nullable(),
    area_ha: z.number(),
    properties: z
      .object({ sums: z.array(PilotSumSchema).optional(), sources: z.array(z.string()).optional() })
      .passthrough(),
    created_at: z.string(),
  }),
});
export type AoiFeature = z.infer<typeof AoiFeatureSchema>;

export const AoiCollectionSchema = z.object({
  type: z.literal("FeatureCollection"),
  features: z.array(AoiFeatureSchema),
});

export const ModuleIdSchema = z.enum(["m01", "m02", "m03", "m04", "m05", "m06", "m07"]);
export type ModuleId = z.infer<typeof ModuleIdSchema>;

const ValidationItemSchema = z.object({
  key: z.string(),
  value: z.number(),
  ci95: z.tuple([z.number(), z.number()]).nullable(),
  n: z.number().nullable(),
});
export type ValidationItem = z.infer<typeof ValidationItemSchema>;

/** Headline validation of the latest registered model (pipelines/models/registry.py). */
export const ModelBriefSchema = z.object({
  name: z.string(),
  version: z.string(),
  trained_at: z.string(),
  confidence: ConfidenceSchema,
  meets_target: z.boolean().nullable(),
  target: z.object({ key: z.string(), value: z.number() }).optional(),
  validation: z.array(ValidationItemSchema),
  reference_sample: z.object({ planned: z.number(), labelled: z.number() }).optional(),
  map_published: z.boolean(),
  /** Pilot holdout significantly below chance (m03): the map stays, with this warning. */
  pilot_warning: z
    .object({
      roc_auc: z.number(),
      ci95: z.tuple([z.number(), z.number()]),
      positives: z.number(),
      years: z.tuple([z.number(), z.number()]),
    })
    .nullish(),
});
export type ModelBrief = z.infer<typeof ModelBriefSchema>;

export const ModelCardSchema = z.object({
  module: z.string(),
  name: z.string(),
  version: z.string(),
  trained_at: z.string(),
  card_md: z.string(),
});
export type ModelCard = z.infer<typeof ModelCardSchema>;

export const ModuleSummarySchema = z.object({
  module: ModuleIdSchema,
  slug: z.string(),
  mvp: z.boolean(),
  phase: z.number(),
  status: z.enum(["not_computed", "planned", "ready", "running", "failed", "outside"]),
  computed_at: z.string().nullable(),
  metrics: z.array(MetricSchema),
  layers: z.array(z.string()),
  model: ModelBriefSchema.nullable().optional(),
  /** Zonal statistics for this module are being computed on the worker. */
  pending: z.boolean().optional(),
});
export type ModuleSummary = z.infer<typeof ModuleSummarySchema>;

export const SummarySchema = z.object({
  aoi: z.object({
    id: z.number(),
    name_mn: z.string(),
    is_pilot: z.boolean(),
    area: MetricSchema,
  }),
  modules: z.array(ModuleSummarySchema),
  generated_at: z.string(),
  system_version: z.string(),
});
export type Summary = z.infer<typeof SummarySchema>;

export const AdminUnitSchema = z.object({
  id: z.number(),
  code: z.string(),
  name_mn: z.string(),
  name_en: z.string(),
  level: z.enum(["country", "aimag", "sum", "forest_unit"]),
  parent_name_mn: z.string().nullable(),
  area_ha: z.number().nullable(),
  bbox: z.tuple([z.number(), z.number(), z.number(), z.number()]),
});
export type AdminUnit = z.infer<typeof AdminUnitSchema>;

export const SourceSchema = z.object({
  slug: z.string(),
  title: z.string(),
  provider: z.string().nullable(),
  license: z.string().nullable(),
  attribution: z.string().nullable(),
  modules: z.array(z.string()),
  verified: z.boolean(),
});
export type Source = z.infer<typeof SourceSchema>;

export const GlossaryTermSchema = z.object({
  key: z.string(),
  term_mn: z.string(),
  term_en: z.string(),
  definition_mn: z.string(),
  definition_en: z.string(),
  range_mn: z.string(),
  range_en: z.string(),
  high_means_mn: z.string(),
  high_means_en: z.string(),
  unit: z.string().nullable(),
});
export type GlossaryTerm = z.infer<typeof GlossaryTermSchema>;

export const LayerSchema = z.object({
  id: z.number(),
  module: ModuleIdSchema,
  slug: z.string(),
  title_mn: z.string(),
  title_en: z.string(),
  unit: z.string(),
  year: z.number().nullable(),
  date_start: z.string().nullable(),
  date_end: z.string().nullable(),
  cog_path: z.string(),
  dataset_version: z.string(),
  source_attribution: z.string(),
  license: z.string(),
  palette: z.string(),
  legend_json: z
    .object({
      type: z.string().optional(),
      colormap: z.string().optional(),
      rescale: z.tuple([z.number(), z.number()]).optional(),
      value_offset: z.number().optional(),
      temporal: z.string().optional(),
      bidx: z.number().optional(),
      label_min: z.string().optional(),
      label_max: z.string().optional(),
      /** Ramp drawn continuously (TiTiler colormap_name + rescale) even for integer ranges. */
      continuous: z.boolean().optional(),
      /** Value drawn transparent (TiTiler nodata), e.g. 0 = no trees. */
      display_nodata: z.number().optional(),
      source: z.string().optional(),
      low_obs_share: z.number().optional(),
      low_confidence_bidx: z.number().optional(),
      low_confidence_share: z.number().optional(),
      low_confidence_min_obs: z.number().optional(),
      model: z.string().optional(),
      class_share: z.record(z.string(), z.number()).optional(),
      class_stats: z
        .array(
          z.object({
            class: z.number(),
            forest_share: z.number(),
            holdout_fire_share: z.number().optional(),
          }),
        )
        .optional(),
      holdout_positives: z.number().optional(),
      holdout_years: z.tuple([z.number(), z.number()]).optional(),
      year_agreement_where_both: z.number().nullable().optional(),
      landtrendr_pixels_also_hansen: z.number().nullable().optional(),
      n_obs_median: z.number().optional(),
      min_obs: z.number().optional(),
      calibration: z
        .object({ holdout_rmse: z.number().optional(), holdout_bias: z.number().optional() })
        .passthrough()
        .optional(),
    })
    .passthrough(),
});
export type MapLayer = z.infer<typeof LayerSchema>;

export const FireSummarySchema = z.object({
  total: z.number(),
  by_year: z.record(z.string(), z.object({ all: z.number(), forest: z.number() })),
  sources: z.array(z.string()),
  first: z.string().nullable(),
  last: z.string().nullable(),
  in_forest_method: z.string(),
});
export type FireSummary = z.infer<typeof FireSummarySchema>;

const JobStateSchema = z
  .object({
    fetched_at: z.string().optional(),
    ok: z.boolean().optional(),
    error: z.string().nullable().optional(),
    rows: z.number().optional(),
    interval_min: z.number().optional(),
  })
  .passthrough()
  .nullable()
  .optional();

/** ``GET /fires/status`` — freshness of the near-real-time feed. */
export const FireStatusSchema = z.object({
  now: z.string(),
  latest_detection: z.string().nullable(),
  counts: z.object({
    day: z.number(),
    day_forest: z.number(),
    week: z.number(),
    week_forest: z.number(),
  }),
  firms: JobStateSchema,
  fwi: JobStateSchema,
});
export type FireStatus = z.infer<typeof FireStatusSchema>;

export const LiveFireSchema = z.object({
  type: z.literal("Feature"),
  id: z.number(),
  geometry: z.object({ type: z.literal("Point"), coordinates: z.tuple([z.number(), z.number()]) }),
  properties: z.object({
    source: z.string(),
    acq_datetime: z.string(),
    confidence: z.string(),
    frp: z.number().nullable(),
    in_forest: z.boolean(),
    age_h: z.number(),
  }),
});
export const LiveFiresSchema = z.object({
  type: z.literal("FeatureCollection"),
  features: z.array(LiveFireSchema),
});
export type LiveFires = z.infer<typeof LiveFiresSchema>;

const Interval = z.tuple([z.number(), z.number()]);

const AccuracyProductSchema = z.object({
  key: z.enum(["mfis_rf", "worldcover", "hansen"]),
  oa: z.number(),
  oa_ci95: Interval.nullable(),
  pa_forest: z.number(),
  pa_forest_ci95: Interval.nullable(),
});

/** ``GET /stats/national`` — country facts for the landing page (all numbers from the API). */
export const NationalStatsSchema = z.object({
  tree_cover: z
    .object({
      name_mn: z.string(),
      name_en: z.string(),
      area_ha: z.number(),
      value: z.number(),
      unit: z.string(),
      share: z.number(),
      ci95: Interval.nullable(),
      confidence: ConfidenceSchema,
      as_of: z.string(),
      sources: z.array(z.string()),
      method: z.string(),
    })
    .nullable(),
  loss: z
    .object({
      years: z.array(z.number()),
      values_ha: z.array(z.number()),
      value: z.number(),
      unit: z.string(),
      peak_year: z.number().nullable(),
      peak_ha: z.number().nullable(),
      ci95: Interval.nullable(),
      confidence: ConfidenceSchema,
      as_of: z.string(),
      sources: z.array(z.string()),
      method: z.string(),
    })
    .nullable(),
  top_aimags: z.array(
    z.object({
      name_mn: z.string(),
      name_en: z.string(),
      tree_cover_ha: z.number(),
      tree_share: z.number(),
    }),
  ),
  accuracy: z
    .object({
      region_mn: z.string(),
      region_en: z.string(),
      n: z.number(),
      interpreters: z.number(),
      as_of: z.string(),
      confidence: ConfidenceSchema,
      method: z.string(),
      products: z.array(AccuracyProductSchema),
      forest_area: z.object({ value: z.number(), unit: z.string(), ci95: Interval }),
    })
    .nullable(),
  outline: z
    .object({
      type: z.literal("MultiPolygon"),
      coordinates: z.array(z.array(z.array(z.tuple([z.number(), z.number()])))),
    })
    .nullable(),
});
export type NationalStats = z.infer<typeof NationalStatsSchema>;

/** Module 07 report job (``POST /aoi/{id}/report``, ``GET /jobs/{id}``). */
export const ReportJobSchema = z.object({
  job_id: z.number(),
  aoi_id: z.number(),
  status: z.enum(["queued", "running", "done", "failed"]),
  error: z.string().nullable(),
  download_url: z.string().nullable(),
});
export type ReportJob = z.infer<typeof ReportJobSchema>;

/** Forest sets: 1 forest, 0 non-forest; fire audit: b burnt forest, n outside forest, i industrial; x unknown. */
export const ReferenceAnswerSchema = z.enum(["0", "1", "x", "b", "n", "i"]);
export type ReferenceAnswer = z.infer<typeof ReferenceAnswerSchema>;

export const ReferenceSampleSchema = z.object({
  sample_id: z.string(),
  lon: z.number(),
  lat: z.number(),
  footprint: z.array(z.tuple([z.number(), z.number()])).nullable(),
  chips: z.array(z.object({ kind: z.string(), url: z.string() })).default([]),
  info: z.record(z.string(), z.union([z.string(), z.number()])).default({}),
  label: ReferenceAnswerSchema.nullable(),
  tree_cover_pct: z.number().nullable(),
  imagery: z.string(),
  notes: z.string(),
  updated_at: z.string().nullable(),
});
export type ReferenceSample = z.infer<typeof ReferenceSampleSchema>;

const ProgressSchema = z.object({ a: z.number(), b: z.number() });

export const ReferenceSetInfoSchema = z.object({
  id: z.string(),
  module: z.string(),
  answers: z.array(ReferenceAnswerSchema),
  tree_cover: z.boolean(),
  total: z.number(),
  progress: ProgressSchema,
});
export type ReferenceSetInfo = z.infer<typeof ReferenceSetInfoSchema>;

export const ReferenceSetSchema = z.object({
  module: z.string(),
  set: ReferenceSetInfoSchema.optional(),
  year: z.number().nullable(),
  interpreter: z.enum(["a", "b"]),
  total: z.number(),
  progress: ProgressSchema,
  samples: z.array(ReferenceSampleSchema),
});
export type ReferenceSet = z.infer<typeof ReferenceSetSchema>;

export const SavedLabelSchema = ReferenceSampleSchema.pick({
  sample_id: true,
  label: true,
  tree_cover_pct: true,
  imagery: true,
  notes: true,
  updated_at: true,
}).extend({ progress: ProgressSchema });

export type LabelInput = {
  label: ReferenceAnswer;
  tree_cover_pct: number | null;
  imagery: string;
  notes: string;
};

export const ApiErrorSchema = z.object({
  code: z.string(),
  detail: z.unknown(),
  params: z.record(z.string(), z.unknown()).default({}),
});

// ------------------------------------------------------------------ client

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    readonly params: Record<string, unknown> = {},
  ) {
    super(`API ${status}: ${code}`);
    this.name = "ApiError";
  }
}

async function requestNoContent(path: string, init: RequestInit): Promise<void> {
  let resp: Response;
  try {
    resp = await fetch(`${API_URL}${path}`, init);
  } catch {
    throw new ApiError(0, "network_error");
  }
  if (!resp.ok) throw new ApiError(resp.status, resp.status === 404 ? "not_found" : "server_error");
}

/** Binary download through the same API origin as every other call (https on the public site). */
async function requestFile(path: string): Promise<{ blob: Blob; filename: string | null }> {
  let resp: Response;
  try {
    resp = await fetch(`${API_URL}${path}`);
  } catch {
    throw new ApiError(0, "network_error");
  }
  if (!resp.ok) throw new ApiError(resp.status, resp.status === 404 ? "not_found" : "server_error");
  return {
    blob: await resp.blob(),
    filename: filenameFromDisposition(resp.headers.get("Content-Disposition")),
  };
}

async function request<T>(
  path: string,
  schema: z.ZodType<T>,
  init?: RequestInit & { signal?: AbortSignal },
): Promise<T> {
  let resp: Response;
  try {
    resp = await fetch(`${API_URL}${path}`, {
      ...init,
      headers: { Accept: "application/json", "Content-Type": "application/json", ...init?.headers },
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ApiError(0, "network_error");
  }
  const body: unknown = await resp.json().catch(() => null);
  if (!resp.ok) {
    const parsed = ApiErrorSchema.safeParse(body);
    throw parsed.success
      ? new ApiError(resp.status, parsed.data.code, parsed.data.params)
      : new ApiError(resp.status, resp.status === 404 ? "not_found" : "server_error");
  }
  const parsed = schema.safeParse(body);
  if (!parsed.success) throw new ApiError(resp.status, "contract_mismatch");
  return parsed.data;
}

export const api = {
  aois: (signal?: AbortSignal) => request("/aoi", AoiCollectionSchema, { signal }),
  aoi: (id: number, signal?: AbortSignal) => request(`/aoi/${id}`, AoiFeatureSchema, { signal }),
  summary: (id: number, signal?: AbortSignal) =>
    request(`/aoi/${id}/summary`, SummarySchema, { signal }),
  searchAdminUnits: (q: string, signal?: AbortSignal) =>
    request(`/admin-units?q=${encodeURIComponent(q)}`, z.array(AdminUnitSchema), { signal }),
  createAoiFromAdminUnit: (adminUnitId: number) =>
    request("/aoi", AoiFeatureSchema, {
      method: "POST",
      body: JSON.stringify({ admin_unit: adminUnitId }),
    }),
  createAoiFromGeometry: (geometry: unknown, name: string) =>
    request("/aoi", AoiFeatureSchema, {
      method: "POST",
      body: JSON.stringify({ geometry, name_mn: name }),
    }),
  layers: (signal?: AbortSignal) => request("/layers", z.array(LayerSchema), { signal }),
  fireStatus: (signal?: AbortSignal) => request("/fires/status", FireStatusSchema, { signal }),
  createReport: (aoiId: number, locale: string) =>
    request(`/aoi/${aoiId}/report?locale=${locale}`, ReportJobSchema, { method: "POST" }),
  reportJob: (jobId: number, signal?: AbortSignal) =>
    request(`/jobs/${jobId}`, ReportJobSchema, { signal }),
  reportPdf: (jobId: number) => requestFile(`/reports/${jobId}/pdf`),
  liveFires: (hours: number, includeAll: boolean, signal?: AbortSignal) =>
    request(`/fires/live?hours=${hours}${includeAll ? "&all=true" : ""}`, LiveFiresSchema, { signal }),
  fireSummary: (signal?: AbortSignal) => request("/fires/summary", FireSummarySchema, { signal }),
  nationalStats: (signal?: AbortSignal) =>
    request("/stats/national", NationalStatsSchema, { signal }),
  referenceSets: (signal?: AbortSignal) =>
    request("/reference/sets", z.object({ sets: z.array(ReferenceSetInfoSchema) }), { signal }),
  referenceSamples: (module: string, interpreter: "a" | "b", signal?: AbortSignal) =>
    request(`/reference/${module}/samples?interpreter=${interpreter}`, ReferenceSetSchema, {
      signal,
    }),
  saveReferenceLabel: (module: string, sampleId: string, interpreter: "a" | "b", body: LabelInput) =>
    request(
      `/reference/${module}/samples/${encodeURIComponent(sampleId)}/labels/${interpreter}`,
      SavedLabelSchema,
      { method: "PUT", body: JSON.stringify(body) },
    ),
  clearReferenceLabel: (module: string, sampleId: string, interpreter: "a" | "b") =>
    requestNoContent(
      `/reference/${module}/samples/${encodeURIComponent(sampleId)}/labels/${interpreter}`,
      { method: "DELETE" },
    ),
  modelCard: (module: string, signal?: AbortSignal) =>
    request(`/models/${module}/card`, ModelCardSchema, { signal }),
  sources: (signal?: AbortSignal) =>
    request("/sources", z.object({ sources: z.array(SourceSchema) }), { signal }),
  glossary: (signal?: AbortSignal) =>
    request("/glossary", z.object({ terms: z.array(GlossaryTermSchema) }), { signal }),
};
