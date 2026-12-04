# CRT — bot de signaux Candle Range Theory

Bot de **signaux** (marchés Deriv : l'or, le BTC/USD et les indices de Trenbot) basé sur la méthode **CRT** de Civ Money Maker (PDF « CRT Concept » et livre
« How to become a Money Maker »). Il **ne prend aucune position** : il analyse les marchés et t'envoie sur Telegram :

1. 🟡 une **alerte** dès qu'un CRT se forme en Daily (sens attendu, CRH / CRM / CRL, graphique) ;
2. 🔴🟢 le **signal d'entrée** quand la cassure de structure arrive en H1 : un **ordre limite** sur la zone, le SL,
   les TP posés sur des niveaux du graphique (la sortie conseillée est marquée ⭐), les confluences et le graphique
   (dans le style des captures TradingView).

C'est toi qui décides de trader. Résultats du backtest : **[resultats/RAPPORT.md](resultats/RAPPORT.md)**.

![Exemple de signal](resultats/exemples/achat_20261126.png)

---

## La stratégie, telle qu'elle est codée

**1. Le CRT** (PDF, pages 3 à 5) — sur deux bougies Daily terminées :
- la bougie 2 (la « TS ») dépasse le **haut (CRH)** ou le **bas (CRL)** de la bougie 1 avec sa **mèche** ;
- puis elle **clôture à l'intérieur** du range de la bougie 1. Si son corps clôture au-delà : CRT invalide.
- Balayage du haut → **VENTE** ; balayage du bas → **ACHAT**. Une bougie qui balaie les deux côtés est ignorée.

**2. L'entrée** (« safe entry » du livre, pages 22 à 27 et module 7) — on descend en H1 (PDF CRT page 10 :
CRT Daily → entrée 1h) :
- on attend, dans la journée qui suit la TS, une **cassure de structure H1 (CHoCH)** dans le sens du trade ;
- on repère la **zone** qui a fait la cassure : la bougie qui a manipulé ou pris la liquidité au sommet (vente) ou
  au creux (achat) de la jambe ;
- on place un **ordre limite** sur le bord de cette zone, **SL à quelques pips au-delà** ;
- l'ordre est annulé si le prix atteint le milieu du range sans revenir sur la zone, ou au bout d'un jour ;
- pas de signal si le prix repasse au-delà de la mèche de la TS (CRT invalidé) ou si le R:R jusqu'au bout du range est sous 1.

**Les TP** ne sont pas calculés en multiples du risque : ce sont des **niveaux du graphique**, du plus proche au plus loin :
la liquidité H1 (le bout de la jambe de cassure), le **CRM**, le **CRL / CRH** (bout du range), puis la liquidité Daily
au-delà du range. Le backtest conseille de **sortir au TP3** (`gestion.sortie`).

**3. Les confluences** (livre, modules 1 à 4) — affichées dans chaque signal, exigibles dans `config.json` :
- **tendance** : le trade va dans le sens de la tendance Daily (dernier BOS), la loi des 80/20 ;
- **premium / discount** : vente dans la moitié haute du dernier range Daily, achat dans la moitié basse ;
- **liquidité externe** : la TS a aussi pris un ancien sommet (ou creux) Daily.

---

## Mise en route

### 1. Telegram
1. Dans Telegram, ouvre **@BotFather**, envoie `/newbot`, choisis un nom et un identifiant finissant par `bot`.
2. Garde le **jeton** (`123456789:AAH...`) pour toi : il donne le contrôle du bot.
3. Ouvre ton nouveau bot et appuie sur **Démarrer**.
4. Sur ton PC : `python bot.py --telegram` et colle le jeton. Il trouve ta discussion, l'enregistre dans `config.json`
   (jamais envoyé sur GitHub) et t'envoie un message d'essai. Note le `telegram_chat_id` qu'il a écrit dans `config.json`.

Tu peux aussi réutiliser le bot Telegram de Trenbot (même jeton et même chat id) : les signaux arriveront au même endroit.

### 2. GitHub Actions (tourne tout seul, gratuit pour un dépôt public)
1. Dépôt → **Settings → Secrets and variables → Actions → New repository secret** :
   `TELEGRAM_TOKEN` (le jeton) et `TELEGRAM_CHAT_ID` (le chat id).
