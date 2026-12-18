# Se construye desde la RAÍZ del repositorio: docker build -f front/Dockerfile -t wm-front .
FROM node:22-alpine

WORKDIR /app

COPY front/package.json front/package-lock.json ./
RUN npm ci --omit=dev

COPY front/server.js ./
COPY front/public ./public

ENV PORT=3000
ENV API_CENTRAL_URL=http://api-central:8000

EXPOSE 3000

CMD ["node", "server.js"]