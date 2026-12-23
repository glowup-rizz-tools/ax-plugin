# 서버 전용 도구와 화면(Next.js) 도구가 같은 Dockerfile 을 쓴다(보호 파일: 고치지 않는다). Railway 가 이 파일로 빌드한다.
# 빌드 단계에서 화면 도구이면 빌드하고, 실행에 필요한 것만 /out 에 모아 최종 이미지로 옮긴다.
FROM node:22-alpine AS build
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN if [ -f next.config.mjs ] || [ -f next.config.js ] || [ -f next.config.ts ]; then npm run build; fi
RUN mkdir /out \
 && if [ -d .next/standalone ]; then \
      cp -r .next/standalone/. /out/ \
      && mkdir -p /out/.next && cp -r .next/static /out/.next/static \
      && if [ -d public ]; then cp -r public /out/public; fi \
      && cp -r db /out/db; \
    else \
      npm prune --omit=dev \
      && cp -r node_modules src db package.json /out/; \
    fi \
 && cp -r platform /out/platform

FROM node:22-alpine
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1
COPY --from=build /out ./
USER node
EXPOSE 3000
# 앞단 접근 게이트(platform/gate.mjs)가 3000을 받고, 앱은 3001에서 따로 뜬다.
# 서버 전용 도구는 src/server.ts, 화면 도구는 Next.js 단독 실행 파일(server.js)을 게이트가 띄운다.
CMD ["node", "platform/gate.mjs"]
