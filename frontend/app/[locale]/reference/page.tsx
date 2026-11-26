import type { Metadata } from "next";
import { getTranslations, setRequestLocale } from "next-intl/server";

import { Labelling } from "@/components/reference/labelling";
import { toLocale } from "@/i18n/routing";

export async function generateMetadata({ params }: PageProps<"/[locale]/reference">): Promise<Metadata> {
  const { locale } = await params;
  const t = await getTranslations({ locale: toLocale(locale), namespace: "reference" });
  return { title: t("title") };
}

export default async function ReferencePage({ params }: PageProps<"/[locale]/reference">) {
  const { locale } = await params;
  setRequestLocale(toLocale(locale));
  return <Labelling />;
}
