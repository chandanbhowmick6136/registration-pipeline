# Stage 1: Build React static assets
FROM node:20-alpine AS build

WORKDIR /app

# Copy package locks and install dependencies
COPY package.json package-lock.json ./
RUN npm ci

# Copy code and compile
COPY . .
RUN npm run build

# Stage 2: Serve using Nginx
FROM nginx:alpine

# Copy Nginx proxy configuration
COPY nginx.conf /etc/nginx/conf.d/default.conf

# Copy compiled build output from Stage 1
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
