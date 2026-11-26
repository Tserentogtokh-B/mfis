import { setRequestLocale } from "next-intl/server";

import { Dashboard } from "@/components/layout/dashboard";
import { toLocale } from "@/i18n/routing";

export default async function HomePage({ params }: PageProps<"/[locale]">) {
  const { locale } = await params;
  setRequestLocale(toLocale(locale));
  return <Dashboard />;
}
