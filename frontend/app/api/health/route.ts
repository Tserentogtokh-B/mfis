/** Liveness probe for the Docker healthcheck. */
export function GET(): Response {
  return Response.json({ status: "ok" });
}
