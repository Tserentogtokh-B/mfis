import { setRequestLocale } from "next-intl/server";

import { Landing } from "@/components/landing/landing";
import { toLocale } from "@/i18n/routing";

export default async function HomePage({ params }: PageProps<"/[locale]">) {
  const { locale } = await params;
  setRequestLocale(toLocale(locale));
  return <Landing />;
}
