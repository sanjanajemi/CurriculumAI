# Local academic runtime: build once, serve with Vite's preview server and API proxy.
FROM node:24-alpine

WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build \
    && mkdir -p node_modules/.vite-temp \
    && chown -R node:node node_modules/.vite-temp

USER node
EXPOSE 5173
CMD ["npm", "run", "preview", "--", "--host", "0.0.0.0", "--port", "5173", "--strictPort"]
