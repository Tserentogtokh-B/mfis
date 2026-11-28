"use client";

import { create } from "zustand";

import { DEFAULT_YEAR, YEAR_RANGE } from "./config";

export type FitRequest = { bbox: [number, number, number, number]; nonce: number };

type DashboardState = {
  /** Selected AOI id (null until the pilot AOI loads). */
  aoiId: number | null;
  /** Year driving time-dependent layers (2001–2025). */
  year: number;
  playing: boolean;
  leftOpen: boolean;
  /** Mobile sheets. */
  mobileAnalysisOpen: boolean;
  searchOpen: boolean;
  /** Ask the map to fit a bbox; the nonce makes repeated requests distinct. */
  fit: FitRequest | null;
  showBoundaries: boolean;
  /** Slugs of raster layers switched on in the layer panel. */
  activeLayers: string[];
  /** 3D relief (MapLibre terrain from the national DEM). */
  terrain3d: boolean;
  setTerrain3d: (on: boolean) => void;
  toggleLayer: (slug: string) => void;
  setAoi: (id: number, bbox?: [number, number, number, number]) => void;
  setYear: (year: number) => void;
  stepYear: () => void;
  setPlaying: (playing: boolean) => void;
  toggleLeft: () => void;
  setMobileAnalysisOpen: (open: boolean) => void;
  setSearchOpen: (open: boolean) => void;
  requestFit: (bbox: [number, number, number, number]) => void;
  setShowBoundaries: (show: boolean) => void;
};

export const useDashboard = create<DashboardState>((set) => ({
  aoiId: null,
  year: DEFAULT_YEAR,
  playing: false,
  leftOpen: true,
  mobileAnalysisOpen: false,
  searchOpen: false,
  fit: null,
  showBoundaries: true,
  // The live fire feed is on by default: the dashboard opens on what is burning now.
  activeLayers: ["live-fires"],
  terrain3d: false,
  setTerrain3d: (on) => set({ terrain3d: on }),
  toggleLayer: (slug) =>
    set((s) => ({
      activeLayers: s.activeLayers.includes(slug)
        ? s.activeLayers.filter((x) => x !== slug)
        : [...s.activeLayers, slug],
    })),
  setAoi: (id, bbox) =>
    set((s) => ({
      aoiId: id,
      fit: bbox ? { bbox, nonce: (s.fit?.nonce ?? 0) + 1 } : s.fit,
    })),
  setYear: (year) =>
    set({ year: Math.min(YEAR_RANGE.max, Math.max(YEAR_RANGE.min, Math.round(year))) }),
  stepYear: () =>
    set((s) => ({ year: s.year >= YEAR_RANGE.max ? YEAR_RANGE.min : s.year + 1 })),
  setPlaying: (playing) => set({ playing }),
  toggleLeft: () => set((s) => ({ leftOpen: !s.leftOpen })),
  setMobileAnalysisOpen: (open) => set({ mobileAnalysisOpen: open }),
  setSearchOpen: (open) => set({ searchOpen: open }),
  requestFit: (bbox) => set((s) => ({ fit: { bbox, nonce: (s.fit?.nonce ?? 0) + 1 } })),
  setShowBoundaries: (show) => set({ showBoundaries: show }),
}));
