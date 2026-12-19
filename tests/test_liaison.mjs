// node tests/test_liaison.mjs — verrous et curseurs de l'état partagé (REPRENDRE-V1-1912@1), données fictives
import assert from "node:assert";
import { operer, Liaison, DUREE_MS, PROLONGATION_MS, GARDE_MS } from "../cloudflare/liaison.js";

export function magasin() {   // même interface que le stockage d'un objet durable Cloudflare
  const m = new Map();
  return { m, get: async k => structuredClone(m.get(k)), put: async (k, v) => { m.set(k, structuredClone(v)); },
    delete: async k => m.delete(k), list: async ({ prefix }) => new Map([...m].filter(([k]) => k.startsWith(prefix)).map(([k, v]) => [k, structuredClone(v)])) };
}
const T = Date.parse("2026-12-19T10:00:00Z"), s = magasin(), op = (o, a, t) => operer(s, o, a, t);
const M = "TEST-VERROU-1912@1";

assert.equal(DUREE_MS, 120000); assert.equal(PROLONGATION_MS, 60000);
const p1 = await op("PRIS", { role: "GEMINI", id: M }, T);
assert.ok(p1.ok && /^[0-9a-f]{32}$/.test(p1.jeton)); assert.equal(p1.expire_a, new Date(T + 120000).toISOString());
const p2 = await op("PRIS", { role: "CHAT", id: M }, T + 10000);
assert.equal(p2.raison, "pris-par-autre"); assert.match(p2.detail, /GEMINI jusqu'à 2026-12-19T10:02:00/);
const p3 = await op("PRIS", { role: "GEMINI", id: M }, T + 20000);
assert.ok(p3.deja_a_toi); assert.equal(p3.jeton, p1.jeton);                               // reprendre son propre verrou : même jeton
const r1 = await op("RENOUVELER", { role: "GEMINI", id: M, jeton: p1.jeton }, T + 30000);
assert.equal(r1.expire_a, new Date(T + 150000).toISOString());                              // +60 s, jamais plus de 120 s devant soi
const r2 = await op("RENOUVELER", { role: "GEMINI", id: M, jeton: p1.jeton }, T + 31000);
assert.equal(r2.expire_a, new Date(T + 151000).toISOString());                              // plafond : pas de temps « en banque »
assert.equal((await op("RENOUVELER", { role: "GEMINI", id: M, jeton: "faux" }, T + 32000)).raison, "jeton-perime");
assert.equal((await op("LIVRÉ", { role: "CHAT", id: M, jeton: p1.jeton }, T + 32000)).raison, "jeton-perime"); // le jeton d'un autre
const l1 = await op("LIVRÉ", { role: "GEMINI", id: M, jeton: p1.jeton }, T + 152000);
assert.equal(l1.raison, "verrou-expire"); assert.match(l1.detail, /livraison rejetée/);
const p4 = await op("PRIS", { role: "CHAT", id: M }, T + 153000);
assert.ok(p4.ok && p4.jeton !== p1.jeton); assert.equal(p4.repris_apres_expiration.role, "GEMINI");
assert.equal((await op("LIVRÉ", { role: "GEMINI", id: M, jeton: p1.jeton }, T + 154000)).raison, "jeton-perime"); // ancien jeton : rejeté
assert.ok((await op("LIVRÉ", { role: "CHAT", id: M, jeton: p4.jeton }, T + 160000)).ok);
assert.ok((await op("LIVRÉ", { role: "CHAT", id: M, jeton: p4.jeton }, T + 161000)).deja_livre);  // même livraison rejouée : pas d'erreur
assert.equal((await op("PRIS", { role: "GEMINI", id: M }, T + 162000)).raison, "deja-livre");
assert.equal((await op("LIVRÉ", { role: "GEMINI", id: "AUTRE-1912@1", jeton: "x" }, T)).raison, "pas-de-verrou");
console.log("verrou : ok");

// curseurs : un par rôle, jamais en arrière
assert.equal((await op("LU", { role: "GEMINI", id: 100 }, T)).curseur, 100);
assert.equal((await op("LU", { role: "GEMINI", id: 50 }, T)).inchange, true);
assert.equal((await op("etat", { role: "GEMINI" }, T)).curseur, 100);
assert.equal((await op("etat", { role: "CHAT" }, T)).curseur, 0);                            // Gemini ne bouge pas le curseur de Chat
assert.equal((await op("LU", { role: "CHAT", id: "abc" }, T)).raison, "id-invalide");
console.log("curseurs : ok");

// refus clairs
assert.equal((await op("PRIS", { role: "INCONNU", id: M }, T)).raison, "role-inconnu");
assert.equal((await op("PRIS", { role: "DOT", id: "pas un id" }, T)).raison, "id-invalide");
assert.equal((await op("FINI", { role: "DOT", id: "X-1912@1" }, T)).raison, "statut-inconnu");

// état : missions en cours, verrous expirés sans livraison, ménage après 7 jours
await op("PRIS", { role: "DOT", id: "EN-COURS-1912@1" }, T);
await op("PRIS", { role: "CHAT", id: "OUBLIE-1912@1" }, T - 600000);
const e = await op("etat", { role: "DOT" }, T + 1000);
assert.deepEqual(e.missions_en_cours.map(x => x.id), ["EN-COURS-1912@1"]);
assert.deepEqual(e.verrous_expires_sans_livraison.map(x => x.id), ["OUBLIE-1912@1"]);
await op("etat", { role: "DOT" }, T + GARDE_MS + 200000);
assert.deepEqual([...s.m.keys()], ["curseur:GEMINI"], "les verrous de plus de 7 jours sont effacés, les curseurs restent");
console.log("état et ménage : ok");

// objet durable : deux PRIS simultanés sur la même mission, un seul gagne
{
  let file = Promise.resolve();
  const ctx = { storage: magasin(), blockConcurrencyWhile(f) { const r = file.then(f); file = r.catch(() => {}); return r; } };
  const o = new Liaison(ctx), demande = role => o.fetch(new Request("https://liaison/op", { method: "POST",
    body: JSON.stringify({ op: "PRIS", args: { role, id: "COURSE-1912@1" } }) })).then(r => r.json());
  const [a, b] = await Promise.all([demande("GEMINI"), demande("CHAT")]);
  assert.equal([a, b].filter(x => x.ok).length, 1, JSON.stringify([a, b]));
  assert.equal([a, b].find(x => !x.ok).raison, "pris-par-autre");
  console.log("course : un seul gagnant");
}
console.log("LIAISON : tous les tests passent");
