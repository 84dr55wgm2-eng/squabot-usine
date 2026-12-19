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
assert.deepEqual(outils, ["lire_pr", "commenter", "lire_fichier", "bilan_rapide"]);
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
  const { sonner } = await import("../cloudflare/mcp.js");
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
  assert.equal((await get("/mcp/faux/essai")).status, 404);                                    // essai : secret exigé
  const r = await get("/mcp/" + S + "/essai");
  assert.equal(r.headers.get("Content-Type"), "text/event-stream");
  const lecteur = r.body.getReader(), dec = new TextDecoder();
  assert.match(dec.decode((await lecteur.read()).value), /flux ouvert/);
  const s = await (await w.fetch(new Request("https://x/mcp/" + S + "/essai/sonner", { method: "POST" }), env)).json();
  assert.equal(s.flux_notifies, 1);
  assert.match(dec.decode((await lecteur.read()).value), /notifications\/resources\/updated/);
  await lecteur.cancel(); assert.equal(sonner(), 0);
  const ini = await (await w.fetch(req("/mcp/" + S + "/essai", { jsonrpc: "2.0", id: 1, method: "initialize", params: {} }), env)).json();
  assert.deepEqual(ini.result.capabilities.resources, { subscribe: true, listChanged: false });
  const ini2 = await (await w.fetch(req("/mcp/" + S, { jsonrpc: "2.0", id: 1, method: "initialize", params: {} }), env)).json();
  assert.equal(ini2.result.capabilities.resources, undefined);                                  // service : pas de ressources
  const sub = await (await w.fetch(req("/mcp/" + S + "/essai", { jsonrpc: "2.0", id: 2, method: "resources/subscribe", params: { uri: "squabot://pr4" } }), env)).json();
  assert.deepEqual(sub.result, {});
  console.log("SSE : essai isolé ok");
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
