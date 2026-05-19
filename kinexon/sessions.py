"""Récupération de la liste des sessions et des phases depuis l'API Kinexon."""

from __future__ import annotations

import logging
from datetime import timedelta

import pandas as pd

from .client import KinexonClient
from .config import Config, Group

logger = logging.getLogger(__name__)

# Normalisation des noms de phases saisis manuellement dans Kinexon
PHASE_MAPPING: dict[str, str] = {
    "Warm-up": "Warm-up",
    "Warm up": "Warm-up",
    "Warm-up ": "Warm-up",
    "Warm up ": "Warm-up",
    "1e quart temps": "1st quarter",
    "1e quart-temps": "1st quarter",
    "1er QT": "1st quarter",
    "1er QT ": "1st quarter",
    "1er quart temps": "1st quarter",
    "1er quart-temps": "1st quarter",
    "1e quart temps ": "1st quarter",
    "1e quart-temps ": "1st quarter",
    "1er Quart Temps": "1st quarter",
    "1e qtemps": "1st quarter",
    "1 qt": "1st quarter",
    "2e quart temps": "2nd quarter",
    "2e quart-temps": "2nd quarter",
    "2eme quart temps": "2nd quarter",
    "2ème QT": "2nd quarter",
    "2e  quart-temps": "2nd quarter",
    "2e quart temps ": "2nd quarter",
    "2e quart tempa": "2nd quarter",
    "2e quart-temps ": "2nd quarter",
    "2nd quart temps": "2nd quarter",
    "2ème QT ": "2nd quarter",
    "2e qtemps": "2nd quarter",
    "2 qt": "2nd quarter",
    "3e quart temps": "3rd quarter",
    "3e quart-temps": "3rd quarter",
    "3eme quart temps": "3rd quarter",
    "3ème QT": "3rd quarter",
    "3ème Quart Temps": "3rd quarter",
    "3e quart temps ": "3rd quarter",
    "3e quart-temps ": "3rd quarter",
    "3ème QT ": "3rd quarter",
    "3e qtemps": "3rd quarter",
    "3 qt": "3rd quarter",
    "4e quart temps": "4th quarter",
    "4e quart-temps": "4th quarter",
    "4eme quart temps": "4th quarter",
    "4ème QT": "4th quarter",
    "4ème Quart Temps": "4th quarter",
    "4e quart temps ": "4th quarter",
    "4e quart-temps ": "4th quarter",
    "4ème QT ": "4th quarter",
    "4e qtemps": "4th quarter",
    "4 qt": "4th quarter",
    "Half-time": "Half-time",
    "Half time": "Half-time",
    "Halftime": "Half-time",
    "Half-time ": "Half-time",
    "Half time ": "Half-time",
    "Halftime ": "Half-time",
    "Mi-temps": "Half-time",
    "Mi-temps ": "Half-time",
}


def _apply_timezone_offset(df: pd.DataFrame, group: Group) -> pd.DataFrame:
    """Corrige le décalage horaire des phases selon le groupe et l'ID session.

    Les données Kinexon sont stockées en UTC. Les corrections ci-dessous
    ont été déterminées empiriquement pour correspondre à l'heure locale
    (heure française / heure d'été).
    """
    if df.empty:
        return df

    sid = df["session"]

    if group == Group.JUNIOR_F:
        # Base +1h, sauf sessions > 500 (0h net) et sessions < 100 (+2h net)
        offset = pd.Series(timedelta(hours=1), index=df.index)
        offset[sid < 100] = timedelta(hours=2)
        offset[sid > 500] = timedelta(hours=0)

    else:  # JUNIOR_M
        # Base +1h ; sessions 29–99 → +2h ; sessions > 500 → +2h ; sessions < 29 → +1h
        offset = pd.Series(timedelta(hours=1), index=df.index)
        offset[(sid >= 29) & (sid < 100)] = timedelta(hours=2)
        offset[sid > 500] = timedelta(hours=2)
        offset[sid < 29] = timedelta(hours=1)

    df = df.copy()
    df["debut"] = df["debut"] + offset
    df["fin"] = df["fin"] + offset
    return df


def fetch_sessions_and_phases(
    client: KinexonClient,
    group: Group,
    date_min: str,
    date_max: str,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Interroge l'API pour récupérer les sessions et leurs phases.

    Args:
        client: instance KinexonClient.
        group: Group.JUNIOR_M ou Group.JUNIOR_F.
        date_min: date de début au format YYYY-MM-DD.
        date_max: date de fin au format YYYY-MM-DD.

    Returns:
        (df_sessions, df_phases) — DataFrames prêts à être sauvegardés.
    """
    config = client._config
    url = (
        f"{config.base_url}/public/v1/teams/1/sessions-and-phases"
        f"?min={date_min}&max={date_max}&apiKey={config.api_key(group)}"
    )

    try:
        response = client._session.get(url, headers={"accept": "application/json"}, timeout=30)
        response.raise_for_status()
        data = response.json()
    except Exception as exc:
        logger.error("Erreur lors de la récupération des sessions (%s) : %s", group.value, exc)
        return pd.DataFrame(), pd.DataFrame()

    if not data:
        logger.warning("Aucune session retournée pour %s entre %s et %s.", group.value, date_min, date_max)
        return pd.DataFrame(), pd.DataFrame()

    # --- Sessions ---
    df_sessions = pd.DataFrame(
        [{"id_session": s["session_id"], "type": s["type"]} for s in data]
    ).drop_duplicates()

    # --- Phases (uniquement pour les matchs) ---
    rows = []
    for session in data:
        if session["type"] != "Match":
            continue
        for phase in session.get("phases", []):
            rows.append({
                "session": session["session_id"],
                "phase": phase["description"],
                "debut": phase["start_phase"],
                "fin": phase["end_phase"],
            })

    if not rows:
        logger.info("Aucune phase de match trouvée pour %s.", group.value)
        return df_sessions, pd.DataFrame()

    df_phases = pd.DataFrame(rows)
    df_phases["phase"] = df_phases["phase"].map(PHASE_MAPPING).fillna(df_phases["phase"])
    df_phases["debut"] = pd.to_datetime(df_phases["debut"])
    df_phases["fin"] = pd.to_datetime(df_phases["fin"])

    unmapped = df_phases.loc[~df_phases["phase"].isin(PHASE_MAPPING.values()), "phase"].unique()
    if len(unmapped):
        logger.warning("Phases non reconnues (conservées telles quelles) : %s", list(unmapped))

    df_phases = _apply_timezone_offset(df_phases, group)

    return df_sessions, df_phases
