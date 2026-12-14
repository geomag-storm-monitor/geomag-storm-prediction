FROM node:24.20.0-bookworm-slim@sha256:ba849c60be29959425b8734d57b8b4b7d56f98edd9504c9af091d5281095a71e AS build

WORKDIR /app/apps/dashboard
COPY apps/dashboard/package.json apps/dashboard/package-lock.json ./
RUN npm ci

COPY apps/dashboard/index.html apps/dashboard/tsconfig*.json apps/dashboard/vite.config.ts ./
COPY apps/dashboard/src ./src
COPY apps/dashboard/tests ./tests
COPY packages/contracts/examples/api /app/packages/contracts/examples/api
COPY packages/contracts/examples/forecast.json packages/contracts/examples/forecast_kp_g1_v3.json packages/contracts/examples/forecast_kp_g1_v4.json /app/packages/contracts/examples/
RUN npm run build

FROM nginx:stable-alpine@sha256:8eb04fe3b385090e9aa02961f77398ad09b6bf33ab07f6669a5bb7acce22c0d3

COPY infrastructure/docker/dashboard.nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/apps/dashboard/dist /usr/share/nginx/html
