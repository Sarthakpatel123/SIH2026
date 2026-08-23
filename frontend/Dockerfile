# ---- Stage 1: Build ----
FROM node:20-slim AS builder

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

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
