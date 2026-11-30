# -*- coding: utf-8 -*-
"""Manda codice Python al ponte Blender attivo e stampa la risposta.

Uso:
    python bridge_call.py <file_codice.py>
    python bridge_call.py -c "print(bpy.app.version_string)"

Variabili d'ambiente:
    BLENDER_BRIDGE_HOST  default 127.0.0.1
    BLENDER_BRIDGE_PORT  default 9879 (porta dedicata a CTRL_DEF, la 9878 e' di ACTD)
"""

import json
import os
import socket
import sys

HOST = os.environ.get("BLENDER_BRIDGE_HOST", "127.0.0.1")
PORT = int(os.environ.get("BLENDER_BRIDGE_PORT", "9879"))


def call(code, timeout=60):
    client = socket.create_connection((HOST, PORT), timeout=10)
    client.settimeout(timeout)
    client.sendall((json.dumps({"code": code}) + "\0").encode("utf-8"))

    buffer = b""
    while b"\0" not in buffer:
        chunk = client.recv(65536)
        if not chunk:
            break
        buffer += chunk
    client.close()

    raw = buffer.split(b"\0", 1)[0]
    if not raw:
        raise RuntimeError("Nessuna risposta dal ponte Blender")
    return json.loads(raw.decode("utf-8"))


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2

    if sys.argv[1] == "-c":
        code = " ".join(sys.argv[2:])
    else:
        with open(sys.argv[1], encoding="utf-8") as handle:
            code = handle.read()

    payload = call(code)
    print("OK:", payload.get("ok"))
    stdout = payload.get("stdout", "")
    if stdout:
        print("--- STDOUT ---")
        print(stdout, end="" if stdout.endswith("\n") else "\n")
    error = payload.get("error", "")
    if error:
        print("--- ERRORE ---")
        print(error)
    return 0 if payload.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
