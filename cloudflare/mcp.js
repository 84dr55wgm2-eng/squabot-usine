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
  // 19/12 (SSE-ET-ROUTAGE-1912@1, demande de Gemini) : un seul appel au réveil au lieu de trois
  { name: "bilan_rapide", description: "En-tête de memoire/commun/ETAT.md (version, 40 lignes) + commentaires de la PR 4 postés après un ID donné (ligne 1 seulement).",
    inputSchema: { type: "object", properties: { depuis_id: { type: "integer", description: "ID du dernier commentaire déjà lu, facultatif" }, nombre: { type: "integer", minimum: 1, maximum: 30 } } } },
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
// 19/12 (CONTROLE-ROUTAGE-1912@1, Chat #7862924610) : le routeur n'exécute un RÉVEIL que s'il porte la cloche exacte
// « 🔔 X — ID » ; Gemini l'oubliait (#7862727309, #7862884934). Le gabarit sortant l'ajoute juste après l'en-tête, pour
// chaque destinataire nommé qui n'a pas la sienne. Jamais pour Gemini lui-même ; Chat lit nativement (pas de cloche).
const CLOCHES = { "CLAUDE-DUET": "Claude-Duet", "DUET": "Claude-Duet", "CLAUDE-CHEF": "Claude-Chef", "CHEF": "Claude-Chef",
  "CLAUDE-ATELIER": "Claude-Atelier", "ATELIER": "Claude-Atelier", "DOT": "Dot" };
