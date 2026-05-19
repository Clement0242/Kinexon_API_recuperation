"""Client HTTP pour l'API Kinexon."""

from __future__ import annotations

import io
import logging

import pandas as pd
import requests
from requests.auth import HTTPBasicAuth

from .config import Config, Group

logger = logging.getLogger(__name__)

COLS_TO_DROP = {"sensor id", "metabolic power in W/kg", "acceleration load", "Unnamed: 17", "league id"}

POSITION_DATE_FORMAT = "%d.%m.%Y %H:%M:%S.%f"


class KinexonClient:
    def __init__(self, config: Config) -> None:
        self._config = config
        self._auth = HTTPBasicAuth(config.auth_username, config.auth_password)
        self._session = requests.Session()
        self._session.auth = self._auth

    def fetch_positions(self, session_id: int, group: Group) -> pd.DataFrame | None:
        """Télécharge les données de position pour une session.

        Retourne un DataFrame ou None si la session est ignorée/introuvable.
        """
        url = (
            f"{self._config.base_url}/public/v1/export/positions/session/{session_id}"
            f"?apiKey={self._config.api_key(group)}"
        )

        try:
            response = self._session.get(url, timeout=60)
        except requests.RequestException as exc:
            logger.error("Session %s — erreur réseau : %s", session_id, exc)
            return None

        if response.status_code != 200:
            logger.warning("Session %s — HTTP %s", session_id, response.status_code)
            return None

        if b"[IMU CSV Export]" in response.content:
            logger.info("Session %s — format IMU ignoré.", session_id)
            return None

        return self._parse_csv(session_id, response.content)

    def _parse_csv(self, session_id: int, content: bytes) -> pd.DataFrame | None:
        buf = io.BytesIO(content)
        try:
            df = pd.read_csv(buf, sep=";", dtype={"formatted local time": str})
        except pd.errors.ParserError:
            logger.warning("Session %s — format irrégulier, tentative avec skiprows=3.", session_id)
            buf.seek(0)
            try:
                df = pd.read_csv(buf, sep=";", skiprows=3, dtype={"formatted local time": str})
            except Exception as exc:
                logger.error("Session %s — impossible de parser le CSV : %s", session_id, exc)
                return None

        # Fallback: si le séparateur était une virgule au lieu d'un point-virgule,
        # le CSV se retrouve en une seule colonne — on retente avec sep=","
        if "formatted local time" not in df.columns and len(df.columns) == 1:
            logger.warning(
                "Session %s — colonne 'formatted local time' absente avec sep=';', tentative avec sep=','.",
                session_id,
            )
            buf = io.BytesIO(content)
            try:
                df = pd.read_csv(buf, sep=",", dtype={"formatted local time": str})
            except Exception as exc:
                logger.error("Session %s — impossible de parser le CSV (virgule) : %s", session_id, exc)
                return None

        if "formatted local time" not in df.columns:
            logger.error(
                "Session %s — colonne 'formatted local time' introuvable. Colonnes disponibles : %s",
                session_id,
                list(df.columns),
            )
            return None

        df["session"] = session_id
        drop = COLS_TO_DROP & set(df.columns)
        if drop:
            df = df.drop(columns=list(drop))

        return df

    def close(self) -> None:
        self._session.close()

    def __enter__(self) -> "KinexonClient":
        return self

    def __exit__(self, *_) -> None:
        self.close()
