// Réveil Squabot (Cloudflare Worker, gratuit) : toutes les 15 min, vérifie que le « cœur » de l'usine tourne sur GitHub
// et le relance s'il s'est arrêté. Les horaires de GitHub peuvent sauter des heures ; ceux de Cloudflare sont fiables.
import { PAGE, ICONE } from "./page.js";   // 05/12 : suivi iPhone (page web, état chiffré lu dans le téléphone)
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
    const sur = { "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer" };
    if (req.method === "GET" && (url.pathname === "/" || url.pathname === "/index.html"))
      return new Response(PAGE, { headers: { ...sur, "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-cache" } });
    if (req.method === "GET" && url.pathname === "/icone.png")
      return new Response(Uint8Array.from(atob(ICONE), c => c.charCodeAt(0)), { headers: { ...sur, "Content-Type": "image/png", "Cache-Control": "max-age=86400" } });
    if (req.method === "GET" && url.pathname === "/manifest.json")
      return Response.json({ name: "Squabot", short_name: "Squabot", start_url: "/", display: "standalone", background_color: "#07070c",
        theme_color: "#07070c", icons: [{ src: "/icone.png", sizes: "180x180", type: "image/png" }] }, { headers: sur });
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
