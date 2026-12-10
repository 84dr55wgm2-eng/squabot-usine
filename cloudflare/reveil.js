// Réveil Squabot (Cloudflare Worker, gratuit) : toutes les 15 min, vérifie que le « cœur » de l'usine tourne sur GitHub
// et le relance s'il s'est arrêté. Les horaires de GitHub peuvent sauter des heures ; ceux de Cloudflare sont fiables.
import { PAGE, ICONE } from "./page.js";   // 05/12 : suivi iPhone (page web, état chiffré lu dans le téléphone)
async function codeOk(code, env) {      // code de l'appli vérifié par son empreinte SHA-256, comparaison à temps constant
  const emp = Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(String(code || "").trim().toUpperCase()))))
    .map(b => b.toString(16).padStart(2, "0")).join("");
  const att = String(env.APP_CODE_SHA || "");
  let diff = emp.length ^ att.length;
  for (let i = 0; i < Math.min(emp.length, att.length); i++) diff |= emp.charCodeAt(i) ^ att.charCodeAt(i);
  return !!att && !diff;
}
async function signer(texte, env) {      // signature du « state » TikTok (contre un retour forgé)
  const k = await crypto.subtle.importKey("raw", new TextEncoder().encode("tiktok:" + env.APP_CODE_SHA + env.REVEIL_TOKEN), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return Array.from(new Uint8Array(await crypto.subtle.sign("HMAC", k, new TextEncoder().encode(texte)))).slice(0, 16).map(b => b.toString(16).padStart(2, "0")).join("");
}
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
    // 05/12 : aperçu vidéo de l'appli (branche etat publique), servi avec le bon type et les plages (Safari les exige)
    const av = url.pathname.match(/^\/v\/([a-z0-9-]{5,100})\.mp4$/);
    if (req.method === "GET" && av) {
      const h = {}; if (req.headers.get("Range")) h.Range = req.headers.get("Range");
      const r = await fetch("https://raw.githubusercontent.com/84dr55wgm2-eng/squabot-usine/etat/v/" + av[1] + ".mp4", { headers: h });
      if (!r.ok) return new Response("Aperçu pas encore prêt", { status: 404, headers: sur });
      const o = { ...sur, "Content-Type": "video/mp4", "Accept-Ranges": "bytes", "Cache-Control": "max-age=600" };
      for (const k of ["Content-Length", "Content-Range"]) if (r.headers.get(k)) o[k] = r.headers.get(k);
      return new Response(r.body, { status: r.status, headers: o });
    }
    // TikTok (API officielle) : la page demande un lien d'accord signé, TikTok revient ici, on lance le branchement.
    if (url.pathname === "/tiktok/lien" && req.method === "POST") {
      let d; try { d = await req.json(); } catch { return new Response("JSON invalide", { status: 400 }); }
      if (!(await codeOk(d.code, env))) return new Response("Code refusé", { status: 401 });
      if (!env.TIKTOK_CLIENT_KEY) return new Response("Clés TikTok pas encore ajoutées", { status: 503 });
      if (!/^[a-z0-9-]{2,40}$/.test(String(d.compte || ""))) return new Response("Compte invalide", { status: 400 });
      const ts = String(Math.floor(Date.now() / 1000)), etat = `${d.compte}.${ts}.${await signer(d.compte + "." + ts, env)}`;
      const q = new URLSearchParams({ client_key: env.TIKTOK_CLIENT_KEY, scope: "user.info.basic,video.upload", response_type: "code",
                                      redirect_uri: url.origin + "/tiktok/retour", state: etat });
      return Response.json({ url: "https://www.tiktok.com/v2/auth/authorize/?" + q });
    }
    if (url.pathname === "/tiktok/retour" && req.method === "GET") {
      const html = (titre, texte) => new Response(`<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>Squabot</title><body style="background:#07070c;color:#f4f4f7;font:17px -apple-system,system-ui;padding:40px 20px;text-align:center"><h1>${titre}</h1><p>${texte}</p><p><a href="/" style="color:#ff375f">Retour à Squabot</a></p>`, { headers: { ...sur, "Content-Type": "text/html; charset=utf-8" } });
      const [compte, ts, sig] = String(url.searchParams.get("state") || "").split(".");
      const code = url.searchParams.get("code");
      if (!code) return html("Branchement annulé", "TikTok n'a pas donné son accord.");
      if (!compte || !ts || sig !== await signer(compte + "." + ts, env) || Date.now() / 1000 - Number(ts) > 900)
        return html("Lien expiré", "Recommence depuis Squabot → Chaînes → Brancher TikTok.");
      const h = { "Authorization": "Bearer " + env.REVEIL_TOKEN, "Accept": "application/vnd.github+json",
                  "User-Agent": "squabot-reveil", "X-GitHub-Api-Version": "2022-11-28" };
      const r = await fetch(DEPOT + "brancher-tiktok.yml/dispatches", { method: "POST", headers: h,
        body: JSON.stringify({ ref: "main", inputs: { compte, code: code.slice(0, 500) } }) });
      return r.ok ? html("TikTok branché ✓", "Le compte sera relié dans une minute. Les vidéos arriveront en brouillon dans ta boîte de réception TikTok.")
                  : html("Erreur", "GitHub : " + r.status + ". Réessaie dans quelques minutes.");
    }
    // 10/12 (créateur : « voir ce que fait GitHub en direct » + boutons avec confirmation) : état des travaux en cours et relance.
    const hg = { "Authorization": "Bearer " + env.REVEIL_TOKEN, "Accept": "application/vnd.github+json", "User-Agent": "squabot-reveil", "X-GitHub-Api-Version": "2022-11-28" };
    const BASE = "https://api.github.com/repos/84dr55wgm2-eng/squabot-usine/actions/";
    if ((url.pathname === "/direct" || url.pathname === "/lancer") && req.method === "POST") {
      let d; try { d = await req.json(); } catch { return new Response("JSON invalide", { status: 400 }); }
      if (!(await codeOk(d.code, env))) return new Response("Code refusé", { status: 401 });
      if (url.pathname === "/lancer") {
        const ATELIERS = { redacteur: "redacteur.yml", fabriquer: "fabriquer.yml", publier: "publier.yml", coeur: "coeur.yml" };
        if (!ATELIERS[d.atelier]) return new Response("Atelier inconnu", { status: 400 });
        const r = await fetch(DEPOT + ATELIERS[d.atelier] + "/dispatches", { method: "POST", headers: hg, body: JSON.stringify({ ref: "main" }) });
        return new Response(r.ok ? "OK" : "GitHub : " + r.status, { status: r.ok ? 200 : 502 });
      }
      const en_cours = [];
      for (const st of ["in_progress", "queued"]) {
        const r = await (await fetch(BASE + "runs?status=" + st + "&per_page=12", { headers: hg })).json();
        for (const w of (r.workflow_runs || [])) en_cours.push({ id: w.id, nom: w.name, statut: st, debut: w.run_started_at || w.created_at, etape: "" });
      }
      await Promise.all(en_cours.filter(x => x.statut === "in_progress").slice(0, 8).map(async x => {
        try { const j = await (await fetch(BASE + "runs/" + x.id + "/jobs", { headers: hg })).json();
          const c = (((j.jobs || [])[0] || {}).steps || []).find(t => t.status === "in_progress"); x.etape = c ? c.name : ""; } catch (e) {} }));
      const f = await (await fetch(BASE + "runs?status=completed&per_page=8", { headers: hg })).json();
      const finis = (f.workflow_runs || []).map(w => ({ nom: w.name, resultat: w.conclusion, fin: w.updated_at }));
      return new Response(JSON.stringify({ en_cours, finis }), { headers: { "Content-Type": "application/json", "Cache-Control": "no-store", ...sur } });
    }
    if (url.pathname !== "/decision" || req.method !== "POST") return new Response("Squabot réveil : OK");
    let d; try { d = await req.json(); } catch { return new Response("JSON invalide", { status: 400 }); }
    if (!(await codeOk(d.code, env))) return new Response("Code refusé", { status: 401 });
    if (!/^[a-z0-9-]{5,100}$/.test(String(d.id || "")) || !/^(valider|rejeter|aime|aime-pas|note-([1-9]|10))$/.test(String(d.action || "")))
      return new Response("Demande invalide", { status: 400 });
    const h = { "Authorization": "Bearer " + env.REVEIL_TOKEN, "Accept": "application/vnd.github+json",
                "User-Agent": "squabot-reveil", "X-GitHub-Api-Version": "2022-11-28" };
    // 05/12 : GitHub répond parfois 502/503 quelques minutes → 4 essais espacés avant de dire « erreur » au créateur
    let r;
    for (let i = 0; i < 4; i++) {
      r = await fetch(DEPOT + "decision.yml/dispatches", { method: "POST", headers: h,
        body: JSON.stringify({ ref: "main", inputs: { id: d.id, action: d.action, avis: String(d.avis || "").slice(0, 500) } }) });
      if (r.ok || r.status < 500) break;
      await new Promise(f => setTimeout(f, 2000 * (i + 1)));
    }
    return new Response(r.ok ? "OK" : "GitHub : " + r.status, { status: r.ok ? 200 : 502 });
  }
};
