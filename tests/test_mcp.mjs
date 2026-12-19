// node tests/test_mcp.mjs — serveur MCP Gemini sur une GitHub simulée
import w, { repondre } from "../cloudflare/mcp.js";
import assert from "node:assert";
const S = "s".repeat(40), env = { MCP_SECRET: S, MCP_GITHUB_TOKEN: "x" };
const postes = [];
globalThis.fetch = async (u, i = {}) => {
  if (i.method === "POST") { postes.push(JSON.parse(i.body)); return new Response(JSON.stringify({ html_url: "https://exemple/1" })); }
  if (u.includes("/contents/")) return new Response(JSON.stringify({ type: "file", content: btoa("bonjour") }));
  return new Response(JSON.stringify([{ id: 1, created_at: "t", user: { login: "a" }, body: "salut" }]));
};
const req = (chemin, corps) => new Request("https://x" + chemin, { method: "POST", body: JSON.stringify(corps) });
assert.equal((await w.fetch(req("/mcp/faux", { method: "ping", id: 1 }), env)).status, 404);           // sans secret : refus
assert.equal((await w.fetch(req("/mcp/" + S, { method: "ping", id: 1 }), { ...env, MCP_SECRET: "" })).status, 404); // secret non configuré : refus
const init = await (await w.fetch(req("/mcp/" + S, { jsonrpc: "2.0", id: 1, method: "initialize", params: { protocolVersion: "2025-03-26" } }), env)).json();
assert.equal(init.result.protocolVersion, "2025-03-26");
assert.equal((await w.fetch(req("/mcp/" + S, { jsonrpc: "2.0", method: "notifications/initialized" }), env)).status, 202);
const outils = (await repondre({ id: 2, method: "tools/list" }, env)).result.tools.map(t => t.name);
assert.deepEqual(outils, ["lire_pr", "commenter", "lire_fichier", "bilan_rapide", "reprendre", "accuser"]);
const appel = (name, a) => repondre({ id: 3, method: "tools/call", params: { name, arguments: a } }, env);
assert.ok((await appel("lire_pr", { pr: 3 })).result.isError);                                           // PR hors liste
assert.ok((await appel("commenter", { pr: 2, texte: "GEMINI | x" })).result.isError);                    // PR 2 interdite en écriture
assert.ok((await appel("commenter", { pr: 4, texte: "salut" })).result.isError);                          // sans préfixe
assert.equal(postes.length, 0);
assert.ok(!(await appel("commenter", { pr: 4, texte: "GEMINI | ok" })).result.isError); assert.equal(postes.length, 1);
assert.ok((await appel("lire_fichier", { chemin: "../x" })).result.isError);                              // chemin refusé
assert.equal((await appel("lire_fichier", { chemin: "a.md" })).result.content[0].text, "bonjour");
assert.match((await appel("lire_pr", { pr: 1 })).result.content[0].text, /salut/);

// 19/12 (GEMINI-MCP-FIABLE-1912@1, MEMOIRE-UNIQUE-1912@1) : idempotence et réponse sous 5 s
{
  const publies = []; let lent = false;
  globalThis.fetch = async (u, i = {}) => {
    if (i.method === "POST") {
      const b = JSON.parse(i.body).body; publies.push(b);
      if (lent) await new Promise((ok, ko) => { const t = setTimeout(ok, 8000); i.signal && i.signal.addEventListener("abort", () => { clearTimeout(t); ko(new Error("délai")); }); });
      return new Response(JSON.stringify({ id: publies.length, html_url: "https://exemple/" + publies.length }));
    }
    if (/\/issues\/\d+$/.test(u)) return new Response(JSON.stringify({ comments: publies.length }));
    return new Response(JSON.stringify(publies.map((b, k) => ({ id: k + 1, html_url: "https://exemple/" + (k + 1), body: b, created_at: "t", user: { login: "g" } }))));
  };
  const e2 = { ...env, MCP_DELAI_MS: "1500" };
  const ap = (a) => repondre({ id: 9, method: "tools/call", params: { name: "commenter", arguments: a } }, e2);
  const t = "GEMINI | JURY | TEST-MCP-1912@1 | essai";
  const r1 = await ap({ pr: 1, texte: t }), r2 = await ap({ pr: 1, texte: t });
  assert.equal(publies.length, 1, "même texte deux fois = un seul commentaire");
  assert.match(publies[0], /<!-- idem:TEST-MCP-1912@1:[0-9a-f]{16} -->/);
  assert.match(r2.result.content[0].text, /déjà publié/);
  lent = true; const d = Date.now();
  const r3 = await ap({ pr: 1, texte: "GEMINI | JURY | TEST-MCP-1912@1 | autre" });
  assert.ok(Date.now() - d < 5000, "réponse sous 5 s même si GitHub traîne");
  lent = false;
  const r4 = await ap({ pr: 1, texte: "GEMINI | JURY | TEST-MCP-1912@1 | autre" });
  assert.equal(publies.length, 2, "après un délai dépassé, le nouvel appel relit et ne republie pas");
  assert.match(r4.result.content[0].text, /déjà publié/);
}
console.log("MCP : tous les tests passent");

