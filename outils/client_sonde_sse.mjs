// Client synthétique de la sonde SSE de laboratoire (ESSAI-CLOUDFLARE-1912@1). Générique, aucune donnée Squabot.
// Entrées (environnement, jamais affichées) : A = adresse du Worker d'essai, C = chemin client, P = jeton opérateur.
// Sortie : des étapes, des durées et des vrais/faux. Jamais l'adresse, un secret ni le témoin.
const { A, C, P } = process.env;
const uri = "squabot://lab/temoin";
const t0 = Date.now(), ms = () => Date.now() - t0;
const out = [];
const note = (etape, ok, extra = {}) => { out.push({ etape, ok, ms: ms(), ...extra }); console.log(JSON.stringify(out.at(-1))); };
const rpc = async (method, params = { uri }) => {
  const r = await fetch(`${A}/mcp/${C}`, { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ jsonrpc: "2.0", id: 1, method, params }) });
  return { status: r.status, json: await r.json().catch(() => null) };
};
const admin = async chemin => {
  const r = await fetch(`${A}${chemin}`, { method: chemin === "/ping" ? "POST" : "GET", headers: { Authorization: "Bearer " + P } });
  return { status: r.status, json: await r.json().catch(() => null) };
};
let pret = false;
for (let i = 0; i < 30 && !pret; i++) {
  try { pret = (await rpc("initialize", { protocolVersion: "2025-06-18" })).status === 200; } catch {}
  if (!pret) await new Promise(r => setTimeout(r, 3000));
}
note("worker joignable (initialize)", pret);
if (!pret) process.exit(1);
note("resources/list", (await rpc("resources/list")).json?.result?.resources?.[0]?.uri === uri);
note("ping refusé sans flux", (await admin("/ping")).json?.raison === "sans-flux");
const ctl = new AbortController();
const flux = await fetch(`${A}/mcp/${C}`, { headers: { Accept: "text/event-stream" }, signal: ctl.signal });
const lecteur = flux.body.getReader(), dec = new TextDecoder();
note("GET SSE ouvert", flux.status === 200 && (flux.headers.get("content-type") || "").includes("text/event-stream"));
note("premier octet du flux", /connexion/.test(dec.decode((await lecteur.read()).value || new Uint8Array())));
note("ping refusé sans abonnement", (await admin("/ping")).json?.raison === "non-abonne");
note("resources/subscribe", (await rpc("resources/subscribe")).status === 200);
const etat1 = (await admin("/etat")).json || {};
note("état : flux ouvert et abonné", etat1.ouvert === true && etat1.abonne === true);
const tPing = Date.now();
const ping = await admin("/ping");
const tRep = Date.now();
const temoin = ping.json?.temoin;
note("ping émis (réponse opérateur)", ping.status === 200 && ping.json?.emis === true, { ms_reponse_ping: tRep - tPing });
let recu = "", tRecu = null;
const limite = Date.now() + 20000;
while (Date.now() < limite && !recu.includes("data:")) {
  const r = await Promise.race([lecteur.read(), new Promise(ok => setTimeout(() => ok({ value: null, done: false }), 2000))]);
  if (r.value) recu += dec.decode(r.value);
  if (r.done) break;
}
if (recu.includes("data:")) tRecu = Date.now();
const ligne = (recu.split("\n").find(l => l.startsWith("data:")) || "").slice(5).trim();
let methode = null; try { methode = JSON.parse(ligne).method; } catch {}
note("notification reçue par le client", methode === "notifications/resources/updated",
  { ms_ping_vers_reception: tRecu ? tRecu - tPing : null, temoin_absent_de_la_notification: !!temoin && !recu.includes(temoin) });
note("relecture du témoin (resources/read)", !!temoin && (await rpc("resources/read")).json?.result?.contents?.[0]?.text === temoin);
note("relecture du témoin (outil)", !!temoin && (await rpc("tools/call", { name: "lire_temoin", arguments: {} })).json?.result?.content?.[0]?.text === temoin);
const doublon = await admin("/ping");
note("second ping refusé (doublon)", doublon.status === 409 && doublon.json?.raison === "deja-emis");
ctl.abort();
await new Promise(r => setTimeout(r, 1500));
const etat2 = (await admin("/etat")).json || {};
note("flux fermé après coupure client", etat2.ouvert === false);
const bon = out.every(x => x.ok);
console.log(JSON.stringify({ bilan: bon ? "TRANSPORT OK" : "ÉCHEC", etapes: out.length, echecs: out.filter(x => !x.ok).map(x => x.etape) }));
process.exit(bon ? 0 : 1);
