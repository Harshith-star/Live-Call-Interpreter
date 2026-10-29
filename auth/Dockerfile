FROM node:24-alpine
WORKDIR /app
COPY auth/package*.json ./
RUN npm ci --omit=dev --no-audit --no-fund
COPY auth/*.mjs ./
RUN mkdir /data && chown node:node /data
USER node
ENV NODE_ENV=production
CMD ["node","server.mjs"]
