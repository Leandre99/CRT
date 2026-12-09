# Rapport de backtest — CRT avec les règles de sa méthode

Période : **déc. 2025 → déc. 2026** (environ un an : c'est tout l'historique que l'API publique de Deriv fournit).
Commandes : `python -m crt.backtest` (réglage par défaut), `python -m crt.backtest --regles` (toutes les combinaisons
des règles, fichiers `regles_*.csv`).

Hypothèses prudentes : spread déduit à chaque trade (0,4 $ sur l'or) ; si le SL et le TP sont touchés dans la même
bougie, on compte le SL ; aucune règle ne regarde le futur ; un seul TP par trade.
1 R = la distance entre l'entrée et le SL.

## Les règles codées (ses documents)

1. **Niveau clé** : la bougie TS réagit sur un niveau frais du Daily/Weekly (CRT D1), du H4/D1 (CRT H4) ou du H1/H4
   (CRT H1) : Money Maker Zone / order block **valide** (a cassé la structure et laissé une imbalance), ancien sommet
   ou creux non balayé, niveau MSNR (QM, Classic A / V).
2. **Premium / discount** : vente dans la moitié haute du dernier range, achat dans la moitié basse.
3. **Confirmation LTF** : avant la cassure, le prix prend de la liquidité (dépasse un ancien sommet / creux), puis
   l'impulsion casse la structure en laissant une imbalance.
4. **Biais top-down** : la tendance de l'unité au-dessus (W1 pour un CRT D1, D1 pour H4, H4 pour H1) va dans le même sens.
5. **Timeframes** : CRT D1 → entrée H1, CRT H4 → entrée M15, CRT H1 → entrée M5 (PDF CRT, page 10).
6. **Killzones** : la cassure arrive pendant l'ouverture de Londres (7h-10h UTC) ou de New York (12h-15h UTC).

TP unique : le premier niveau sur le chemin, en pratique le **milieu du range (CRM)**, ou le bout du range si le prix
l'a déjà dépassé.

## Ce que donne chaque règle (or)

- **Les cinq règles obligatoires en même temps : aucun trade sur l'année**, en D1 comme en H4. Elles sont trop rarement
  réunies d'un coup, du moins telles que je les ai codées (lui les juge à l'œil).
- **Killzone** : la règle qui compte le plus. Entrer pendant l'ouverture de Londres ou de New York fait passer le CRT
  Daily de 54 % à **76 % de gagnants**.
- **Biais top-down** et **confirmation LTF** : ajoutées à la killzone, elles montent encore le taux de gagnants
  (jusqu'à 78-100 %), mais il ne reste que 6 à 9 trades par an.
- **Niveau clé** et **premium / discount** : n'améliorent pas les résultats sur cette année ; le niveau clé est rare
  (18 % des CRT Daily se forment sur un niveau frais).
- **Entrée sur zone** (ordre limite) : SL très serré, donc moins de gagnants avec un seul TP (moins de 50 %).
  L'entrée au marché sur la cassure est celle qui donne la majorité de gagnants.

## Les ajouts de la vidéo SMC (Casper)

- **Entrée OTE** (ordre limite entre 0,62 et 0,786 de Fibonacci sur la jambe de cassure, SL sur le point protégé,
  TP sur la liquidité externe) : beaucoup de signaux ne sont jamais déclenchés (le prix ne revient pas assez), et
  ceux qui le sont gagnent moins souvent (35 à 55 %) qu'une entrée au marché. En D1 → H1 sans filtre, l'OTE 0,5 donne
  pourtant le meilleur gain total (+11,5 R, 24 trades, 50 % de gagnants) : intéressant pour qui accepte un gagnant sur deux.
- **Pas de range** (pas deux CHoCH d'affilée) : avec la killzone, monte le taux de gagnants en D1 → H1 (82 % au lieu
  de 76 %) mais retire 6 trades sur 17 ; neutre en H4 → M15.
- **Pas de liquidité contre** (equal highs / lows juste derrière l'entrée) : aucun effet, ou légèrement négatif.

Les trois sont disponibles en option (`regles.pas_de_range`, `regles.liquidite_contre`, `entree.mode: "ote"`) et les
deux filtres apparaissent dans la checklist de chaque signal.

## Les autres idées de la vidéo SMC (testées le 9 décembre)

- **Entrée sur l'imbalance** : après la cassure H1, ordre limite sur le bord du dernier FVG laissé par l'impulsion,
  SL au-delà du point protégé.
- **TP sur la liquidité externe** : le plus proche des anciens creux (vente) / sommets (achat) pas encore balayés.
- **TP sur les equal highs / equal lows** : quasiment jamais présents sur l'or en H1 / M15 (moins de 10 % des
  trades), donc sans effet mesurable.

Résultat : **entrée sur l'imbalance + TP sur la liquidité externe, sur un CRT Daily, sans killzone** donne 13 trades,
77 % de gagnants, +0,55 R par trade, au pire −1 R, positif sur les deux moitiés de l'année. Ce sont en partie d'autres
trades que ceux de la killzone : **les deux déclencheurs ensemble** (un seul trade par CRT, le premier qui entre)
donnent **24 trades, 79 % de gagnants, +12,9 R sur l'année**, au pire −3 R. C'est le nouveau réglage par défaut.
En H4 → M15, l'entrée sur l'imbalance est autour de zéro : non activée.

## Plus de trades (9 décembre)

Sur l'or, le bot prend en tout environ 51 trades par an (D1 + H4), avec 71 % de gagnants. Pistes testées pour en
prendre plus :
- **CRT à plusieurs bougies** (une grande bougie, jusqu'à 3 petites bougies dedans, puis le balayage, PDF page 21) :
  **61 trades, 70 % de gagnants, +19 R**, au pire −3 R ; stable sur les deux moitiés de l'année. **Retenu.**
- Killzones élargies (6h-11h, 12h-17h UTC) : 64 trades mais 66 % de gagnants et moins de gains. Non retenu.
- Ajouter la session asiatique : 94 trades mais 49 % de gagnants, perdant. Non retenu.
- Entrée sur l'imbalance aussi en H4 : 91 trades, 57 % de gagnants, gains en baisse. Non retenu.
- Fenêtre d'entrée de deux bougies au lieu d'une : 56 trades, 68 % de gagnants. Non retenu.
- CRT H4 → entrée H1 : presque aucun trade.

## Réglage par défaut (or)

Trois déclencheurs : CRT D1 → cassure H1 en killzone (au marché) ; CRT D1 → ordre limite sur l'imbalance H1 (TP sur
la liquidité externe) ; CRT H4 → cassure M15 en killzone. Les autres règles sont affichées dans chaque signal sous
forme de checklist (✅ / ❌) avec une note.

- **CRT D1 → entrée H1** : 17 trades sur l'année, **76 % de gagnants**, +0,42 R par trade, plus forte baisse −2 R.
  Positif sur les deux moitiés de l'année.
- **CRT H4 → entrée M15** : 27 trades, **63 % de gagnants**, +0,14 R par trade, plus forte baisse −2 R.
- **CRT H1 → entrée M5** : codé mais pas encore testé : l'API de Deriv limite le téléchargement de l'historique M5
  (« rate limit »). Désactivé par défaut.

Ensemble : environ 44 trades par an sur l'or, près de 7 sur 10 gagnants. La note (C, B, A, A+) n'est pas encore
validée : sur si peu de trades, une meilleure note ne donne pas clairement plus de gagnants.

## À lire avant de trader

- **Un an de données et quelques dizaines de trades** : ces chiffres montrent que la méthode tient la route sur l'or,
  pas qu'elle gagnera à coup sûr. Le taux de gagnants réel sera probablement plus bas.
- J'ai comparé beaucoup de combinaisons sur les mêmes données. La killzone a été retenue parce qu'elle vient de sa
  méthode et qu'elle améliore les résultats sur les deux unités de temps et les deux moitiés de l'année.
- Avec un seul TP proche, le gain moyen par trade gagnant est d'environ 1 R : la méthode ne gagne que si le taux de
  gagnants reste au-dessus de 50 %. Suivre les signaux quelques semaines sur un compte démo avant d'y mettre de l'argent.
