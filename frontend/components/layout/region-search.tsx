"use client";

import { Loader2, MapPin, Trees } from "lucide-react";
import { useTranslations } from "next-intl";
import { useDeferredValue, useEffect, useState } from "react";
import { toast } from "sonner";

import {
  Command,
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
} from "@/components/ui/command";
import type { AdminUnit } from "@/lib/api";
import { formatArea } from "@/lib/format";
import { useAdminSearch, useErrorMessage, useSelectAdminUnit } from "@/lib/queries";
import { useDashboard } from "@/lib/store";
import { useAppLocale } from "@/lib/use-app-locale";

const LEVEL_ORDER = ["aimag", "sum", "country", "forest_unit"] as const;

/** Region search (Ctrl/⌘ K) over aimags and sums — CLAUDE.md §2 scenario 1. */
export function RegionSearch() {
  const t = useTranslations();
  const locale = useAppLocale();
  const open = useDashboard((s) => s.searchOpen);
  const setOpen = useDashboard((s) => s.setSearchOpen);
  const [query, setQuery] = useState("");
  const deferred = useDeferredValue(query);
  const search = useAdminSearch(deferred);
  const select = useSelectAdminUnit();
  const errorMessage = useErrorMessage();

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen(!useDashboard.getState().searchOpen);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [setOpen]);

  const choose = (unit: AdminUnit) => {
    select.mutate(unit.id, {
      onSuccess: () => {
        setOpen(false);
        setQuery("");
      },
      onError: (err) => toast.error(t("search.selectError"), { description: errorMessage(err) }),
    });
  };

  const results = search.data ?? [];
  const groups = LEVEL_ORDER.map((level) => ({
    level,
    items: results.filter((r) => r.level === level),
  })).filter((g) => g.items.length > 0);
  const tooShort = deferred.trim().length < 2;

  return (
    <CommandDialog
      open={open}
      onOpenChange={setOpen}
      title={t("search.title")}
      description={t("search.description")}
      className="sm:max-w-lg"
    >
      <Command shouldFilter={false}>
      <CommandInput
        value={query}
        onValueChange={setQuery}
        placeholder={t("search.placeholder")}
        aria-label={t("search.placeholder")}
      />
      <CommandList className="max-h-[min(60vh,420px)]">
        {tooShort && (
          <p className="text-muted-foreground px-4 py-6 text-center text-sm">{t("search.hint")}</p>
        )}
        {!tooShort && search.isFetching && results.length === 0 && (
          <p className="text-muted-foreground flex items-center justify-center gap-2 px-4 py-6 text-sm">
            <Loader2 className="size-4 animate-spin" aria-hidden /> {t("search.loading")}
          </p>
        )}
        {!tooShort && search.isError && (
          <p role="alert" className="text-destructive px-4 py-6 text-center text-sm">
            {t("search.error")}
          </p>
        )}
        {!tooShort && search.isSuccess && results.length === 0 && (
          <CommandEmpty>{t("search.empty")}</CommandEmpty>
        )}
        {groups.map((g) => (
          <CommandGroup key={g.level} heading={t(`levels.${g.level}`)}>
            {g.items.map((unit) => (
              <CommandItem
                key={unit.id}
                value={`${unit.level}-${unit.id}`}
                onSelect={() => choose(unit)}
                disabled={select.isPending}
                className="gap-3 py-2"
              >
                {unit.level === "sum" ? (
                  <MapPin className="text-muted-foreground" aria-hidden />
                ) : (
                  <Trees className="text-muted-foreground" aria-hidden />
                )}
                <div className="flex min-w-0 flex-1 flex-col">
                  <span className="truncate font-medium">
                    {locale === "mn" ? unit.name_mn : unit.name_en}
                  </span>
                  {unit.parent_name_mn && (
                    <span className="text-muted-foreground truncate text-xs">
                      {unit.parent_name_mn}
                    </span>
                  )}
                </div>
                {unit.area_ha !== null && (
                  <span className="text-muted-foreground text-xs tabular-nums">
                    {formatArea(unit.area_ha, locale).split(" (")[0]}
                  </span>
                )}
                {select.isPending && select.variables === unit.id && (
                  <Loader2 className="size-4 animate-spin" aria-label={t("search.selecting")} />
                )}
              </CommandItem>
            ))}
          </CommandGroup>
        ))}
      </CommandList>
      </Command>
    </CommandDialog>
  );
}