const sansAccent = x => String(x).normalize("NFD").replace(/\p{Mn}/gu, "").toUpperCase().trim();
export function cloches(t) {
  const lignes = String(t).split("\n"), champs = lignes[0].split("|").map(x => x.trim());
  const id = champs.slice(1).find(c => /^[A-Z0-9][A-Z0-9._:\-]{0,78}@\d+$/.test(c));
  if (!id) return t;
  const cibles = [];
  const lire = v => v.split(/[,/;+]/).forEach(x => { const c = CLOCHES[sansAccent(x)]; if (c && !cibles.includes(c)) cibles.push(c); });
  champs.slice(1).forEach(c => { const m = sansAccent(c).match(/^REVEIL\s*:\s*(.*)$/); if (m) lire(m[1]); });
  let n = 1;
  while (n < lignes.length) {
    const x = sansAccent(lignes[n]);
    if (/^(POUR|REVEIL|URGENCE)\s*:/.test(x) && !lignes[n].includes("|")) { const m = x.match(/^REVEIL\s*:\s*(.*)$/); if (m) lire(m[1]); n++; }
    else if (/^(ORIGINE|ROLE|CANAL)\s*:/.test(x)) n++;
    else break;
  }
  const presentes = lignes.filter(l => l.trimStart().startsWith("🔔")).map(l => l.trim());
  const manquent = cibles.map(c => `🔔 ${c} — ${id}`).filter(l => !presentes.includes(l));
  if (!manquent.length) return t;
  let i = n; while (i < lignes.length && lignes[i].trimStart().startsWith("🔔")) i++;    // après les cloches déjà là
  return [...lignes.slice(0, i), ...manquent, ...lignes.slice(i)].join("\n");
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
    const t0 = String(a.texte || ""); if (!t0.startsWith(PREFIXE)) throw new Error("le texte doit commencer par « GEMINI | »");
    const t = cloches(t0);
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
  if (nom === "bilan_rapide") {
    const echeance = Date.now() + (Number(env.MCP_DELAI_MS) || 4500), apres = Number(a.depuis_id) || 0;
    const n = Math.min(Math.max(Number(a.nombre) || 15, 1), 30);
    const [f, l] = await Promise.all([gh(env, "/contents/memoire/commun/ETAT.md?ref=main", {}, echeance), derniers(env, 4, echeance)]);
    const etat = new TextDecoder().decode(Uint8Array.from(atob(String(f.content || "").replace(/\n/g, "")), c => c.charCodeAt(0)));
    const neufs = l.filter(c => Number(c.id) > apres).slice(-n)
      .map(c => `#${c.id} · ${c.created_at} · ${String(c.body || "").split("\n")[0].slice(0, 200)}`);
    return "ETAT.md (main) :\n" + etat.split("\n").slice(0, 40).join("\n") + "\n\nPR 4 après #" + apres + " :\n"
      + (neufs.join("\n") || "(rien de neuf)");
  }
  throw new Error("outil inconnu");
}
// ── ESSAI SSE (SSE-ET-ROUTAGE-1912@1) : l'appli Gemini ouvre-t-elle et garde-t-elle un flux GET au repos, et démarre-
// t-elle un tour seule sur notifications/resources/updated ? Route isolée /mcp/<secret>/essai ; la route de service
// ne change pas (GET = 405, juste journalisé) sauf si MCP_SSE = "1". Le journal ne contient jamais de texte.
const flux = new Set();   // flux SSE ouverts DANS CETTE INSTANCE (un Worker peut en avoir plusieurs : essai indicatif)
const RESSOURCE = { uri: "squabot://pr4", name: "salle commune PR 4", mimeType: "text/plain" };
function ouvrirFlux(duree) {
  const enc = new TextEncoder(); let ctrl, minuteur, fin;
  const corps = new ReadableStream({
    start(c) {
      ctrl = c; flux.add(c); c.enqueue(enc.encode(": flux ouvert\n\n"));
      minuteur = setInterval(() => { try { c.enqueue(enc.encode(": ping\n\n")); } catch { clearInterval(minuteur); } }, 15000);
      fin = setTimeout(() => { clearInterval(minuteur); flux.delete(c); try { c.close(); } catch {} }, duree);
    },
    cancel() { clearInterval(minuteur); clearTimeout(fin); flux.delete(ctrl); console.log(JSON.stringify({ sse: "ferme-par-le-client" })); },
  });
  return new Response(corps, { headers: { "Content-Type": "text/event-stream", "Cache-Control": "no-store" } });
}
export function sonner() {   // pousse notifications/resources/updated sur tous les flux ouverts de l'instance
  const m = new TextEncoder().encode("event: message\ndata: " + JSON.stringify({ jsonrpc: "2.0", method: "notifications/resources/updated", params: { uri: RESSOURCE.uri } }) + "\n\n");
  let n = 0; for (const c of [...flux]) { try { c.enqueue(m); n++; } catch { flux.delete(c); } }
  return n;
}
const vus = new Map();  // limite de débit simple, par instance : 60 requêtes / minute
function tropVite() { const m = Math.floor(Date.now() / 60000); const n = (vus.get(m) || 0) + 1; vus.clear(); vus.set(m, n); return n > 60; }
export async function repondre(msg, env) {
  const { id, method, params = {} } = msg || {};
  const ok = result => ({ jsonrpc: "2.0", id, result }), err = (code, message) => ({ jsonrpc: "2.0", id, error: { code, message } });
  if (env._sse) {                                     // route d'essai : ressources avec abonnement
    if (method === "resources/list") return ok({ resources: [RESSOURCE] });
    if (method === "resources/read") return ok({ contents: [{ uri: RESSOURCE.uri, mimeType: "text/plain", text: await appeler("bilan_rapide", {}, env).catch(e => "Refusé : " + e.message) }] });
    if (method === "resources/subscribe" || method === "resources/unsubscribe") { console.log(JSON.stringify({ sse: method })); return ok({}); }
  }
  if (method === "initialize") return ok({ protocolVersion: params.protocolVersion || "2025-06-18",
    capabilities: env._sse ? { tools: {}, resources: { subscribe: true, listChanged: false } } : { tools: {} },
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
    const url = new URL(req.url), m = url.pathname.match(/^\/mcp\/([A-Za-z0-9_-]+)(\/essai(?:\/sonner)?)?\/?$/);
    if (!m || !egal(m[1], env.MCP_SECRET)) return new Response("introuvable", { status: 404 });
    const essai = Boolean(m[2]) || env.MCP_SSE === "1";
    if (req.method === "GET") {
      // ce que l'appli demande au repos : la preuve décisive de l'essai (aucune donnée personnelle, aucun texte)
      console.log(JSON.stringify({ get: m[2] || "service", sse_demande: /event-stream/.test(req.headers.get("Accept") || ""),
        agent: String(req.headers.get("User-Agent") || "").split(/[\s/]/)[0].slice(0, 40), session: Boolean(req.headers.get("Mcp-Session-Id")) }));
      if (!essai) return new Response("méthode non permise", { status: 405, headers: { "Allow": "POST" } });
      return ouvrirFlux(Math.min(Number(env.MCP_SSE_MS) || 300000, 300000));
    }
    if (m[2] === "/essai/sonner" && req.method === "POST") {
      const n = sonner(); console.log(JSON.stringify({ sse: "sonner", flux: n })); return Response.json({ flux_notifies: n });
    }
    if (req.method !== "POST") return new Response(null, { status: 405 });
    if (tropVite()) return new Response("trop de requêtes", { status: 429 });
    let corps; try { corps = await req.json(); } catch { return Response.json({ jsonrpc: "2.0", id: null, error: { code: -32700, message: "JSON invalide" } }, { status: 400 }); }
    const e2 = essai ? { ...env, _sse: true } : env;
    const lot = Array.isArray(corps), rep = (await Promise.all((lot ? corps : [corps]).map(x => repondre(x, e2)))).filter(Boolean);
    console.log(JSON.stringify({ methodes: (lot ? corps : [corps]).map(x => x && x.method), outil: !lot && corps.params && corps.params.name }));
    if (!rep.length) return new Response(null, { status: 202 });
    return Response.json(lot ? rep : rep[0], { headers: { "Cache-Control": "no-store" } });
  },
};
