# 构建阶段：Node 只负责把源码变成静态文件
FROM node:22-alpine AS build

WORKDIR /app

RUN npm install -g yarn --force

COPY .yarnrc package.json yarn.lock ./
# postinstall 只跑 scripts/patch-mdast-autolink.mjs（依赖的 Safari 补丁，见脚本头注释）。
# 只复制这一个文件：其它检查脚本变动不会让依赖安装层失效（层失效会重跑数分钟的 yarn install）
COPY scripts/patch-mdast-autolink.mjs ./scripts/patch-mdast-autolink.mjs
RUN yarn install --frozen-lockfile

COPY . .
RUN yarn build

# 运行阶段：只有 nginx 与 dist。
#
# 生产容器里刻意不留 Node、不留源码、不留 node_modules——vite dev server 的
# /@id/__vite-browser-external 与 import.meta.glob 选项注入是"构建期执行代码"的入口
# （2026-12-01 被利用落过 webshell），静态文件没有这条路径。
# 开发机上照旧 yarn dev：那条链只该在开发机存在。
FROM nginx:alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80
