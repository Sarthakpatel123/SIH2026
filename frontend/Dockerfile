<<<<<<< HEAD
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
=======
FROM node:20-slim

WORKDIR /app

COPY package.json .
RUN npm install

COPY . .

EXPOSE 5173

CMD ["npm", "run", "dev", "--", "--host"]
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16
