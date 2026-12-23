FROM node:24-alpine@sha256:deb5d6677935319519001805859a80efb24b45a7e9e291f574809f3b938eba6f AS build

WORKDIR /app

COPY package*.json ./

RUN npm ci

COPY . .

RUN npm run build


# The official image is patched sooner than nginx-unprivileged, and the slim variant leaves out
# curl and other tools the app doesn't need.
FROM nginx:stable-alpine-slim@sha256:2192246648c6f5e77d39051cc572201eca0eb006a4bad0347eeab4768415b682

# Let nginx run without root. It keeps port 80, which Docker lets any user bind since Engine 20.10,
# so deployments that route to port 80 keep working.
RUN sed -i -e '/^user /d' -e 's#^pid .*#pid /tmp/nginx.pid;#' /etc/nginx/nginx.conf \
 && chown -R nginx:nginx /var/cache/nginx

COPY --from=build /app/dist /usr/share/nginx/html

COPY LICENSE /usr/share/licenses/immich-dog-tagger/LICENSE

COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80

USER nginx