2. **Actions → signaux → Run workflow**, coche « Envoyer seulement un message d'essai » : tu dois recevoir un message.
3. C'est tout : le workflow `signaux` passe toutes les 15 minutes.
   GitHub lance les passages programmés de façon irrégulière : comme pour Trenbot, un worker Cloudflare peut servir
   d'horloge en appelant `POST /repos/Leandre99/CRT/actions/workflows/signaux.yml/dispatches`.

### 3. Sur ton PC (essais)
```bash
pip install -r requirements.txt
python bot.py --once          # un passage, n'envoie rien : affiche les CRT en cours
python bot.py --test          # message d'essai sur Telegram
python bot.py --continu       # tourne en continu (un passage par minute)
python -m unittest discover tests
```

---

## Backtest

```bash
python -m crt.telecharger                    # télécharge l'historique Deriv dans data/ (≈ 1 an maximum)
python -m crt.backtest                       # réglages de config.json
python -m crt.backtest --variantes           # compare 360 variantes -> resultats/variantes_*.csv
python -m crt.backtest --graphiques 10       # dessine les 10 derniers trades dans graphiques/
```
Le workflow **donnees** télécharge aussi l'historique chaque lundi sur la branche `donnees`
(`git fetch origin donnees && git archive origin/donnees data | tar -x`).

---

## Réglages (`config.json`, facultatif)

Crée `config.json` à la racine avec seulement ce que tu veux changer. Exemple :

```json
{
 "signaux_marches": ["Or", "Volatility 10"],
 "setups": [{"htf": "D1", "ltf": "M15"}],
 "filtres": {"obligatoires": ["tendance"]}
}
```

| Clé | Par défaut | Rôle |
|---|---|---|
| `marches` | or, BTC/USD, Step Index, Volatility… | nom affiché → code Deriv (tous backtestés chaque semaine) |
| `signaux_marches` | `["Or"]` | marchés qui envoient des signaux (liste vide = tous) |
| `setups` | `[{"htf": "D1", "ltf": "H1"}]` | unité du CRT → unité d'entrée |
| `crt.regle` | `"cloture"` | `"cloture"` : la clôture de la TS revient dans le range ; `"corps"` : tout le corps |
| `crt.bougies_internes_max` | `0` | petites bougies tolérées entre la référence et la TS (types de CRT, page 21) |
| `entree.mode` | `"zone"` | `"zone"` (ordre limite sur la zone après le CHoCH), `"choch"` (au marché à la cassure) ou `"ouverture"` (ouverture de la bougie 3) |
| `entree.zone_entree` | `"proximal"` | prix de l'ordre : bord de la zone (`"proximal"`) ou milieu (`"milieu"`) |
| `entree.sl` | `"ltf"` | `"ltf"` : quelques pips au-delà de la zone ; `"ts"` : mèche de la TS |
| `gestion.sortie` | `"tp3"` | TP conseillé (⭐) : `"tp1"`, `"tp2"`, `"tp3"`, `"fin_range"` ou `"echelle"` |
| `entree.fenetre` | `1` | l'entrée doit arriver dans les N bougies htf après la TS |
| `entree.rr_min` | `1.0` | R:R minimal jusqu'au TP2 |
| `filtres.obligatoires` | `[]` | parmi `"tendance"`, `"premium_discount"`, `"liquidite"` |
| `alerte_setup` | `true` | prévenir dès que le CRT se forme |

> ⚠️ Au backtest, seul l'or est positif de façon stable. Le BTC/USD est négatif et les indices synthétiques (prix
> générés par un algorithme, sans vraie liquidité) donnent des résultats dispersés autour de zéro : voir le rapport
> avant d'en ajouter un à `signaux_marches`.

---

## Organisation du code

```
bot.py               passages, messages Telegram, mémoire des signaux déjà envoyés (etat.json)
crt/strategie.py     détection du CRT, confluences, entrée CHoCH, simulation d'un trade
crt/structure.py     pivots, tendance (BOS), dealing range premium / discount, ATR
crt/data.py          bougies Deriv (API publique, aucun compte)
crt/backtest.py      backtest et comparaison de variantes
crt/graphique.py     graphique d'un signal
crt/notifier.py      envoi Telegram (texte et photo)
crt/config.py        réglages par défaut
```

*Ceci n'est pas un conseil en investissement. Le trading comporte un risque de perte en capital.*
