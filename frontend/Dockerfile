# ---- Stage 1: Build ----
FROM node:20-slim AS builder

WORKDIR /app

COPY package.json package-lock.json ./
# package-lock.json is stale (missing leaflet/react-leaflet, which
# src/components/IndiaMap.jsx and NetworkView.jsx both depend on), so
# `npm ci` — which hard-fails on any lockfile/package.json mismatch —
# breaks the build. `npm install` tolerates and repairs the stale lock.
# Regenerate and commit a fresh package-lock.json when possible so this
# can go back to `npm ci`, which is stricter and faster in CI.
RUN npm install

COPY . .

# The browser talks to Nginx using relative /api and /ws paths.
# Nginx then proxies those requests to the backend container.
RUN npm run build

# ---- Stage 2: Serve ----
FROM nginx:1.27-alpine AS runner

COPY --from=builder /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
