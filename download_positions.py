#!/usr/bin/env python3
"""CLI Kinexon — récupération et téléchargement des données de position.

SOUS-COMMANDES
--------------

  fetch-sessions   Récupère la liste des sessions et les phases depuis l'API
                   pour une plage de dates, et les sauvegarde en CSV.

  download         Télécharge les données de position pour les sessions
                   listées dans les CSV.

  all              Enchaîne fetch-sessions puis download.

EXEMPLES
--------

  # Récupérer les sessions d'une plage de dates
  python download_positions.py fetch-sessions --group junior_f --from 2025-09-01 --to 2026-03-31

  # Télécharger uniquement les matchs déjà listés
  python download_positions.py download --group junior_f --types Match

  # Tout faire d'un coup (fetch + download)
  python download_positions.py all --group junior_f --from 2025-09-01 --to 2026-03-31 --types Match

  # Les deux groupes
  python download_positions.py all --group junior_m junior_f --from 2025-09-01 --to 2026-03-31

  # Re-annoter les phases sur les fichiers existants
  python download_positions.py download --group junior_f --annotate-only

  # Forcer le re-téléchargement
  python download_positions.py download --group junior_f --types Match --force
"""

from __future__ import annotations

import argparse
import logging
import sys

import pandas as pd

from kinexon import Config, Group
from kinexon.client import KinexonClient
from kinexon.downloader import SessionDownloader
from kinexon.sessions import fetch_sessions_and_phases


def setup_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s  %(levelname)-8s  %(message)s",
        datefmt="%H:%M:%S",
    )


# ---------------------------------------------------------------------------
# Sous-commande : fetch-sessions
# ---------------------------------------------------------------------------

def cmd_fetch_sessions(args: argparse.Namespace, config: Config) -> None:
    groups = [Group(g) for g in args.group]

    with KinexonClient(config) as client:
        for group in groups:
            logging.info("=== Récupération sessions : %s ===", group.value)

            df_sessions, df_phases = fetch_sessions_and_phases(
                client, group, args.date_from, args.date_to
            )

            if df_sessions.empty:
                logging.warning("Aucune session trouvée pour %s.", group.value)
                continue

            sessions_path = config.sessions_csv(group)
            phases_path = config.phases_csv(group)

            # Fusion avec l'existant pour ne pas écraser les anciennes sessions
            if sessions_path.exists() and not args.overwrite:
                existing = pd.read_csv(sessions_path)
                if "Unnamed: 0" in existing.columns:
                    existing = existing.drop(columns=["Unnamed: 0"])
                df_sessions = pd.concat([existing, df_sessions]).drop_duplicates(subset=["id_session"])
                logging.info("Fusion avec les sessions existantes (%d au total).", len(df_sessions))

            if not df_phases.empty and phases_path.exists() and not args.overwrite:
                existing_phases = pd.read_csv(phases_path)
                if "Unnamed: 0" in existing_phases.columns:
                    existing_phases = existing_phases.drop(columns=["Unnamed: 0"])
                df_phases = pd.concat([existing_phases, df_phases]).drop_duplicates(
                    subset=["session", "phase", "debut"]
                )

            df_sessions.to_csv(sessions_path, index=False)
            logging.info("Sessions sauvegardées → %s (%d lignes)", sessions_path, len(df_sessions))

            if not df_phases.empty:
                df_phases.to_csv(phases_path, index=False)
                logging.info("Phases sauvegardées → %s (%d lignes)", phases_path, len(df_phases))


# ---------------------------------------------------------------------------
# Sous-commande : download
# ---------------------------------------------------------------------------

