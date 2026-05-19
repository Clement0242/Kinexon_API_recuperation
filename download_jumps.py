#!/usr/bin/env python3
"""
download_jumps.py

Télécharge les événements de saut depuis l'API Kinexon pour chaque
joueur × session des matchs déjà présents dans kalman_output/.

Sortie : sessions/jumps/{session_id}.csv
Colonnes : session, player_id, full_name, timestamp_ms, height_m

Usage :
    python download_jumps.py
    python download_jumps.py --min-height 0.40   # seuil en m (défaut)
    python download_jumps.py --force              # re-télécharge tout
"""

from __future__ import annotations

import argparse
import logging
import time
from pathlib import Path

import pandas as pd
import requests
from requests.auth import HTTPBasicAuth

from kinexon.config import Config, Group

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)

KALMAN_DIR  = Path("kalman_output")
OUTPUT_DIR  = Path("sessions/jumps")
CONFIG_PATH = "logs/api_keys.json"

# Seuils de hauteur par genre (les garçons sautent significativement plus haut)
MIN_HEIGHT_M = {"M": 0.40, "F": 0.20}


def get_sessions_players(min_height: float) -> pd.DataFrame:
    """
    Parcourt les CSV Kalman pour extraire toutes les combinaisons
    session × player_id × full_name × genre.
    """
    rows = []
    for csv_path in sorted(KALMAN_DIR.rglob("*/positions/raw/Match/*.csv")):
        genre = "M" if "junior_m" in csv_path.parts else "F"
        try:
            df = pd.read_csv(csv_path, usecols=["session", "mapped id", "full name"], low_memory=False)
            for (session, pid, name), _ in df.groupby(["session", "mapped id", "full name"]):
                rows.append({"session": int(session), "player_id": int(pid), "full_name": name, "genre": genre})
        except Exception as exc:
            log.warning("Erreur lecture %s : %s", csv_path.name, exc)

    df_sp = pd.DataFrame(rows).drop_duplicates(subset=["session", "player_id"])
    log.info("%d combinaisons session × joueur trouvées.", len(df_sp))
    return df_sp


def fetch_player_jumps(
    session: requests.Session,
    base_url: str,
    api_key: str,
    session_id: int,
    player_id: int,
) -> list[dict] | None:
    """Appelle l'API sauts pour un joueur/session. Retourne None si erreur."""
    url = (
        f"{base_url}/public/v1/events/jump"
        f"/player/{player_id}/session/{session_id}"
        f"?apiKey={api_key}"
    )
    try:
        resp = session.get(url, timeout=30)
    except requests.RequestException as exc:
        log.warning("Réseau — session %s joueur %s : %s", session_id, player_id, exc)
        return None

    if resp.status_code == 404:
        return []   # pas de sauts = liste vide, pas une erreur
    if resp.status_code != 200:
        log.warning("HTTP %s — session %s joueur %s", resp.status_code, session_id, player_id)
        return None

    try:
        return resp.json()
    except Exception as exc:
        log.warning("JSON invalide — session %s joueur %s : %s", session_id, player_id, exc)
        return None


def download_all(config: Config, force: bool) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    df_sp = get_sessions_players(0.0)   # on filtre par genre ci-dessous

    auth = HTTPBasicAuth(config.auth_username, config.auth_password)

    with requests.Session() as http:
        http.auth = auth

        for session_id, grp in df_sp.groupby("session"):
            out_path = OUTPUT_DIR / f"{session_id}.csv"
            if out_path.exists() and not force:
                log.debug("Session %s déjà téléchargée, ignorée.", session_id)
                continue

            genre   = grp["genre"].iloc[0]
            group   = Group.JUNIOR_M if genre == "M" else Group.JUNIOR_F
            api_key = config.api_key(group)
            min_height = MIN_HEIGHT_M[genre]

            session_rows = []
            for _, row in grp.iterrows():
                player_id = int(row["player_id"])
                full_name = row["full_name"]

                jumps = fetch_player_jumps(
                    http, config.base_url, api_key, session_id, player_id
                )
                if jumps is None:
                    continue
                if not jumps:
                    log.debug("  Aucun saut — session %s joueur %s", session_id, player_id)
                    continue

                for j in jumps:
                    height = float(j.get("height") or 0.0)
                    ts     = int(j.get("timestamp_ms") or 0)
                    if height >= min_height:
                        session_rows.append({
                            "session":      session_id,
                            "player_id":    player_id,
                            "full_name":    full_name,
                            "timestamp_ms": int(ts),
                            "height_m":     round(float(height), 4),
                        })

                time.sleep(0.05)   # politesse API

            if session_rows:
                df_out = pd.DataFrame(session_rows)
                df_out.to_csv(out_path, index=False)
                log.info(
                    "Session %s → %d sauts (≥ %.2f m) pour %d joueurs",
                    session_id, len(session_rows), min_height, grp["player_id"].nunique(),
                )
            else:
                log.info("Session %s → aucun saut retenu (≥ %.2f m).", session_id, min_height)
                # Fichier vide pour marquer la session comme traitée
                pd.DataFrame(columns=["session","player_id","full_name","timestamp_ms","height_m"]).to_csv(out_path, index=False)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Téléchargement des sauts Kinexon. Seuils : garcons=0.40m, filles=0.25m."
    )
    parser.add_argument("--force", action="store_true",
                        help="Re-télécharge les sessions déjà présentes.")
    parser.add_argument("--config", default=CONFIG_PATH, metavar="FILE")
    args = parser.parse_args()

    try:
        config = Config.from_file(args.config)
    except (FileNotFoundError, KeyError) as exc:
        log.error("Config introuvable : %s", exc)
        raise SystemExit(1)

    log.info("Seuils : garcons >= %.2f m | filles >= %.2f m", MIN_HEIGHT_M["M"], MIN_HEIGHT_M["F"])
    download_all(config, args.force)
    log.info("Terminé. Sauts dans %s/", OUTPUT_DIR)


if __name__ == "__main__":
    main()
