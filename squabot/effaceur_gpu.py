"""L'effaceur de sous-titres sur une carte Modal (13/12, leçon effaceur-sur-carte).

En fabrication, l'effaceur retombait presque toujours sur le flou : 3,5 s de remplissage LaMa par image sur les 4 cœurs
du serveur GitHub (« calcul trop long (234 s) → flou »). Ici le remplissage passe sur une carte T4 Modal
(calcul/modal_effaceur.py), dans une application éphémère ouverte au premier besoin et fermée à la fin de la fabrication.

Gratuit tant qu'on reste dans le crédit offert : la carte est comptée dans data/analyse/gpu.json (comme le gros œil),
avec un plafond à part par jour, et le gros œil garde la priorité sur le mois. Sans clé, sans crédit, ou si la carte ne
répond pas : None, et l'effaceur reste sur le processeur (puis le flou) exactement comme avant. Rien n'est imprimé
d'autre que des durées et des noms d'erreur (journaux publics).
"""
import atexit, datetime as dt, importlib.util, json, os, re, subprocess, threading, time

import numpy as np
import cv2

from . import config, oeil_gpu

PLAFOND_JOUR_S = int(os.environ.get("SQUABOT_EFFACEUR_JOUR_S") or 1500)   # 25 min de carte par jour pour l'effaceur
PLAFOND_MOIS_H = 20                 # au-delà (tout compris), la carte reste au gros œil (plafond général : oeil_gpu.PLAFOND_H)
DELAI_DEMARRAGE = 60
DELAI_IMAGE = 8
LATENCE_MAX = 2.0                   # s par remplissage : plus lent que ça, la carte n'apporte rien
NOM = "effaceur"
_ETAT = {"tente": False, "distant": None}
_VERROU = threading.Lock()


def consomme_jour(jour=None):
    """Secondes de carte de l'effaceur ce jour-là (UTC)."""
    jour = jour or dt.datetime.utcnow().strftime("%Y-%m-%d")
    try: h = json.loads(oeil_gpu._journal().read_text())
    except Exception: h = []
    return sum(x.get("secondes", 0) for x in h if x.get("modele") == NOM and str(x.get("quand", "")).startswith(jour))


def disponible():
    if os.environ.get("SQUABOT_EFFACEUR_GPU", "1") == "0": return False
    if not (os.environ.get("MODAL_TOKEN_ID") and os.environ.get("MODAL_TOKEN_SECRET")): return False
    try: import modal  # noqa: F401
    except Exception: return False
    return oeil_gpu.consomme() < PLAFOND_MOIS_H * 3600 and consomme_jour() < PLAFOND_JOUR_S


def pret():
    """13/12 (leçon sous-titres-effaces-pas-jetes) : la carte est permise aujourd'hui ET son dernier passage a réussi
    (essai du 13/12 : 0,35 s par remplissage, 120 images nettoyées en 46 s, relecture propre). → True/False."""
    if not disponible(): return False
    try: h = json.loads(oeil_gpu._journal().read_text())
    except Exception: return False
    miens = [x for x in h if x.get("modele") == NOM and x.get("motif") != "sans_rendu"]
    return bool(miens) and bool(miens[-1].get("ok"))


def noter(secondes, ok, carte=None, motif=None):
    """Ajoute la durée de carte au journal commun (même verrou que le gros œil)."""
    with oeil_gpu._VERROU:
        f = oeil_gpu._journal()
        try: h = json.loads(f.read_text())
        except Exception: h = []
        h.append({"quand": dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M"), "secondes": round(secondes),
                  "carte": carte or os.environ.get("SQUABOT_EFFACEUR_CARTE") or "T4", "modele": NOM, "ok": bool(ok), **({"motif": motif} if motif else {})})
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(h[-2000:], ensure_ascii=False, indent=0))


def _module():
    f = oeil_gpu.MOTEUR / "calcul" / "modal_effaceur.py"
    spec = importlib.util.spec_from_file_location("modal_effaceur", f)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


class ErreurCarte(RuntimeError):
    """Échec borné de l'effaceur distant ; le rendu peut continuer sans carte."""

    def __init__(self, motif):
        super().__init__(motif)
        self.motif = motif


def _appel(methode, *args, delai, simulation=False):
    """Attend la réponse avec une échéance côté client, puis annule la requête si nécessaire."""
    if simulation and not hasattr(methode, "spawn"):
        return methode.remote(*args)
    appel = methode.spawn(*args)
    try:
        return appel.get(timeout=delai)
    except Exception:
        try:
            appel.cancel()
        except Exception:
            pass
        raise


