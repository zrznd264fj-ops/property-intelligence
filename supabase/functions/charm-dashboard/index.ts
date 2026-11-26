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
    if (body.length > 61000) return fail(413);
    input = JSON.parse(body);
    if (input?.action !== 'crm_save' && body.length > 4096) return fail(413);
  } catch {
    return fail(400);
  }
  if (!["read", "save", "review", "rmc", "map", "companies", "crm", "crm_save", "overview"].includes(input?.action)) return fail(400);
  try {
    const rpc = (name: string, args: unknown) => fetch(project + "/rest/v1/rpc/" + name, {
      method: "POST",
      headers: {apikey: service, Authorization: "Bearer " + service, "Content-Type": "application/json"},
      body: JSON.stringify(args),
      signal: AbortSignal.timeout(12000),
    });
    if (input.action === "overview") {
      const result = await rpc("charm_crm_overview", {gateway, actor_id: actor});
      return result.ok ? new Response(result.body, {headers}) : fail(502);
    }
    if (["map","companies","crm","crm_save"].includes(input.action)) {
      const result = await rpc("charm_app_data", {
        gateway, actor_id: actor, action: input.action, entry: input.entry ?? null,
      });
      if (!result.ok) {
        const detail = await result.json().catch(()=>null);
        return fail(["23505","40001"].includes(detail?.code) ? 409 :
          [401,403,409,400].includes(result.status) ? result.status : 502);
      }
      return new Response(result.body, {headers});
    }
    if (input.action === "review" || input.action === "rmc") {
      const result = await rpc("charm_rmc_milestone", {
        gateway, actor_id: actor, action: input.action === "rmc" ? "read" : "review", entry: input.entry ?? null,
      });
      if (!result.ok) return fail([401,403,409,400].includes(result.status) ? result.status : 502);
      return new Response(result.body, {headers});
    }
    const result = await rpc("charm_dashboard", {gateway, actor_id: actor, action: input.action, entry: input.entry ?? null});
    if (!result.ok) return fail([401,403,409,400].includes(result.status) ? result.status : 502);
    if (input.action !== "read") return new Response(result.body, {headers});
    const leads = await rpc("charm_shortlist", {gateway});
    const data = await result.json();
    data.leads = leads.ok ? await leads.json() : null;
    return new Response(JSON.stringify(data), {headers});
  } catch {
    return fail(502);
  }
});
