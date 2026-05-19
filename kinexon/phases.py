"""Annotation des phases de match sur les données de position."""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)

# Format des timestamps dans les fichiers de position Kinexon : "23.09.2023 15:32:21.650"
POSITION_DATE_FORMAT = "%d.%m.%Y %H:%M:%S.%f"

# Format ISO utilisé par pandas lors de la sauvegarde des phases en CSV
PHASES_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

# Décalages horaires testés lors de la détection automatique
_TZ_CANDIDATES = [0, -1, 1, -2, 2]


def load_phases(phases_csv: Path) -> pd.DataFrame:
    """Charge et prépare le fichier de phases."""
    df = pd.read_csv(phases_csv)
    if df.empty:
        return df

    df["debut"] = pd.to_datetime(df["debut"], format=PHASES_DATE_FORMAT, errors="coerce")
    df["fin"] = pd.to_datetime(df["fin"], format=PHASES_DATE_FORMAT, errors="coerce")
    df["session"] = df["session"].astype(int)

    invalid = df["debut"].isna() | df["fin"].isna()
    if invalid.any():
        logger.warning("%d lignes de phases avec des dates invalides ignorées.", invalid.sum())
        df = df[~invalid]

    return df


def _parse_timestamps(series: pd.Series) -> pd.Series:
    """Parse les timestamps des fichiers de position.

    Gère deux formats :
    - Format natif Kinexon : "23.09.2023 15:32:21.650"
    - Format ISO (fichiers re-sauvegardés par pandas) : "2025-04-18 17:35:41.115"
    """
    ts = pd.to_datetime(series, format=POSITION_DATE_FORMAT, errors="coerce")
    if ts.isna().any():
        ts_iso = pd.to_datetime(series, format="ISO8601", errors="coerce")
        ts = ts.fillna(ts_iso)
    return ts


def _count_phases_found(
    timestamps: pd.Series,
    session_phases: pd.DataFrame,
    offset: pd.Timedelta,
) -> int:
    """Compte combien de phases distinctes sont couvertes avec ce décalage."""
    found = set()
    for _, row in session_phases.iterrows():
        debut = row["debut"] + offset
        fin = row["fin"] + offset
        if ((timestamps >= debut) & (timestamps <= fin)).any():
            found.add(row["phase"])
    return len(found)


def _detect_tz_offset(
    timestamps: pd.Series,
    session_phases: pd.DataFrame,
    session_id: int,
) -> int:
    """Détecte automatiquement le décalage horaire optimal pour une session.

    On cherche le décalage (parmi 0, -1, +1, -2, +2 heures) qui permet de
    retrouver le plus de phases distinctes dans les données de position.
    Si 0h fonctionne (toutes les phases trouvées), on s'arrête immédiatement.
    """
    expected = session_phases["phase"].dropna().nunique()
    if expected == 0:
        return 0

    best_offset = 0
    best_found = 0

    for h in _TZ_CANDIDATES:
        offset = pd.Timedelta(hours=h)
        found = _count_phases_found(timestamps, session_phases, offset)
        if found > best_found:
            best_found = found
            best_offset = h
        if found == expected:
            # Décalage parfait trouvé, pas besoin de continuer
            break

    if best_offset != 0:
        logger.info(
            "Session %s — décalage auto détecté : %+dh (%d/%d phases trouvées).",
            session_id, best_offset, best_found, expected,
        )

    return best_offset


def annotate_phases(
    data: pd.DataFrame,
    session_id: int,
    phases: pd.DataFrame,
    default_label: str = "Hors Phase",
    tz_offset_hours: int | None = None,
) -> pd.DataFrame:
    """Ajoute une colonne 'phase_en_cours' au DataFrame de positions.

    Args:
        tz_offset_hours: décalage horaire en heures à appliquer sur les fenêtres
            de phases. Si None (défaut), le décalage est détecté automatiquement :
            on teste 0h, -1h, +1h… et on garde celui qui couvre le plus de phases.
    """
    if phases.empty:
        data["phase_en_cours"] = default_label
        return data

    if "formatted local time" not in data.columns:
        logger.warning(
            "Session %s — colonne 'formatted local time' absente, annotation des phases ignorée.",
            session_id,
        )
        data = data.copy()
        data["phase_en_cours"] = default_label
        return data

    timestamps = _parse_timestamps(data["formatted local time"])
    session_phases = phases[phases["session"] == session_id]

    if session_phases.empty:
        data = data.copy()
        data["phase_en_cours"] = default_label
        return data

    # Détection automatique si aucun offset n'est forcé
    if tz_offset_hours is None:
        tz_offset_hours = _detect_tz_offset(timestamps, session_phases, session_id)

    offset = pd.Timedelta(hours=tz_offset_hours)

    data = data.copy()
    data["phase_en_cours"] = default_label

    for _, row in session_phases.iterrows():
        debut = row["debut"] + offset
        fin = row["fin"] + offset
        mask = (timestamps >= debut) & (timestamps <= fin)
        data.loc[mask, "phase_en_cours"] = row["phase"]

    return data
