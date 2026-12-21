/**
 * Cloudflare entry point for NestWeb CRM.
 *
 * The app itself is the Python server in this repo (FastAPI: dashboard, API, voice calls over WebSockets).
 * Cloudflare runs it as a Container built from ../Dockerfile, and this small Worker sends every request
 * (pages, API, WebSockets) to one shared instance, so live dashboards and calls all see the same server.
 *
 * Settings and keys: add them in the Cloudflare dashboard (Worker > Settings > Variables and Secrets).
 * Every text variable/secret is handed to the container as an environment variable, exactly like .env.
 */
import { Container } from "@cloudflare/containers";

type Env = { APP: DurableObjectNamespace<NestWebApp> } & Record<string, unknown>;

export class NestWebApp extends Container {
  defaultPort = 8000;      // uvicorn port inside the container
  sleepAfter = "30m";      // stop after 30 idle minutes (WebSocket audio counts as activity)
  enableInternet = true;   // needs Sarvam / LLM / database / phone provider APIs

  constructor(ctx: DurableObjectState, env: Env) {
    super(ctx, env);
    this.envVars = settingsOf(env); // plain vars + secrets (bindings are objects and are skipped)
  }
}

function settingsOf(env: Env): Record<string, string> {
  const vars: Record<string, string> = {};
  for (const key of Object.keys(env).sort()) {
    const value = env[key];
    if (typeof value === "string") vars[key] = value;
  }
  return vars;
}

let cachedName: { sig: string; name: string } | null = null;

/** One shared instance, named after a hash of the settings: change a secret in the dashboard and the next
 * request starts a fresh container with the new values (the old one stops after it goes idle). */
async function instanceName(env: Env): Promise<string> {
  const sig = JSON.stringify(settingsOf(env));
  if (cachedName && cachedName.sig === sig) return cachedName.name;
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(sig));
  const hex = [...new Uint8Array(digest)].slice(0, 6).map((b) => b.toString(16).padStart(2, "0")).join("");
  cachedName = { sig, name: "main-" + hex };
  return cachedName.name;
}

const STARTING_PAGE = `<!doctype html><meta name=viewport content="width=device-width"><meta http-equiv="refresh" content="8">
<title>NestWeb CRM is starting</title><body style="font-family:system-ui;padding:40px;max-width:560px;margin:auto;line-height:1.5">
<h1>NestWeb CRM is starting…</h1><p>The server was asleep or is updating. This page refreshes by itself in a few seconds.</p>
<p style="color:#666">If it stays here for more than 2 minutes, check the latest deployment and the container logs in Cloudflare.</p>`;

export default {
  /** Keep-warm: a ping every 10 minutes during the day (see "triggers" in wrangler.jsonc) so the first caller
   * never waits for the server to boot. Costs about 1 GiB of memory-time while awake. */
  async scheduled(_event: ScheduledEvent, env: Env, ctx: ExecutionContext): Promise<void> {
    const stub = env.APP.getByName(await instanceName(env));
    ctx.waitUntil(stub.fetch(new Request("https://crm.internal/ping")).then(() => undefined).catch((err) => {
      console.error("keep-warm ping failed", err);
    }));
  },

  async fetch(request: Request, env: Env): Promise<Response> {
    const stub = env.APP.getByName(await instanceName(env));
    const isWebSocket = request.headers.get("Upgrade")?.toLowerCase() === "websocket";
    const canRetry = isWebSocket || request.method === "GET" || request.method === "HEAD";
    let lastError: unknown;
    for (let attempt = 0; attempt < (canRetry ? 5 : 1); attempt++) {
      try {
        const res = await stub.fetch(attempt === 0 ? request : request.clone());
        // During a rollout or cold start the platform answers with a plain 500 instead of throwing:
        // "Error proxying request to container: The container is not running...". Treat it like a failed attempt.
        if (res.status === 500 && !isWebSocket) {
          const text = await res.clone().text();
          if (/Error proxying request to container|container is not running/i.test(text)) {
            lastError = new Error(text.slice(0, 200));
            await new Promise((r) => setTimeout(r, 2500));
            continue;
          }
        }
        return res;
      } catch (err) {
        lastError = err; // container still booting (cold start or rollout): wait and try again
        await new Promise((r) => setTimeout(r, 2500));
      }
    }
    console.error("NestWeb CRM container not reachable", lastError);
    const wantsHtml = (request.headers.get("Accept") || "").includes("text/html");
    return wantsHtml
      ? new Response(STARTING_PAGE, { status: 503, headers: { "content-type": "text/html; charset=utf-8", "retry-after": "8" } })
      : Response.json({ ok: false, error: "starting", detail: "The server is starting. Try again in a few seconds." }, { status: 503, headers: { "retry-after": "8" } });
  },
};
