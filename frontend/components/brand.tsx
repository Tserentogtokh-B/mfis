import { cn } from "@/lib/utils";

/** MFIS mark: a stylised Siberian larch on a forest-green tile. Decorative. */
export function BrandMark({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 32 32"
      aria-hidden="true"
      focusable="false"
      className={cn("size-8 shrink-0", className)}
    >
      <rect width="32" height="32" rx="8" fill="#166534" />
      <path d="M16 5.5 9.5 14h3.2L8 21h5.2l-2.7 4.2H21.5L18.8 21H24l-4.7-7h3.2L16 5.5Z" fill="#f0fdf4" />
      <rect x="15" y="24" width="2" height="3.5" rx="0.6" fill="#bbf7d0" />
    </svg>
  );
}
