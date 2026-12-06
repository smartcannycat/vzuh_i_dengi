FROM oven/bun:1.4.4-alpine@sha256:4cf82f5686b196504fe119db3fcd9185b191f82ece82c40680e597228ec6070a AS dev
WORKDIR /app
COPY package.json bun.lock ./
RUN bun install --frozen-lockfile && rm -rf /root/.bun/install/cache
COPY . .
CMD ["bun", "--bun", "run", "dev"]

FROM dev AS build
RUN bun --bun run build

FROM caddy:2.10-alpine AS prod
RUN addgroup -S -g 10001 app \
    && adduser -S -u 10001 -G app app \
    && mkdir -p /srv /config/caddy /data/caddy \
    && chown -R app:app /srv /config/caddy /data/caddy
COPY --chown=app:app Caddyfile /etc/caddy/Caddyfile
COPY --from=build --chown=app:app /app/dist /srv
USER app
EXPOSE 8080
CMD ["caddy", "run", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"]
