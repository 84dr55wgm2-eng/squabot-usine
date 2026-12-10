"""Repêcher une vidéo jetée À TORT par le contrôle (règle corrigée depuis) — leçon correctif-retroactif.

    python outils/repecher.py <id> [date="AAAA-MM-JJ HH:MM"] [titre="…"] [--ecrire]

Télécharge la vidéo finie (release du dépôt privé), rejoue TOUT le contrôle avec les règles du jour (mesures + défauts
d'IA déjà notés, filtrés par la liste grave du créateur) et le contrôle du script. Un seul défaut grave ou bloquant :
elle reste jetée. Sinon, avec --ecrire, elle redevient « prête ». Règle 7 : regarder aussi la planche ENTIÈRE avant."""
import json, subprocess, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from squabot import config, controle, qualite

DEPOT = "84dr55wgm2-eng/squabot"


def repecher(vid, date=None, titre=None, ecrire=False):
    f = config.RACINE / "data" / "videos" / vid / "video.json"
    v = json.loads(f.read_text())
    if v.get("statut") != "rejete": raise SystemExit(f"{vid} : statut {v.get('statut')}, rien à repêcher")
    if titre: v["titre"] = titre
    if date: v["date_prevue"] = date
    aid = subprocess.run(["gh", "api", f"repos/{DEPOT}/releases/tags/{vid}", "--jq", '.assets[]|select(.name=="video.mp4")|.id'],
                         capture_output=True, text=True).stdout.strip().split("\n")[0]
    if not aid: raise SystemExit("vidéo finie introuvable (release)")
    with tempfile.TemporaryDirectory() as d:
        mp4 = Path(d) / "video.mp4"
        with mp4.open("wb") as fh:
            subprocess.run(["gh", "api", "-H", "Accept: application/octet-stream", f"repos/{DEPOT}/releases/assets/{aid}"], stdout=fh, check=True)
        c = controle.controler(v, mp4, ia=False)
        vision = Path(d) / "vision.json"
        if vision.exists(): (f.parent / "vision.json").write_text(vision.read_text())
    anciens = [p for p in (v.get("controle") or {}).get("problemes", []) if str(p.get("quoi", "")).startswith("(IA)")]
    c["problemes"] += [dict(p, gravite="moyen", hors_liste_grave=True) if p.get("gravite") == "grave" and not controle.grave_reel(p["quoi"]) else p
                       for p in anciens]
    autres = []
    for x in (config.RACINE / "data" / "videos").glob("*/video.json"):
        if x == f: continue
        try: a = json.loads(x.read_text())
        except Exception: continue
        if a.get("compte") == v.get("compte") and a.get("statut") not in ("rejete", "remplacee"): autres.append(a)
    bloq, _ = qualite.controler(v, autres)
    graves = [p["quoi"] for p in c["problemes"] if p["gravite"] == "grave"]
    for p in c["problemes"]: print(f"  {p['gravite']:8} {p['quoi'][:150]} | {p.get('ou', '')}")
    if graves or bloq:
        print(f"{vid} : RESTE JETÉE — graves : {graves} ; script : {bloq}"); return False
    print(f"{vid} : repêchable (note {c.get('note')})" + ("" if ecrire else " — relancer avec --ecrire après avoir regardé la planche entière"))
    if ecrire:
        v["repechee"] = {"le": time.strftime("%Y-%m-%d %H:%M"), "rejet_leve": v.get("rejet")}
        for k in ("rejet", "rejet_auto", "lecon", "alerte", "statut_force", "raison_rejet"): v.pop(k, None)
        v["controle"] = json.loads(json.dumps(c, default=float)); v["statut"] = "prete"
        f.write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")
    return True


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    opt = dict(x.split("=", 1) for x in a[1:] if "=" in x)
    repecher(a[0], opt.get("date"), opt.get("titre"), "--ecrire" in sys.argv)
