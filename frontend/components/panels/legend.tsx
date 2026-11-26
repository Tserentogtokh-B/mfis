import { RAMPS, type LegendSpec } from "@/lib/catalog";
import { cn } from "@/lib/utils";

/** Compact legend preview for a layer (decorative; class names are listed in text elsewhere). */
export function LegendSwatch({ spec, className }: { spec: LegendSpec; className?: string }) {
  const base = cn("h-2.5 w-12 shrink-0 overflow-hidden rounded-[3px] ring-1 ring-black/10 dark:ring-white/15", className);
  switch (spec.kind) {
    case "single":
      return <span aria-hidden className={base} style={{ background: spec.color, opacity: 0.85 }} />;
    case "point":
      return (
        <span aria-hidden className={cn(base, "flex items-center justify-center bg-transparent ring-0")}>
          <span
            className="size-2.5 rounded-full ring-2 ring-white dark:ring-zinc-900"
            style={{ background: spec.color }}
          />
        </span>
      );
    case "ramp": {
      const stops = RAMPS[spec.colormap] ?? [];
      return (
        <span
          aria-hidden
          className={base}
          style={{ background: `linear-gradient(90deg, ${stops.join(", ")})` }}
        />
      );
    }
    case "classes":
      return (
        <span aria-hidden className={cn(base, "flex")}>
          {spec.colors.map((c) => (
            <span key={c} className="h-full flex-1" style={{ background: c }} />
          ))}
        </span>
      );
  }
}
