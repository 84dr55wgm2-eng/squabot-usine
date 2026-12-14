# M1-35 : qui écrit la preuve de rythme ?

**Opt-in de la chaîne :** `rythme_preuve: true`, inchangé. Le clic de cette régie ne vaut pas validation éditoriale ou juridique. Ne pas généraliser avant le jury contradictoire sur notre stock.

```
clip local avant nettoyage, recadrage et ralenti
    → PTS source et images réellement décodées (ffmpeg showinfo, sans filtre fps)
    → déplacements locaux contigus, calme observé avant/après, fond texturé vérifié
    → sources[SHA-256] dans rythme-preuve.json (format déjà lu)
    → garde des coupes + contrôle de la timeline sur les intermédiaires réellement rendus
```

- `fabrique.preparer_images` partage un producteur par vidéo. `vertical` l'appelle après avoir résolu l'extrait, avant de fabriquer les filtres de rythme, sur **le fichier source original**. Les vidéos externes de stock passent aussi par ce chemin. Les images générées, le script, les pics de son/OCR et les pauses ne suffisent pas.
- `vision.json` est le compte rendu du **rendu final** (aval du montage), sans filiation stricte avec les octets source. On ne le fait pas passer pour un constat source. Un lot source éventuel `medias[i].rythme_indices` peut fournir `sha256` et des instants `suivi`, `interet` et `instants` ; à SHA exact il départage l'ordre de vérification, sans changer les bornes ni promouvoir une hypothèse. Les anciennes fiches ne le renseignent pas. Pas de relance de YOLO, Qwen, OCR ou analyse audio pour cette mission.
- Le moteur observe un **mouvement local continu**, pas « un but », « un arrêt » ou « le bon joueur ». En cas de coupe, flash, panoramique, bord animé, manque de texture, trou de PTS ou budget dépassé, il peut s'abstenir. Un clip long n'est regardé que dans une fenêtre de l'extrait plus contexte calme; la source avec origines PTS ambiguës, la très haute définition et les fenêtres trop longues sont non évaluables. Un geste dont le début ou la fin sont hors fenêtre ne devient pas une preuve.
- Aucun `detail` automatique : la régie n'ajoute un zoom que sur une preuve séparée couvrant **tous** les sujets, par exemple issue d'une relecture. Les relectures conservées ne sont pas écrasées. Quand le réglage est absent, aucun changement. Quand il est présent mais le geste inconnu, la géométrie et le montage de base restent en place sans le zoom aléatoire que la régie M1-04 supprimait déjà. Un zoom éditorial explicite, la caméra enregistrée et les transitions décoratives restent hors de cette garantie.
- Par tentative : décodage réduit 256×144, au plus 720 images, fenêtre de 20 s max, limite du décodeur 10 s, 12 fenêtres max et budget cumulé de 26 s vérifié entre tentatives. Ce n'est pas un nouveau coût d'API ni une décision vidéo temps réel. Stocker `observations` séparément de `sources` rend visible l'abstention ; écriture atomique sous verrou par dossier. Le montage utilise les événements déjà persistés, pas une impression tirée du titre.
- Si un début calé tombe au milieu d'un geste connu, M1-04 rejette ce passage plutôt que couper dans le geste. C'est un garde-fou et un risque de faux refus : l'A/B doit mesurer les plans de substitution et pas seulement compter les zooms.

Tests : `python -m pytest -q tests/test_m135_rythme_source.py tests/test_rythme_preuve.py`. Voir [showinfo FFmpeg](https://ffmpeg.org/ffmpeg-filters.html#showinfo) et [phaseCorrelate OpenCV](https://docs.opencv.org/4.8.0/d7/df3/group__imgproc__motion.html). Aucun média de stock n'est inclus.
