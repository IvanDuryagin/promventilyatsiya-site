# Node.js-приложение: статика сайта + API (GigaChat-чат, калькулятор, прокси BIM-генератора)
FROM node:20-alpine

WORKDIR /app

ENV NODE_ENV=production

# Сначала только манифесты — слой с зависимостями кэшируется
COPY package.json package-lock.json ./
RUN npm ci --omit=dev && npm cache clean --force

# Код и статика (что НЕ копировать — см. .dockerignore)
COPY . .

EXPOSE 3000

CMD ["node", "server.js"]
