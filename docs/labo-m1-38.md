# M1-38 — Viseur et mots chocs, laboratoire local

Deux JSON 1080 × 1920 à 30 images/s, hors catalogue du rédacteur. Le rendu ne
reçoit pas de position inventée : il lit le clip **déjà recadré**, de 0,73 à 8 s,
en 9:16 à 30 i/s, et mesure dans ce même repère. Le viseur suit une seule piste
YOLOX existante, mesurée sur une image réellement décodée sur deux (et à
la reprise d'une coupe). Pas d'interpolation depuis le futur : une boîte
expire après deux images de sortie. Moyenne causale sur cinq images ; une
enveloppe conserve aussi la dernière boîte avec 8 % de marge de chaque côté.
Coins de 18 % de chaque côté du cadre, trait d'accent de 6 px, liseré sombre
de 2 px. Le cadre est masqué si ses coins touchent un visage détecté ou sortent
du cadre ; l'étiquette écrite par le rédacteur est indépendante et facultative.

Les mots gardent les entrées de la voix. Une seule ancre centrée à x=540
et une hauteur hors visages pour toute la séquence. Les boîtes des glyphes
servent à aligner les centres sans déformer les lettres : même police, graisse
et corps pour la série, même si un mot est beaucoup plus court. Le dernier
mot seul prend l'accent couleur et le zoom +25 %. Sans couche compatible avec
les visages détectés, ou sans cadence de voix valide, pas de calque. Comme
toute détection, cela ne prouve pas l'absence de visage manqué.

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
p = {}  # ou {"etiquette": "LE GARDIEN"} ; la position ne vient pas des paramètres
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
