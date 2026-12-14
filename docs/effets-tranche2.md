# Tranche 2 : coffre d'essai des effets sur image

Ces gabarits ne sont pas proposés au rédacteur (`laboratoire: true`). Pas de branchement dans la fabrication ni de déploiement. Ils reprennent `parametres` / `reglages` / `calque` : HTML+GSAP hors réseau, HyperFrames → MOV alpha → composition FFmpeg sur l'image fournie. `couleur` / `fond` sont fournis par l'appelant ; la police `polices.texte` existante est copiée dans le projet.

| Gabarit | Données obligatoires | Mouvement |
|---|---|---|
| `compteur-argent` | `montant` entier 1–9999, `unite` explicite, `legende` | Progression et pulsation de fin, jamais un chiffre inféré du script |
| `alerte-geante` | `texte` en 2–5 mots | Ressort puis secousse locale, marquée comme animation |
| `chat-live` | `message1` … `message3`, puis 4/5 si utiles | Messages successifs ; carton « chat reconstitué », pas de logo ni de pseudonyme |
| `avis-public` | `question`, deux choix distincts `choix_a` et `choix_b` | Deux options lisibles, pas de faux résultat de sondage |

Les dimensions et la durée de chaque carte sont bornées ; l'habillage ne peut quitter la boîte visible pendant l'animation. `place_hors_visages(..., stricte=True)` prend la plus grande bande sans visage, réserve une marge autour des boîtes et renvoie `None` plutôt qu'une carte trop petite ou superposée. La largeur maximale est **620 px à 1080 px** (~57,4 % de l'écran, plus strict que 62 %). Le maximum d'échelle est 0,62. Sans image décodable, si YuNet ne peut pas répondre, ou si l'échelle utile serait inférieure à 0,58, pas de rendu. Cela protège les visages vus sur **l'image d'entrée** uniquement. Protéger un visage qui se déplace sous un futur calque vidéo demandera un suivi sur la durée ; le comportement de la tranche 1 n'est pas changé.

## Rejouer

Installer les versions du lockfile avec `npm ci --prefix habillage` et les dépendances Python d'atelier. Si le navigateur système manque, utiliser le Chrome headless épinglé de HyperFrames via `HYPERFRAMES_BROWSER_PATH`. Installer ffmpeg/ffprobe. Appeler `atelier_effets.rendre(gabarit, params, 2.4, sortie, couleur, image=..., fond=..., polices={"texte":"MontserratBlack.woff2"})`. À 30 i/s, les preuves sont les images 9, 36 et 71 (0,300 ; 1,200 ; 2,367 s, dernière image avant 2,4 s), extraites puis réduites à 270×480. Le compteur peut naturellement être intermédiaire à 0,3 s ; le chat ne doit pas afficher les derniers messages prématurément. Vérifier aussi le texte après le mi-parcours et la fin, et déclarer séparément les limites de l'OCR et du détecteur de visages.
