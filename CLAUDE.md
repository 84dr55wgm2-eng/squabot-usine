# Squabot — règles de travail

Usine à vidéos automatique, multi-comptes et multi-thèmes. Projet séparé de SQUA WORLD et de Vidsqua :
on peut s'en inspirer ou copier leur code, jamais les modifier depuis ici.

## Avec le créateur

- Répondre en français, court : l'essentiel d'abord.
- Le créateur vit à Ottawa : toujours donner les heures en heure d'Ottawa (les créneaux du bot sont en heure de Paris, +6 h).
- Tout gratuit : pas de service payant ni de clé à acheter. L'abonnement Claude est la seule dépense.
- Ne jamais annoncer un niveau visuel sans l'avoir vérifié sur une image réellement produite.
- Discuter de la direction avant un gros chantier.
- **Le créateur ne monte jamais à la main** (05/12) : aucune proposition « retouche dans Final Cut / Resolve ». Tout
  format (Short, long) sort monté, contrôlé et publié par l'usine ; on cherche des skills/agents de montage automatique.

## Règles fixes de publication (créateur, 03/12/2026 — ne plus les rediscuter, Claude les fait respecter seul)

1. **1 vidéo par jour minimum sur chaque chaîne active**, à son créneau. Un jour vide est une panne, à corriger sans attendre.
2. **Ce qui rate le contrôle est jeté et remplacé tout de suite**, qu'il rate au script ou après fabrication :
   on ne termine pas, on ne demande pas, on réécrit le créneau (rédacteur toutes les 2 h, refus → rédacteur relancé).
3. **Si rien ne sort aujourd'hui sur une chaîne**, la prochaine vidéo prête est avancée à aujourd'hui (`publier.combler`).
4. **Pas d'attente du créateur** : toutes les chaînes publiées sont en `validation: auto` ; « à vérifier » n'existe
   qu'après 3 refus le même jour sur une chaîne.
5. **Fausse alerte = Claude la règle à la source** (seuil, règle du contrôle), après l'avoir vérifiée sur l'image, sans
   la remonter au créateur. Maillot de bain, torse de sportif = pas de la nudité (seuil NudeNet 0,75).
7. **Lever une alerte = lire TOUT le contrôle de la vidéo** (`controle.problemes`) : un seul défaut grave réel et
   elle reste jetée. Regarder la planche entière, pas seulement la seconde signalée (erreur du 03/12 : Marchand, Bolt).
6. Le créateur n’entend parler que de ce qu'il doit décider lui-même (clé, compte, direction). Le reste, Claude le gère.
8. **Besoin d'illustrer quelque chose de nouveau** (la Terre, une carte, un graphique, un objet qui parle…) : chercher
   d'abord l'outil le plus simple déjà sur GitHub (gratuit, licence libre), l'ajouter à `docs/outils-illustration.md`
   (dépôt squabot), puis l'utiliser. Ne pas réinventer ce qui existe. Chercher = fouiller les topics GitHub triés par
   étoiles, 5 pages chacun + topics voisins (`python outils/fouille_topics.py <topics>`, leçon recherche-github-profonde).
9. **Une erreur réglée ne revient jamais** : chaque problème résolu devient une leçon dans `data/analyse/lecons.yaml`
   (symptôme, règle, garde-fou, motif) + un test dans `tests/test_lecons.py` (dépôt squabot-usine). Le rédacteur relit les
   leçons d'écriture à chaque script et `lecons.apprendre()` signale les régressions et les nouveaux motifs de rejet
   (`lecons_etat.json`) : la ronde quotidienne les transforme en garde-fou + test.
   **Une leçon est une règle absolue, pour TOUTES les chaînes et toutes les plateformes (YouTube, TikTok, à venir) ;
   elle ne se supprime jamais** (créateur, 04/12) : chaque leçon réglée est gelée (`python -m squabot lecons-geler`,
   registre `squabot/lecons_gelees.json` où l'on ne fait qu'ajouter, + liste `LECONS_MINIMUM` du test). Une leçon gelée
   effacée ou rétrogradée est restaurée toute seule et le test casse. Le contrôle IA reçoit toutes les leçons.

## Contenu

- Le niveau d'une vidéo (`tout-public`, `mature`, `adulte`) est celui de son thème ; ne jamais publier un niveau
  interdit par `plateformes.yaml`. Le contenu adulte reste fictif, entre adultes, non explicite, en validation manuelle.
- Histoires vraies : sources lues et citées. Histoires virales : reformulées, signalées comme non vérifiées.
- Pas de personne privée nommée, de mineur, de victime identifiable, ni de copie d'un autre créateur.
- Décision du créateur : reprendre des clips 𝕏 courts (≤ 15 s), filigranes gardés, source citée et commentés par notre
  voix n'est pas une copie ; c'est le format de WTF Club et de Story2fou (extraits de match ou de média compris).

## Code

- Vérifier chaque changement de rendu sur une planche-contact ou une image extraite de la vidéo.
- **Lancer un atelier GitHub = toujours `python outils/lancer.py <atelier.yml> [cle=valeur]`** (dépôt squabot-usine),
  jamais `gh api .../dispatches` à la main : il vérifie l'atelier, les entrées, les secrets, le code poussé et les tests,
  puis suit le lancement et note la cause d'un échec dans `data/analyse/lancements.jsonl` (leçon `lancement-verifie`).
- Écrire les vidéos selon `docs/consignes-claude.md`.
