# mds_recup — Récupération des données Kinexon

Package Python pour télécharger les données de position des sessions basket (INSEP) depuis l'API Kinexon.

---

## Prérequis

- Python 3.10+
- Clés API Kinexon (voir section Configuration)

```bash
pip install -r requirements.txt
```

---

## Configuration

Créer le fichier `logs/api_keys.json` avec vos credentials :

```json
{
  "api_key_juniorM": "votre-cle-api-junior-m",
  "api_key_juniorF": "votre-cle-api-junior-f",
  "auth_username": "votre-username",
  "auth_password": "votre-mot-de-passe"
}
```

> Ce fichier est dans `.gitignore` — ne jamais le committer.

---

## Structure du projet

```
mds_recup/
├── kinexon/                    # Package Python
│   ├── client.py               # Client HTTP Kinexon
│   ├── config.py               # Chargement des credentials
│   ├── sessions.py             # Récupération sessions & phases depuis l'API
│   ├── downloader.py           # Téléchargement des fichiers de position
│   └── phases.py               # Annotation des phases sur les positions
├── sessions/
│   ├── sessions_JuniorM.csv    # Liste des sessions masculines
│   ├── sessions_JuniorF.csv    # Liste des sessions féminines
│   ├── phases_match_juniorM.csv
│   ├── phases_match_juniorF.csv
│   └── junior_m/positions/raw/Match/   # Fichiers de position par session
│       junior_f/positions/raw/Match/
├── logs/
│   └── api_keys.json           # Credentials (non versionné)
├── save/                       # Notebooks d'analyse
└── download_positions.py       # CLI principale
```

---

## Utilisation

### Récupérer les données d'un mois

```bash
# Récupérer sessions + phases + positions en une commande
python download_positions.py all \
  --group junior_m junior_f \
  --from 2026-04-01 --to 2026-04-30 \
  --types Match
```

### Commandes disponibles

#### `fetch-sessions` — Récupère la liste des sessions depuis l'API

```bash
python download_positions.py fetch-sessions \
  --group junior_m junior_f \
  --from 2026-04-01 --to 2026-04-30
```

Sauvegarde dans `sessions/sessions_JuniorM.csv`, `sessions/sessions_JuniorF.csv` et les CSV de phases.
Les nouvelles sessions sont **fusionnées** avec l'existant (pas d'écrasement).

Options :
- `--overwrite` : écrase les CSV existants au lieu de fusionner

#### `download` — Télécharge les données de position

```bash
python download_positions.py download \
  --group junior_m junior_f \
  --types Match
```

Ne re-télécharge pas les sessions déjà présentes (suivi via `already_downloaded_sessions_position.txt`).

Options :
- `--types Match Training Testing` : filtre par type de session (défaut : tous)
- `--force` : re-télécharge même les sessions déjà présentes
- `--annotate-only` : re-applique uniquement les phases sur les fichiers existants
- `--tz-offset -1` : force un décalage horaire en heures (défaut : détection automatique)

#### `all` — Enchaîne fetch-sessions + download

```bash
python download_positions.py all \
  --group junior_m \
  --from 2026-01-01 --to 2026-04-30 \
  --types Match Training
```

---

### Exemples courants

```bash
# Matchs du mois en cours (avril 2026)
python download_positions.py all --group junior_m junior_f --from 2026-04-01 --to 2026-04-30 --types Match

# Toute la saison (les deux groupes, tous types)
python download_positions.py all --group junior_m junior_f --from 2025-09-01 --to 2026-06-30

# Re-annoter les phases sur les fichiers déjà téléchargés
python download_positions.py download --group junior_m --annotate-only

# Forcer le re-téléchargement d'un groupe
python download_positions.py download --group junior_f --types Match --force

# Mode verbeux pour déboguer
python download_positions.py all --group junior_m --from 2026-04-01 --to 2026-04-30 -v
```

---

## Workflow typique en début de mois

```bash
# 1. Récupérer les nouvelles sessions du mois précédent
python download_positions.py fetch-sessions --group junior_m junior_f --from 2026-04-01 --to 2026-04-30

# 2. Télécharger les positions des matchs
python download_positions.py download --group junior_m junior_f --types Match
```

---

## Format des fichiers de sortie

Chaque session produit un CSV dans `sessions/<groupe>/positions/raw/<type>/<id_session>.csv` avec :

| Colonne | Description |
|---|---|
| `formatted local time` | Timestamp de la mesure |
| `player id` | Identifiant joueur |
| `x position in m` | Position X sur le terrain |
| `y position in m` | Position Y sur le terrain |
| `speed in m/s` | Vitesse instantanée |
| `session` | ID de la session |
| `phase_en_cours` | Phase du match (`1st quarter`, `Warm-up`, `Hors Phase`…) |

---

## Utilisation comme module Python

```python
from kinexon import Config, Group
from kinexon.sessions import fetch_sessions_and_phases
from kinexon.client import KinexonClient
from kinexon.downloader import SessionDownloader

config = Config.from_file("logs/api_keys.json")

# Récupérer les sessions
with KinexonClient(config) as client:
    df_sessions, df_phases = fetch_sessions_and_phases(
        client, Group.JUNIOR_M, "2026-04-01", "2026-04-30"
    )

# Télécharger les positions
with SessionDownloader(config) as dl:
    stats = dl.run(Group.JUNIOR_M, session_types=["Match"])
    print(stats)  # {"downloaded": 3, "skipped": 10, "failed": 0}
```

---

## Groupes disponibles

| Valeur CLI | Enum Python | Description |
|---|---|---|
| `junior_m` | `Group.JUNIOR_M` | Équipe junior masculine |
| `junior_f` | `Group.JUNIOR_F` | Équipe junior féminine |
