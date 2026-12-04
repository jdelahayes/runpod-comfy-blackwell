#!/usr/bin/env python3
"""Crée le volume qui stockera modèles, custom nodes et réglages (persiste entre les pods).
À lancer une seule fois. Le VOLUME_ID est écrit dans deploy/.env.

VOLUME_TYPE=network (défaut) : network volume de VOLUME_SIZE_GB Go dans DATA_CENTER_ID ; le pod
devra être créé dans ce même datacenter. VOLUME_TYPE=global : volume global, sans taille fixe
(facturé à l'usage) ni datacenter, mais lent (stockage objet : petits fichiers, fichiers absents
et lecture des modèles, voir env.example) ; déconseillé.
"""
import lib


def main():
    lib.setup()

    volume_id = lib.get_env("VOLUME_ID")
    if volume_id:
        found = lib.find_volume(volume_id)
        if found:
            kind, volume = found
            print(f">> VOLUME_ID déjà défini dans .env : volume {kind} {volume.get('name') or volume_id}, rien à faire.")
            return
        raise SystemExit(f"!! VOLUME_ID={volume_id} dans .env ne correspond à aucun volume : vide-le "
                         "pour en créer un, ou renseigne l'ID d'un volume existant.")

    name = f"{lib.require_env('POD_NAME')}-models"
    kind = lib.get_env("VOLUME_TYPE", "network")
    if kind == "global":
        print(f">> Création du volume global '{name}'")
        out = lib.api("POST", "/global-volumes", {"name": name})
    elif kind == "network":
        size = int(lib.require_env("VOLUME_SIZE_GB"))
        dc = lib.require_env("DATA_CENTER_ID")
        print(f">> Création du network volume '{name}' ({size} Go, {dc})")
        out = lib.api("POST", "/network-volumes", {"name": name, "size": size, "dataCenter": dc})
    else:
        raise SystemExit(f"!! VOLUME_TYPE={kind} : global ou network attendu.")
    print(out)

    new_id = (out or {}).get("id")
    if not new_id:
        raise SystemExit(
            "!! Impossible d'extraire l'ID du volume depuis la sortie ci-dessus. "
            "Reporte-le manuellement dans deploy/.env (VOLUME_ID=...)."
        )

    lib.save_env_var("VOLUME_ID", new_id)
    print(f">> VOLUME_ID={new_id} enregistré dans deploy/.env")
    if kind == "network":
        print(f">> Important : ton pod devra être créé dans le MÊME data-center ({dc}) que ce volume.")


if __name__ == "__main__":
    main()
