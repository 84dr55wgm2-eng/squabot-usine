// Serveur MCP distant pour Gemini (« + Custom ») — Cloudflare Worker, gratuit.
// Gemini y lit les PR 1, 2 et 4 du dépôt privé et répond sur la PR 1 ou 4, toujours avec le préfixe « GEMINI | ».
// Sécurité : l'adresse contient un secret (MCP_SECRET) ; le jeton GitHub (MCP_GITHUB_TOKEN) est dédié et limité.
// Rien d'autre : pas d'écriture de fichier, pas de fusion, aucun autre dépôt. Le journal ne contient jamais de texte.
const DEPOT = "84dr55wgm2-eng/squabot";
const PR_LECTURE = [1, 2, 4], PR_ECRITURE = [1, 4];
const PREFIXE = "GEMINI | ";
const OUTILS = [
  { name: "lire_pr", description: "Lit les derniers commentaires d'une PR de coordination Squabot (1 = reçus, 2 = Dot, 4 = résultats pour Chat).",
    inputSchema: { type: "object", properties: { pr: { type: "integer", enum: PR_LECTURE }, depuis: { type: "string", description: "date ISO, facultatif" }, nombre: { type: "integer", minimum: 1, maximum: 30 } }, required: ["pr"] } },
  { name: "commenter", description: "Publie un commentaire sur la PR 1 ou 4. Le texte doit commencer par « GEMINI | ».",
    inputSchema: { type: "object", properties: { pr: { type: "integer", enum: PR_ECRITURE }, texte: { type: "string", maxLength: 20000 } }, required: ["pr", "texte"] } },
  { name: "lire_fichier", description: "Lit un fichier texte du dépôt Squabot (lecture seule) ; ref = branche ou commit, main par défaut.",
    inputSchema: { type: "object", properties: { chemin: { type: "string" }, ref: { type: "string" } }, required: ["chemin"] } },
];
function egal(a, b) { a = String(a || ""); b = String(b || ""); let d = a.length ^ b.length;
  for (let i = 0; i < Math.min(a.length, b.length); i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i); return !d && b.length >= 32; }
