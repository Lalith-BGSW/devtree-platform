#!/usr/bin/env bash
# Usage (from the project root, as a sudo-capable user):  sudo bash deploy/ubuntu/install.sh devtree.company.com
set -euo pipefail
DOMAIN="${1:?usage: install.sh <domain>}"
SRC="$(cd "$(dirname "$0")/../.." && pwd)"
APP=/opt/devtree

if [[ ! -f "$SRC/frontend/dist/index.html" ]]; then
	echo "Frontend build missing. Build frontend/dist on a Node.js 18+ machine and copy it into this project before installing."
	exit 1
fi

apt update
apt install -y python3-venv nginx rsync
id devtree >/dev/null 2>&1 || useradd --system --home "$APP" --shell /usr/sbin/nologin devtree
mkdir -p "$APP"
rsync -a --delete --exclude node_modules --exclude .venv --exclude __pycache__ --exclude 'backend/data/uploads' --exclude 'backend/.env' "$SRC"/ "$APP"/

python3 -m venv "$APP/backend/.venv"
"$APP/backend/.venv/bin/pip" install -r "$APP/backend/requirements.txt"

chown -R devtree:devtree "$APP"
if [ -f "$APP/backend/.env" ]; then
	chmod 600 "$APP/backend/.env"
else
	echo "NOTE: create $APP/backend/.env with your LLM_* settings (AI features stay off without it)"
fi

sed "s/DOMAIN/${DOMAIN}/g" "$SRC/deploy/ubuntu/devtree.service" > /etc/systemd/system/devtree.service
sed "s/DOMAIN/${DOMAIN}/g" "$SRC/deploy/ubuntu/nginx-devtree.conf" > /etc/nginx/sites-available/devtree
ln -sf /etc/nginx/sites-available/devtree /etc/nginx/sites-enabled/devtree
nginx -t
systemctl daemon-reload
systemctl enable --now devtree
systemctl reload nginx
command -v ufw >/dev/null && { ufw allow 80/tcp; ufw allow 443/tcp; } || true

echo "Running at http://${DOMAIN}/  (ask IT for the DNS A record -> $(hostname -I | awk '{print $1}'))"
echo "HTTPS: sudo apt install -y certbot python3-certbot-nginx && sudo certbot --nginx -d ${DOMAIN}   (or install the corporate certificate)"
