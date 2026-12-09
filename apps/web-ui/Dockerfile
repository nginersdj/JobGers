# Production/local-bundle Node 22 + Vite 8.4 SPA image for Jobgers web-ui (Tech PRD §4.5, §6)
FROM node:22-slim AS base

ENV PNPM_HOME=/usr/local/share/pnpm \
    PATH=/usr/local/share/pnpm:$PATH

RUN corepack enable && corepack prepare pnpm@10.6.0 --activate

RUN groupadd --system jobgers \
    && useradd --system --gid jobgers --create-home jobgers \
    && mkdir -p /app \
    && chown -R jobgers:jobgers /app

WORKDIR /app

COPY package.json pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile

COPY index.html tsconfig.json vite.config.ts eslint.config.js .dependency-cruiser.cjs ./
COPY src ./src

ARG VITE_FEATURE_OUTREACH_ENABLED=false
ARG VITE_FEATURE_INSIGHTS_ENABLED=false
ARG VITE_JOBGERS_SESSION_TOKEN=jobgers-local-session

ENV VITE_FEATURE_OUTREACH_ENABLED=${VITE_FEATURE_OUTREACH_ENABLED} \
    VITE_FEATURE_INSIGHTS_ENABLED=${VITE_FEATURE_INSIGHTS_ENABLED} \
    VITE_JOBGERS_SESSION_TOKEN=${VITE_JOBGERS_SESSION_TOKEN}

RUN pnpm run build && chown -R jobgers:jobgers /app

USER jobgers

EXPOSE 3000

CMD ["pnpm", "exec", "vite", "preview", "--host", "0.0.0.0", "--port", "3000"]