// 19/12 (Chef) : lire_fichier accepte « ref » (branche ou commit), lecture seule, dépôt squabot uniquement ; main par défaut
{
  const lus = [];
  globalThis.fetch = async (u, i = {}) => { lus.push(String(u)); return new Response(JSON.stringify({ type: "file", content: btoa("v") })); };
  assert.equal((await appel("lire_fichier", { chemin: "a.md", ref: "claude/project-thread-p1far5" })).result.content[0].text, "v");
  assert.ok(lus.at(-1).endsWith("/repos/84dr55wgm2-eng/squabot/contents/a.md?ref=claude%2Fproject-thread-p1far5"), lus.at(-1));
  await appel("lire_fichier", { chemin: "a.md", ref: "ee30b1955" }); assert.ok(lus.at(-1).endsWith("?ref=ee30b1955"));
  await appel("lire_fichier", { chemin: "a.md" }); assert.ok(lus.at(-1).endsWith("?ref=main"));
  const n = lus.length;
  for (const ref of ["../x", "a b", "-x", "a..b", "x?y=1", "a#b", "r".repeat(201)])
    assert.ok((await appel("lire_fichier", { chemin: "a.md", ref })).result.isError, ref);
  assert.equal(lus.length, n);                                                              // ref refusée : aucun appel
  const schema = (await repondre({ id: 9, method: "tools/list" }, env)).result.tools.find(t => t.name === "lire_fichier").inputSchema;
  assert.ok(schema.properties.ref);
}
console.log("ref ok");

