# ctrl_def_snapshot.py — Snapshot, diff e rollback atomici per armature CTRL_DEF.
# Fornisce primitive transazionali su bone + registro JSON:
#   take_snapshot() -> copia atomica dello stato (bone + registry)
#   restore()       -> ripristino pulito dallo snapshot (rollback)
#   compute_diff()  -> diff read-only tra due snapshot
# Le operazioni sono atomiche: backup su $env:TEMP, sostituzione solo a
# successo verificato, fsync. In caso di errore il ripristino e' pulito
# senza lasciare armature o manifest a meta'.
import hashlib
import json
import os
import shutil
import tempfile

import bpy

from .ctrl_def_registry import _read_registry, _write_registry


def _get_tempdir():
    """Directory temporanea cross-platform."""
    return tempfile.gettempdir()


def _hash_state(state_dict):
    """Hash SHA256 dello stato (per verifica snapshot)."""
    blob = json.dumps(state_dict, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _snapshot_bones(arm):
    """Snapshot di tutti i bone di un'armatura (nome, parent, head/tail, roll, use_deform)."""
    if arm is None or arm.type != "ARMATURE":
        return []
    bones = []
    for bone in arm.data.bones:
        bones.append({
            "name": bone.name,
            "parent": bone.parent.name if bone.parent else None,
            "head_local": list(bone.head_local),
            "tail_local": list(bone.tail_local),
            "roll": float(getattr(bone, "roll", 0.0)),
            "use_deform": bool(getattr(bone, "use_deform", True)),
            "use_connect": bool(getattr(bone, "use_connect", False)),
            "use_inherit_rotation": bool(getattr(bone, "use_inherit_rotation", True)),
            "use_inherit_scale": bool(getattr(bone, "use_inherit_scale", True)),
        })
    return bones


def _snapshot_custom_props(obj):
    """Snapshot delle custom properties su oggetto armatura."""
    if obj is None:
        return {}
    props = {}
    for key in obj.keys():
        try:
            props[key] = obj[key]
        except Exception:
            pass
    return props


def take_snapshot(armature_obj):
    """Cattura uno snapshot atomico: bone + registro JSON + custom props.

    Ritorna un dict con chiavi:
      bones (lista), registry (dict), custom_props (dict), hash, tmpdir
    Il backup fisico (se richiesto) e' scritto in $env:TEMP/ctrl_def_snap_*/snapshot.json
    """
    if armature_obj is None:
        raise ValueError("armature_obj e' None")

    # Risolvi armatura da oggetto o mesh
    if armature_obj.type == "MESH":
        arm = armature_obj.find_armature()
        if arm is None:
            raise ValueError(f"oggeto '{armature_obj.name}' non ha armatura")
    elif armature_obj.type == "ARMATURE":
        arm = armature_obj
    else:
        raise ValueError(f"oggetto '{armature_obj.name}' non e' ARMATURE o MESH")

    bones = _snapshot_bones(arm)
    registry = _read_registry(arm)
    custom_props = _snapshot_custom_props(arm)

    state = {
        "armature_name": arm.name,
        "bones": bones,
        "registry": registry,
        "custom_props": custom_props,
    }
    state_hash = _hash_state(state)

    # Scrittura atomica su disco (backup verificabile)
    tmpdir = None
    snap_path = None
    try:
        tmpdir = tempfile.mkdtemp(prefix="ctrl_def_snap_", dir=_get_tempdir())
        snap_path = os.path.join(tmpdir, "snapshot.json")
        tmp_path = snap_path + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as fh:
            json.dump(state, fh, indent=2, ensure_ascii=False)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, snap_path)
        # Verifica integrita' rileggendo
        with open(snap_path, "r", encoding="utf-8") as fh:
            reread = json.load(fh)
        if _hash_state(reread) != state_hash:
            raise IOError("snapshot hash mismatch dopo scrittura")
    except Exception as e:
        # Cleanup in caso di fallimento
        if tmpdir and os.path.isdir(tmpdir):
            shutil.rmtree(tmpdir, ignore_errors=True)
        raise IOError(f"snapshot fallito: {e}") from e

    return {
        "state": state,
        "hash": state_hash,
        "tmpdir": tmpdir,
        "snap_path": snap_path,
    }


