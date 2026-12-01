# 构建阶段：Node 只负责把源码变成静态文件
FROM node:22-alpine AS build

WORKDIR /app

RUN npm install -g yarn --force

COPY .yarnrc package.json yarn.lock ./
# postinstall 会跑 scripts/patch-mdast-autolink.mjs（依赖的 Safari 补丁，见脚本头注释），
# 补丁脚本必须先于 install 就位——否则 install 直接 MODULE_NOT_FOUND
COPY scripts ./scripts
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
