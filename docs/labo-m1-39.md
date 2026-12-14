# M1-39 — Accroche cadrée, laboratoire uniquement

`SQUABOT_ACCROCHE_CADREE=1` ouvre le banc. Une seule source vidéo effective dans
le plan d'ouverture (> 2,2 s). Le suivi CPU relit le cadrage déjà rendu à
10 Hz, puis vérifie la présence suffisante du sujet et la place occupée par sa
boîte pendant tout le punch-in. Le centre est calculé sur l'enveloppe de ce
trajet, pas sur le centre arbitraire de la vidéo. Marge 2,5 points de chaque
côté. Une coupure proche, une perte de suivi, des sujets équivalents ou une
boîte qui ne tient pas à ×1,25 font conserver le plan sans ce zoom.

A 30 i/s le recadrage commence à l'image 54 (1,8 s). Sur un plan de plus de 4 s,
retour au cadre initial à l'image 108 (3,6 s) ; sinon le cadrage tient jusqu'à
la fin utile. Le zoom additionnel va de ×1,25 à ×1,35, sans dépasser ×1,40
avec le cadrage de base. Un seul flux encodé, même cadence, pas de découpage
`_sous` supplémentaire. Le mix récupère toujours la source et l'origine
temporelle du clip, indépendamment de sa piste image.

Pas de superposition de cette expérience avec le cadre large imposé, les
arrêts/ralentis, les flèches, l'effacement de sous-titres de source, la
régie à preuve activée ou l'atelier d'agrandissement natif. Quand le banc
prend en charge le cadrage, il ne superpose pas non plus les zooms décoratifs
historiques. Photos, cartons et plans suivants inchangés. Le banc ne suffit
pas à établir un gain de rétention, ni la généralisation aux plans de match.

Tests : `pytest -q tests/test_lecons.py -k accroche`.
