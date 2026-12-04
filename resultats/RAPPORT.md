# Rapport de backtest — CRT sur l'or (XAU/USD, Deriv)

Période : **déc. 2025 → déc. 2026** (environ un an : c'est tout l'historique que l'API publique de Deriv fournit).
Commande : `python -m crt.backtest --variantes`. Détail : `variantes_frxXAUUSD.csv` (360 combinaisons), `trades_frxXAUUSD_D1_H1.csv`.

Hypothèses prudentes : spread de 0,4 $ par trade ; si le SL et un TP sont touchés dans la même bougie, on compte le SL ;
sortie au prix après 5 bougies htf ; les pivots ne sont utilisés qu'une fois confirmés (aucun regard vers le futur).
1 R = la distance entre l'entrée et le SL.

## Réglage retenu : CRT Daily → entrée H1 sur cassure de structure (CHoCH)

87 CRT Daily détectés ; 34 donnent une entrée (les autres : 28 invalidés avant l'entrée, 19 R:R trop faible, 5 ratés, 1 sans cassure).

| Gestion | Trades | Gagnants | R moyen | R total | Profit factor | Drawdown | R moyen 1re moitié | R moyen 2e moitié |
|---|---|---|---|---|---|---|---|---|
| Tout au TP1 (CRM) | 34 | 64,7 % | +0,20 | +6,6 | 1,55 | −3,7 R | +0,28 | +0,11 |
| Tout au TP2 (CRL / CRH) | 34 | 47,1 % | +0,34 | +11,6 | 1,65 | −6,1 R | +0,02 | +0,66 |
| Moitié TP1, SL au prix d'entrée, reste au TP2 | 34 | 64,7 % | +0,13 | +4,3 | 1,36 | −4,5 R | +0,24 | +0,02 |

Avec la confluence **tendance D1 obligatoire** (loi des 80/20 du livre) : 22 trades, TP2 : 50 % de gagnants,
**+0,44 R** en moyenne, drawdown −4 R, positif sur les deux moitiés (+0,28 / +0,64).

## Ce qui ne marche pas (ou pas encore)

- **CRT Daily → entrée H4** : presque aucune entrée (1 sur 87). Le H4 est trop lent : le prix invalide le CRT ou atteint
  l'objectif avant qu'une cassure de structure H4 se forme. C'est cohérent avec son PDF, qui associe le Daily au 1h / 30m.
- **CRT H4 → entrée M15** : autour de zéro selon les variantes (−0,13 à +0,05 R par trade). Non activé par défaut.
- **Entrée à l'ouverture de la bougie 3** (sans attendre la cassure) : positive en D1 → H1 (+0,17 R au TP2) mais négative
  sur la première moitié de l'année. L'entrée sur CHoCH est meilleure et plus stable.
- **SL au-delà de la mèche de la TS** au lieu du dernier sommet H1 : le R:R devient trop faible, résultats négatifs.

## À lire avant de trader

- **34 trades, c'est peu.** Un an de données ne suffit pas pour conclure. Ces chiffres montrent que l'idée n'est pas
  absurde, pas qu'elle est rentable à coup sûr.
- **J'ai comparé 360 variantes** sur les mêmes données : la meilleure paraît toujours meilleure qu'elle ne l'est.
  C'est pour ça que le réglage par défaut n'est pas la variante en tête du classement, mais celle qui est
  la plus proche du PDF et qui reste positive sur les deux moitiés de l'année.
- Avant de mettre de l'argent : laisser tourner le bot quelques semaines et noter ce que donnent les signaux (compte démo).
- Relancer le backtest de temps en temps (`donnees` télécharge un historique frais chaque lundi).

## Exemples (graphiques produits par le bot)

![Achat du 26/11/2026](exemples/achat_20261126.png)
![Vente du 19/10/2026](exemples/vente_20261019.png)
![Perte du 01/10/2026](exemples/perte_20261001.png)
