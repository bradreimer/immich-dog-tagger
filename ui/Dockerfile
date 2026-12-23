FROM node:24-alpine@sha256:deb5d6677935319519001805859a80efb24b45a7e9e291f574809f3b938eba6f AS build

WORKDIR /app

COPY package*.json ./

RUN npm ci

COPY . .

RUN npm run build


# Runs as a non-root user. Docker lets it bind port 80 (since Engine 20.10), so deployments that
# route to port 80 keep working.
FROM nginxinc/nginx-unprivileged:stable-alpine@sha256:f5116ed4606f3eb015dd4a8e28cb9b351476dc0ad4bc6e9f93b19cec130cdf03

COPY --from=build /app/dist /usr/share/nginx/html

COPY LICENSE /usr/share/licenses/immich-dog-tagger/LICENSE

COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80
