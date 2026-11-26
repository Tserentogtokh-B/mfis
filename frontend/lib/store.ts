"use client";

import { create } from "zustand";

import { YEAR_RANGE } from "./config";

export type FitRequest = { bbox: [number, number, number, number]; nonce: number };

type DashboardState = {
  /** Selected AOI id (null until the pilot AOI loads). */
  aoiId: number | null;
  /** Year driving time-dependent layers (2001–2025). */
  year: number;
  playing: boolean;
  leftOpen: boolean;
  /** Mobile sheets. */
  mobileLayersOpen: boolean;
  mobileAnalysisOpen: boolean;
  searchOpen: boolean;
  /** Ask the map to fit a bbox; the nonce makes repeated requests distinct. */
  fit: FitRequest | null;
  showBoundaries: boolean;
  setAoi: (id: number, bbox?: [number, number, number, number]) => void;
  setYear: (year: number) => void;
  stepYear: () => void;
  setPlaying: (playing: boolean) => void;
  toggleLeft: () => void;
  setMobileLayersOpen: (open: boolean) => void;
  setMobileAnalysisOpen: (open: boolean) => void;
  setSearchOpen: (open: boolean) => void;
  requestFit: (bbox: [number, number, number, number]) => void;
  setShowBoundaries: (show: boolean) => void;
};

export const useDashboard = create<DashboardState>((set) => ({
  aoiId: null,
  year: YEAR_RANGE.max,
  playing: false,
  leftOpen: true,
  mobileLayersOpen: false,
  mobileAnalysisOpen: false,
  searchOpen: false,
  fit: null,
  showBoundaries: true,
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
  setMobileLayersOpen: (open) => set({ mobileLayersOpen: open }),
  setMobileAnalysisOpen: (open) => set({ mobileAnalysisOpen: open }),
  setSearchOpen: (open) => set({ searchOpen: open }),
  requestFit: (bbox) => set((s) => ({ fit: { bbox, nonce: (s.fit?.nonce ?? 0) + 1 } })),
  setShowBoundaries: (show) => set({ showBoundaries: show }),
}));
