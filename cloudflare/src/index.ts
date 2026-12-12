/**
 * 7DaysTV public site (read-only).
 *
 * Static assets (the React app) are served by Workers Static Assets; this
 * Worker only runs for /api/*. It never computes anything: every response is
 * a JSON file that publish_cloudflare.py wrote to the R2 bucket.
 *
 *   /api/<path>                      -> api/<path>.json
 *   /api/programs?date=YYYY-MM-DD    -> data/programs/<date>.json
 *   /api/oscars/monthly?year=&month= -> data/summaries/<YYYY-MM>_oscar_monthly.json
 */

interface Env {
  DATA: R2Bucket;
}

const JSON_TYPE = "application/json; charset=utf-8";
// Short browser cache; ETag revalidation keeps repeat loads cheap while new
// data shows up within a minute of being published.
const CACHE_CONTROL = "public, max-age=60";

function json(status: number, body: unknown, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": JSON_TYPE, "cache-control": "no-store", ...headers },
  });
}

type Route = { key: string; notFound: string } | { error: Response };

function resolve(url: URL): Route {
  const path = url.pathname.replace(/\/+$/, "");
  const now = new Date();

  if (path === "/api/programs") {
    const date = url.searchParams.get("date") ?? now.toISOString().slice(0, 10);
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) {
      return { error: json(400, { detail: "date must be YYYY-MM-DD" }) };
    }
    return { key: `data/programs/${date}.json`, notFound: "No programs found for this date" };
  }

  if (path === "/api/oscars/monthly") {
    const year = Number(url.searchParams.get("year") ?? now.getUTCFullYear());
    const month = Number(url.searchParams.get("month") ?? now.getUTCMonth() + 1);
    if (!Number.isInteger(year) || year < 1000 || year > 9999) {
      return { error: json(400, { detail: "year must be a 4-digit number" }) };
    }
    if (!Number.isInteger(month) || month < 1 || month > 12) {
      return { error: json(400, { detail: "month must be between 1 and 12" }) };
    }
    const ym = `${year}-${String(month).padStart(2, "0")}`;
    return {
      key: `data/summaries/${ym}_oscar_monthly.json`,
      notFound: `Summary for ${ym} not found. Generate it first using POST /api/oscars/monthly/generate`,
    };
  }

  const match = /^\/api\/([a-z0-9-]+(?:\/[a-z0-9-]+)*)$/.exec(path);
  if (!match) {
    return { error: json(404, { detail: "Not Found" }) };
  }
  return { key: `api/${match[1]}.json`, notFound: "Not Found" };
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const url = new URL(request.url);

    if (request.method !== "GET" && request.method !== "HEAD") {
      return json(405, { detail: "This site is read-only" }, { allow: "GET, HEAD" });
    }

    const route = resolve(url);
    if ("error" in route) return route.error;

    const object = await env.DATA.get(route.key, { onlyIf: request.headers });
    if (object === null) {
      return json(404, { detail: route.notFound });
    }

    const headers = new Headers({
      "content-type": JSON_TYPE,
      "cache-control": CACHE_CONTROL,
      etag: object.httpEtag,
      "last-modified": object.uploaded.toUTCString(),
    });

    // No body means the browser's cached copy is still current.
    if (!("body" in object)) {
      return new Response(null, { status: 304, headers });
    }
    return new Response(request.method === "HEAD" ? null : object.body, { headers });
  },
} satisfies ExportedHandler<Env>;
