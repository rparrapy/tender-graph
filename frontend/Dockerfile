FROM node:24-bookworm-slim

WORKDIR /app
RUN corepack enable
COPY package.json pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY . .
RUN pnpm exec vite build

# vite preview serves the build and proxies /api to the backend (API_URL).
EXPOSE 4173
CMD ["pnpm", "exec", "vite", "preview", "--port", "4173", "--strictPort"]