def _motif(erreur, etape):
    if isinstance(erreur, ErreurCarte):
        return erreur.motif
    if "timeout" in type(erreur).__name__.lower():
        return etape + "_delai"
    if "unsupported quantization type" in str(erreur).lower():
        return "quantification_incompatible"
    if "sans cuda" in str(erreur).lower():
        return "sans_cuda"
    return etape + "_erreur"


class Distant:
    """Image 512×512 BGR et masque 512×512 → image BGR ou erreur explicite."""

    def __init__(self, module=None):
        self.simulation = module is not None
        m = module or _module()
        self.ctx = m.app.run()
        self.t0 = time.monotonic()
        self.appels = 0
        self.ferme = False
        self.ctx.__enter__()
        try:
            self.r = m.Remplisseur()
            self.fournisseur = str(_appel(self.r.fournisseur, delai=DELAI_DEMARRAGE, simulation=self.simulation))
            if "CUDA" not in self.fournisseur:
                raise ErreurCarte("sans_cuda")
        except Exception as e:
            self.fermer(ok=False, motif=_motif(e, "demarrage"))
            raise
        atexit.register(self.fermer)

    def __call__(self, img_bgr, trou, *, test=False):
        if self.ferme:
            raise ErreurCarte("carte_fermee")
        try:
            if img_bgr.shape != (512, 512, 3) or trou.shape != (512, 512) or img_bgr.dtype != np.uint8 or trou.dtype != np.uint8:
                raise ErreurCarte("entree_invalide")
            oa, a = cv2.imencode(".png", img_bgr)
            ob, b = cv2.imencode(".png", trou)
            if not (oa and ob):
                raise ErreurCarte("encodage_invalide")
            o = _appel(self.r.remplir, a.tobytes(), b.tobytes(), delai=DELAI_IMAGE, simulation=self.simulation)
            rendu = cv2.imdecode(np.frombuffer(o, np.uint8), cv2.IMREAD_COLOR) if o else None
            if rendu is None or rendu.shape != img_bgr.shape:
                raise ErreurCarte("sortie_invalide")
            if not test:
                self.appels += 1
            return rendu
        except Exception as e:
            motif = _motif(e, "image")
            self.fermer(ok=False, motif=motif)
            raise ErreurCarte(motif) from e

    def fermer(self, ok=True, motif=None):
        if self.ferme:
            return
        self.ferme = True
        try:
            self.ctx.__exit__(None, None, None)
        except Exception:
            pass
        # Même calcul conservateur que précédemment pour ne pas élargir le budget permis.
        secondes = time.monotonic() - self.t0 + 60
        try:
            noter(secondes, ok and self.appels > 0, motif=motif or (None if self.appels else "sans_rendu"))
        except Exception:
            pass
        print(f"  effaceur sur carte : {self.appels} remplissages, ~{secondes:.0f} s de carte comptées", flush=True)

def remplisseur():
    """Le remplisseur sur carte (ouvert une seule fois par fabrication), ou None : l'effaceur reste alors sur le processeur."""
    with _VERROU:
        if _ETAT["tente"]:
            d = _ETAT["distant"]
            return d if d is not None and not d.ferme else None
        _ETAT["tente"] = True
        if not disponible(): return None
        t, d = time.monotonic(), None
        try:
            d = Distant()
            ta, lats = time.monotonic(), []
            for _ in range(3):                  # 13/12 : la 1re mesure comptait le démarrage à froid ; la meilleure des 3 fait foi
                tb = time.monotonic()
                d(np.zeros((512, 512, 3), np.uint8), np.zeros((512, 512), np.uint8), test=True)
                lats.append(time.monotonic() - tb)
            lat = min(lats); d.latences = _ETAT["latences"] = [round(x, 2) for x in lats]
            if lat > LATENCE_MAX:
                d.fermer(ok=False, motif="latence_chaude"); print(f"  effaceur sur carte : {lat:.1f} s par remplissage, trop lent → processeur", flush=True)
                return None
            print(f"  effaceur sur carte : prête en {ta - t:.0f} s, {lat:.2f} s par remplissage", flush=True)
            d.latence = lat; _ETAT["distant"] = d
        except Exception as e:
            if d is not None:
                d.fermer(ok=False, motif=_motif(e, "sonde"))
            _ETAT["erreur"] = f"{type(e).__name__}: {str(e)[-3000:]}"     # rangé dans le dépôt privé par l'essai, jamais imprimé
            print(f"  effaceur sur carte : indisponible ({type(e).__name__}) → processeur", flush=True)
        return _ETAT["distant"]


