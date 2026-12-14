# M1-35b : banc de gestes sur rush exact

**Ne pas activer la régie à partir de ce banc.** Le module `gestes_observation` ne produit que des candidats et n'est appelé nulle part par la fabrication. Un score, une note d'intérêt, un mot dans le script ou le mouvement d'un cartouche ne sont pas des preuves d'action. Les droits d'essai sont à vérifier à la source, notamment pour les images de diffuseurs sportifs. Une démo ou un MP4 final ne remplace pas les rushes.

## Refaire le test hors réseau

```sh
python -m outils.banc_gestes /chemin/prive/manifest.json /chemin/prive/rushes > /chemin/prive/scores.json
python -m pytest -q tests/test_m135b_gestes.py
```

Le manifeste privé a `schema: 1`, `lot: "stock"` (ou `"auxiliaire"`), et `clips`. Pour chaque rush :

```json
{
  "id": "unite-opaque",
  "fichier": "unite-opaque.mp4",
  "sha256": "<64 chiffres hexadécimaux des octets exacts>",
  "provenance": "<référence privée au dossier, média et droits d’essai>",
  "origine_rush_stock": true,
  "droits_essai_confirmes": true,
  "exhaustif": false,
  "gestes": [
    {"id": "geste-1", "classe": "frappe", "image": 120, "boite": [0.34, 0.2, 0.49, 0.75]}
  ],
  "negatifs": [[3, 33]]
}
```

- Tracer l'identité du produit **avant** recadrage, sous-titres, ralenti ou composition ; conserver son SHA, la source et la base de droits. Ne pas compter plusieurs transformations du même rush comme des rushes distincts. Les autorisations du manifeste ne doivent être inscrites que par un opérateur légitime.
- Figer les références avant de regarder les prédictions. Numéro d'image à partir de zéro dans l'ordre vidéo décodé (pas une conversion `secondes × FPS moyen`), boîte normalisée relative au rush entier au même instant. Nommer un instant témoin visible par geste, pas trois points successifs du même saut. Documenter séparément les scènes non évaluables.
- Une prédiction et une référence s'apparient une seule fois, à ±3 images et IoU ≥0,25 (intersection des boîtes divisée par leur union). Seul un lot **exhaustivement** relu permet de calculer toutes les fausses alertes par rush. Hors fenêtres revisées, les candidats non appariés restent non jugés. Pour un diagnostic auxiliaire, les fenêtres négatives explicites peuvent donner un nombre de faux contrôlés, pas une précision globale.
- Le seuil de sortie exige 10 rushes du stock distincts au SHA vérifié, avec 2 à 3 gestes validés par rush, rappel ≥80 % et au plus 1 faux par rush. Une absence de fichier ou de mesure ne compte pas comme un bon score. Un résultat auxiliaire n'ouvre jamais ce verrou.

## Alternative testée

PTS et images natives → angles et flot Lucas–Kanade dans les deux sens → affine RANSAC du fond réparti sur au moins trois quadrants → regroupement du flot résiduel en zones → candidats espacés temporellement. Idée de compensation issue de [Wang et Schmid, ICCV 2013](https://www.cv-foundation.org/openaccess/content_iccv_2013/html/Wang_Action_Recognition_with_2013_ICCV_paper.html), sans reprendre leur descripteur, leur code ni leur score. [FFmpeg showinfo](https://ffmpeg.org/ffmpeg-filters.html#showinfo) indique les PTS des images décodées. Traitement CPU réduit 256×144, pas de modèle ajouté ; débit natif trop lent, trou de PTS, coupe, fond non texturé et flot incohérent restent visibles dans les diagnostics. Le flot mesure un déplacement, pas le contact d'un ballon ou l'identité du joueur.

Prochaine comparaison utile : piste sujet réellement observée et liée au même SHA, puis fenêtres centrées sur le geste validées indépendamment. Ne pas améliorer artificiellement le rappel en multipliant les pics ou en élargissant la tolérance temporelle sur le même lot.
