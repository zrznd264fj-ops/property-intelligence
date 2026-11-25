Deno.serve(async (request) => {
  const headers = {"Cache-Control": "private, no-store", "Content-Type": "application/json"};
  const fail = (status: number) => new Response('{"error":"Dashboard request failed"}', {status, headers});
  if (request.method !== "POST") return fail(405);
  const gateway = request.headers.get("x-charm-gateway") ?? "";
  const actor = request.headers.get("x-charm-actor") ?? "";
  if (!/^[a-f0-9]{64}$/.test(gateway) || !actor || actor.length > 200) return fail(401);
  const service = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
  const project = Deno.env.get("SUPABASE_URL");
  if (!service || !project) return fail(503);
  let input;
  try {
    const body = await request.text();
    if (body.length > 4096) return fail(413);
    input = JSON.parse(body);
  } catch {
    return fail(400);
  }
  if (!["read", "save"].includes(input?.action)) return fail(400);
  try {
    const result = await fetch(project + "/rest/v1/rpc/charm_dashboard", {
      method: "POST",
      headers: {apikey: service, Authorization: "Bearer " + service, "Content-Type": "application/json"},
      body: JSON.stringify({gateway, actor_id: actor, action: input.action, entry: input.entry ?? null}),
      signal: AbortSignal.timeout(12000),
    });
    if (!result.ok) return fail([401,403,409,400].includes(result.status) ? result.status : 502);
    if (input.action !== "read") return new Response(result.body, {headers});
    const leads = await fetch(project + "/rest/v1/rpc/charm_shortlist", {
      method: "POST",
      headers: {apikey: service, Authorization: "Bearer " + service, "Content-Type": "application/json"},
      body: JSON.stringify({gateway}),
      signal: AbortSignal.timeout(12000),
    });
    const data = await result.json();
    data.leads = leads.ok ? await leads.json() : null;
    return new Response(JSON.stringify(data), {headers});
  } catch {
    return fail(502);
  }
});
