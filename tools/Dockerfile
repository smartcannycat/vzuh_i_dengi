FROM ghcr.io/astral-sh/ruff:0.17.6@sha256:2671e9bf3e50c24a88e731f209f9bf01c0360da6857ae36bca680b222efc3528 AS ruff
FROM oven/bun:1.4.4-alpine@sha256:4cf82f5686b196504fe119db3fcd9185b191f82ece82c40680e597228ec6070a
RUN apk add --no-cache git && ln -sf /usr/local/bin/bun /usr/local/bin/node
COPY --from=ruff /ruff /usr/local/bin/ruff
WORKDIR /opt/checks
COPY package.json bun.lock ./
RUN bun install --ignore-scripts --frozen-lockfile && rm -rf /root/.bun/install/cache
ENV PATH="/opt/checks/node_modules/.bin:${PATH}" RUFF_NO_CACHE=true LEFTHOOK_INTERACTIVE=false
WORKDIR /repo
ENTRYPOINT ["sh", "/repo/tools/run-checks"]
