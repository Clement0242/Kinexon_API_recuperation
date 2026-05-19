"""Téléchargement et suivi des sessions de position."""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

from .client import KinexonClient
from .config import Config, Group
from .phases import annotate_phases, load_phases

logger = logging.getLogger(__name__)


def _load_tracking(path: Path) -> set[str]:
    """Charge la liste des sessions déjà téléchargées."""
    if not path.exists():
        return set()
    content = path.read_text(encoding="utf-8").strip()
    return {s for s in content.split(",") if s}


def _save_tracking(path: Path, downloaded: set[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(",".join(sorted(downloaded)), encoding="utf-8")


class SessionDownloader:
    """Télécharge les données de position depuis l'API Kinexon.

    Usage :
        config = Config.from_file("logs/api_keys.json")
        with SessionDownloader(config) as dl:
            dl.run(Group.JUNIOR_F, session_types=["Match"])
    """

    def __init__(self, config: Config) -> None:
        self._config = config
        self._client = KinexonClient(config)

    def run(
        self,
        group: Group,
        session_types: list[str] | None = None,
        force: bool = False,
        tz_offset_hours: int | None = None,
    ) -> dict[str, int]:
        """Lance le téléchargement pour un groupe.

        Args:
            group: Group.JUNIOR_M ou Group.JUNIOR_F
            session_types: filtre sur le type de session (ex. ["Match", "Training"]).
                           None = toutes les sessions.
            force: re-télécharge même les sessions déjà présentes.

        Returns:
            Dictionnaire {"downloaded": n, "skipped": n, "failed": n}
        """
        sessions_df = self._load_sessions(group)
        if sessions_df.empty:
            logger.warning("Aucune session trouvée pour %s.", group.value)
            return {"downloaded": 0, "skipped": 0, "failed": 0}

        if session_types:
            sessions_df = sessions_df[sessions_df["type"].isin(session_types)]
            logger.info("%d sessions après filtre type=%s.", len(sessions_df), session_types)

        phases = load_phases(self._config.phases_csv(group))
        tracking_path = self._config.tracking_file(group)
        already_done = set() if force else _load_tracking(tracking_path)

        stats = {"downloaded": 0, "skipped": 0, "failed": 0}

        for _, row in sessions_df.iterrows():
            session_id = int(row["id_session"])
            session_type = str(row["type"])

            if str(session_id) in already_done:
                logger.debug("Session %s déjà téléchargée, ignorée.", session_id)
                stats["skipped"] += 1
                continue

            logger.info("Téléchargement session %s (%s)...", session_id, session_type)
            df = self._client.fetch_positions(session_id, group)

            if df is None:
                stats["failed"] += 1
                continue

            if not phases.empty:
                df = annotate_phases(df, session_id, phases, tz_offset_hours=tz_offset_hours)

            output_path = self._config.output_dir(group, session_type) / f"{session_id}.csv"
            output_path.parent.mkdir(parents=True, exist_ok=True)
            df.to_csv(output_path, index=False)

            already_done.add(str(session_id))
            _save_tracking(tracking_path, already_done)

            stats["downloaded"] += 1
            logger.info("Session %s sauvegardée → %s", session_id, output_path)

        return stats

    def annotate_existing(self, group: Group, tz_offset_hours: int | None = None) -> None:
        """Re-applique les phases sur les fichiers déjà téléchargés."""
        phases = load_phases(self._config.phases_csv(group))
        if phases.empty:
            logger.warning("Aucune phase disponible pour %s.", group.value)
            return

        base_dir = self._config.sessions_dir / group.value / "positions" / "raw"
        csv_files = list(base_dir.rglob("*.csv"))
        logger.info("%d fichiers à annoter.", len(csv_files))

        for file in csv_files:
            try:
                session_id = int(file.stem)
            except ValueError:
                continue

            try:
                df = pd.read_csv(file, dtype={"formatted local time": str})
                df = annotate_phases(df, session_id, phases, tz_offset_hours=tz_offset_hours)
                df.to_csv(file, index=False)
                logger.info("Annoté : %s", file.name)
            except Exception as exc:
                logger.error("Erreur sur %s : %s", file.name, exc)

    def _load_sessions(self, group: Group) -> pd.DataFrame:
        path = self._config.sessions_csv(group)
        if not path.exists():
            logger.error("Fichier sessions introuvable : %s", path)
            return pd.DataFrame()
        df = pd.read_csv(path)
        # Retire la colonne index si présente
        if "Unnamed: 0" in df.columns:
            df = df.drop(columns=["Unnamed: 0"])
        return df

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "SessionDownloader":
        return self

    def __exit__(self, *_) -> None:
        self.close()
