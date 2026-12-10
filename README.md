# CRT — bot de signaux Candle Range Theory

Bot de **signaux sur l'or** (XAU/USD, données Deriv) basé sur la méthode **CRT** de Civ Money Maker (PDF « CRT Concept » et livre
« How to become a Money Maker »). Il **ne prend aucune position** : il analyse les marchés et t'envoie sur Telegram :

1. 🟡 une **alerte** dès qu'un CRT se forme en Daily (sens attendu, CRH / CRM / CRL, graphique) ;
2. 🔴🟢 le **signal d'entrée** quand la cassure de structure arrive en LTF pendant une killzone : entrée, SL,
   **un seul TP**, la checklist des règles de sa méthode (✅ / ❌) avec une note, et le graphique (style TradingView).

C'est toi qui décides de trader. Résultats du backtest : **[resultats/RAPPORT.md](resultats/RAPPORT.md)**.

![Exemple de signal](resultats/exemples/achat_20261126.png)

---

## La stratégie, telle qu'elle est codée

**Les timeframes** (PDF CRT, page 10) : CRT Daily → entrée H1, CRT 4H → entrée M15, CRT 1H → entrée M5.

**1. Le CRT** (PDF, pages 3 à 5 et 21) — sur deux bougies terminées, ou une grande bougie suivie de 1 à 3 petites
bougies restées dans son range :
- la bougie 2 (la « TS ») dépasse le **haut (CRH)** ou le **bas (CRL)** de la bougie 1 avec sa **mèche** ;
- puis elle **clôture à l'intérieur** du range de la bougie 1. Si son corps clôture au-delà : CRT invalide.
- Balayage du haut → **VENTE** ; balayage du bas → **ACHAT**.

**2. L'entrée** — on descend sur l'unité d'entrée :
- on attend une **cassure de structure (CHoCH)** dans le sens du trade : une clôture sous le dernier creux confirmé
  (vente) ou au-dessus du dernier sommet (achat) ;
- la cassure doit arriver pendant une **killzone** : ouverture de Londres (7h-10h UTC) ou de New York (12h-15h UTC) ;
- **entrée au marché** à la clôture de la bougie de cassure, **SL** juste au-delà du sommet (ou du creux) de la jambe ;
- **un seul TP** : le premier niveau sur le chemin, en pratique le **milieu du range (CRM)** ;
- pas de signal si le prix repasse au-delà de la mèche de la TS (CRT invalidé) ou si le R:R est sous 0,5.

**3. La checklist** (livre « Money Maker » et PDF, pages 26 à 31) — affichée dans chaque signal, chaque ligne peut
être rendue obligatoire dans `config.json` (`regles`) :
- **niveau clé** : la TS a réagi sur un niveau frais de l'unité du CRT ou de l'unité supérieure : Money Maker Zone /
  order block valide (a cassé la structure et laissé une imbalance), ancien sommet ou creux non balayé, niveau MSNR
  (QM, Classic A / V) ;
- **biais top-down** : la tendance de l'unité supérieure (W1, D1 ou H4) va dans le même sens ;
- **confirmation LTF** : avant la cassure, le prix a pris de la liquidité puis l'impulsion a laissé une imbalance ;
- **premium / discount** : vente dans la moitié haute du range, achat dans la moitié basse ;
- **pas de range** : pas deux CHoCH d'affilée sur l'unité d'entrée (marché indécis) ;
- **pas de liquidité contre** : pas d'equal highs / lows non balayés juste derrière l'entrée (le prix irait les
  chercher en touchant le SL).

**Second déclencheur sur le CRT Daily** (vidéo SMC) : après la cassure H1, **ordre limite sur l'imbalance** laissée par
l'impulsion, SL au-delà du point protégé, **TP sur la liquidité externe** (le plus proche des anciens creux / sommets
pas encore balayés), sans condition de killzone. Le bot n'envoie qu'un signal par CRT : le premier déclencheur qui
se présente. Au backtest, les deux ensemble : 24 trades sur un an d'or, 79 % de gagnants.

Pourquoi seule la killzone est obligatoire : avec les cinq règles exigées en même temps, il ne reste **aucun trade**
sur un an d'or. Voir [resultats/RAPPORT.md](resultats/RAPPORT.md).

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

## Trading automatique sur un compte démo (sans MT5, PC éteint)

Comme Trenbot : **Cloudflare** sert d'horloge, **GitHub** fait le travail, tu pilotes depuis **Telegram**.