// 19/12 (GEMINI-MCP-FIABLE-1912@1) : chaque appel GitHub a une échéance ; la réponse part toujours sous 5 s
async function gh(env, chemin, init = {}, echeance = Date.now() + (Number(env.MCP_DELAI_MS) || 4500)) {
  const reste = Math.max(300, echeance - Date.now());
  const r = await fetch("https://api.github.com/repos/" + DEPOT + chemin, { ...init, signal: AbortSignal.timeout(reste), headers: { "Authorization": "Bearer " + String(env.MCP_GITHUB_TOKEN || "").trim(),
    "Accept": "application/vnd.github+json", "User-Agent": "squabot-mcp", "X-GitHub-Api-Version": "2022-11-28", ...(init.headers || {}) } });
  const t = await r.text(); if (!r.ok) throw new Error("GitHub " + r.status); return JSON.parse(t);
}
// MEMOIRE-UNIQUE-1912@1 (proposition de Gemini, validée par Chef) : clé d'idempotence = ID de mission + empreinte du texte
async function cleIdem(t) {
  const id = (t.match(/[A-Z][A-Z0-9-]*-\d{4}@\d+/) || ["SANS-ID"])[0];
  const h = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(t)));
  return id + ":" + Array.from(h.slice(0, 8), b => b.toString(16).padStart(2, "0")).join("");
}
async function derniers(env, pr, echeance) {   // les ~100 derniers commentaires (dernière page, et l'avant-dernière si courte)
  const n = Number((await gh(env, `/issues/${pr}`, {}, echeance)).comments) || 0, page = Math.max(1, Math.ceil(n / 100));
  let l = await gh(env, `/issues/${pr}/comments?per_page=100&page=${page}`, {}, echeance);
  if (page > 1 && l.length < 30) l = (await gh(env, `/issues/${pr}/comments?per_page=100&page=${page - 1}`, {}, echeance)).concat(l);
  return Array.isArray(l) ? l : [];
}
export async function appeler(nom, a, env) {
  if (nom === "lire_pr") {
    const pr = Number(a.pr); if (!PR_LECTURE.includes(pr)) throw new Error("PR non autorisée");
    const n = Math.min(Math.max(Number(a.nombre) || 10, 1), 30);
    const q = a.depuis ? "&since=" + encodeURIComponent(a.depuis) : "";
    // 19/12 (GEMINI-MCP-FIABLE-1912@1) : la dernière page directement (total lu sur l'issue), sous une seule échéance
    const echeance = Date.now() + (Number(env.MCP_DELAI_MS) || 4500);
    let tout;
    if (q) { tout = await gh(env, `/issues/${pr}/comments?per_page=100${q}`, {}, echeance); }
    else tout = await derniers(env, pr, echeance);
    return tout.slice(-n).map(c => `#${c.id} · ${c.created_at} · ${c.user && c.user.login}\n${c.body}`).join("\n\n---\n\n") || "(aucun commentaire)";
  }
  if (nom === "commenter") {
    const pr = Number(a.pr); if (!PR_ECRITURE.includes(pr)) throw new Error("PR non autorisée en écriture");
    const t = String(a.texte || ""); if (!t.startsWith(PREFIXE)) throw new Error("le texte doit commencer par « GEMINI | »");
    if (t.length > 20000) throw new Error("texte trop long");
    const echeance = Date.now() + (Number(env.MCP_DELAI_MS) || 4500), cle = await cleIdem(t), marque = `<!-- idem:${cle} -->`;
    const deja = l => l.find(c => String(c.body || "").includes(marque));
    // relire avant d'écrire : un rappel de Gemini après un délai ne crée jamais de doublon
    const avant = deja(await derniers(env, pr, echeance));
    if (avant) return `déjà publié (aucun doublon, clé ${cle}) : ${avant.html_url}`;
    try {
      const c = await gh(env, `/issues/${pr}/comments`, { method: "POST", body: JSON.stringify({ body: t + "\n\n" + marque }),
        headers: { "Content-Type": "application/json" } }, echeance);
      return `publié (clé ${cle}) : ${c.html_url}`;
    } catch (e) {
      if (!/délai|abort|timeout/i.test(String(e && (e.name + " " + e.message)))) throw e;
      return `GitHub lent : écriture non confirmée sous 5 s (clé ${cle}). Rappelle « commenter » avec le MÊME texte : `
        + "s'il a été publié, tu recevras son lien, sans doublon.";
    }
  }
  if (nom === "lire_fichier") {
    const ch = String(a.chemin || ""); if (!ch || ch.includes("..") || ch.startsWith("/")) throw new Error("chemin refusé");
    // 19/12 (Chef) : ref = branche ou commit du même dépôt (lecture seule) ; caractères d'un nom de branche git, sans « .. »
    const ref = a.ref === undefined || a.ref === "" ? "main" : String(a.ref);
    if (ref.length > 200 || !/^[A-Za-z0-9._\/-]+$/.test(ref) || ref.includes("..") || ref.startsWith("-") || ref.startsWith("/")) throw new Error("ref refusée");
    const f = await gh(env, "/contents/" + ch.split("/").map(encodeURIComponent).join("/") + "?ref=" + encodeURIComponent(ref));
    if (Array.isArray(f) || f.type !== "file") throw new Error("pas un fichier");
    const txt = new TextDecoder().decode(Uint8Array.from(atob(f.content.replace(/\n/g, "")), c => c.charCodeAt(0)));
    return txt.length > 60000 ? txt.slice(0, 60000) + "\n…(tronqué à 60 000 caractères)" : txt;
  }
  throw new Error("outil inconnu");
}
const vus = new Map();  // limite de débit simple, par instance : 60 requêtes / minute
function tropVite() { const m = Math.floor(Date.now() / 60000); const n = (vus.get(m) || 0) + 1; vus.clear(); vus.set(m, n); return n > 60; }
export async function repondre(msg, env) {
  const { id, method, params = {} } = msg || {};
  const ok = result => ({ jsonrpc: "2.0", id, result }), err = (code, message) => ({ jsonrpc: "2.0", id, error: { code, message } });
  if (method === "initialize") return ok({ protocolVersion: params.protocolVersion || "2025-06-18", capabilities: { tools: {} },
    serverInfo: { name: "squabot-mcp", version: "1.0.0" }, instructions: "Outils Squabot pour Gemini : lire les PR 1, 2 et 4, répondre sur la PR 1 ou 4 avec « GEMINI | », lire un fichier (main ou ref)." });
  if (method === "tools/list") return ok({ tools: OUTILS });
  if (method === "tools/call") {
    try { return ok({ content: [{ type: "text", text: await appeler(params.name, params.arguments || {}, env) }] }); }
    catch (e) { return ok({ content: [{ type: "text", text: "Refusé : " + e.message }], isError: true }); }
  }
  if (method === "ping") return ok({});
  if (id === undefined) return null;            // notification (ex. notifications/initialized) : pas de réponse
  return err(-32601, "méthode inconnue");
}
export default {
  async fetch(req, env) {
    const url = new URL(req.url), m = url.pathname.match(/^\/mcp\/([A-Za-z0-9_-]+)\/?$/);
    if (!m || !egal(m[1], env.MCP_SECRET)) return new Response("introuvable", { status: 404 });
    if (req.method === "GET") return new Response("méthode non permise", { status: 405, headers: { "Allow": "POST" } });
    if (req.method !== "POST") return new Response(null, { status: 405 });
    if (tropVite()) return new Response("trop de requêtes", { status: 429 });
    let corps; try { corps = await req.json(); } catch { return Response.json({ jsonrpc: "2.0", id: null, error: { code: -32700, message: "JSON invalide" } }, { status: 400 }); }
    const lot = Array.isArray(corps), rep = (await Promise.all((lot ? corps : [corps]).map(x => repondre(x, env)))).filter(Boolean);
    console.log(JSON.stringify({ methodes: (lot ? corps : [corps]).map(x => x && x.method), outil: !lot && corps.params && corps.params.name }));
    if (!rep.length) return new Response(null, { status: 202 });
    return Response.json(lot ? rep : rep[0], { headers: { "Cache-Control": "no-store" } });
  },
};
