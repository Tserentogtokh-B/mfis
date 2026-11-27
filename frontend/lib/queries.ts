"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useEffect } from "react";

import { api, ApiError, type AdminUnit } from "./api";
import { useDashboard } from "./store";

export const queryKeys = {
  aois: ["aois"] as const,
  aoi: (id: number) => ["aoi", id] as const,
  summary: (id: number) => ["summary", id] as const,
  search: (q: string) => ["admin-search", q] as const,
  sources: ["sources"] as const,
  layers: ["layers"] as const,
  fireSummary: ["fire-summary"] as const,
  glossary: ["glossary"] as const,
};

/** All AOIs; selects the pilot AOI once on first load. */
export function usePilotAoi() {
  const aoiId = useDashboard((s) => s.aoiId);
  const setAoi = useDashboard((s) => s.setAoi);
  const query = useQuery({ queryKey: queryKeys.aois, queryFn: ({ signal }) => api.aois(signal) });
  const pilot = query.data?.features.find((f) => f.properties.is_pilot) ?? null;
  useEffect(() => {
    if (aoiId === null && pilot) setAoi(pilot.id, pilot.bbox);
  }, [aoiId, pilot, setAoi]);
  return { ...query, pilot };
}

export function useAoi(id: number | null) {
  return useQuery({
    queryKey: queryKeys.aoi(id ?? -1),
    queryFn: ({ signal }) => api.aoi(id as number, signal),
    enabled: id !== null,
  });
}

export function useSummary(id: number | null) {
  return useQuery({
    queryKey: queryKeys.summary(id ?? -1),
    queryFn: ({ signal }) => api.summary(id as number, signal),
    enabled: id !== null,
    // Poll while the worker computes zonal statistics for a module card.
    refetchInterval: (query) =>
      query.state.data?.modules.some((m) => m.pending) ? 4000 : false,
  });
}

export function useAdminSearch(q: string) {
  const term = q.trim();
  return useQuery({
    queryKey: queryKeys.search(term),
    queryFn: ({ signal }) => api.searchAdminUnits(term, signal),
    enabled: term.length >= 2,
    staleTime: 30 * 60 * 1000,
  });
}

/** Turn an admin unit (from search or a map click) into the selected AOI. */
export function useSelectAdminUnit() {
  const client = useQueryClient();
  const setAoi = useDashboard((s) => s.setAoi);
  return useMutation({
    mutationFn: (unitId: number) => api.createAoiFromAdminUnit(unitId),
    onSuccess: (aoi) => {
      client.setQueryData(queryKeys.aoi(aoi.id), aoi);
      setAoi(aoi.id, aoi.bbox);
    },
  });
}

export function useLayers() {
  return useQuery({ queryKey: queryKeys.layers, queryFn: ({ signal }) => api.layers(signal) });
}

export function useFireSummary() {
  return useQuery({
    queryKey: queryKeys.fireSummary,
    queryFn: ({ signal }) => api.fireSummary(signal),
  });
}

export function useSources() {
  return useQuery({ queryKey: queryKeys.sources, queryFn: ({ signal }) => api.sources(signal) });
}

export function useGlossary() {
  return useQuery({ queryKey: queryKeys.glossary, queryFn: ({ signal }) => api.glossary(signal) });
}

const KNOWN_ERRORS = new Set([
  "network_error",
  "server_error",
  "not_found",
  "contract_mismatch",
  "aoi_too_large",
  "aoi_too_many_vertices",
  "aoi_not_polygon",
  "aoi_invalid_geojson",
  "aoi_bad_coordinates",
  "aoi_empty",
  "reference_not_loaded",
]);

/** Human label for a dataset slug; unknown slugs are shown as-is (never a missing-key error). */
export function useDatasetLabel(): (slug: string) => string {
  const t = useTranslations("datasets");
  return (slug: string) => (t.has(slug as "osm") ? t(slug as "osm") : slug);
}

/** Localised message for an API error code (codes are part of the API contract). */
export function useErrorMessage(): (error: unknown) => string {
  const t = useTranslations("errors");
  return (error: unknown) => {
    if (error instanceof ApiError && KNOWN_ERRORS.has(error.code)) {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any -- params vary per code
      return t(error.code as "unknown", error.params as any);
    }
    return t("unknown");
  };
}

export type { AdminUnit };
