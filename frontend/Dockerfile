# ---- Frontend (React/Vite) -----------------------------------------------
# Build stage
FROM node:20-alpine AS builder
WORKDIR /frontend

# 1️⃣ Copy only the package files (they live directly in the build context)
COPY package.json package-lock.json* ./
RUN npm install   # normal install (creates node_modules without needing a lockfile)

# 2️⃣ Copy source files
COPY . .

# Build the static assets (Vite outputs to /frontend/dist)
RUN npm run build

# Production stage – serve static files with nginx
FROM nginx:stable-alpine
COPY --from=builder /frontend/dist /usr/share/nginx/html

# Optional: expose the port nginx listens on (80 inside the container)
EXPOSE 80
