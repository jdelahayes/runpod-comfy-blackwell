#!/usr/bin/env python3
"""Crée les secrets RunPod référencés par le template et le pod ({{ RUNPOD_SECRET_<nom> }}) à partir
des tokens de deploy/.env : HF_TOKEN -> hf_token, CIVITAI_TOKEN -> civitai_token,
JUPYTER_TOKEN -> jupyter_token, GDRIVE_ZIP_PASSWORD -> gdrive_zip_password. Un secret déjà présent
est conservé, sauf avec --force qui remplace sa valeur par celle de .env (sa description est
gardée ; l'API ne permet pas de relire la valeur d'un secret).
"""
import sys

import lib

SECRETS = {
    "HF_TOKEN": "hf_token",
    "CIVITAI_TOKEN": "civitai_token",
    "JUPYTER_TOKEN": "jupyter_token",
    "GDRIVE_ZIP_PASSWORD": "gdrive_zip_password",
}


def main():
    lib.setup()
    force = "--force" in sys.argv[1:]

    existing = {s["name"]: s for s in (lib.api("GET", "/account/secrets") or {}).get("secrets") or []}

    for var, name in SECRETS.items():
        value = lib.get_env(var)
        secret = existing.get(name)

        if not value:
            if secret:
                print(f">> [{name}] {var} vide dans .env, secret existant conservé")
            else:
                print(
                    f"!! [{name}] {var} vide dans .env et secret absent : "
                    f"{{{{ RUNPOD_SECRET_{name} }}}} ne sera pas résolu dans le pod"
                )
            continue

        if secret:
            if not force:
                print(f">> [{name}] existe déjà, conservé (relance avec --force pour le remplacer par {var})")
                continue
            lib.api("PATCH", f"/account/secrets/{secret['id']}", {"value": value})
            action = "remplacé"
        else:
            lib.api("POST", "/account/secrets", {"name": name, "value": value})
            action = "créé"
        print(f">> [{name}] {action} depuis {var}")


if __name__ == "__main__":
    main()
