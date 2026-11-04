# Hosting the devtree platform

Goal: colleagues open `https://devtree.<company>.com/` and use the platform. DNS maps the name to the server; the app is one process.

## What runs where
- One backend process (FastAPI, **one worker only** - uploaded workbooks are held in its memory).
- It also serves the web app when `DEVTREE_FRONTEND_DIR` points at `frontend/dist`. The browser calls `/api` on the same host, so no extra frontend setting is needed.
- Nginx (Ubuntu) or IIS/Nginx (Windows) in front gives HTTPS, a 100 MB upload limit and long timeouts.

## Ubuntu (recommended)
Build the frontend on a machine with Node.js 18 or newer, then copy the generated `frontend/dist` directory into the project on the server. Node.js is not needed on the server:
```bash
cd frontend
npm install
npm run build
```

Run the installer from the project root as a sudo-capable administrator. It installs the Python backend and Nginx, then serves the prebuilt frontend. It preserves `/opt/devtree/backend/.env` during updates and restricts its permissions to the service account.
```bash
sudo bash deploy/ubuntu/install.sh devtree.company.com
```
If AI is approved, create `/opt/devtree/backend/.env` with the LLM settings, owned by `devtree` and mode `600`, then run `sudo systemctl restart devtree`. Install a certificate (certbot or corporate) before enabling HTTPS.
Logs: `journalctl -u devtree -f`. Update: copy the new code over, rerun the install script.

## Windows
```powershell
powershell -ExecutionPolicy Bypass -File .\deploy\windows\install.ps1 -Port 8000
```
Starts at boot as a scheduled task named "Devtree". For HTTPS either pass `-CertFile cert.pem -KeyFile key.pem -Port 443`, or put IIS (URL Rewrite + ARR) / Nginx for Windows in front and proxy to port 8000.

## Needed from IT
1. A fixed IP for the server.
2. A DNS A record: `devtree.company.com` -> that IP.
3. Inbound TCP 443 (and 80) allowed.
4. A trusted HTTPS certificate.

## Safety with open access (no login)
Anyone who can reach the URL can upload workbooks and trigger AI calls with your key. Already built in:
- `LLM_DAILY_CALL_CAP` (default 300 in the service files): AI calls stop for the day after N calls; Python output keeps working.
- Nginx rate limit on `/api/` and a 100 MB upload limit.
- `DEVTREE_CORS_ORIGINS` limited to your host.
Strongly recommended: keep the URL on the internal network/VPN, or add basic auth in Nginx (`auth_basic` + `htpasswd`) - one line each, no code change.
Uploaded workbooks are stored on the server temporarily; do not host confidential workbooks without access control.