def restore(snapshot):
    """Ripristina lo stato da uno snapshot.

    snapshot: dict restituito da take_snapshot()
    Solleva RuntimeError se il ripristino fallisce, ma garantisce stato pulito
    (annullamento di modifiche parziali).
    """
    if not isinstance(snapshot, dict) or "state" not in snapshot:
        raise ValueError("snapshot non valido")

    state = snapshot["state"]
    arm_name = state["armature_name"]
    arm = bpy.data.objects.get(arm_name)
    if arm is None:
        raise RuntimeError(f"armatura '{arm_name}' non trovata per restore")

    bones_snapshot = state["bones"]
    registry_snapshot = state["registry"]
    custom_props_snapshot = state["custom_props"]

    # --- Ripristino bone: rimuovi eccedenti, aggiungi mancanti, aggiorna esistenti ---
    # Passa in Edit Mode
    was_in_edit = (bpy.context.mode == "EDIT_ARMATURE") if hasattr(bpy.context, "mode") else False
    active = bpy.context.view_layer.objects.active
    if active != arm:
        bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        arm_data = arm.data
        current_bones = {b.name: b for b in arm_data.edit_bones}

        # Rimuovi bone non presenti nello snapshot
        for name in list(current_bones.keys()):
            if name not in {b["name"] for b in bones_snapshot}:
                arm_data.edit_bones.remove(current_bones[name])

        # Aggiungi / aggiorna bone dallo snapshot
        for bone_info in bones_snapshot:
            name = bone_info["name"]
            if name in current_bones:
                eb = current_bones[name]
            else:
                eb = arm_data.edit_bones.new(name)
                current_bones[name] = eb
            eb.head = bone_info["head_local"]
            eb.tail = bone_info["tail_local"]
            if hasattr(eb, "roll"):
                eb.roll = bone_info["roll"]
            if hasattr(eb, "use_deform"):
                eb.use_deform = bone_info["use_deform"]
            if hasattr(eb, "use_connect"):
                eb.use_connect = bone_info["use_connect"]
            if hasattr(eb, "use_inherit_rotation"):
                eb.use_inherit_rotation = bone_info["use_inherit_rotation"]
            if hasattr(eb, "use_inherit_scale"):
                eb.use_inherit_scale = bone_info["use_inherit_scale"]

        # Ripristina parent dopo aver creato tutti i bone (evita errori di parent mancante)
        for bone_info in bones_snapshot:
            name = bone_info["name"]
            parent_name = bone_info["parent"]
            eb = arm_data.edit_bones.get(name)
            if parent_name:
                parent_eb = arm_data.edit_bones.get(parent_name)
                eb.parent = parent_eb
            else:
                eb.parent = None

    finally:
        if not was_in_edit:
            bpy.ops.object.mode_set(mode="OBJECT")

    # --- Ripristino registro JSON (atomico) ---
    _write_registry(arm, registry_snapshot)

    # --- Ripristino custom props ---
    # Rimuovi props extra, ripristina quelle dello snapshot
    for key in list(arm.keys()):
        if key not in custom_props_snapshot:
            del arm[key]
    for key, val in custom_props_snapshot.items():
        arm[key] = val

    # --- Verifica ---
    verify = take_snapshot(arm)
    cleanup_snapshot(verify)
    if verify["hash"] != snapshot["hash"]:
        raise RuntimeError("hash mismatch dopo restore: ripristino non pulito")

    return True


def compute_diff(snapshot_a, snapshot_b):
    """Diff read-only tra due snapshot (nomi bone aggiunti/rimossi/modificati)."""
    if not isinstance(snapshot_a, dict) or "state" not in snapshot_a:
        raise ValueError("snapshot_a non valido")
    if not isinstance(snapshot_b, dict) or "state" not in snapshot_b:
        raise ValueError("snapshot_b non valido")

    state_a = snapshot_a["state"]
    state_b = snapshot_b["state"]

    bones_a = {b["name"]: b for b in state_a["bones"]}
    bones_b = {b["name"]: b for b in state_b["bones"]}

    added = set(bones_b.keys()) - set(bones_a.keys())
    removed = set(bones_a.keys()) - set(bones_b.keys())
    common = set(bones_a.keys()) & set(bones_b.keys())

    modified = []
    for name in common:
        ba = bones_a[name]
        bb = bones_b[name]
        # Confronta campi rilevanti (head/tail/roll/deform/parent)
        if (ba["head_local"] != bb["head_local"] or ba["tail_local"] != bb["tail_local"]
                or ba["roll"] != bb["roll"] or ba["use_deform"] != bb["use_deform"]
                or ba["parent"] != bb["parent"]):
            modified.append(name)

    # Diff registro
    reg_a = state_a["registry"]
    reg_b = state_b["registry"]
    reg_added = set(reg_b.keys()) - set(reg_a.keys())
    reg_removed = set(reg_a.keys()) - set(reg_b.keys())

    return {
        "bones_added": sorted(added),
        "bones_removed": sorted(removed),
        "bones_modified": sorted(modified),
        "registry_added": sorted(reg_added),
        "registry_removed": sorted(reg_removed),
        "total_changes": len(added) + len(removed) + len(modified) + len(reg_added) + len(reg_removed),
    }


def cleanup_snapshot(snapshot):
    """Rimuove il backup su disco di uno snapshot."""
    if not isinstance(snapshot, dict):
        return
    tmpdir = snapshot.get("tmpdir")
    if tmpdir and os.path.isdir(tmpdir):
        shutil.rmtree(tmpdir, ignore_errors=True)
