# M1-38 — Viseur et mots chocs, laboratoire local

Deux JSON 1080 × 1920 à 30 images/s, hors catalogue du rédacteur. Le rendu ne
reçoit pas de position inventée : il lit le clip **déjà recadré**, de 0,73 à 8 s,
en 9:16 à 30 i/s, et mesure dans ce même repère. Le viseur suit une seule piste
YOLOX existante (10 mesures/s), sans franchir une coupe ni extrapoler au-delà
des mesures. Les quatre angles ne sont pas un panneau opaque. Le label et les
bords sont masqués si leur géométrie empiète sur un visage détecté ou sort du
cadre. Les mots conservent les entrées de la voix. Si les PTS sont hors cadence
ou si l'ensemble du passage ne laisse pas de bande exempte de visage, pas de
calque. Comme toute détection, cela n'établit pas l’absence de visage manqué.

Pour refaire le banc sur un vrai clip privé (MP4 original déjà au format de
sortie et autorisé), vérifier son empreinte avant découpe. Préparer localement
le Chromium, les dépendances verrouillées de `habillage`, les poids YOLOX
habituels et la police ; aucun accès réseau n'est nécessaire au rendu HTML.
Utiliser uniquement une portion de voix dont l'empreinte est celle du fichier
de minutage. Soustraire l’origine de l’extrait aux champs `s` et `e`.

```python
import json
from pathlib import Path
from squabot import atelier_effets as a

g = json.loads((a.EFFETS / "viseur-de-suivi.json").read_text())
p = {"etiquette": "SUIVI"}  # la position ne vient pas des paramètres
a.rendre(g, p, 2.5, Path("viseur.mp4"), "#23d5e4",
         video=Path("plan-portrait.mp4"), rapport=Path("viseur.json"))

g = json.loads((a.EFFETS / "mots-chocs.json").read_text())
# mots = ordre issu de la voix, 3 à 5 objets {w, s, e}; secondes locales au clip.
a.rendre(g, {"mots": mots}, 1.6, Path("mots.mp4"), "#ffda43",
         video=Path("plan-avec-voix.mp4"), rapport=Path("mots.json"))
```

L'horloge effective est celle du clip fourni, pas une consigne de durée qui peut
l'écraser. Le rapport est écrit seulement après un rendu et une composition
vidéo réussis. Sans argument `video`, aucune simulation sur photo. Ni suivi sur
les vidéos de production, ni publication, ni modification d’une chaîne.
