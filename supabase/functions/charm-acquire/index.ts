const issuer = "https://token.actions.githubusercontent.com";
const audience = "charm-sdwjpccwyyknzebvtsvp-companies-house";
const repo = "zrznd264fj-ops/property-intelligence";
const workflow = repo + "/.github/workflows/companies-house-acquisition.yml@refs/heads/main";
const decode = (value: string) => Uint8Array.from(
  atob(value.replaceAll("-", "+").replaceAll("_", "/")), (c) => c.charCodeAt(0));
const parse = (value: string) => JSON.parse(new TextDecoder().decode(decode(value)));

async function authorized(bearer: string) {
  if (!/^Bearer [\w.-]+$/.test(bearer) || bearer.length > 12000) return false;
  const parts = bearer.slice(7).split(".");
  if (parts.length !== 3) return false;
  const [head, payload, signature] = parts;
  const header = parse(head);
  const claims = parse(payload);
  const now = Date.now() / 1000;
  if (header.alg !== "RS256" || typeof header.kid !== "string" ||
      claims.iss !== issuer || claims.aud !== audience || claims.repository !== repo ||
      claims.repository_id !== "1472179298" || claims.workflow_ref !== workflow ||
      claims.ref !== "refs/heads/main" || !["workflow_dispatch", "schedule"].includes(claims.event_name) ||
      !Number.isFinite(claims.exp) || claims.exp < now || claims.exp > now + 900 ||
      !Number.isFinite(claims.nbf) || claims.nbf > now + 30) return false;
  const response = await fetch(issuer + "/.well-known/jwks", {signal: AbortSignal.timeout(5000)});
  if (!response.ok) return false;
  const jwk = (await response.json()).keys.find((key: JsonWebKey & {kid: string}) =>
    key.kid === header.kid && key.kty === "RSA" && key.use === "sig");
  if (!jwk) return false;
  const key = await crypto.subtle.importKey("jwk", jwk, {name:"RSASSA-PKCS1-v1_5", hash:"SHA-256"}, false, ["verify"]);
  return crypto.subtle.verify("RSASSA-PKCS1-v1_5", key, decode(signature), new TextEncoder().encode(head+"."+payload));
}

Deno.serve(async (request) => {
  const headers = {"Cache-Control":"no-store","Content-Type":"application/json"};
  const fail = (status: number) => new Response('{"error":"Acquisition request failed"}', {status,headers});
  if (request.method !== "POST") return fail(405);
  try {
    if (!await authorized(request.headers.get("Authorization") ?? "")) return fail(401);
  } catch {
    return fail(401);
  }
  let input;
  try {
    const body = await request.text();
    if (body.length > 800000) return fail(413);
    input = JSON.parse(body);
  } catch { return fail(400); }
  if (!["start","finish","fail"].includes(input?.action)) return fail(400);
  const service = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
  const project = Deno.env.get("SUPABASE_URL");
  if (!service || !project) return fail(503);
  try {
    const result = await fetch(project+"/rest/v1/rpc/charm_acquire",{
      method:"POST",headers:{apikey:service,Authorization:"Bearer "+service,"Content-Type":"application/json"},
      body:JSON.stringify(input),signal:AbortSignal.timeout(12000),
    });
    if (!result.ok) {
      const detail=await result.json().catch(()=>null);
      const code=typeof detail?.code==="string" && /^[0-9A-Z]{5}$/.test(detail.code) ? detail.code : "unknown";
      return new Response(JSON.stringify({error:"Acquisition database error",code}),{status:502,headers});
    }
    return new Response(result.body,{headers});
  } catch { return fail(502); }
});
