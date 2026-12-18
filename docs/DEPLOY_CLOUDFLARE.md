# Deploy on Cloudflare (auto-deploys from GitHub)

Every push to `main` on GitHub is built and deployed by Cloudflare automatically. Address: **https://crm.nestwebs.com**.

## How it runs

```
phone / browser ──► Cloudflare Worker (cloudflare/worker.ts) ──► Container: this repo's Dockerfile
                    crm.nestwebs.com                             (Python app: dashboard, API, voice calls)
                                                                         │
                                         Neon Postgres (leads, calls) ◄──┘──► Sarvam AI (listen, speak, think)
```

- **Container** (Cloudflare Containers): runs the same Python server as on a laptop. One shared instance, so live
  dashboards and calls see the same server. It sleeps after 30 idle minutes; the next visit wakes it (about 10-20 s).
- **Database**: the container's disk is wiped when it sleeps, so data lives in **Neon Postgres** (free tier).
- **Settings and keys**: Cloudflare dashboard → the `nestweb-crm` Worker → **Settings → Variables and Secrets**.
  Every text variable/secret reaches the app as an environment variable, exactly like a `.env` line.
  Changing one starts a fresh container with the new values on the next request.
- Needs the **Workers Paid** plan ($5/month), which includes container usage for normal test traffic.

## One-time setup (all from a phone browser)

1. **Database (Neon, free)**: neon.tech → sign up → New project `nestweb` (region closest to India) →
   **Connect** → copy the connection string (`postgresql://...neon.tech/neondb?sslmode=require...`).
2. **Cloudflare plan**: dash.cloudflare.com → Workers & Pages → **Plans** → Workers Paid.
3. **Connect the repo**: Workers & Pages → **Create** → **Import a repository** → GitHub → `arun-arudra/nestweb-crm`.
   Project name `nestweb-crm`, deploy command `npx wrangler deploy` (default), root directory `/`. Save and deploy.
   The first build takes 5-10 minutes (it builds the Docker image).
4. **Secrets**: open the `nestweb-crm` Worker → Settings → Variables and Secrets → **Add**, type **Secret**:

   | Name | Value |
   |---|---|
   | `SARVAM_API_KEY` | your Sarvam key |
   | `ADMIN_TOKEN` | a long password-like string; the dashboard asks for it |
   | `DATABASE_URL` | the Neon connection string |
   | `ANTHROPIC_API_KEY` | optional: Claude as the brain (Sarvam keeps the voice) |

5. Open **https://crm.nestwebs.com**, enter the ADMIN_TOKEN. Go live → "Connected now" should show Sarvam.
   The custom domain is created by `wrangler.jsonc` (`routes`); nestwebs.com must be in the same Cloudflare
   account and `crm` must not already have a DNS record.

Non-secret settings (`SEED_DEMO_DATA=0`, `PUBLIC_BASE_URL`, share-link limits) are in `wrangler.jsonc` → `vars`.

## Share with testers

AI agents → **Real estate: site visit booking** → **Share link**. The address is pre-filled with
`https://crm.nestwebs.com`; send the link on WhatsApp. Limits: `PUBLIC_CALL_MAX_CONCURRENT` (5) calls at once and
`PUBLIC_CALL_DAILY_LIMIT` (300) per day. Links stay valid across restarts (signed with `SHARE_SECRET`, or derived from
`ADMIN_TOKEN` if not set). Change `SHARE_SECRET` to revoke every link.

## Troubleshooting

- **Build fails**: Workers & Pages → nestweb-crm → Deployments → open the build log.
- **Page slow the first time**: the container was asleep; wait 10-20 seconds.
- **"Voice calls aren't switched on yet"**: `SARVAM_API_KEY` is missing or misspelled.
- **Data disappears after a while**: `DATABASE_URL` is not set, so the app fell back to a temporary SQLite file.
- **Logs**: Worker → Logs (observability is enabled in `wrangler.jsonc`).
