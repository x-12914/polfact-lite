# Fact Checker AI — VPS Deployment Guide

A production deployment guide for a single Linux VPS (Ubuntu 22.04/24.04).
The stack runs without Docker, Celery, Redis, or PostgreSQL:

- **Backend:** FastAPI + Uvicorn (managed by systemd), SQLite database, FastAPI
  `BackgroundTasks` for transcription/OSINT jobs.
- **Frontend:** React + Vite, built to static files and served by Nginx.
- **Nginx:** TLS termination + reverse proxy to the backend + static frontend.

---

## 0. Before you start — security checklist

> ⚠️ The repository previously contained committed API keys. **Rotate them before
> deploying:** generate a new Reality Defender key (and any OpenAI/Serper keys that
> were ever committed) and only ever store them in the server `.env` file.

- [ ] Rotate every API key that was ever committed (Reality Defender, OpenAI, Serper).
- [ ] Generate a fresh `SECRET_KEY` (instructions below).
- [ ] Change `FIRST_SUPERUSER_PASSWORD` from the `admin123` default.
- [ ] Set `ENVIRONMENT=production` — the app now **refuses to start** with default
      secrets, a weak `SECRET_KEY`, or no CORS origins.
- [ ] Never commit `.env`. It is git-ignored; keep it that way.

---

## 1. Prerequisites

- A VPS with a public IP, SSH access, and a non-root sudo user.
- A domain name pointed at the VPS (an `A` record, e.g. `factcheck.example.com`).
- Software: **Python 3.10+**, **Node.js 18+**, **Nginx**, **git**.

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y python3 python3-venv python3-pip nginx git ffmpeg
# ffmpeg is required by moviepy for audio/video transcription
curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
sudo apt install -y nodejs
```

---

## 2. Get the code

```bash
sudo mkdir -p /opt/factchecker
sudo chown "$USER":"$USER" /opt/factchecker
git clone https://github.com/x-12914/polfact-lite.git /opt/factchecker
cd /opt/factchecker
```

---

## 3. Backend setup

```bash
cd /opt/factchecker/backend
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

### Create the `.env`

```bash
cp .env.example .env
# Generate a strong secret key:
python -c "import secrets; print(secrets.token_urlsafe(48))"
nano .env
```

Fill it in for production:

```env
ENVIRONMENT=production
SECRET_KEY=<paste the generated 48-char string>
SQLALCHEMY_DATABASE_URI=sqlite:////opt/factchecker/backend/polfact.db
UPLOAD_DIR=uploads
MAX_UPLOAD_SIZE_MB=200
FIRST_SUPERUSER=admin@yourdomain.com
FIRST_SUPERUSER_PASSWORD=<a strong unique password>
BACKEND_CORS_ORIGINS=https://factcheck.example.com
OPENAI_API_KEY=<your key>
SERPER_API_KEY=<your key>
JINA_API_KEY=<optional, improves scraping>
REALITY_DEFENDER_API_KEY=<your rotated key>
```

> Note the **four** slashes in `sqlite:////opt/...` — that is an absolute path.

### Smoke test

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000
# In another shell:
curl http://127.0.0.1:8000/api/v1/health   # -> {"status":"healthy","mode":"lite"}
```

The first start seeds the admin user and creates the database. Stop with `Ctrl+C`.

---

## 4. Run the backend as a systemd service

Create `/etc/systemd/system/factchecker.service`:

```ini
[Unit]
Description=Fact Checker AI Backend
After=network.target

[Service]
Type=simple
User=www-data
Group=www-data
WorkingDirectory=/opt/factchecker/backend
EnvironmentFile=/opt/factchecker/backend/.env
ExecStart=/opt/factchecker/backend/venv/bin/uvicorn app.main:app \
    --host 127.0.0.1 --port 8000 --workers 1
Restart=always
RestartSec=3

# Hardening
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full

