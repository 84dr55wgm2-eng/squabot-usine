"""Feuille de décisions d'une vidéo (11/12, plan validé par le créateur : « une ligne de temps image / son / texte que tous
les modules lisent et remplissent »).

Avant, chaque module décidait dans son coin (la caméra ne savait pas qu'un titre arrivait, le bruiteur ne savait pas qu'un
geste tombait au même instant) et rien ne disait POURQUOI un effet était là. Ici : une seule ligne de temps, cinq pistes,
et pour chaque décision qui l'a prise et pour quelle raison. Un jury de règles lit ensuite l'ensemble : surcharge, effet
sans raison, plan immobile, bruit qui ne correspond à rien à l'image, répétition, texte sur texte.

La feuille est écrite dans le dossier de la vidéo (feuille.json) et son résumé dans la fiche (v["feuille"]). Tant que le
jury n'a pas été étalonné sur de vraies vidéos, il signale et ne rejette rien (décidé avant les essais)."""
import json, pathlib

PISTES = ("image", "camera", "son", "texte", "effet")
ATTENTION = ("texte", "effet", "camera")         # ce qui réclame l'œil ; le son réclame l'oreille
CHARGE_MAX = 3                                   # choses nouvelles qui réclament l'œil dans la même seconde
PLAN_FIGE = 4.5                                  # secondes sans rien de neuf à l'image (Short)
PROCHE = 0.3                                     # un bruit « correspond » à un évènement d'image à moins de 0,3 s


class Feuille:
    def __init__(self, duree=0.0, lignes=None):
        self.duree = float(duree or 0); self.lignes = list(lignes or [])

    def noter(self, piste, t0, t1, quoi, par, pourquoi="", **mesures):
        """Une décision : sur quelle piste, de t0 à t1 (secondes de la vidéo finale), quoi, décidée par quel module, pourquoi."""
        assert piste in PISTES, piste
        l = {"piste": piste, "t0": round(float(t0), 2), "t1": round(max(float(t1), float(t0)), 2), "quoi": str(quoi), "par": par,
             "pourquoi": str(pourquoi or "")}
        if mesures: l["mesures"] = mesures
        self.lignes.append(l); return l

    def sur(self, t0, t1, piste=None):
        """Les décisions qui touchent l'intervalle [t0, t1] (sur une piste ou sur toutes) : ce qu'un module lit avant d'agir."""
        return [l for l in self.lignes if l["t0"] < t1 and l["t1"] > t0 and (piste is None or l["piste"] == piste)]

    def libre(self, t0, t1, piste):
        return not self.sur(t0, t1, piste)

    def charge(self, t, fenetre=1.0):
        """Nombre de choses qui COMMENCENT à réclamer l'œil dans la seconde qui suit t."""
        return sum(1 for l in self.lignes if l["piste"] in ATTENTION and t <= l["t0"] < t + fenetre and l["quoi"] != "zoom lent")

    def conflits(self):
        """Le jury : chaque règle lit toute la feuille. → [{"t", "regle", "detail"}] triés par instant."""
        out = []
        debuts = sorted({l["t0"] for l in self.lignes if l["piste"] in ATTENTION})
        vus = -9.0
        for t in debuts:                                               # 1. surcharge : trop de nouveautés dans la même seconde
            n = self.charge(t)
            if n > CHARGE_MAX and t - vus >= 1.0:
                out.append({"t": t, "regle": "surcharge", "detail": f"{n} nouveautés à l'image en 1 s : " + ", ".join(
                    l["quoi"] for l in self.lignes if l["piste"] in ATTENTION and t <= l["t0"] < t + 1.0)[:120]}); vus = t
        for l in self.lignes:                                          # 2. tout effet a une raison
            if l["piste"] in ("effet", "camera") and not l["pourquoi"].strip():
                out.append({"t": l["t0"], "regle": "effet-sans-raison", "detail": f"{l['quoi']} ({l['par']}) sans intention notée"})
        for l in self.sur(0, self.duree or 1e9, "image"):              # 3. plan immobile : rien de neuf pendant trop longtemps
            marques = sorted([l["t0"]] + [x["t0"] for x in self.lignes if x["piste"] in ATTENTION and x["quoi"] != "zoom lent"
                                           and l["t0"] <= x["t0"] < l["t1"]] + [l["t1"]])
            trou = max(((b - a, a) for a, b in zip(marques, marques[1:])), default=(0, 0))
            if trou[0] > PLAN_FIGE and not (l.get("mesures") or {}).get("vivant"):
                out.append({"t": round(trou[1], 2), "regle": "plan-fige", "detail": f"{trou[0]:.1f} s sans rien de neuf sur « {l['quoi'][:40]} »"})
        evenements = [x["t0"] for x in self.lignes if x["piste"] != "son"]
        for l in self.sur(0, self.duree or 1e9, "son"):                # 4. un bruitage correspond à quelque chose qu'on voit
            if l["quoi"].startswith("bruit ") and not any(abs(l["t0"] - e) <= PROCHE for e in evenements):
                out.append({"t": l["t0"], "regle": "bruit-sans-image", "detail": f"{l['quoi']} : rien ne se passe à l'image à cet instant"})
        par_nom = {}
        for l in self.lignes:                                          # 5. répétition : le même effet ou bruit trop souvent
            if l["piste"] in ("effet", "son") and not l["quoi"].startswith(("musique", "voix", "son du clip")):
                par_nom.setdefault(l["quoi"], []).append(l["t0"])
        for nom, ts in par_nom.items():
            ts.sort(); limite = max(3, round((self.duree or 30) / 8))
            if len(ts) > limite:
                out.append({"t": ts[limite], "regle": "repetition", "detail": f"{nom} utilisé {len(ts)} fois (limite {limite} pour cette durée)"})
        textes = [l for l in self.lignes if l["piste"] == "texte" and (l.get("mesures") or {}).get("y") is not None]
        for i, a in enumerate(textes):                                 # 6. deux textes au même endroit au même moment
            for b in textes[i + 1:]:
                if a["t0"] < b["t1"] and b["t0"] < a["t1"] and abs(a["mesures"]["y"] - b["mesures"]["y"]) < 0.12:
                    out.append({"t": max(a["t0"], b["t0"]), "regle": "texte-sur-texte", "detail": f"« {a['quoi'][:30]} » et « {b['quoi'][:30]} » au même endroit"})
        return sorted(out, key=lambda c: c["t"])

    def resume(self):
        c = self.conflits(); n = {p: sum(1 for l in self.lignes if l["piste"] == p) for p in PISTES}
        regles = {}
        for x in c: regles[x["regle"]] = regles.get(x["regle"], 0) + 1
        return {"lignes": n, "conflits": regles, "par_minute": round(60 * (n["effet"] + n["camera"]) / self.duree, 1) if self.duree else 0}

    def ecrire(self, dossier):
        pathlib.Path(dossier, "feuille.json").write_text(json.dumps(
            {"duree": self.duree, "lignes": sorted(self.lignes, key=lambda l: (l["t0"], PISTES.index(l["piste"]))),
             "conflits": self.conflits()}, ensure_ascii=False, indent=1))


