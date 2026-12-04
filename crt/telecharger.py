"""Télécharge l'historique Deriv dans data/ pour le backtest.

    python -m crt.telecharger                      # marchés et unités de config.json, 2 ans
    python -m crt.telecharger --jours 365 --unites D1 H4 H1 M15
"""
from __future__ import annotations

import argparse
import logging
import time

from .config import charger
from .data import ecrire_cache, telecharger, terminees

log = logging.getLogger("crt.telecharger")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    cfg = charger()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--jours", type=int, default=cfg["backtest"]["jours"])
    ap.add_argument("--unites", nargs="+", default=["D1", "H4", "H1", "M15", "M5"])
    ap.add_argument("--dossier", default="data")
    a = ap.parse_args()
    depuis = int(time.time()) - a.jours * 86400
    for nom, code in cfg["marches"].items():
        for u in a.unites:
            df = None
            for essai in range(1, 5):                       # l'API refuse parfois une connexion : on réessaie
                try:
                    df = terminees(telecharger(code, u, depuis=depuis), u)
                    break
                except Exception as e:  # noqa: BLE001
                    log.warning("%s %s : essai %d raté (%s)", nom, u, essai, e)
                    time.sleep(5 * essai)
            if df is None:
                log.error("%s %s : abandon", nom, u)
                continue
            p = ecrire_cache(a.dossier, code, u, df)
            log.info("%s %s : %d bougies -> %s", nom, u, len(df), p)


if __name__ == "__main__":
    main()
