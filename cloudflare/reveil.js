// Réveil Squabot (Cloudflare Worker, gratuit) : toutes les 15 min, vérifie que le « cœur » de l'usine tourne sur GitHub
// et le relance s'il s'est arrêté. Les horaires de GitHub peuvent sauter des heures ; ceux de Cloudflare sont fiables.
const DEPOT = "https://api.github.com/repos/84dr55wgm2-eng/squabot-usine/actions/workflows/";
export default {
  async scheduled(event, env, ctx) {
    const h = { "Authorization": "Bearer " + env.REVEIL_TOKEN, "Accept": "application/vnd.github+json",
                "User-Agent": "squabot-reveil", "X-GitHub-Api-Version": "2022-11-28" };
    const r = await (await fetch(DEPOT + "coeur.yml/runs?per_page=1", { headers: h })).json();
    const st = r.workflow_runs && r.workflow_runs[0] && r.workflow_runs[0].status;
    if (st !== "in_progress" && st !== "queued" && st !== "waiting") {
      await fetch(DEPOT + "coeur.yml/dispatches", { method: "POST", headers: h, body: JSON.stringify({ ref: "main" }) });
      await fetch(DEPOT + "publier.yml/dispatches", { method: "POST", headers: h, body: JSON.stringify({ ref: "main" }) });
    }
  },
  // Boutons de l'appli : POST /decision {code, id, action}. Le code de l'appli est vérifié par son empreinte SHA-256.
  async fetch(req, env) {
    const url = new URL(req.url);
    if (url.pathname !== "/decision" || req.method !== "POST") return new Response("Squabot réveil : OK");
    let d; try { d = await req.json(); } catch { return new Response("JSON invalide", { status: 400 }); }
    const emp = Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(String(d.code || "").trim().toUpperCase()))))
      .map(b => b.toString(16).padStart(2, "0")).join("");
    const att = String(env.APP_CODE_SHA || "");
    let diff = emp.length ^ att.length;
    for (let i = 0; i < Math.min(emp.length, att.length); i++) diff |= emp.charCodeAt(i) ^ att.charCodeAt(i);
    if (!att || diff) return new Response("Code refusé", { status: 401 });
    if (!/^[a-z0-9-]{5,100}$/.test(String(d.id || "")) || !/^(valider|rejeter|aime|aime-pas|note-([1-9]|10))$/.test(String(d.action || "")))
      return new Response("Demande invalide", { status: 400 });
    const h = { "Authorization": "Bearer " + env.REVEIL_TOKEN, "Accept": "application/vnd.github+json",
                "User-Agent": "squabot-reveil", "X-GitHub-Api-Version": "2022-11-28" };
    const r = await fetch(DEPOT + "decision.yml/dispatches", { method: "POST", headers: h,
      body: JSON.stringify({ ref: "main", inputs: { id: d.id, action: d.action, avis: String(d.avis || "").slice(0, 500) } }) });
    return new Response(r.ok ? "OK" : "GitHub : " + r.status, { status: r.ok ? 200 : 502 });
  }
};
