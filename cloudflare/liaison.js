// État partagé du serveur MCP (REPRENDRE-V1-1912@1, go du créateur 19/12) : verrous anti-doublon et curseurs de lecture.
// Un seul objet durable Cloudflare (gratuit, SQLite) : les opérations s'y exécutent l'une après l'autre, donc deux IA
// ne peuvent jamais prendre la même mission en même temps. Aucune donnée privée ici : des ID de mission, des rôles,
// des numéros de commentaire et des heures.
//
// Règles (construites « comme si l'autre en face était aveugle ») :
// - PRIS : verrou de 120 s, renvoie un jeton. Déjà pris par un autre et encore valide : refus qui dit par qui et jusqu'à quand.
// - RENOUVELER : +60 s si le jeton est le bon et le verrou encore valide, sans jamais dépasser 120 s devant soi.
// - LIVRÉ : accepté seulement avec le jeton en cours et avant l'expiration. Un jeton expiré ou remplacé est refusé.
// - LU : avance le curseur de lecture du rôle (jamais en arrière). Chaque rôle a le sien : une IA absente ne bloque personne.
// Chaque refus dit pourquoi en clair ; rien n'est accepté en silence.

export const DUREE_MS = 120_000, PROLONGATION_MS = 60_000, GARDE_MS = 7 * 24 * 3600_000;
export const ROLES = ["GEMINI", "CHAT", "DOT", "CLAUDE-CHEF", "CLAUDE-ATELIER", "CLAUDE-DUET"];
const ID_MISSION = /^[A-Z0-9][A-Z0-9._:\-]{0,78}@\d+$/;
const iso = ms => new Date(ms).toISOString();
const jetonNeuf = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2, "0")).join("");

function refus(raison, detail) { return { ok: false, raison, detail }; }

export async function operer(store, op, a = {}, maintenant = Date.now()) {
  const role = String(a.role || "");
  if (!ROLES.includes(role)) return refus("role-inconnu", `rôle « ${role} » inconnu (connus : ${ROLES.join(", ")})`);

  if (op === "etat") {
    const curseur = Number(await store.get("curseur:" + role)) || 0;
    const tous = await store.list({ prefix: "verrou:" }), actifs = [], expires = [];
    for (const [cle, v] of tous) {
      const fin = v.livre_a || v.expire_a;
      if (maintenant - fin > GARDE_MS) { await store.delete(cle); continue; }          // ménage : 7 jours
      if (v.statut === "PRIS" && v.expire_a > maintenant) actifs.push({ id: v.id, role: v.role, expire_a: iso(v.expire_a) });
      else if (v.statut === "PRIS") expires.push({ id: v.id, role: v.role, expire_a: iso(v.expire_a) });
    }
    return { ok: true, role, curseur, missions_en_cours: actifs, verrous_expires_sans_livraison: expires };
  }

  if (op === "LU") {
    const id = Number(a.id);
    if (!Number.isSafeInteger(id) || id <= 0) return refus("id-invalide", "LU attend le numéro du dernier commentaire lu (entier positif)");
    const avant = Number(await store.get("curseur:" + role)) || 0;
    if (id <= avant) return { ok: true, role, curseur: avant, inchange: true, detail: `curseur déjà à #${avant} (jamais en arrière)` };
    await store.put("curseur:" + role, id);
    return { ok: true, role, curseur: id, avant };
  }

  const id = String(a.id || "");
  if (!ID_MISSION.test(id)) return refus("id-invalide", "ID de mission attendu, forme NOM-1912@1");
  const cle = "verrou:" + id, v = await store.get(cle);

  if (op === "PRIS") {
    if (v && v.statut === "LIVRÉ") return refus("deja-livre", `${id} déjà livré par ${v.role} le ${iso(v.livre_a)}`);
    if (v && v.statut === "PRIS" && v.expire_a > maintenant) {
      if (v.role !== role) return refus("pris-par-autre", `${id} pris par ${v.role} jusqu'à ${iso(v.expire_a)}`);
      return { ok: true, id, role, jeton: v.jeton, expire_a: iso(v.expire_a), deja_a_toi: true };
    }
    const n = { id, role, jeton: jetonNeuf(), statut: "PRIS", pris_a: maintenant, expire_a: maintenant + DUREE_MS,
      repris_apres_expiration: v ? { role: v.role, expire_a: iso(v.expire_a) } : undefined };
    await store.put(cle, n);
    return { ok: true, id, role, jeton: n.jeton, expire_a: iso(n.expire_a), repris_apres_expiration: n.repris_apres_expiration };
  }

  if (op !== "RENOUVELER" && op !== "LIVRÉ") return refus("statut-inconnu", "statut attendu : PRIS, LU, LIVRÉ ou RENOUVELER");
  if (!v) return refus("pas-de-verrou", `${id} n'a jamais été pris : appelle d'abord PRIS`);
  if (v.statut === "LIVRÉ") {
    if (op === "LIVRÉ" && v.jeton === a.jeton && v.role === role) return { ok: true, id, role, deja_livre: true, livre_a: iso(v.livre_a) };
    return refus("deja-livre", `${id} déjà livré par ${v.role} le ${iso(v.livre_a)}`);
  }
  if (!a.jeton || v.jeton !== a.jeton || v.role !== role)
    return refus("jeton-perime", `${id} : ce jeton n'est pas celui du verrou en cours (détenu par ${v.role}) ; reprends avec PRIS`);
  if (v.expire_a <= maintenant)
    return refus("verrou-expire", `${id} : verrou expiré le ${iso(v.expire_a)}, ${op === "LIVRÉ" ? "livraison rejetée" : "renouvellement refusé"} ; reprends avec PRIS`);

  if (op === "RENOUVELER") {
    v.expire_a = Math.min(v.expire_a + PROLONGATION_MS, maintenant + DUREE_MS);
    await store.put(cle, v);
    return { ok: true, id, role, expire_a: iso(v.expire_a) };
  }
  v.statut = "LIVRÉ"; v.livre_a = maintenant;
  await store.put(cle, v);
  return { ok: true, id, role, livre_a: iso(maintenant) };
}

// Objet durable : un seul exemplaire (nom « unique »), qui sérialise toutes les opérations.
export class Liaison {
  constructor(ctx) { this.ctx = ctx; }
  async fetch(req) {
    let corps; try { corps = await req.json(); } catch { return Response.json(refus("json", "corps invalide"), { status: 400 }); }
    // blockConcurrencyWhile : aucune autre requête n'entre tant que celle-ci n'a pas fini (verrou réellement exclusif)
    return Response.json(await this.ctx.blockConcurrencyWhile(() => operer(this.ctx.storage, corps.op, corps.args || {})));
  }
}
