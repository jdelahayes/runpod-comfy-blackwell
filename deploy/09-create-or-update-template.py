#!/usr/bin/env python3
"""Crée le template RunPod s'il n'existe pas encore (recherché par nom parmi tes templates),
ou le met à jour sinon. Un template RunPod regroupe image + ports + env + disque, réutilisable
depuis le dashboard RunPod. Le volume n'en fait pas partie (un template ne monte pas de volume
global ni de network volume) : il se choisit au déploiement, monté sur VOLUME_MOUNT_PATH.
"""
import json

import lib

PORTS = ["8188/http", "8888/http", "22/tcp"]


def build_env_payload():
    # Les tokens ne sont jamais écrits en clair dans le template : on référence des secrets
    # RunPod (Settings -> Secrets, à créer une fois sous les noms hf_token, civitai_token,
    # jupyter_token, gdrive_zip_password), que RunPod substitue au démarrage du pod.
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


def find_template_id(name):
    for t in (lib.api("GET", "/templates") or {}).get("templates") or []:
        if t.get("name") == name and not t.get("public"):
            return t["id"]
    return None


def main():
    lib.setup()
    template_name = lib.require_env("TEMPLATE_NAME")
    body = {
        "name": template_name,
        "image": lib.require_env("IMAGE"),
        "category": "NVIDIA",
        "disk": int(lib.require_env("CONTAINER_DISK_GB")),
        "ports": PORTS,
        "env": build_env_payload(),
        "startSsh": True,
        # JupyterLab est lancé par entrypoint.sh (JUPYTER_TOKEN), pas par RunPod.
        "startJupyter": False,
    }

    # On repart de TEMPLATE_ID si déjà connu (évite une recherche par nom, plus rapide et sans
    # ambiguïté en cas d'homonymes) ; sinon on cherche parmi les templates existants.
    template_id = lib.get_env("TEMPLATE_ID")
    if not template_id:
        print(f">> Recherche d'un template existant nommé '{template_name}'...")
        template_id = find_template_id(template_name)

    if template_id:
        print(f">> Mise à jour du template existant ({template_id})")
        out = lib.api("PATCH", f"/templates/{template_id}", body)
    else:
        print(f">> Aucun template '{template_name}' trouvé, création")
        out = lib.api("POST", "/templates", {**body, "serverless": False, "public": False})

    print(json.dumps({k: (out or {}).get(k) for k in ("id", "name", "image", "disk", "ports")},
                     ensure_ascii=False))

    new_id = (out or {}).get("id") or template_id
    if not new_id:
        raise SystemExit(
            "!! Impossible d'extraire l'ID du template depuis la sortie ci-dessus. "
            "Reporte-le manuellement dans deploy/.env (TEMPLATE_ID=...)."
        )

    lib.save_env_var("TEMPLATE_ID", new_id)
    lib.save_env_var("TEMPLATE_NAME", template_name)
    print(f">> TEMPLATE_ID={new_id} enregistré dans deploy/.env")
    print(f">> Utilisable depuis la console RunPod (Deploy, template '{template_name}', GPU "
          f"{lib.get_env('GPU_ID')}), avec le volume monté sur {lib.get_env('VOLUME_MOUNT_PATH', '/runpod-volume')}.")


if __name__ == "__main__":
    main()
