#!/usr/bin/env python3
"""Crée le pod ComfyUI/MiniMax H3 sur une RTX PRO 6000, avec le volume (global ou network) monté.
Une fois le pod créé, attend que les ports HTTP exposés répondent vraiment (pas juste que
SSH soit joignable) avant d'afficher leurs URLs publiques.
"""
import json
import time
import urllib.error
import urllib.request

import lib

PORTS = ["8188/http", "8888/http", "22/tcp"]


def check_url(url, timeout=5):
    """Retourne le code HTTP final (suit les redirections, comme `curl -L`), ou None si
    injoignable (connexion refusée, timeout, ...)."""
    # Le proxy RunPod (Cloudflare) répond 403 au User-Agent par défaut de urllib, comme l'API
    # (voir lib.api) : sans en-tête, le pod semblait ne jamais répondre.
    req = urllib.request.Request(url, headers={"User-Agent": "runpod-comfy-deploy"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return None


def build_env_payload():
    # Les tokens ne sont jamais passés en clair au pod : on référence des secrets RunPod (créés
    # depuis .env par 10-create-or-update-secrets.py), que RunPod substitue au démarrage du pod.
    return {
        "COMFY_PROFILES": lib.get_env("COMFY_PROFILES"),
        "COMFY_PROFILES_CONFIG": lib.get_env("COMFY_PROFILES_CONFIG"),
        "COMFY_PROFILES_URL": lib.get_env("COMFY_PROFILES_URL"),
        "COMFYUI_PROFILES_REF": lib.get_env("COMFYUI_PROFILES_REF"),
        "HF_TOKEN": "{{ RUNPOD_SECRET_hf_token }}",
        "CIVITAI_TOKEN": "{{ RUNPOD_SECRET_civitai_token }}",
        "JUPYTER_TOKEN": "{{ RUNPOD_SECRET_jupyter_token }}",
        "GDRIVE_ZIP_PASSWORD": "{{ RUNPOD_SECRET_gdrive_zip_password }}",
    }


def main():
    lib.setup()
    mounts, volume_label = lib.volume_mounts()
    # 1 h : au premier démarrage sur un volume vide, le pod télécharge les profils (plusieurs
    # dizaines de Go) avant de lancer ComfyUI. On s'arrête dès que les URLs répondent.
    url_wait_timeout = int(lib.get_env("URL_WAIT_TIMEOUT", "3600"))

    pod_name = lib.require_env("POD_NAME")
    gpu_id = lib.require_env("GPU_ID")
    # Les wheels PyTorch cu132 exigent un driver de la branche CUDA 13 (R580+) : sans ce
    # filtre, RunPod peut choisir un hôte encore en 12.8/12.9 où torch ne voit pas le GPU.
    min_cuda = lib.get_env("MIN_CUDA_VERSION", "13.0")
    env_payload = build_env_payload()

    print(f">> Création du pod '{pod_name}' ({gpu_id}, CUDA hôte >= {min_cuda}, volume {volume_label})")
    body = {
        "name": pod_name,
        "image": lib.require_env("IMAGE"),
        "gpu": {"id": gpu_id, "count": 1, "minCudaVersion": min_cuda},
        "disk": int(lib.require_env("CONTAINER_DISK_GB")),
        "mounts": mounts,
        "ports": PORTS,
        "env": env_payload,
        "startSsh": True,
        # JupyterLab est lancé par entrypoint.sh (JUPYTER_TOKEN), pas par RunPod.
        "startJupyter": False,
    }
    # Un volume global n'impose pas de datacenter : POD_DATA_CENTER_IDS (optionnel, séparés par
    # des virgules) restreint le placement ; un network volume impose déjà le sien.
    if lib.get_env("POD_DATA_CENTER_IDS"):
        body["dataCenterIds"] = [d.strip() for d in lib.get_env("POD_DATA_CENTER_IDS").split(",") if d.strip()]
    out = lib.api("POST", "/pods", body) or {}

    print(json.dumps({k: out.get(k) for k in ("id", "name", "status", "dataCenterId", "cudaVersion")},
                     ensure_ascii=False))

    new_id = out.get("id")
    if not new_id:
        raise SystemExit(
            "!! Impossible d'extraire l'ID du pod depuis la sortie ci-dessus. "
            "Reporte-le manuellement dans deploy/.env (POD_ID=...)."
        )
    lib.save_env_var("POD_ID", new_id)
    print(f">> POD_ID={new_id} enregistré dans deploy/.env")

    # La création rend la main tout de suite : on poll chaque URL proxy RunPod
    # (https://<pod-id>-<port>.proxy.runpod.net) jusqu'à ce qu'elle réponde vraiment.
    http_ports = [p.split("/")[0] for p in PORTS if p.endswith("/http")]
    if not http_ports:
        print(">> Aucun port HTTP exposé, rien à attendre.")
        return

    if env_payload["COMFY_PROFILES"]:
        print(f">> Le pod installe ce qui manque pour les profils {env_payload['COMFY_PROFILES']} avant de démarrer")
        print("   ComfyUI : long au premier démarrage sur un volume vide (suivi : ./06-ssh.py, ou l'onglet")
        print("   Logs de la console RunPod).")

    print(f">> Attente que les URLs répondent (timeout {url_wait_timeout}s) :")
    ready = set()
    elapsed = 0
    while elapsed < url_wait_timeout and len(ready) < len(http_ports):
        for port in http_ports:
            if port in ready:
                continue
            url = f"https://{new_id}-{port}.proxy.runpod.net"
            if check_url(url) == 200:
                ready.add(port)
                print(f">> [{port}] prêt : {url}")
        if len(ready) < len(http_ports):
            time.sleep(10)
            elapsed += 10

    for port in http_ports:
        if port not in ready:
            print(
                f"!! [{port}] ne répond toujours pas après {url_wait_timeout}s : "
                f"https://{new_id}-{port}.proxy.runpod.net"
            )
            print("   Vérifie les logs du pod (./06-ssh.py) — peut-être encore en train de démarrer/télécharger.")

    print(">> Token JupyterLab : valeur du secret RunPod 'jupyter_token' (voir 10-create-or-update-secrets.py).")

    print(">> Ajouter un profil sans redémarrer : ./07-sync-profiles.py sync <profil> (liste : ./07-sync-profiles.py list)")


if __name__ == "__main__":
    main()
