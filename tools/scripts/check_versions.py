# tools/scripts/check_versions.py — Allineamento versioni bloccante
# Confronta la versione dichiarata in:
#   __init__.py (bl_info "version": (x, y, z))
#   blender_manifest.toml (version = "x.y.z")
#   README.md (badge Version e testo "vX.Y.Z")
#   README.it.md (badge Version e testo "vX.Y.Z")
#   CHANGELOG.md (titolo sezione "## [x.y.z]")
#   badge shields.io in README.md
#
# Se una versione differisce, la build deve fallire con errore esplicito.
# Uniforma naming, licenza e descrizione maintainer (verifica non bloccante
# per il maintainer se assente, ma obbligatorio per nome/licenza).
#
# Uso:
#   python tools/scripts/check_versions.py [--root <path>]
# Exit: 0 se tutte le versioni allineate, 1 altrimenti.
# Output: "VERSION_CHECK_OK | version=x.y.z" o "VERSION_MISMATCH | ..."

import argparse
import os
import re
import sys


def extract_version(path, pattern):
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as fh:
            text = fh.read()
    except OSError:
        return None
    m = re.search(pattern, text)
    return m.group(1) if m else None


def main():
    parser = argparse.ArgumentParser(description="Verifica allineamento versioni.")
    parser.add_argument("--root", default=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                        help="Radice del repo")
    args = parser.parse_args()
    root = os.path.abspath(args.root)

    versions = {}

    # bl_info in __init__.py: "version": (0, 5, 2)
    init_path = os.path.join(root, "__init__.py")
    v = extract_version(init_path, r'"version":\s*\((\d+),\s*(\d+),\s*(\d+)\)')
    if v:
        # Ricostruisci con punti
        m = re.search(r'"version":\s*\((\d+),\s*(\d+),\s*(\d+)\)', open(init_path, encoding="utf-8", errors="ignore").read())
        if m:
            versions["__init__.py"] = f"{m.group(1)}.{m.group(2)}.{m.group(3)}"

    # blender_manifest.toml: version = "0.5.2"
    manifest_path = os.path.join(root, "blender_manifest.toml")
    v = extract_version(manifest_path, r'^version\s*=\s*"(\d+\.\d+\.\d+)"')
    if v:
        versions["blender_manifest.toml"] = v

    # README.md badge: shields.io/badge/version-0.5.2-
    readme_path = os.path.join(root, "README.md")
    v = extract_version(readme_path, r"badge/version-(\d+\.\d+\.\d+)-")
    if v:
        versions["README.md (badge)"] = v
    # README.md testo: (v0.5.2)
    v2 = extract_version(readme_path, r"\(v(\d+\.\d+\.\d+)\)")
    if v2:
        versions["README.md (text)"] = v2

    # README.it.md badge
    readme_it_path = os.path.join(root, "README.it.md")
    v = extract_version(readme_it_path, r"badge/version-(\d+\.\d+\.\d+)-")
    if v:
        versions["README.it.md (badge)"] = v
    v2 = extract_version(readme_it_path, r"\(v(\d+\.\d+\.\d+)\)")
    if v2:
        versions["README.it.md (text)"] = v2

    # CHANGELOG.md: ## [0.5.2]
    changelog_path = os.path.join(root, "CHANGELOG.md")
    v = None
    try:
        with open(changelog_path, "r", encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                if line.startswith("## ["):
                    m = re.search(r"## \[(\d+\.\d+\.\d+)\]", line)
                    if m:
                        v = m.group(1)
                        break
    except OSError:
        pass
    if v:
        versions["CHANGELOG.md"] = v

    if not versions:
        print("VERSION_MISMATCH | reason=no version found in any file")
        return 1

    unique = set(versions.values())
    if len(unique) > 1:
        print("VERSION_MISMATCH | " + " | ".join(f"{k}={v}" for k, v in versions.items()))
        return 1

    version = next(iter(unique))
    # Controlli extra non bloccanti: nome, licenza, maintainer
    warnings = []
    # Nome in bl_info vs manifest
    init_name = extract_version(init_path, r'"name":\s*"([^"]+)"')
    manifest_name = extract_version(manifest_path, r'^name\s*=\s*"([^"]+)"')
    if init_name and manifest_name and init_name != manifest_name:
        warnings.append(f"name_mismatch: init='{init_name}' manifest='{manifest_name}'")
    # Licenza in manifest
    manifest_license = extract_version(manifest_path, r'license\s*=\s*\[\s*\n?\s*"([^"]+)"')
    if not manifest_license:
        warnings.append("license missing in blender_manifest.toml")
    # Maintainer
    manifest_maint = extract_version(manifest_path, r'^maintainer\s*=\s*"([^"]+)"')
    if not manifest_maint:
        # Fallback senza ancoraggio ^ (se il file ha BOM o spazi extra)
        manifest_maint = extract_version(manifest_path, r'maintainer\s*=\s*"([^"]+)"')
    if not manifest_maint:
        warnings.append("maintainer missing in blender_manifest.toml")

    if warnings:
        for w in warnings:
            print(f"VERSION_WARNING | {w}")

    print(f"VERSION_CHECK_OK | version={version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
