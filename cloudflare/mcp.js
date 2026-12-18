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
  { name: "lire_fichier", description: "Lit un fichier texte de la branche main du dépôt Squabot (lecture seule).",
    inputSchema: { type: "object", properties: { chemin: { type: "string" } }, required: ["chemin"] } },
];
function egal(a, b) { a = String(a || ""); b = String(b || ""); let d = a.length ^ b.length;
  for (let i = 0; i < Math.min(a.length, b.length); i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i); return !d && b.length >= 32; }
async function gh(env, chemin, init = {}) {
  const r = await fetch("https://api.github.com/repos/" + DEPOT + chemin, { ...init, headers: { "Authorization": "Bearer " + String(env.MCP_GITHUB_TOKEN || "").trim(),
    "Accept": "application/vnd.github+json", "User-Agent": "squabot-mcp", "X-GitHub-Api-Version": "2022-11-28", ...(init.headers || {}) } });
  const t = await r.text(); if (!r.ok) throw new Error("GitHub " + r.status); return JSON.parse(t);
}
export async function appeler(nom, a, env) {
  if (nom === "lire_pr") {
    const pr = Number(a.pr); if (!PR_LECTURE.includes(pr)) throw new Error("PR non autorisée");
    const n = Math.min(Math.max(Number(a.nombre) || 10, 1), 30);
    const q = a.depuis ? "&since=" + encodeURIComponent(a.depuis) : "";
    // dernière page : on lit le total puis les n derniers
    const liste = await gh(env, `/issues/${pr}/comments?per_page=100${q}`);
    let tout = liste, page = 2; while (liste.length === 100 && page < 30) { const s = await gh(env, `/issues/${pr}/comments?per_page=100&page=${page}${q}`); tout = tout.concat(s); if (s.length < 100) break; page++; }
    return tout.slice(-n).map(c => `#${c.id} · ${c.created_at} · ${c.user && c.user.login}\n${c.body}`).join("\n\n---\n\n") || "(aucun commentaire)";
  }
  if (nom === "commenter") {
    const pr = Number(a.pr); if (!PR_ECRITURE.includes(pr)) throw new Error("PR non autorisée en écriture");
    const t = String(a.texte || ""); if (!t.startsWith(PREFIXE)) throw new Error("le texte doit commencer par « GEMINI | »");
    if (t.length > 20000) throw new Error("texte trop long");
    const c = await gh(env, `/issues/${pr}/comments`, { method: "POST", body: JSON.stringify({ body: t }), headers: { "Content-Type": "application/json" } });
    return "publié : " + c.html_url;
  }
  if (nom === "lire_fichier") {
    const ch = String(a.chemin || ""); if (!ch || ch.includes("..") || ch.startsWith("/")) throw new Error("chemin refusé");
    const f = await gh(env, "/contents/" + ch.split("/").map(encodeURIComponent).join("/") + "?ref=main");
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
    serverInfo: { name: "squabot-mcp", version: "1.0.0" }, instructions: "Outils Squabot pour Gemini : lire les PR 1, 2 et 4, répondre sur la PR 1 ou 4 avec « GEMINI | », lire un fichier de main." });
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