_DIAG = (
    "import importlib.util, sys, modal\n"
    "s = importlib.util.spec_from_file_location('m', sys.argv[1]); m = importlib.util.module_from_spec(s); s.loader.exec_module(m)\n"
    "with modal.enable_output():\n"
    "    with m.app.run():\n"
    "        print('IMAGE_OK', m.Remplisseur().fournisseur.remote())\n")


def diagnostic_image(timeout=1200):
    """Reconstruit l'image de la carte de force dans un sous-processus dont toute la sortie est capturée (elle peut nommer
    l'espace Modal : rangée dans le dépôt privé seulement, jamais imprimée). → (réussi, fin du journal sans couleurs)."""
    import sys
    f = oeil_gpu.MOTEUR / "calcul" / "modal_effaceur.py"
    try:
        r = subprocess.run([sys.executable, "-c", _DIAG, str(f)], capture_output=True, text=True, timeout=timeout,
                           env={**os.environ, "MODAL_FORCE_BUILD": "1"})
        txt = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", r.stdout + "\n" + r.stderr)
        return "IMAGE_OK" in r.stdout, txt[-9000:]
    except Exception as e:
        return False, type(e).__name__


def essai(url, longueur=4.0):
    """Banc réel (atelier « Effaceur sur carte (essai) ») : un clip public sous-titré, effacé sur la carte ; planche
    avant/après et chiffres rangés dans le dépôt privé (data/analyse/essais/effaceur/). Journal public : chiffres seuls."""
    import hashlib, tempfile
    from pathlib import Path
    from . import effaceur, passages, x
    d = Path(tempfile.mkdtemp(prefix="eff_"))
    fichiers = [Path(f) for f in (x.telecharger(url, d / "src") or []) if str(f).endswith(".mp4")]
    if not fichiers: print("  essai : clip introuvable", flush=True); return None
    mp4 = str(fichiers[0])
    passages.profil(mp4)                     # comme la fabrique : les textes du clip sont lus avant de chercher quoi effacer
    zones = passages.zones_effacees(mp4, 0.0, fenetre=30.0)
    if not zones: print("  essai : aucun sous-titre repéré", flush=True); return None
    debut = max(0.0, min(z[0] for z in zones))
    zones = passages.zones_effacees(mp4, debut, fenetre=longueur + 1)
    remplisseur()                            # la carte est ouverte d'abord, pour la mesurer (erreur rangée sinon)
    if _ETAT.get("distant") is None and "ImageBuildError" in str(_ETAT.get("erreur")):
        ok, _ETAT["journal_image"] = diagnostic_image()
        print(f"  essai : reconstruction forcée de l'image de la carte : {'réussie' if ok else 'en échec'}", flush=True)
    t = time.time()
    propre = effaceur.nettoyer(mp4, debut, longueur, zones, d, fps=30)
    r = {"quand": dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M"), "secondes": round(time.time() - t, 1),
         "zones": len(zones), "carte": getattr(_ETAT.get("distant"), "fournisseur", None), "latences_carte": _ETAT.get("latences"),
         "journal": effaceur.JOURNAL[-1] if effaceur.JOURNAL else None, "erreur_carte": _ETAT.get("erreur"),
         "journal_image": _ETAT.get("journal_image")}
    print(f"  essai : {r['zones']} zones, {r['secondes']} s, issue {(r['journal'] or {}).get('issue')}, "
          f"carte {'oui' if r['carte'] else 'non'}", flush=True)
    sortie = config.RACINE / "data" / "analyse" / "essais" / "effaceur"; sortie.mkdir(parents=True, exist_ok=True)
    nom = hashlib.sha1(url.encode()).hexdigest()[:8]
    if propre:
        lignes = []
        for k in (0.5, longueur / 2, longueur - 0.5):
            av = next(effaceur.images(mp4, debut + k, 0.04, 25, effaceur.taille(mp4)), None)
            ap = next(effaceur.images(propre, k, 0.04, 25, effaceur.taille(propre)), None)
            if av is None or ap is None: continue
            h = 640; f = lambda im: cv2.resize(im, (int(im.shape[1] * h / im.shape[0]), h))
            lignes.append(np.hstack([f(av), np.full((h, 8, 3), 255, np.uint8), f(ap)]))
        if lignes: cv2.imwrite(str(sortie / f"planche-{nom}.jpg"), np.vstack(lignes), [cv2.IMWRITE_JPEG_QUALITY, 88])
    (sortie / f"essai-{nom}.json").write_text(json.dumps({**r, "url": url}, ensure_ascii=False, default=str))
    d_ = _ETAT.get("distant")
    if d_: d_.fermer()
    return r
