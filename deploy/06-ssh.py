#!/usr/bin/env python3
"""Ouvre une session SSH interactive sur le pod (nécessite une clé SSH ajoutée à ton compte
RunPod, cf. https://docs.runpod.io/pods/configuration/use-ssh)."""
import os
import shlex
import lib


def main():
    lib.setup()
    pod_id = lib.require_env("POD_ID", "Aucun POD_ID dans .env")

    # Commande ssh fournie par l'API (connexion directe, sinon par le proxy RunPod).
    ssh_cmd = lib.ssh_command(pod_id)
    if not ssh_cmd:
        raise SystemExit("!! Pas d'accès SSH au pod pour l'instant (port 22 pas encore publié ?).")

    print(f">> {ssh_cmd}")
    argv = shlex.split(ssh_cmd)
    os.execvp(argv[0], argv)


if __name__ == "__main__":
    main()
