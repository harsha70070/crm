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

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    return env.APP.getByName(await instanceName(env)).fetch(request);
  },
};
