# MFIS frontend (Next.js 16). Targets: `dev` (docker compose) and `prod` (standalone server).
FROM node:24.21-alpine AS base
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1

FROM base AS deps
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

FROM deps AS dev
COPY . .
EXPOSE 3000
CMD ["npm", "run", "dev", "--", "--hostname", "0.0.0.0", "--port", "3000"]

FROM deps AS build
COPY . .
ARG NEXT_PUBLIC_API_URL=http://localhost:8100/api/v1
ARG NEXT_PUBLIC_TITILER_URL=http://localhost:8101
ARG NEXT_PUBLIC_MARTIN_URL=http://localhost:8102
ARG NEXT_PUBLIC_REFERENCE_ENABLED=1
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL \
    NEXT_PUBLIC_TITILER_URL=$NEXT_PUBLIC_TITILER_URL \
    NEXT_PUBLIC_MARTIN_URL=$NEXT_PUBLIC_MARTIN_URL \
    NEXT_PUBLIC_REFERENCE_ENABLED=$NEXT_PUBLIC_REFERENCE_ENABLED
RUN npm run build

FROM base AS prod
ENV NODE_ENV=production HOSTNAME=0.0.0.0 PORT=3000
COPY --from=build --chown=node:node /app/.next/standalone ./
COPY --from=build --chown=node:node /app/.next/static ./.next/static
COPY --from=build --chown=node:node /app/public ./public
USER node
EXPOSE 3000
CMD ["node", "server.js"]
