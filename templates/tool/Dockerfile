# 도구 이미지(보호 파일: 고치지 않는다). Railway 가 이 파일로 빌드한다.
FROM node:26-alpine AS build
WORKDIR /app
RUN npm install -g pnpm@12.30.1
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile
COPY . .
RUN pnpm run build && pnpm prune --prod

FROM node:26-alpine
WORKDIR /app
ENV NODE_ENV=production
COPY --from=build /app/package.json ./
COPY --from=build /app/node_modules ./node_modules
COPY --from=build /app/dist ./dist
COPY --from=build /app/server ./server
COPY --from=build /app/db ./db
COPY --from=build /app/platform ./platform
USER node
EXPOSE 3000
# 앞단 접근 게이트(platform/gate.mjs)가 3000을 받고, 앱(server/main.ts)은 3001에서 따로 뜬다.
CMD ["node", "platform/gate.mjs"]