- Toutes les 5 minutes, Cloudflare réveille GitHub. GitHub analyse l'or, envoie les signaux, lit tes commandes et passe
  les ordres sur ton **compte démo Deriv** (contrats *multipliers* sur l'or, avec SL et TP gérés par Deriv).
- Commandes, depuis ta discussion avec le bot : **`/demarrer`**, **`/arreter`**, **`/etat`** (réponse en 5 minutes au plus).
  Arrêté au premier lancement ; les signaux émis avant `/demarrer` ne sont jamais pris.
- Taille : perte au SL = **1 %** du solde (`execution.risque_pct`). Mise et multiplicateur sont calculés pour que le SL
  et le TP tombent sur les niveaux de la stratégie (vérifié sur les devis réels de Deriv, commission comprise).
- Entrée au marché : prise si le signal a moins de 30 minutes et que le prix n'est pas parti de plus de 0,5 R.
- Ordre limite (imbalance) : Deriv n'en propose pas sur les multipliers ; le bot surveille les bougies M1 et entre dès
  que le prix touche le niveau. Annulé si le prix atteint d'abord le milieu du range, ou à l'expiration.
- Tu reçois un message à chaque position prise ou sautée (avec la raison), et à chaque fermeture (TP / SL, résultat, solde).
- **Sécurité** : le bot n'accepte qu'une connexion *démo* de Deriv. Il refuse de se lancer sur un compte réel.
- Limite des multipliers : même au plus petit multiplicateur (x100), Deriv coupe la position si l'or bouge d'environ
  1 % contre toi. Les signaux dont le SL est plus loin sont sautés (environ 1 sur 6 au backtest).

### Mise en place

1. **Un bot Telegram rien que pour le CRT** (@BotFather → `/newbot`). Ne réutilise pas celui de TrenBot : deux robots
   ne peuvent pas lire les commandes d'un même bot. Ouvre-le, appuie sur **Démarrer**, et récupère ton identifiant
   de discussion (`https://api.telegram.org/bot<JETON>/getUpdates`, nombre après `"chat":{"id":`).
2. **Deriv** : dans ton espace Deriv, crée (ou vérifie) ton **compte démo Options**. Sur **developers.deriv.com**,
   enregistre une application (tu obtiens un **App ID**), puis crée un **jeton personnel** (PAT) avec le droit **trade**.
3. **GitHub** (dépôt CRT → Settings → Secrets and variables → Actions) : `TELEGRAM_TOKEN`, `TELEGRAM_CHAT_ID`,
   `DERIV_TOKEN` (le jeton personnel), `DERIV_APP_ID`. Si tu as plusieurs comptes démo : `DERIV_COMPTE` (son identifiant).
4. **Cloudflare** (dash.cloudflare.com → Workers & Pages → Create → Worker, nom `crt-horloge`) : colle
   `cloudflare/worker.js`, **Deploy**. Secrets : `GITHUB_TOKEN` (jeton GitHub *fine-grained*, dépôt CRT, droit
   **Actions : lecture et écriture**), `TELEGRAM_TOKEN`, `TELEGRAM_CHAT_ID`. Déclencheur Cron : `1-59/5 * * * *`.
5. **Essai** : ouvre `https://crt-horloge.<ton-sous-domaine>.workers.dev/test?cle=<TELEGRAM_CHAT_ID>`. Tu dois recevoir
   « Horloge CRT branchée ». Puis envoie **`/etat`** au bot : il doit afficher ton compte démo et son solde.
6. Envoie **`/demarrer`**.

## Backtest

```bash
python -m crt.telecharger                    # télécharge l'historique Deriv dans data/ (≈ 1 an maximum)
python -m crt.backtest                       # réglages de config.json
python -m crt.backtest --regles              # toutes les combinaisons des règles -> resultats/regles_*.csv
python -m crt.backtest --variantes           # autres variantes (entrée, TP...) -> resultats/variantes_*.csv
python -m crt.backtest --graphiques 10       # dessine les 10 derniers trades dans graphiques/
```
Le workflow **donnees** télécharge aussi l'historique chaque lundi sur la branche `donnees`
(`git fetch origin donnees && git archive origin/donnees data | tar -x`).

---

## Réglages (`config.json`, facultatif)

Crée `config.json` à la racine avec seulement ce que tu veux changer. Exemple :

```json
{
 "setups": [{"htf": "D1", "ltf": "H1"}],
 "regles": {"biais": true, "confirmation_ltf": true}
}
```

| Clé | Par défaut | Rôle |
|---|---|---|
| `setups` | D1 → H1 (killzone), D1 → H1 (imbalance), H4 → M15 | unité du CRT → unité d'entrée ; un setup peut avoir ses propres `reglages` |
| `regles` | killzone seule obligatoire | `true` = règle exigée, `false` = seulement affichée dans la checklist |
| `crt.regle` | `"cloture"` | `"cloture"` : la clôture de la TS revient dans le range ; `"corps"` : tout le corps |
| `crt.bougies_internes_max` | `3` | petites bougies tolérées dans la bougie de référence avant le balayage (CRT à plusieurs bougies, PDF page 21) |
| `entree.mode` | `"choch"` | `"choch"` (au marché à la cassure), `"fvg"` (ordre limite sur l'imbalance), `"zone"` (ordre limite sur la zone), `"ote"` (ordre limite au Fibonacci de la jambe) ou `"ouverture"` |
| `entree.ote_niveau` | `0.62` | niveau de Fibonacci de l'ordre en mode `"ote"` (zone OTE : 0,62 – 0,786) |
| `entree.rr_min` | `0.5` | R:R minimal jusqu'au TP |
| `gestion.tp` | `"premier"` | TP unique : `"premier"` (premier niveau sur le chemin), `"crm"` (milieu du range), `"externe"` (liquidité externe) ou `"egaux"` (equal highs / lows) |
| `alerte_setup` | `["D1"]` | unités dont on annonce le CRT dès qu'il se forme |


---

## Organisation du code

```
bot.py               passages, messages Telegram, mémoire des signaux déjà envoyés (etat.json)
crt/strategie.py     détection du CRT, confluences, entrée CHoCH, simulation d'un trade
crt/structure.py     pivots, tendance (BOS), dealing range premium / discount, ATR
crt/niveaux.py       niveaux clés : Money Maker Zones valides, liquidité, MSNR (QM, Classic A / V)
crt/data.py          bougies Deriv (API publique, aucun compte)
crt/backtest.py      backtest et comparaison de variantes
crt/graphique.py     graphique d'un signal
crt/notifier.py      envoi Telegram (texte et photo)
crt/execution.py     ordres sur le compte démo Deriv (multipliers), calcul de la mise et du SL / TP
crt/automate.py      commandes Telegram, exécution des signaux, ordres limites, suivi des positions
cloudflare/worker.js horloge : réveille GitHub toutes les 5 minutes
crt/config.py        réglages par défaut
```

*Ceci n'est pas un conseil en investissement. Le trading comporte un risque de perte en capital.*
