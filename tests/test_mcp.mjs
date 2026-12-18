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
console.log("MCP : tous les tests passent");
