# 前端：vite 构建 → nginx 静态托管 + 同源反代 /api /media
FROM node:24-alpine AS build

WORKDIR /app

# 默认官方源；国内机器传 --build-arg NPM_REGISTRY=https://registry.npmmirror.com
ARG NPM_REGISTRY=https://registry.npmjs.org
COPY package.json package-lock.json ./
RUN npm ci --registry="${NPM_REGISTRY}"

COPY . .
# base 是 /vibe/（对齐官网把活动页挂在 linkgen.cc/vibe/ 的用法）
RUN npm run build

FROM nginx:1.29-alpine

COPY deploy/nginx-web.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80