[Install]
WantedBy=multi-user.target
```

> **Keep `--workers 1`.** Transcription/OSINT jobs run via in-process
> `BackgroundTasks` and the database is SQLite — multiple workers would each hold
> separate job state and contend on the DB file. To scale, migrate to Postgres +
> a real task queue first (see *Scaling notes*).

Give the service user ownership, then enable it:

```bash
sudo chown -R www-data:www-data /opt/factchecker/backend
sudo systemctl daemon-reload
sudo systemctl enable --now factchecker
sudo systemctl status factchecker
journalctl -u factchecker -f          # live logs
```

---

## 5. Build the frontend

```bash
cd /opt/factchecker/frontend
npm ci        # or: npm install
echo "VITE_API_URL=https://factcheck.example.com/api/v1" > .env.production
npm run build
```

This produces `/opt/factchecker/frontend/dist`. Nginx will serve it.

---

## 6. Nginx reverse proxy

Create `/etc/nginx/sites-available/factchecker`:

```nginx
server {
    listen 80;
    server_name factcheck.example.com;

    # Frontend static files
    root /opt/factchecker/frontend/dist;
    index index.html;

    # Allow large media uploads (must be >= MAX_UPLOAD_SIZE_MB)
    client_max_body_size 220M;

    # SPA routing — fall back to index.html
    location / {
        try_files $uri $uri/ /index.html;
    }

    # API -> Uvicorn
    location /api/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 360s;   # long transcription requests
    }

    # Uploaded media served by the backend's static mount
    location /uploads/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
    }
}
```

Enable it and reload:

```bash
sudo ln -s /etc/nginx/sites-available/factchecker /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
```

---

## 7. HTTPS with Let's Encrypt

```bash
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d factcheck.example.com
```

Certbot rewrites the Nginx config for TLS and sets up auto-renewal. After this,
your `BACKEND_CORS_ORIGINS` and `VITE_API_URL` must use `https://`.

---

## 8. Firewall

```bash
sudo ufw allow OpenSSH
sudo ufw allow 'Nginx Full'
sudo ufw enable
```

Port 8000 stays private (bound to `127.0.0.1`) — only Nginx is exposed.

---

## 9. Updating a deployment

```bash
cd /opt/factchecker
git pull
# Backend deps (if changed):
cd backend && source venv/bin/activate && pip install -r requirements.txt
sudo systemctl restart factchecker
# Frontend:
cd ../frontend && npm ci && npm run build
```

---

## 10. Backups

The entire state is two paths — back them up regularly:

```bash
# SQLite database
cp /opt/factchecker/backend/polfact.db /backups/polfact-$(date +%F).db
# Uploaded media
tar czf /backups/uploads-$(date +%F).tgz -C /opt/factchecker/backend uploads
```

A simple cron entry (`crontab -e`):

```
0 3 * * * cp /opt/factchecker/backend/polfact.db /backups/polfact-$(date +\%F).db
```

---

## Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| Service won't start, `ValueError: Insecure configuration for ENVIRONMENT=production` | `SECRET_KEY` too short, `FIRST_SUPERUSER_PASSWORD=admin123`, or empty `BACKEND_CORS_ORIGINS`. Fix `.env`. |
| Frontend loads but API calls fail (CORS) | `BACKEND_CORS_ORIGINS` must exactly match the browser origin (scheme + host, no trailing slash). |
| Uploads fail at ~size limit | Raise both `MAX_UPLOAD_SIZE_MB` (`.env`) and Nginx `client_max_body_size`. |
| Transcription always errors | `ffmpeg` not installed, or `OPENAI_API_KEY` unset. Check `journalctl -u factchecker`. |
| 502 Bad Gateway | Backend down — `sudo systemctl status factchecker`. |

---

## Scaling notes (beyond a single VPS)

This "lite" architecture is intentionally simple. Before scaling horizontally:

1. **Move heavy jobs off the request process.** Transcription/OSINT run in
   `BackgroundTasks`, which are lost on restart and block the single worker.
   Introduce a task queue (RQ, Celery, or Dramatiq) with Redis.
2. **Switch SQLite → PostgreSQL** so you can run multiple Uvicorn workers and a
   real connection pool. Add **Alembic** migrations at the same time (the app
   currently auto-creates tables and cannot alter existing schemas).
3. **Move uploads to object storage** (S3-compatible) and serve via CDN instead
   of the local `uploads/` mount.
4. **Add rate limiting** (e.g. `slowapi`) to `/login/access-token` to throttle
   brute-force attempts.
