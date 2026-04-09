# Telegram Group MCP Server

MCP Desktop Server qui expose les conversations d'un groupe Telegram comme outils MCP pour Claude Cowork.

```
Groupe Telegram ←→ Telegram Bot API ←→ MCP Server (local Python) ←→ Claude Cowork (desktop extension)
```

## Prérequis

- Python 3.11+
- Un bot Telegram (créé via [@BotFather](https://t.me/BotFather))
- Claude Cowork (desktop)

## Setup du Bot Telegram

### 1. Créer le bot

1. Ouvrir [@BotFather](https://t.me/BotFather) sur Telegram
2. Envoyer `/newbot` et suivre les instructions
3. Copier le **token** (format : `123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11`)

### 2. Désactiver Group Privacy

Le bot doit pouvoir lire **tous** les messages du groupe, pas seulement les commandes :

1. Dans BotFather : `/setprivacy`
2. Sélectionner le bot
3. Choisir **Disable**

### 3. Ajouter le bot au groupe

1. Ouvrir le groupe Telegram
2. Ajouter le bot comme membre

### 4. Trouver le Group ID

1. Envoyer un message dans le groupe après avoir ajouté le bot
2. Ouvrir dans un navigateur :
   ```
   https://api.telegram.org/bot<VOTRE_TOKEN>/getUpdates
   ```
3. Chercher le champ `"chat": {"id": -100xxxxxxxxxx}` — c'est votre Group ID (nombre négatif)

## Installation

```bash
git clone <repo-url>
cd telegram-group-mcp

# Copier et configurer l'environnement
cp .env.example .env
# Éditer .env avec votre TELEGRAM_BOT_TOKEN et TELEGRAM_GROUP_ID

# Installation automatique (venv + deps + config Cowork)
./install.sh
```

Le script `install.sh` :
- Crée un virtualenv Python
- Installe toutes les dépendances
- Configure l'extension desktop Claude Cowork

## Configuration manuelle (alternative)

Si vous préférez configurer manuellement :

```bash
python3 -m venv .venv
.venv/bin/pip install -e .
```

Ajouter dans `~/.config/claude/desktop_extensions.json` :

```json
{
  "telegram-group": {
    "command": "/chemin/absolu/.venv/bin/python",
    "args": ["-m", "src"],
    "cwd": "/chemin/absolu/telegram-group-mcp",
    "env": {
      "TELEGRAM_BOT_TOKEN": "votre_token",
      "TELEGRAM_GROUP_ID": "-100xxxxxxxxxx"
    }
  }
}
```

## Outils MCP disponibles

| Outil | Description |
|-------|-------------|
| `get_recent_messages` | Récupère les N derniers messages (max 200) |
| `search_messages` | Recherche full-text dans l'historique |
| `get_messages_since` | Messages depuis une date ISO 8601 |
| `send_message` | Envoie un message dans le groupe |
| `get_group_info` | Infos du groupe (nom, membres, description) |
| `get_user_activity` | Résumé de l'activité d'un utilisateur |
| `get_conversation_threads` | Fils de conversation (basé sur les réponses) |

## Ressource MCP

| URI | Description |
|-----|-------------|
| `telegram://group/summary` | Résumé dynamique : dernier message, messages du jour, membres actifs |

## Test manuel

```bash
# Lancer le serveur directement
.venv/bin/python -m src

# Lancer les tests unitaires
.venv/bin/pytest
```

## Variables d'environnement

| Variable | Description | Défaut |
|----------|-------------|--------|
| `TELEGRAM_BOT_TOKEN` | Token du bot (BotFather) | — |
| `TELEGRAM_GROUP_ID` | ID du groupe (négatif) | — |
| `RETENTION_DAYS` | Rétention des messages (jours) | `30` |
| `DB_PATH` | Chemin vers la base SQLite | `./data/messages.db` |

## Architecture

- **`src/server.py`** — Entry point MCP (transport stdio)
- **`src/telegram_client.py`** — Bot Telegram en mode polling
- **`src/db.py`** — Couche SQLite + FTS5 pour la recherche
- **`src/models.py`** — Modèles Pydantic

## Notes

- Le bot ne récupère que les messages **futurs** au premier lancement (limitation de l'API Bot Telegram)
- Les messages sont stockés **localement** en SQLite — rien ne quitte votre machine
- Le transport est **stdio** (pas HTTP) — c'est une extension desktop, pas un serveur web
- Le nettoyage des vieux messages (> `RETENTION_DAYS`) tourne automatiquement toutes les heures
