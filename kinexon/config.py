"""Configuration et chargement des credentials Kinexon."""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import Enum
from pathlib import Path


class Group(str, Enum):
    JUNIOR_M = "junior_m"
    JUNIOR_F = "junior_f"


@dataclass(frozen=True)
class Config:
    api_key_junior_m: str
    api_key_junior_f: str
    auth_username: str
    auth_password: str

    base_url: str = "https://facility-insep-basketball.access.kinexon.com"
    sessions_dir: Path = Path("sessions")

    @classmethod
    def from_file(cls, path: str | Path = "logs/api_keys.json") -> "Config":
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return cls(
            api_key_junior_m=data["api_key_juniorM"],
            api_key_junior_f=data["api_key_juniorF"],
            auth_username=data["auth_username"],
            auth_password=data["auth_password"],
        )

    def api_key(self, group: Group) -> str:
        return self.api_key_junior_m if group == Group.JUNIOR_M else self.api_key_junior_f

    def sessions_csv(self, group: Group) -> Path:
        name = "sessions_JuniorM.csv" if group == Group.JUNIOR_M else "sessions_JuniorF.csv"
        return self.sessions_dir / name

    def phases_csv(self, group: Group) -> Path:
        name = "phases_match_juniorM.csv" if group == Group.JUNIOR_M else "phases_match_juniorF.csv"
        return self.sessions_dir / name

    def output_dir(self, group: Group, session_type: str) -> Path:
        return self.sessions_dir / group.value / "positions" / "raw" / session_type

    def tracking_file(self, group: Group) -> Path:
        return self.sessions_dir / group.value / "already_downloaded_sessions_position.txt"
