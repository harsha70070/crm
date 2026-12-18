# Deploying

## Docker (any VPS / Azure VM in Central India)
```bash
cp .env.example .env      # fill keys, set SEED_DEMO_DATA=0, ADMIN_TOKEN, PUBLIC_BASE_URL
docker compose up -d --build
```
Put it behind HTTPS (Caddy, Nginx + Let's Encrypt, or Azure App Gateway). Telcos require `wss://` and `https://`.

Minimal Caddyfile:
```
crm.yourdomain.in {
  reverse_proxy localhost:8000
}
```

## Azure App Service / Container Apps
- Build the image, push to Azure Container Registry, deploy as a Container App in **Central India**.
- Enable WebSockets (on by default in Container Apps; on App Service turn on *Web sockets*).
- Set environment variables from `.env.example` in the app's configuration.
- Use **Azure Database for PostgreSQL** for production: `DATABASE_URL=postgresql+psycopg://...` and add
  `psycopg[binary]` to requirements.

## Scaling notes
- One Python process comfortably handles many concurrent calls (I/O bound), but the live event bus is
  in-memory: run **one instance**, or replace `app/events.py` with Redis pub/sub before scaling out.
- Keep the server, Azure Speech and Azure OpenAI in the same region to save latency.
- Back up the database daily; transcripts are business data.

## Security checklist
- [ ] `ADMIN_TOKEN` set (dashboard + API require it)
- [ ] HTTPS only
- [ ] `.env` never committed
- [ ] `SEED_DEMO_DATA=0`
- [ ] Restrict `/ws/exotel` using the authentication / IP-whitelisting options in Exotel's streaming docs
