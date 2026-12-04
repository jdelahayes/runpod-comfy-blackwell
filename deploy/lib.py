"""Utilitaires partagés par les scripts deploy/*.py : deploy/.env et API REST v2 de RunPod
(https://api.runpod.io/v2).

Bibliothèque standard uniquement : ni runpodctl ni dépendance externe à installer (runpodctl 2.x
appelle encore rest.runpod.io/v1, qui n'existe plus).
"""
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

DEPLOY_DIR = Path(__file__).resolve().parent
ENV_FILE = DEPLOY_DIR / ".env"


def _parse_env_file(path):
    pairs = {}
    for raw_line in path.read_text().splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        pairs[key] = value
    return pairs


def load_env():
    if not ENV_FILE.is_file():
        sys.exit(
            f"!! {ENV_FILE} introuvable. Copie deploy/env.example vers deploy/.env "
            f"et complète-le."
        )
    for key, value in _parse_env_file(ENV_FILE).items():
        os.environ[key] = value  # comme `source .env` en bash : le fichier prime


def get_env(key, default=""):
    return os.environ.get(key, default)


def require_env(key, hint=None):
    value = os.environ.get(key, "")
    if not value:
        sys.exit(f"!! {hint or f'{key} manquant dans deploy/.env'}")
    return value


def setup():
    """À appeler en tout début de chaque script."""
    load_env()
    require_env("RUNPOD_API_KEY")


def save_env_var(key, value):
    """Ajoute ou met à jour KEY=value dans deploy/.env, en conservant le reste du fichier."""
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        if line.startswith(f"{key}="):
            lines[i] = f"{key}={value}"
            break
    else:
        lines.append(f"{key}={value}")
    # r+ puis truncate plutôt que write_text (mode w) : sous Windows, ouvrir en mode w un fichier
    # caché existant est refusé (Access denied), et un partage Samba marque .env comme caché.
    with ENV_FILE.open("r+", encoding="utf-8", newline="") as f:
        f.write("\n".join(lines) + "\n")
        f.truncate()


API = "https://api.runpod.io/v2"


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def api(method, path, body=None, check=True):
    """Appel de l'API REST v2. Retourne le JSON de la réponse (None si vide). En cas d'erreur :
    quitte le script, ou lève ApiError avec check=False. Les valeurs passent par le corps JSON,
    jamais interpolées ailleurs."""
    req = urllib.request.Request(
        API + path, method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={
            "Authorization": f"Bearer {require_env('RUNPOD_API_KEY')}",
            "Content-Type": "application/json",
            # Cloudflare (devant api.runpod.io) rejette le User-Agent par défaut de urllib
            # (erreur 1010) : on en fournit un explicite.
            "User-Agent": "runpod-comfy-deploy",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = resp.read()
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")
        try:
            err = json.loads(detail)
            detail = "; ".join(filter(None, [err.get("detail"), *(err.get("errors") or [])])) or detail
        except (json.JSONDecodeError, AttributeError):
            pass
        if not check:
            raise ApiError(e.code, detail) from None
        sys.exit(f"!! API RunPod : {method} {path} -> HTTP {e.code} : {detail}")
    except OSError as e:
        if not check:
            raise ApiError(None, str(e)) from None
        sys.exit(f"!! API RunPod injoignable ({method} {path}) : {e}")
    return json.loads(data) if data else None


def find_volume(volume_id):
    """(type, volume) de VOLUME_ID : "global" (volume global, sans datacenter) ou "network"
    (network volume, lié à un datacenter). None s'il n'existe pas."""
    for kind, key in (("global", "global-volumes"), ("network", "network-volumes")):
        try:
            return kind, api("GET", f"/{key}/{volume_id}", check=False)
        except ApiError as e:
            if e.status != 404:
                sys.exit(f"!! API RunPod : volume {volume_id} : {e}")
    return None


def list_volumes():
    volumes = [("global", v) for v in (api("GET", "/global-volumes") or {}).get("globalVolumes") or []]
    volumes += [("network", v) for v in (api("GET", "/network-volumes") or {}).get("networkVolumes") or []]
    return volumes


def volume_mounts():
    """Montage de VOLUME_ID sur VOLUME_MOUNT_PATH, pour la création d'un pod : mounts.global ou
    mounts.network selon le type du volume. Quitte avec la liste des volumes du compte si
    VOLUME_ID est vide ou inconnu."""
    volume_id = get_env("VOLUME_ID")
    found = find_volume(volume_id) if volume_id else None
    if not found:
        listing = "\n".join(f"   - {v['id']} : {v.get('name', '')} ({kind})"
                            for kind, v in list_volumes()) or "   (aucun : lance 01-create-volume.py)"
        sys.exit(f"!! {'VOLUME_ID ' + volume_id + ' introuvable' if volume_id else 'VOLUME_ID vide'}"
                 f" dans deploy/.env. Volumes du compte :\n{listing}")
    kind, volume = found
    mount = {"volumeId": volume_id, "path": require_env("VOLUME_MOUNT_PATH")}
    return {kind: [mount]}, f"{kind} {volume.get('name') or volume_id}"


def get_pod(pod_id):
    return api("GET", f"/pods/{pod_id}") or {}


def ssh_command(pod_id, need_command=False):
    """Commande ssh du pod : connexion directe (port 22 publié, tout ssh possible), sinon par le
    proxy RunPod (shell interactif seulement : pas de commande à distance, d'où need_command).
    None si le pod n'est pas joignable en SSH."""
    pod = get_pod(pod_id)
    if pod.get("status") != "RUNNING":
        sys.exit(f"!! Pod {pod_id} : statut {pod.get('status', '?')}, pas RUNNING.")
    ssh = pod.get("ssh") or {}
    for kind in ("direct",) if need_command else ("direct", "proxy"):
        if ssh.get(kind) and ssh[kind].get("command"):
            return ssh[kind]["command"]
    return None