def cmd_download(args: argparse.Namespace, config: Config) -> None:
    groups = [Group(g) for g in args.group]

    with SessionDownloader(config) as dl:
        for group in groups:
            logging.info("=== Téléchargement : %s ===", group.value)

            tz_offset = getattr(args, "tz_offset", 0)
            if getattr(args, "annotate_only", False):
                dl.annotate_existing(group, tz_offset_hours=tz_offset)
            else:
                stats = dl.run(group, session_types=args.types, force=args.force, tz_offset_hours=tz_offset)
                logging.info(
                    "Résultat %s — téléchargées: %d  |  ignorées: %d  |  erreurs: %d",
                    group.value,
                    stats["downloaded"],
                    stats["skipped"],
                    stats["failed"],
                )


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="download_positions.py",
        description="CLI Kinexon — récupération et téléchargement des données de position.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--config",
        default="logs/api_keys.json",
        metavar="FILE",
        help="Fichier de credentials (défaut : logs/api_keys.json).",
    )
    parser.add_argument("-v", "--verbose", action="store_true")

    sub = parser.add_subparsers(dest="command", metavar="COMMANDE")
    sub.required = True

    # --- Groupe d'arguments commun ---
    group_arg = argparse.ArgumentParser(add_help=False)
    group_arg.add_argument(
        "--group",
        nargs="+",
        choices=[g.value for g in Group],
        default=[g.value for g in Group],
        metavar="GROUP",
        help="junior_m, junior_f ou les deux (défaut : les deux).",
    )

    # --- fetch-sessions ---
    fetch_parser = sub.add_parser(
        "fetch-sessions",
        parents=[group_arg],
        help="Récupère sessions et phases depuis l'API pour une plage de dates.",
    )
    fetch_parser.add_argument(
        "--from", dest="date_from", required=True, metavar="YYYY-MM-DD",
        help="Date de début (incluse).",
    )
    fetch_parser.add_argument(
        "--to", dest="date_to", required=True, metavar="YYYY-MM-DD",
        help="Date de fin (incluse).",
    )
    fetch_parser.add_argument(
        "--overwrite", action="store_true",
        help="Écrase les CSV existants au lieu de fusionner.",
    )

    # --- download ---
    dl_parser = sub.add_parser(
        "download",
        parents=[group_arg],
        help="Télécharge les données de position.",
    )
    dl_parser.add_argument(
        "--types", nargs="*", metavar="TYPE",
        help="Filtrer par type : Match, Training, Testing… (défaut : tous).",
    )
    dl_parser.add_argument(
        "--force", action="store_true",
        help="Re-télécharge les sessions déjà présentes.",
    )
    dl_parser.add_argument(
        "--annotate-only", action="store_true",
        help="Re-applique uniquement les phases sur les fichiers existants.",
    )
    dl_parser.add_argument(
        "--tz-offset", type=int, default=None, metavar="HEURES",
        help="Décalage horaire (en heures) à appliquer sur les phases. "
             "Par défaut : détection automatique par session (0h, -1h, +1h…). "
             "Forcer avec ex: --tz-offset -1 pour toutes les sessions.",
    )

    # --- all ---
    all_parser = sub.add_parser(
        "all",
        parents=[group_arg],
        help="Enchaîne fetch-sessions puis download.",
    )
    all_parser.add_argument(
        "--from", dest="date_from", required=True, metavar="YYYY-MM-DD",
    )
    all_parser.add_argument(
        "--to", dest="date_to", required=True, metavar="YYYY-MM-DD",
    )
    all_parser.add_argument("--overwrite", action="store_true")
    all_parser.add_argument("--types", nargs="*", metavar="TYPE")
    all_parser.add_argument("--force", action="store_true")

    return parser


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    setup_logging(args.verbose)

    try:
        config = Config.from_file(args.config)
    except (FileNotFoundError, KeyError) as exc:
        logging.error("Impossible de charger la config : %s", exc)
        sys.exit(1)

    if args.command == "fetch-sessions":
        cmd_fetch_sessions(args, config)

    elif args.command == "download":
        cmd_download(args, config)

    elif args.command == "all":
        cmd_fetch_sessions(args, config)
        cmd_download(args, config)


if __name__ == "__main__":
    main()
