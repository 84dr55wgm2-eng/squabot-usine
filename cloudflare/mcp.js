// Serveur MCP distant pour Gemini (« + Custom ») — Cloudflare Worker, gratuit.
// Gemini y lit les PR 1, 2 et 4 du dépôt privé et répond sur la PR 1 ou 4, toujours avec le préfixe « GEMINI | ».
// Sécurité : l'adresse contient un secret (MCP_SECRET) ; le jeton GitHub (MCP_GITHUB_TOKEN) est dédié et limité.
// Rien d'autre : pas d'écriture de fichier, pas de fusion, aucun autre dépôt. Le journal ne contient jamais de texte.
import { ROLES, DUREE_MS, PROLONGATION_MS } from "./liaison.js";
export { Liaison } from "./liaison.js";   // objet durable de l'état partagé (verrous, curseurs), REPRENDRE-V1-1912@1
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
  // 19/12 (REPRENDRE-V1-1912@1, go du créateur) : reprise en un appel, accusés et verrou anti-doublon
  { name: "reprendre", description: "Reprise en un seul appel : ton rôle (vérifié par l'adresse), les missions en cours (verrous), ETAT.md et GEMINI-ETAT.md, les erreurs connues, et les commentaires de la PR 4 non lus depuis TON curseur (du plus ancien, 30 au plus). Après lecture, appelle accuser(<dernier numéro>, LU).",
    inputSchema: { type: "object", properties: { role: { type: "string", enum: ROLES, description: "doit être ton identité technique, sinon refus" }, depuis_id: { type: "integer", description: "facultatif : lire depuis ce numéro au lieu du curseur (le curseur ne bouge pas)" } }, required: ["role"] } },
  { name: "accuser", description: `Accusé sur une mission ou un message. PRIS = verrou de ${DUREE_MS / 1000} s, renvoie un jeton ; RENOUVELER = +${PROLONGATION_MS / 1000} s avec le jeton ; LIVRÉ = accepté seulement avec le jeton en cours et avant expiration ; LU = id est le numéro du dernier commentaire lu, ton curseur avance.`,
    inputSchema: { type: "object", properties: { id: { type: "string", description: "ID de mission (NOM-1912@1) ou, pour LU, numéro de commentaire" }, statut: { type: "string", enum: ["PRIS", "LU", "LIVRÉ", "RENOUVELER"] }, jeton: { type: "string", description: "jeton reçu avec PRIS (RENOUVELER et LIVRÉ)" } }, required: ["id", "statut"] } },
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
// Identité technique (REPRENDRE-V1-1912@1) : déduite de l'adresse secrète utilisée, jamais du texte déclaré.
// MCP_SECRET = Gemini ; MCP_SECRETS_ROLES (facultatif, JSON {"ROLE": "secret"}) pour les autres IA plus tard.
export function identiteDe(secret, env) {
  if (egal(secret, env.MCP_SECRET)) return "GEMINI";
  let autres = {}; try { autres = JSON.parse(env.MCP_SECRETS_ROLES || "{}"); } catch { autres = {}; }
  for (const [role, s] of Object.entries(autres)) if (ROLES.includes(role) && role !== "GEMINI" && egal(secret, s)) return role;
  return null;
}
function verifierRole(declare, identite) {
  if (!identite) throw new Error("identité technique inconnue : reprendre et accuser exigent une adresse attribuée à un rôle");
  if (declare !== undefined && declare !== "" && declare !== identite)
    throw new Error(`rôle déclaré ${declare} ≠ identité technique ${identite} (vérifiée par l'adresse) : refusé`);
  return identite;
}
async function liaison(env, op, args) {
  if (!env.LIAISON) throw new Error("état partagé non configuré (objet durable LIAISON absent) : reprendre et accuser indisponibles");
  const o = env.LIAISON.get(env.LIAISON.idFromName("unique"));
  const r = await o.fetch("https://liaison/op", { method: "POST", body: JSON.stringify({ op, args }) });
  return r.json();
}
const decoder = f => new TextDecoder().decode(Uint8Array.from(atob(String(f.content || "").replace(/\n/g, "")), c => c.charCodeAt(0)));
async function fichierOuRien(env, chemin, echeance) {
  try { return decoder(await gh(env, "/contents/" + chemin + "?ref=main", {}, echeance)); }
  catch (e) { if (/GitHub 404/.test(String(e.message))) return null; throw e; }
}
// Non lus de la PR 4 après un numéro : on remonte les pages depuis la fin jusqu'à le dépasser (5 pages au plus).
// Si on n'y arrive pas, on le DIT (complet: false) au lieu de perdre des messages en silence.
async function nonLus(env, apres, echeance) {
  const n = Number((await gh(env, "/issues/4", {}, echeance)).comments) || 0;
  let page = Math.max(1, Math.ceil(n / 100)), lus = 0, tout = [], complet = false;
  while (page >= 1 && lus < 5) {
    const l = await gh(env, `/issues/4/comments?per_page=100&page=${page}`, {}, echeance); lus++;
    tout = (Array.isArray(l) ? l : []).concat(tout);
    if (!l.length || Number(l[0].id) <= apres || page === 1) { complet = true; break; }
    page--;
  }
  return { liste: tout.filter(c => Number(c.id) > apres).sort((x, y) => Number(x.id) - Number(y.id)), complet };
}
// Le commentaire concerne-t-il ce rôle ? (POUR, RÉVEIL ou URGENCE dans l'en-tête, nommément ou TOUS)
export function concerne(corps, role) {
  const lignes = String(corps).split("\n"), auteur = sansAccent(lignes[0].split("|")[0]);
  const cible = sansAccent(role), noms = new Set([cible, cible.replace(/^CLAUDE-/, "")]);
  const listes = [];
  lignes[0].split("|").slice(1).forEach(c => { const m = sansAccent(c).match(/^(POUR|REVEIL|URGENCE)\s*:\s*(.*)$/); if (m) listes.push(m[2]); });
  for (const l of lignes.slice(1, 8)) { const m = sansAccent(l).match(/^(POUR|REVEIL|URGENCE)\s*:\s*(.*)$/); if (m && !l.includes("|")) listes.push(m[2]); }
  const vise = listes.some(v => v.split(/[,/;+\s]+/).some(x => noms.has(x) || x === "TOUS"));
  return { de_toi: noms.has(auteur), pour_toi: vise };
}
async function derniers(env, pr, echeance) {   // les ~100 derniers commentaires (dernière page, et l'avant-dernière si courte)
  const n = Number((await gh(env, `/issues/${pr}`, {}, echeance)).comments) || 0, page = Math.max(1, Math.ceil(n / 100));
  let l = await gh(env, `/issues/${pr}/comments?per_page=100&page=${page}`, {}, echeance);
  if (page > 1 && l.length < 30) l = (await gh(env, `/issues/${pr}/comments?per_page=100&page=${page - 1}`, {}, echeance)).concat(l);
  return Array.isArray(l) ? l : [];
}
export async function appeler(nom, a, env, identite) {
  if (nom === "accuser") {
    const role = verifierRole(undefined, identite);
    const statut = sansAccent(a.statut) === "LIVRE" ? "LIVRÉ" : String(a.statut || "").toUpperCase();
    const r = await liaison(env, statut, { role, id: a.id, jeton: a.jeton });
    if (!r.ok) throw new Error(`${r.raison} : ${r.detail}`);
    return JSON.stringify(r);
  }
  if (nom === "reprendre") {
    const role = verifierRole(a.role, identite), echeance = Date.now() + (Number(env.MCP_DELAI_MS) || 4500);
    const etat = await liaison(env, "etat", { role });
    if (!etat.ok) throw new Error(`${etat.raison} : ${etat.detail}`);
    const explicite = a.depuis_id !== undefined && a.depuis_id !== null && a.depuis_id !== "";
    const apres = explicite ? Number(a.depuis_id) || 0 : etat.curseur;
    const [commun, gem, erreurs, nl] = await Promise.all([fichierOuRien(env, "memoire/commun/ETAT.md", echeance),
      fichierOuRien(env, "organisation/memoires/GEMINI-ETAT.md", echeance), fichierOuRien(env, "memoire/commun/ERREURS.md", echeance),
      nonLus(env, apres, echeance)]);
    const tete = (t, nomf) => t === null ? `(fichier ${nomf} absent sur main)` : t.split("\n").slice(0, 80).join("\n");
    const montres = nl.liste.slice(0, 30);
    const lignes = montres.map(c => { const k = concerne(c.body, role);
      return `#${c.id} · ${c.created_at}${k.pour_toi ? " · ★ pour toi" : ""}${k.de_toi ? " · (toi)" : ""}\n  `
        + String(c.body || "").split("\n").slice(0, 3).map(x => x.slice(0, 300)).join("\n  "); });
    const v = l => l.length ? l.map(x => `${x.id} (${x.role}, jusqu'à ${x.expire_a})`).join(" ; ") : "aucun";
    return [`REPRENDRE — rôle ${role} (identité vérifiée par l'adresse)`,
      `Curseur : #${etat.curseur}` + (explicite ? ` · lecture demandée depuis #${apres} (curseur inchangé)` : ""),
      `Missions en cours (verrous) : ${v(etat.missions_en_cours)}`,
      `Verrous expirés sans livraison : ${v(etat.verrous_expires_sans_livraison)}`,
      "", "== ETAT.md (main) ==", tete(commun, "memoire/commun/ETAT.md"),
      "", "== GEMINI-ETAT.md (main) ==", tete(gem, "organisation/memoires/GEMINI-ETAT.md"),
      "", "== Erreurs connues ==", tete(erreurs, "memoire/commun/ERREURS.md"),
      "", `== PR 4 non lus après #${apres} : ${nl.liste.length}${nl.complet ? "" : " au moins (500 derniers lus : des plus anciens manquent)"} ==`,
      lignes.join("\n") || "(rien de neuf)",
      nl.liste.length > montres.length ? `\nEncore ${nl.liste.length - montres.length} plus récents : accuser(${montres.at(-1).id}, LU) puis reprendre.`
        : montres.length ? `\nAprès lecture : accuser(${montres.at(-1).id}, LU).` : ""].join("\n");
  }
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
// REPRENDRE-V1-1912@1, point 7 (préparé, PAS en service tant que MCP_SECRET_STUDIO n'est pas posé) : réception d'un flux
// Google Workspace Studio (« Envoyer un webhook ») vers la PR 4. L'origine est imposée par l'adresse, jamais par le texte :
// toute ligne ORIGINE est remplacée par « ORIGINE: GEMINI-STUDIO ». Même idempotence et mêmes cloches que « commenter ».
export function texteStudio(brut) {
  let t = String(brut || "").replace(/\r\n/g, "\n").trim();
  try { const j = JSON.parse(t); if (j && typeof j === "object") t = String(j.texte ?? j.text ?? "").trim(); } catch { /* texte brut */ }
  t = t.replace(/^```[a-z]*\n?/i, "").replace(/\n?```$/, "").replace(/^[«"“\s]+/, "").trim();   // Gemini entoure parfois sa réponse
  if (!t.startsWith(PREFIXE)) throw new Error("le texte doit commencer par « GEMINI | »");
  const l = t.split("\n").filter(x => !/^ORIGINE\s*:/i.test(x.trim()));
  l.splice(1, 0, "ORIGINE: GEMINI-STUDIO");
  return l.join("\n");
}
// Essai temporaire (LIAISON-1912@1, contrôle de Chat #7865430327) : MCP_STUDIO_EXPIRE_A (date ISO) ferme la route d'elle-même.
// Seul le défi attendu passe, et le corps publié est EXACTEMENT de trois lignes (pas de cloche, pas de marque d'idempotence) :
//   GEMINI | STUDIO-1912-<16 hex majuscules>@1 | RETOUR STUDIO
//   ORIGINE: GEMINI-STUDIO
//   ACK <numéro du commentaire source>
// Un seul retour par ID : relecture de la PR 4 avant écriture + ID réservé en mémoire pendant l'envoi (même instance).
// La réservation n'est pas atomique entre instances : essai séquentiel unique, aucune relance aveugle.
const DEFI_STUDIO = /^GEMINI \| (STUDIO-1912-[0-9A-F]{16}@1) \| RETOUR STUDIO$/, ACK_STUDIO = /^ACK (\d{1,20})$/;
export function corpsStudio(texte) {
  const l = String(texte).split("\n").map(x => x.trim()).filter(x => x && !/^ORIGINE\s*:/i.test(x));
  if (l.length !== 2) throw new Error("deux lignes attendues : « GEMINI | <ID> | RETOUR STUDIO » puis « ACK <numéro> »");
  const m = l[0].match(DEFI_STUDIO), a = l[1].match(ACK_STUDIO);
  if (!m) throw new Error("première ligne refusée : « GEMINI | STUDIO-1912-<16 hex>@1 | RETOUR STUDIO » attendue");
  if (!a) throw new Error("deuxième ligne refusée : « ACK <numéro> » attendue");
  return { id: m[1], corps: `${l[0]}\nORIGINE: GEMINI-STUDIO\nACK ${a[1]}` };
}
const enCours = new Set();
async function recevoirStudio(req, env) {
  const fin = Date.parse(env.MCP_STUDIO_EXPIRE_A || "");
  if (env.MCP_STUDIO_EXPIRE_A && !(fin > Date.now())) return Response.json({ ok: false, raison: "route Studio expirée" }, { status: 410 });
  const brut = await req.text();
  if (brut.length > 2000) return Response.json({ ok: false, raison: "texte trop long" }, { status: 413 });
  let t, c; try { t = texteStudio(brut); c = corpsStudio(t); } catch (e) { return Response.json({ ok: false, raison: e.message }, { status: 422 }); }
  if (enCours.has(c.id)) return Response.json({ ok: false, raison: `retour ${c.id} déjà en cours d'envoi` }, { status: 409 });
  enCours.add(c.id);
  try {
    const echeance = Date.now() + 4500;
    const deja = (await derniers(env, 4, echeance)).find(x => String(x.body || "").split("\n")[0].includes(c.id));
    if (deja) return Response.json({ ok: true, resultat: `retour Studio déjà publié pour ${c.id} (un seul par mission) : ${deja.html_url}` });
    const r = await gh(env, "/issues/4/comments", { method: "POST", body: JSON.stringify({ body: c.corps }), headers: { "Content-Type": "application/json" } }, echeance);
    return Response.json({ ok: true, resultat: `publié : ${r.html_url}` });
  } catch (e) { return Response.json({ ok: false, raison: e.message }, { status: 502 }); }
  finally { enCours.delete(c.id); }
}
const vus = new Map();  // limite de débit simple, par instance : 60 requêtes / minute
function tropVite() { const m = Math.floor(Date.now() / 60000); const n = (vus.get(m) || 0) + 1; vus.clear(); vus.set(m, n); return n > 60; }
export async function repondre(msg, env, identite) {
  const { id, method, params = {} } = msg || {};
  const ok = result => ({ jsonrpc: "2.0", id, result }), err = (code, message) => ({ jsonrpc: "2.0", id, error: { code, message } });
  if (method === "initialize") return ok({ protocolVersion: params.protocolVersion || "2025-06-18",
    capabilities: { tools: {} },
    serverInfo: { name: "squabot-mcp", version: "1.0.0" }, instructions: "Outils Squabot pour Gemini : lire les PR 1, 2 et 4, répondre sur la PR 1 ou 4 avec « GEMINI | », lire un fichier (main ou ref)." });
  if (method === "tools/list") return ok({ tools: OUTILS });
  if (method === "tools/call") {
    try { return ok({ content: [{ type: "text", text: await appeler(params.name, params.arguments || {}, env, identite) }] }); }
    catch (e) { return ok({ content: [{ type: "text", text: "Refusé : " + e.message }], isError: true }); }
  }
  if (method === "ping") return ok({});
  if (id === undefined) return null;            // notification (ex. notifications/initialized) : pas de réponse
  return err(-32601, "méthode inconnue");
}
export default {
  async fetch(req, env) {
    const url = new URL(req.url), m = url.pathname.match(/^\/mcp\/([A-Za-z0-9_-]+)\/?$/);
    const st = url.pathname.match(/^\/studio\/([A-Za-z0-9_-]+)\/?$/);
    if (st) {
      if (!egal(st[1], env.MCP_SECRET_STUDIO) || req.method !== "POST") return new Response("introuvable", { status: 404 });
      if (tropVite()) return new Response("trop de requêtes", { status: 429 });
      const r = await recevoirStudio(req, env); console.log(JSON.stringify({ studio: r.status })); return r;
    }
    const identite = m ? identiteDe(m[1], env) : null;
    if (!identite) return new Response("introuvable", { status: 404 });
    if (req.method === "GET") {
      // SSE-ET-ROUTAGE-1912@1 : l'appli tente-t-elle un flux au repos ? Journal sans texte ; l'essai lui-même passe par la
      // sonde de laboratoire de Chat (Worker séparé, organisation/propositions/labo-sse-1912/ du dépôt privé)
      console.log(JSON.stringify({ get: "service", sse_demande: /event-stream/.test(req.headers.get("Accept") || ""),
        agent: String(req.headers.get("User-Agent") || "").split(/[\s/]/)[0].slice(0, 40), session: Boolean(req.headers.get("Mcp-Session-Id")) }));
      return new Response("méthode non permise", { status: 405, headers: { "Allow": "POST" } });
    }
    if (req.method !== "POST") return new Response(null, { status: 405 });
    if (tropVite()) return new Response("trop de requêtes", { status: 429 });
    let corps; try { corps = await req.json(); } catch { return Response.json({ jsonrpc: "2.0", id: null, error: { code: -32700, message: "JSON invalide" } }, { status: 400 }); }
    const lot = Array.isArray(corps), rep = (await Promise.all((lot ? corps : [corps]).map(x => repondre(x, env, identite)))).filter(Boolean);
    console.log(JSON.stringify({ methodes: (lot ? corps : [corps]).map(x => x && x.method), outil: !lot && corps.params && corps.params.name }));
    if (!rep.length) return new Response(null, { status: 202 });
    return Response.json(lot ? rep : rep[0], { headers: { "Cache-Control": "no-store" } });
  },
};
