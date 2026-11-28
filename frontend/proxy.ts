import createMiddleware from "next-intl/middleware";

import { routing } from "./i18n/routing";

export default createMiddleware(routing);

export const config = {
  // Everything except API routes, Next internals and files with an extension.
  // The backslash is doubled so the pattern keeps a literal dot ("\." in a JS string is ".").
  matcher: "/((?!api|_next|_vercel|.*\\..*).*)",
};
