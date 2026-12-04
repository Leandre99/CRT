# Rapport de backtest — CRT Daily

Période : **déc. 2025 → déc. 2026** (environ un an : c'est tout l'historique que l'API publique de Deriv fournit).
Commandes : `python -m crt.backtest --variantes` et le script de comparaison des marchés (`comparaison_marches_D1.csv`).

Hypothèses prudentes : spread déduit à chaque trade (0,4 $ sur l'or, 20 $ sur le BTC, 3 % de l'ATR ailleurs) ;
si le SL et une cible sont touchés dans la même bougie, on compte le SL ; un ordre limite n'est compté que si le prix
revient vraiment sur la zone ; sortie au prix après 5 jours ; aucune règle ne regarde le futur.
1 R = la distance entre l'entrée et le SL : avec un risque fixe par trade (par exemple 1 % du compte), +1 R = +1 %.

## Réglage retenu (or)

**CRT Daily → entrée H1 sur la zone** (safe entry du livre) :
1. le CRT Daily se forme (la TS balaie le haut ou le bas de la veille et clôture dans son range) ;
2. en H1, on attend la cassure de structure (CHoCH) dans le sens du trade ;
3. on place un **ordre limite** sur la zone H1 qui a fait la cassure (la bougie qui a manipulé ou pris la liquidité),
   **SL à quelques pips au-delà de la zone** ;
4. les TP sont des **niveaux du graphique** : TP1 la liquidité H1, TP2 le CRM, TP3 le bout du range (CRL / CRH) ou la
   liquidité Daily ; **sortie conseillée : TP3**.

Sur l'année : 50 signaux, dont **23 ordres déclenchés** (les 27 autres : le prix n'est pas revenu sur la zone, aucune perte).
Avec sortie au TP3 : **35 % de gagnants, +1,41 R par trade en moyenne, +32 R sur l'année**, plus forte baisse −4 R,
au plus 5 pertes d'affilée. Positif sur les deux moitiés de l'année (+1,45 R puis +1,38 R par trade).

Les autres sorties sur les mêmes trades : TP1 seul +0,07 R par trade (le TP1 est trop proche) ; TP2 +0,44 R ;
bout du range (TP2 du PDF) +1,05 R ; une part à chaque TP +0,35 R. Rester jusqu'au TP3 est nettement le meilleur.

## Pourquoi H1 et pas M15

L'entrée en M15 marche aussi sur l'or (+0,61 R par trade, +29 R sur l'année avec 48 trades), mais le SL est si serré
que le bruit le touche souvent : 19 % de gagnants seulement, jusqu'à 11 pertes d'affilée et une baisse de −11 R.
En H1 : un gain total équivalent, avec deux fois moins de trades, trois fois moins de baisse et deux fois plus de gagnants.
Le PDF CRT associe d'ailleurs le CRT Daily à une entrée en 1h (page 10). Pour passer en M15 :
`"setups": [{"htf": "D1", "ltf": "M15"}]` dans `config.json`.

## Les autres marchés (mêmes réglages)

| Marché | Trades | Gagnants | R par trade | R sur l'année |
|---|---|---|---|---|
| **Or** | 23 | 35 % | +1,41 | **+32,4** |
| Volatility 10 | 15 | 33 % | +1,22 | +18,4 |
| Volatility 50 (1s) | 15 | 33 % | +0,92 | +13,9 |
| Volatility 25 | 20 | 35 % | +0,57 | +11,3 (négatif sur la 2e moitié) |
| Volatility 50 | 19 | 26 % | +0,19 | +3,6 |
| Volatility 100 (1s) | 19 | 16 % | −0,20 | −3,7 |
| Volatility 10 (1s) | 20 | 20 % | −0,25 | −5,1 |
| Volatility 75 | 23 | 13 % | −0,29 | −6,6 |
| BTC/USD | 20 | 5 % | −0,48 | −9,6 |
| Step Index | 24 | 13 % | −0,48 | −11,5 |
| Volatility 25 (1s) | 22 | 9 % | −0,67 | −14,8 |
| Volatility 100 | 16 | 0 % | −1,00 | −16,0 |

(Volatility 15 (1s) et 75 (1s) : données incomplètes au premier téléchargement.)

Lecture : sur les indices synthétiques, les résultats partent dans tous les sens, comme attendu sur des prix générés
par un algorithme. Quand on teste une douzaine de marchés, deux ou trois sortent positifs par hasard : Volatility 10 et
50 (1s) sont à surveiller, pas à trader sur cette seule base. Le BTC est négatif. **Seul l'or envoie des signaux par défaut**
(`signaux_marches` dans la config) ; tous les marchés restent dans le backtest de chaque semaine.

## À lire avant de trader

- **23 trades, c'est peu.** Un an de données ne suffit pas pour conclure : ces chiffres montrent que la méthode tient
  la route sur l'or, pas qu'elle gagnera à coup sûr.
- J'ai comparé beaucoup de variantes sur les mêmes données. Le réglage retenu suit la méthode de ses documents
  (zone, SL à quelques pips, TP sur les niveaux) et reste positif sur les deux moitiés de l'année, mais la vraie
  performance sera probablement plus faible que celle du backtest.
- 35 % de gagnants veut dire **deux trades sur trois perdants** : la méthode ne gagne que parce que les gains sont
  4 à 9 fois plus grands que les pertes. Il faut tenir le plan jusqu'au TP3 et risquer peu par trade.
- Avant d'y mettre de l'argent : suivre les signaux quelques semaines sur un compte démo.

## Exemples (graphiques produits par le bot)

![Achat du 26/11/2026](exemples/achat_20261126.png)
![Vente du 19/10/2026](exemples/vente_20261019.png)
![Perte du 01/12/2026](exemples/perte_20261201.png)
