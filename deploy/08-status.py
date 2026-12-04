#!/usr/bin/env python3
"""Affiche le statut détaillé du pod."""
import json

import lib


def main():
    lib.setup()
    pod_id = lib.require_env("POD_ID", "Aucun POD_ID dans .env")
    print(json.dumps(lib.get_pod(pod_id), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
