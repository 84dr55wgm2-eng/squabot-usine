# M1-10c : quatre formes, une règle de placement

**Non activé.** Les quatre gabarits gardent `laboratoire: true`. Le chemin 2027 exige un plan vidéo portrait, une charte valide et des bandes de sous-titres explicites en pixels dans le référentiel 1080×1920 (une liste vide signifie que le plan est confirmé sans sous-titres). L'ancien appel du monteur avec une image seule n'active pas ce chemin. Pas d'installation ni d'appel distant par le gabarit.

| Effet | Composition |
|---|---|
| Alerte géante | Bande oblique saturée bord à bord. Glyphes à 906 px mesurés par la boîte typographique. Ressort, courte secousse puis sortie complète à 0,78 s. Pas de faux système, pas de label ANIMATION. |
| Compteur d'argent | Silhouette de billet, chiffres à 180 px, unité sur la même ligne. Ralentissement final, éclat. Seul le montant fourni est la cible ; les valeurs intermédiaires ne sont jamais des faits supplémentaires. |
| Chat live | Piles de bulles en montée, pastilles sans identité, dernière bulle en accent, chat explicitement reconstitué. Quatre bulles visibles au maximum, même avec cinq messages. |
| Avis public | Question en tête et deux grandes touches opposées, accent et clair, pulsation alternée. Aucun vote ni résultat inventé. |

`style_chaine` → encre/accent/clair/bandeau et deux polices → bande sûre → calque HyperFrames/GSAP local → composite FFmpeg. Le choix du noir/blanc en dernier recours concerne le contraste du texte, pas les aplats de la charte. Les caractères proviennent des polices déjà embarquées.

Pose : deux bandes haute/basse, 24 px de marge autour des sous-titres fournis ; visages et sujets échantillonnés à environ 6 Hz, différence locale sur chaque image (recalage de petites translations si fiable), saillance pour départager les bandes restantes. Aucun placement au milieu si les deux bandes sont occupées. En cas de doute, pas de calque. Limites : seuils non étalonnés sur la production ; un visage furtif entre deux observations, un geste stationnaire non reconnu ou une boîte manquée restent possibles. Le caller doit donner la vraie emprise des sous-titres. L'alerte renonce à masquer le plan entier : un aplat plein écran gênerait l'action qu'on cherche à préserver ; une version plein écran serait réservée à un carton séparé.

Catalogue examiné : [registre officiel](https://github.com/heygen-com/hyperframes/blob/main/registry/registry.json) et copies locales `apple-money-count`, `ai-chat-reveal`, `chatgpt-exchange`. On conserve l'idée de tween numérique déterministe et de progression par messages, pas les scènes horizontales, marques, contenus ou chargements CDN.

## Rejouer

Après `npm ci --prefix habillage` et installation des dépendances Python, appeler
`atelier_effets.rendre(g, params, 2.4, mp4, video=plan, compte="wtfclub", sous_titres=[(930, 1090)], rapport={})`.
Le plan doit durer au moins autant que le rendu et son audio est repris s'il est présent. En cas de refus, préférer un autre moment ou un carton séparé ; ne jamais forcer le recouvrement d'une action. Les tests de pose (mouvement, visage tardif, contraintes de sous-titres, plan trop court) sont dans `tests/test_m110c_effets.py`.
