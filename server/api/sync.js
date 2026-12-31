// One endpoint for both reading and writing: the page sends what it changed plus
// the last revision it saw, and gets back everything newer than that.
//
// Env: SYNC_CODE_A, SYNC_CODE_B  the two people's invite codes
//      KV_REST_API_URL, KV_REST_API_TOKEN  set by the Upstash integration
import { createHash, timingSafeEqual } from "node:crypto";

const ORIGINS = ["https://botbean-pro.github.io"];
const KEY = "printprice";
const ID = /^(rates|name:[ab]|p:[A-Za-z0-9_-]{1,40})$/;
const MAX_BODY = 500_000, MAX_RECORD = 20_000, MAX_CHANGES = 500;

// Each hash field holds "<rev>|<json>". A write only lands if the writer had seen
// the current revision, so two people saving at once can't silently overwrite each
// other: the loser gets the winner's copy back, merges, and tries again.
const SCRIPT = `
local rev = tonumber(redis.call('HGET', KEYS[1], '_rev') or '0')
local start, ok = rev, {}
for i = 2, #ARGV, 3 do
  local cur = redis.call('HGET', KEYS[1], ARGV[i])
  local currev = cur and tonumber(string.match(cur, '^(%d+)|')) or 0
  if currev == tonumber(ARGV[i+1]) then
    rev = rev + 1
    redis.call('HSET', KEYS[1], ARGV[i], rev .. '|' .. ARGV[i+2])
    ok[#ok+1] = ARGV[i]
    ok[#ok+1] = tostring(rev)
  end
end
if rev ~= start then redis.call('HSET', KEYS[1], '_rev', tostring(rev)) end
local all = {}
if rev ~= tonumber(ARGV[1]) then all = redis.call('HGETALL', KEYS[1]) end
return { tostring(rev), ok, all }
`;

const sha = (s) => createHash("sha256").update(s).digest();
function whoIs(request) {
  const code = (request.headers.get("authorization") || "").replace(/^Bearer /, "");
  for (const who of ["a", "b"]) {
    const want = process.env["SYNC_CODE_" + who.toUpperCase()];
    if (want && timingSafeEqual(sha(want.trim()), sha(code))) return who;
  }
  return null;
}

function cors(request) {
  const allowed = [...ORIGINS, ...(process.env.EXTRA_ORIGIN ? [process.env.EXTRA_ORIGIN] : [])];
  const origin = request.headers.get("origin");
  return {
    "Access-Control-Allow-Origin": allowed.includes(origin) ? origin : ORIGINS[0],
    "Access-Control-Allow-Headers": "authorization, content-type",
    "Access-Control-Allow-Methods": "POST",
    "Access-Control-Max-Age": "7200",
    "Cache-Control": "no-store",
    Vary: "Origin",
  };
}

const isRev = (n) => Number.isSafeInteger(n) && n >= 0;

export function OPTIONS(request) {
  return new Response(null, { status: 204, headers: cors(request) });
}

export async function POST(request) {
  const reply = (status, body) => Response.json(body, { status, headers: cors(request) });

  const me = whoIs(request);
  if (!me) return reply(401, { error: "unknown code" });

  const text = await request.text();
  if (text.length > MAX_BODY) return reply(413, { error: "too big" });
  let since, changes;
  try { ({ since, changes } = JSON.parse(text)); } catch { return reply(400, { error: "bad json" }); }
  if (!isRev(since) || !Array.isArray(changes) || changes.length > MAX_CHANGES)
    return reply(400, { error: "bad request" });

  const args = [String(since)];
  for (const c of changes) {
    if (!c || typeof c.id !== "string" || !ID.test(c.id) || !isRev(c.base) || c.data === undefined)
      return reply(400, { error: "bad change" });
    if (c.id.startsWith("name:") && c.id !== "name:" + me) return reply(403, { error: "not your name" });
    const data = JSON.stringify(c.data);
    if (data.length > MAX_RECORD) return reply(413, { error: "record too big" });
    args.push(c.id, String(c.base), data);
  }

  const res = await fetch(process.env.KV_REST_API_URL, {
    method: "POST",
    headers: { Authorization: "Bearer " + process.env.KV_REST_API_TOKEN },
    body: JSON.stringify(["EVAL", SCRIPT, "1", KEY, ...args]),
  });
  const out = await res.json();
  if (!res.ok || out.error) {
    console.error("redis", res.status, out.error);
    return reply(502, { error: "storage unavailable" });
  }

  const [rev, okFlat, all] = out.result;
  const ok = [], records = [];
  for (let i = 0; i < okFlat.length; i += 2) ok.push({ id: okFlat[i], rev: Number(okFlat[i + 1]) });
  for (let i = 0; i < all.length; i += 2) {
    if (all[i] === "_rev") continue;
    const cut = all[i + 1].indexOf("|"), r = Number(all[i + 1].slice(0, cut));
    // a page that has seen more than we hold is out of step: send it everything
    if (r > since || since > Number(rev)) records.push({ id: all[i], rev: r, data: JSON.parse(all[i + 1].slice(cut + 1)) });
  }
  return reply(200, { me, rev: Number(rev), ok, records });
}
