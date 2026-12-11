"""Chrono de la fabrication (11/12, créateur : « tout ce qui prend beaucoup de temps, cherche à le rendre plus rapide » ;
on ne rend rapide que ce qu'on a mesuré). Les fonctions lourdes sont suivies sans être modifiées : à la fin de chaque
vidéo, le journal et la fiche (`chrono`) disent où le temps est parti, de la plus longue à la plus courte."""
import functools, importlib, time

TEMPS = {}          # étiquette -> [appels, secondes]
SUIVIES = (("passages", "profil"), ("passages", "textes_bas"), ("fabrique", "vertical"), ("fabrique", "coupes"),
           ("fabrique", "moment_fort"), ("fabrique", "faire_miniature"), ("fabrique", "exporter_1440"),
           ("suivi", "axe"), ("suivi", "detecter"), ("silhouette", "masques"), ("motion", "rendre"),
           ("voix", "synthese_auto"), ("voix", "synthese_dialogue"), ("voix", "calage"), ("son", "mixer"),
           ("habillage_html", "rendre"), ("placement", "mesurer"), ("placement", "textes"), ("regard", "textes"),
           ("miniature", "images_cles"), ("surete", "nudite"), ("controle", "controler"), ("controle", "regard_ia"),
           ("controle", "contre_verifier"), ("controle", "images"), ("portraits", "preparer"), ("x", "telecharger"),
           ("restauration", "lumiere"), ("realisateur", "preparer"), ("modeles", "chemin"), ("llm", "demander"))


def suivre(module, nom, etiquette=None):
    f = getattr(module, nom, None)
    if f is None or getattr(f, "_chrono", False) or not callable(f): return False
    cle = etiquette or f"{module.__name__.split('.')[-1]}.{nom}"
    @functools.wraps(f)
    def g(*a, **k):
        t = time.time()
        try: return f(*a, **k)
        finally:
            c = TEMPS.setdefault(cle, [0, 0.0]); c[0] += 1; c[1] += time.time() - t
    g._chrono = True
    setattr(module, nom, g)
    return True


def installer():
    """Branche le suivi sur les fonctions lourdes qui existent (une fois ; les absentes sont passées)."""
    for mod, nom in SUIVIES:
        try: suivre(importlib.import_module(f"squabot.{mod}"), nom)
        except Exception: pass
    TEMPS.clear()


def bilan(total=None, n=10, mini=3.0):
    """→ [[étiquette, appels, secondes]] des étapes d'au moins `mini` s, la plus longue d'abord. Les temps se
    recouvrent (une étape en contient d'autres) : ils se lisent un par un, ils ne s'additionnent pas."""
    l = sorted(([k, c[0], round(c[1], 1)] for k, c in TEMPS.items() if c[1] >= mini), key=lambda x: -x[2])[:n]
    if total: l.insert(0, ["total", 1, round(total, 1)])
    return l
