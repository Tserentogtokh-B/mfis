import { useTranslations } from "next-intl";

import { BrandMark } from "@/components/brand";
import { Button } from "@/components/ui/button";
import { Link } from "@/i18n/navigation";

export default function NotFound() {
  const t = useTranslations("notFound");
  return (
    <main className="grid h-dvh place-items-center p-6">
      <div className="flex flex-col items-center gap-4 text-center">
        <BrandMark className="size-12" />
        <h1 className="text-xl font-semibold">{t("title")}</h1>
        <Button asChild>
          <Link href="/">{t("back")}</Link>
        </Button>
      </div>
    </main>
  );
}
