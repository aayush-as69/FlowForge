import { apiBase } from "@/lib/api-base";

export const dynamic = "force-dynamic";

async function pythonStatus() {
  const remote = !!process.env.FLOWFORGE_API_URL;
  try {
    const res = await fetch(`${apiBase()}/api/system/health`, { signal: AbortSignal.timeout(remote ? 3000 : 800) });
    return res.ok ? "up" : "degraded";
  } catch {
    return "starting";
  }
}

export async function GET() {
  const api = await pythonStatus();
  return Response.json({ ok: api === "up", api }, { status: api === "up" ? 200 : 503 });
}