def lire(dossier):
    try: d = json.loads(pathlib.Path(dossier, "feuille.json").read_text())
    except (OSError, ValueError): return None
    return Feuille(d.get("duree"), d.get("lignes"))


def _source(p):
    for w in p.get("visuels") or []:
        if w.get("x"): return "clip " + str(w["x"]).rstrip("/").split("/")[-1][-8:]
        if w.get("motion"): return "dessin animé " + str((w["motion"] or {}).get("type", ""))
    return p.get("type") or "image"


def depuis_plans(v, duree, gestes=(), musique=None):
    """Rassemble en une feuille les décisions que la fabrique a déjà prises sur chaque plan (et les gestes de caméra)."""
    f = Feuille(duree); plans = v.get("_plans") or []
    for i, p in enumerate(plans):
        d, e = p.get("_debut", 0.0), p.get("_fin", duree)
        vivant = any((w.get("motion") for w in p.get("visuels") or [])) or p.get("type") in ("titre", "fiche", "compteur", "score")
        f.noter("image", d, e, _source(p), "fabrique", (p.get("a") or "")[:60], plan=i, vivant=bool(vivant))
        tr = p.get("_transition")
        if i and tr and tr != "coupe": f.noter("effet", d, d + 0.3, "transition " + str(tr), "rendu", "changement de sujet")
        if p.get("texte"):
            f.noter("texte", d, min(e, d + 3.0), "titre " + str(p["texte"])[:40], "rédacteur", "annonce du plan",
                    y=round((p.get("_y_titre") or 420) / 1920, 2))
        if isinstance(p.get("fleche"), dict):
            f.noter("effet", d + float(p["fleche"].get("retard", 0.3)), e, "flèche", "rédacteur",
                    "montre " + str(p["fleche"].get("cible") or "le sujet")[:40], vise=bool(p.get("_vise")))
        if p.get("_tampon_t") is not None: f.noter("effet", p["_tampon_t"], p["_tampon_t"] + 1.2, "tampon", "rédacteur", "mot-choc : " + str(p.get("tampon"))[:30])
        if p.get("_arret_t") is not None: f.noter("effet", p["_arret_t"], p["_arret_t"] + 0.8, "arrêt sur image", "réalisateur", "moment clé à voir")
        for b in p.get("_bruits") or []:
            f.noter("son", b[0], b[0] + 0.4, "bruit " + str(b[1]), "réalisateur", "", gain=b[2] if len(b) > 2 else None)
        for sp in p.get("_sous") or []:
            if sp.get("fin", 0) - sp.get("debut", 0) > 0 and len(p.get("_sous") or []) > 1:
                f.noter("camera", sp["debut"], sp["debut"] + 0.1, "changement de vue", "découpage", "varier l'image sous la même phrase")
    pourquoi = {"secousse": "bruitage d'impact", "punch": "mot fort prononcé", "dezoom": "réponse à une question", "lent": "plan de plus de 3 s sans geste"}
    for g in gestes or []:
        nom = {"lent": "zoom lent", "punch": "zoom coup de poing"}.get(g["type"], g["type"])
        f.noter("camera", g["t"], g.get("fin", g["t"] + 0.4), nom, "gestes", pourquoi.get(g["type"], ""), force=g.get("force"))
    f.noter("son", 0.0, duree, "voix", "fabrique", "récit")
    if musique: f.noter("son", 0.0, duree, "musique " + str(musique)[:40], "son", "ambiance de la chaîne")
    if (v.get("appel") or {}).get("t") is not None:
        f.noter("texte", v["appel"]["t"], min(duree, v["appel"]["t"] + 2.5), "appel à l'action", "appel", "fin de vidéo", y=0.8)
    return f
