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
assert.deepEqual(outils, ["lire_pr", "commenter", "lire_fichier"]);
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