// 19/12 (SSE-ET-ROUTAGE-1912@1) : bilan_rapide, route de service inchangée (GET = 405), route d'essai SSE isolée
{
  globalThis.fetch = async (u) => {
    if (u.includes("/contents/memoire/commun/ETAT.md")) return new Response(JSON.stringify({ type: "file", content: btoa("VERSION 7 · hash ab\nligne") }));
    if (/\/issues\/4$/.test(u)) return new Response(JSON.stringify({ comments: 3 }));
    return new Response(JSON.stringify([{ id: 10, created_at: "t1", body: "CHAT | A-1912@1 | GO\nsuite" },
                                        { id: 11, created_at: "t2", body: "GEMINI | B-1912@1 | INFO\nsuite secrète" }]));
  };
  const b = (await repondre({ id: 9, method: "tools/call", params: { name: "bilan_rapide", arguments: { depuis_id: 10 } } }, env)).result;
  assert.ok(!b.isError); assert.match(b.content[0].text, /VERSION 7/); assert.match(b.content[0].text, /#11 · t2 · GEMINI \| B-1912@1/);
  assert.ok(!/#10 ·/.test(b.content[0].text) && !/secrète/.test(b.content[0].text));          // après l'ID, ligne 1 seulement
  const get = chemin => w.fetch(new Request("https://x" + chemin, { headers: { Accept: "text/event-stream" } }), env);
  assert.equal((await get("/mcp/" + S)).status, 405);                                          // service : inchangé
  const ini2 = await (await w.fetch(req("/mcp/" + S, { jsonrpc: "2.0", id: 1, method: "initialize", params: {} }), env)).json();
  assert.equal(ini2.result.capabilities.resources, undefined);                                  // service : pas de ressources
  assert.equal((await get("/mcp/" + S + "/essai")).status, 404);                                // route d'essai retirée
  console.log("bilan_rapide et GET journalisé : ok");
}

// 19/12 (CONTROLE-ROUTAGE-1912@1) : la cloche exacte est ajoutée au gabarit sortant pour chaque RÉVEIL nommé
{
  const { cloches } = await import("../cloudflare/mcp.js");
  const t = "GEMINI | SSE-1912@1 | ACTION | POUR: CLAUDE-DUET,CHAT | k\nORIGINE: GEMINI-CHAT\nRÉVEIL: CLAUDE-DUET, DOT, GEMINI, CHAT\n\ntexte";
  const c = cloches(t).split("\n");
  assert.deepEqual(c.slice(0, 5), ["GEMINI | SSE-1912@1 | ACTION | POUR: CLAUDE-DUET,CHAT | k", "ORIGINE: GEMINI-CHAT",
    "RÉVEIL: CLAUDE-DUET, DOT, GEMINI, CHAT", "🔔 Claude-Duet — SSE-1912@1", "🔔 Dot — SSE-1912@1"]);
  assert.equal(cloches(cloches(t)), cloches(t));                                              // idempotent
  assert.equal(cloches("GEMINI | SSE-1912@1 | INFO | POUR: TOUS | k\ntexte"), "GEMINI | SSE-1912@1 | INFO | POUR: TOUS | k\ntexte");
  assert.equal(cloches("GEMINI | sans id | RÉVEIL: DOT\nx"), "GEMINI | sans id | RÉVEIL: DOT\nx");   // pas d'ID : rien
  const deja = "GEMINI | A-1912@1 | RÉVEIL: DUET | k\n🔔 Claude-Duet — A-1912@1\nx";
  assert.equal(cloches(deja), deja);
  console.log("cloches : gabarit sortant ok");
}

// 19/12 (REPRENDRE-V1-1912@1) : reprendre et accuser, identité technique par l'adresse, état partagé obligatoire
{
  const { Liaison } = await import("../cloudflare/liaison.js");
  const { magasin } = await import("./test_liaison.mjs");
  let file = Promise.resolve();
  const ctx = { storage: magasin(), blockConcurrencyWhile(f) { const r = file.then(f); file = r.catch(() => {}); return r; } };
  const LIAISON = { idFromName: n => n, get: () => ({ fetch: (u, i) => new Liaison(ctx).fetch(new Request(u, i)) }) };
  const C = "c".repeat(40), e3 = { ...env, LIAISON, MCP_SECRETS_ROLES: JSON.stringify({ CHAT: C, GEMINI: "g".repeat(40) }) };
  // 150 commentaires fictifs sur la PR 4 : 2 pages, certains pour Gemini, certains de Gemini
  const coms = Array.from({ length: 150 }, (_, k) => ({ id: 1000 + k, created_at: "t" + k,
    body: k % 10 === 0 ? `CHAT | M${k}-1912@1 | ACTION | POUR: GEMINI | k\nligne 2\nligne 3\nligne 4 cachée`
        : k % 10 === 1 ? `GEMINI | M${k}-1912@1 | INFO | POUR: CHAT | k` : `DOT | M${k}-1912@1 | INFO | POUR: CHAT | k\nRÉVEIL: TOUS` }));
  let total = 150;
  globalThis.fetch = async (u) => {
    if (/\/issues\/4$/.test(u)) return new Response(JSON.stringify({ comments: total }));
    const m = u.match(/\/issues\/4\/comments\?per_page=100&page=(\d+)/);
    if (m) { const p = Number(m[1]); return new Response(JSON.stringify(coms.slice((p - 1) * 100, p * 100))); }
    if (u.includes("/contents/memoire/commun/ERREURS.md")) return new Response("{}", { status: 404 });
    if (u.includes("/contents/")) return new Response(JSON.stringify({ type: "file", content: btoa("VERSION 9\nétat fictif") }));
    return new Response("[]");
  };
  const post = (sec, corps) => w.fetch(req("/mcp/" + sec, corps), e3).then(r => r.status === 404 ? 404 : r.json());
  const outil = (sec, name, a) => post(sec, { jsonrpc: "2.0", id: 7, method: "tools/call", params: { name, arguments: a } }).then(r => r.result);
  const texte = r => r.content[0].text;

  // identité : vient de l'adresse ; le rôle déclaré ne peut pas la contredire
  assert.match(texte(await outil(S, "reprendre", { role: "CHAT" })), /rôle déclaré CHAT ≠ identité technique GEMINI/);
  assert.equal(await post("g".repeat(40), { jsonrpc: "2.0", id: 1, method: "ping" }), 404);   // MCP_SECRETS_ROLES ne peut pas créer un 2e Gemini
  assert.match(texte(await outil(C, "reprendre", { role: "CHAT" })), /REPRENDRE — rôle CHAT/);
  // sans adresse attribuée (appel interne) ou sans état partagé : refus clair, jamais un succès muet
  assert.match(texte((await repondre({ id: 1, method: "tools/call", params: { name: "accuser", arguments: { id: "1", statut: "LU" } } }, e3)).result), /identité technique inconnue/);
  assert.match(texte((await repondre({ id: 1, method: "tools/call", params: { name: "reprendre", arguments: { role: "GEMINI" } } }, env, "GEMINI")).result), /état partagé non configuré/);

  // reprendre : curseur 0 → les 30 plus anciens, marqués, 3 lignes au plus, sources absentes dites
  const r1 = texte(await outil(S, "reprendre", { role: "GEMINI" }));
  assert.match(r1, /Curseur : #0/); assert.match(r1, /PR 4 non lus après #0 : 150 ==/); assert.match(r1, /VERSION 9/);
  assert.match(r1, /fichier memoire\/commun\/ERREURS\.md absent sur main/);
  assert.match(r1, /#1000 · t0 · ★ pour toi\n  CHAT \| M0-1912@1/); assert.match(r1, /#1001 · t1 · \(toi\)/);
  assert.match(r1, /#1002 · t2 · ★ pour toi/);                                                  // RÉVEIL: TOUS
  assert.ok(!/ligne 4 cachée/.test(r1) && !/#1030 ·/.test(r1));
  assert.match(r1, /Encore 120 plus récents : accuser\(1029, LU\)/);
  // accuser LU : le curseur de Gemini avance, celui de Chat non
  assert.equal(JSON.parse(texte(await outil(S, "accuser", { id: "1029", statut: "LU" }))).curseur, 1029);
  const r2 = texte(await outil(S, "reprendre", { role: "GEMINI" }));
  assert.match(r2, /Curseur : #1029/); assert.match(r2, /^#1030 ·/m); assert.match(r2, /non lus après #1029 : 120 ==/);
  assert.match(texte(await outil(C, "reprendre", {})), /Curseur : #0/);
  // depuis_id explicite : lit d'ailleurs, ne déplace pas le curseur
  assert.match(texte(await outil(S, "reprendre", { role: "GEMINI", depuis_id: 1140 })), /Curseur : #1029 · lecture demandée depuis #1140 \(curseur inchangé\)[\s\S]*non lus après #1140 : 9 ==/);
  // verrou par l'outil, avec le jeton
  const p = JSON.parse(texte(await outil(S, "accuser", { id: "REPRISE-1912@1", statut: "PRIS" })));
  assert.match(texte(await outil(C, "accuser", { id: "REPRISE-1912@1", statut: "PRIS" })), /^Refusé : pris-par-autre : REPRISE-1912@1 pris par GEMINI/);
  assert.match(texte(await outil(S, "reprendre", { role: "GEMINI" })), /Missions en cours \(verrous\) : REPRISE-1912@1 \(GEMINI/);
  assert.match(texte(await outil(C, "accuser", { id: "REPRISE-1912@1", statut: "LIVRÉ", jeton: p.jeton })), /jeton-perime/);  // pas son verrou
  assert.ok(JSON.parse(texte(await outil(S, "accuser", { id: "REPRISE-1912@1", statut: "LIVRE", jeton: p.jeton }))).ok);    // LIVRE = LIVRÉ
  // plus de 500 commentaires après le curseur : on le dit au lieu de perdre des messages
  total = 700; for (let k = 150; k < 700; k++) coms.push({ id: 1000 + k, created_at: "t" + k, body: `DOT | N${k}-1912@1 | INFO | POUR: CHAT | k` });
  assert.match(texte(await outil(C, "reprendre", {})), /non lus après #0 : 500 au moins \(500 derniers lus : des plus anciens manquent\)/);
  console.log("reprendre et accuser : ok");
}

// 19/12 (REPRENDRE-V1-1912@1, point 7) : route Studio → PR 4, origine imposée par l'adresse, inerte sans son secret
{
  const { texteStudio } = await import("../cloudflare/mcp.js");
  const publies = [];
  globalThis.fetch = async (u, i = {}) => {
    if (i.method === "POST") { publies.push(JSON.parse(i.body).body); return new Response(JSON.stringify({ html_url: "https://exemple/" + publies.length })); }
    if (/\/issues\/4$/.test(u)) return new Response(JSON.stringify({ comments: publies.length }));
    return new Response(JSON.stringify(publies.map((b, k) => ({ id: k + 1, body: b, html_url: "https://exemple/" + (k + 1) }))));
  };
  const ST = "t".repeat(40), e4 = { ...env, MCP_SECRET_STUDIO: ST };
  const envoi = (sec, corps, e = e4) => w.fetch(new Request("https://x/studio/" + sec, { method: "POST", body: corps }), e);
  assert.equal((await envoi(ST, "GEMINI | A-1912@1 | INFO | POUR: TOUS | k", env)).status, 404);       // sans secret posé : inerte
  assert.equal((await envoi("faux".repeat(10), "GEMINI | A-1912@1 | INFO | POUR: TOUS | k")).status, 404);
  assert.equal((await w.fetch(new Request("https://x/studio/" + ST), e4)).status, 404);               // GET : rien
  assert.equal((await envoi(ST, "bonjour")).status, 422); assert.equal(publies.length, 0);           // sans préfixe : refus dit
  const t = "GEMINI | STUDIO-1912@1 | INFO | POUR: CLAUDE-DUET | k\nORIGINE: GEMINI-CHAT\nRÉVEIL: CLAUDE-DUET\n\nRéponse";
  const r1 = await (await envoi(ST, JSON.stringify({ texte: t }))).json();
  assert.ok(r1.ok, JSON.stringify(r1)); assert.equal(publies.length, 1);
  assert.deepEqual(publies[0].split("\n").slice(0, 4), ["GEMINI | STUDIO-1912@1 | INFO | POUR: CLAUDE-DUET | k",
    "ORIGINE: GEMINI-STUDIO", "RÉVEIL: CLAUDE-DUET", "🔔 Claude-Duet — STUDIO-1912@1"]);       // origine imposée, cloche ajoutée
  assert.match((await (await envoi(ST, t)).json()).resultat, /déjà publié/); assert.equal(publies.length, 1); // rejeu : pas de doublon
  assert.equal(texteStudio("GEMINI | X-1912@1 | INFO\nORIGINE: GEMINI-BOUCLE").split("\n").filter(l => l.startsWith("ORIGINE")).join(), "ORIGINE: GEMINI-STUDIO");
  // un seul retour par mission, même si le texte change
  assert.match((await (await envoi(ST, t + "\nautre phrase")).json()).resultat, /déjà publié pour STUDIO-1912@1/); assert.equal(publies.length, 1);
  // réponse entourée par Gemini, texte brut (variable collée telle quelle dans le webhook)
  assert.ok((await (await envoi(ST, "```\nGEMINI | AUTRE-1912@1 | REÇU | POUR: CHAT | k\nok\n```")).json()).ok); assert.equal(publies.length, 2);
  assert.match(publies[1], /^GEMINI \| AUTRE-1912@1 \| REÇU \| POUR: CHAT \| k\nORIGINE: GEMINI-STUDIO\nok/);
  assert.equal((await envoi(ST, "GEMINI | sans id | REÇU")).status, 422); assert.equal(publies.length, 2);
  // expiration explicite
  assert.equal((await envoi(ST, "GEMINI | TARD-1912@1 | REÇU", { ...e4, MCP_STUDIO_EXPIRE_A: "2020-01-01T00:00:00Z" })).status, 410);
  assert.ok((await (await envoi(ST, "GEMINI | TOT-1912@1 | REÇU", { ...e4, MCP_STUDIO_EXPIRE_A: "2099-01-01T00:00:00Z" })).json()).ok);
  assert.equal(publies.length, 3);
  console.log("route Studio : ok");
}
