# The web image for the servers (compose.prod.yaml): Caddy, with the web
# app's files, the admin site's, the two shared files the browser reads, and Caddyfile.prod
# baked in, so each release's image holds exactly that release's site.
# Built with prod/ as the context; web.Dockerfile.dockerignore keeps out the
# rest. (Locally, compose.yaml runs caddy:2 with these folders mounted instead.)
FROM caddy:2.11
COPY infra/Caddyfile.prod /etc/caddy/Caddyfile
COPY shared/version.json shared/permissions.json /srv/shared/
COPY web/ /srv/web/
# The admin site (docs/dev_plan_admin.md), served at ADMIN_ADDRESS.
COPY admin/ /srv/admin/
