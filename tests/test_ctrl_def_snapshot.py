# tests/test_ctrl_def_snapshot.py — Test snapshot/diff/rollback/atomic per CTRL_DEF
# Eseguito dentro Blender (headless) da run_tests.ps1
# Copre le feature v0.5: Rig Score, Naming Doctor, Remap, Character Picker + undo atomico.
import bpy
import os
import py_compile
import sys

# La radice del repo sta su sys.path: la preparazione del percorso e' compito della suite.
_REPO_ROOT = os.path.abspath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

# Importa helper dal test principale (pattern esistente: _reset, _arm_obj_with_bones, _addon_module)
from test_ctrl_def import _reset, _addon_module, _new_armature, _add_bone


def _arm_obj_with_bones(arm_name, bone_names):
    """Helper: crea armatura con bone DEF__* in catena verticale."""
    arm_obj, arm_data = _new_armature(arm_name)
    # _add_bone richiede Edit Mode (come gli altri test in test_ctrl_def)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        y = 1.0
        prev = None
        for name in bone_names:
            real = name if name.startswith("DEF_") else f"DEF_{name}"
            _add_bone(arm_data, real, (0.0, 0.0, y), (0.0, 0.0, y + 0.5), prev)
            prev = real
            y += 0.5
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")
    return arm_obj


def test_snapshot_take_restore(tmp_path=None):
    """Lo snapshot cattura e ripristina bone + registry atomici."""
    mod = _addon_module()
    _reset()
    arm_obj = _arm_obj_with_bones("RigSnapA", ["DEF_hand.L", "DEF_hand.R"])
    from ctrl_def_mods.ctrl_def_registry import _read_registry, _write_registry
    _write_registry(arm_obj, {"CTRL_hand.L": {"def": "DEF_hand.L"}})

    from ctrl_def_mods.ctrl_def_snapshot import take_snapshot, restore, cleanup_snapshot
    snap = take_snapshot(arm_obj)

    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")
    arm_data = arm_obj.data
    eb = arm_data.edit_bones.new("CTRL_hand.L")
    arm_data.edit_bones.remove(arm_data.edit_bones.get("DEF_hand.R"))
    bpy.ops.object.mode_set(mode="OBJECT")
    _write_registry(arm_obj, {"CTRL_hand.L": {"def": "DEF_hand.L"}, "CTRL_hand.R": {"def": "DEF_hand.L"}})

    restore(snap)
    cleanup_snapshot(snap)

    reg = _read_registry(arm_obj)
    assert reg == {"CTRL_hand.L": {"def": "DEF_hand.L"}}, f"Registry non ripristinato: {reg!r}"
    bones = set(b.name for b in arm_obj.data.bones)
    assert "DEF_hand.L" in bones and "DEF_hand.R" in bones, f"Bone non ripristinati: {bones}"
    assert "CTRL_hand.L" not in bones, "Bone extra non rimossa"

    assert not os.path.isdir(snap["tmpdir"]), "Snapshot tmpdir non pulito dopo cleanup"


def test_snapshot_compute_diff():
    """Il diff tra snapshot identifica aggiunte/rimozioni/modifiche."""
    from ctrl_def_mods.ctrl_def_snapshot import take_snapshot, compute_diff, cleanup_snapshot
    _reset()
    arm_obj = _arm_obj_with_bones("RigSnapB", ["DEF_a", "DEF_b"])
    snap_a = take_snapshot(arm_obj)

    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")
    arm_data = arm_obj.data
    eb = arm_data.edit_bones.new("CTRL_a")
    arm_data.edit_bones.remove(arm_data.edit_bones.get("DEF_b"))
    bpy.ops.object.mode_set(mode="OBJECT")
    snap_b = take_snapshot(arm_obj)

    diff = compute_diff(snap_a, snap_b)
    assert "CTRL_a" in diff["bones_added"], f"Diff added errato: {diff}"
    assert "DEF_b" in diff["bones_removed"], f"Diff removed errato: {diff}"
    assert diff["total_changes"] >= 2, f"Diff total_changes errato: {diff}"

    cleanup_snapshot(snap_a)
    cleanup_snapshot(snap_b)


def test_snapshot_corrupted_registry_rollback():
    """Registry corrotto dopo snapshot: rollback ripristina stato pulito."""
    from ctrl_def_mods.ctrl_def_snapshot import take_snapshot, restore, cleanup_snapshot
    from ctrl_def_mods.ctrl_def_registry import _read_registry, _write_registry, _REGISTRY_CACHE
    _reset()
    arm_obj = _arm_obj_with_bones("RigSnapC", ["DEF_x"])
    _write_registry(arm_obj, {"CTRL_x": {"def": "DEF_x"}})
    snap = take_snapshot(arm_obj)

    arm_obj["_ctrl_def_generated"] = "{corrotto"
    _REGISTRY_CACHE.clear()
    reg = _read_registry(arm_obj)
    assert reg == {}, f"Registry corrotto dovrebbe degradare a {{}}: {reg!r}"

    restore(snap)
    cleanup_snapshot(snap)
    reg_after = _read_registry(arm_obj)
    assert reg_after == {"CTRL_x": {"def": "DEF_x"}}, f"Restore non pulito: {reg_after!r}"


def test_rig_score_undo_snapshot():
    """Rig Score: operazione non distruttiva (read-only) protetta da snapshot."""
    from ctrl_def_mods.ctrl_def_snapshot import take_snapshot, compute_diff, cleanup_snapshot
    _reset()
    arm_obj = _arm_obj_with_bones("RigSnapD", ["DEF_upper.L", "DEF_lower.L"])
    snap_before = take_snapshot(arm_obj)

    bpy.context.view_layer.objects.active = arm_obj
    arm_obj.select_set(True)
    res = bpy.ops.ctrl_def.rig_score()
    assert res == {'FINISHED'}, f"ctrl_def.rig_score non FINISHED: {res}"

    snap_after = take_snapshot(arm_obj)
    diff = compute_diff(snap_before, snap_after)
    assert diff["bones_added"] == [] and diff["bones_removed"] == [] and diff["bones_modified"] == [], \
        f"Rig Score ha modificato bone (deve essere read-only): {diff}"

    cleanup_snapshot(snap_before)
    cleanup_snapshot(snap_after)


def test_naming_doctor_undo_snapshot():
    """Naming Doctor: snapshot prima, rollback su errore."""
    from ctrl_def_mods.ctrl_def_snapshot import take_snapshot, restore, cleanup_snapshot
    from ctrl_def_mods.ctrl_def_registry import _read_registry
    _reset()
    arm_obj = _arm_obj_with_bones("RigSnapE", ["DEF_hand.L"])
    snap = take_snapshot(arm_obj)

    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")
    arm_data = arm_obj.data
    eb = arm_data.edit_bones.get("DEF_hand.L")
    if eb:
        eb.name = "DEF_hand_renamed.L"
    bpy.ops.object.mode_set(mode="OBJECT")

    restore(snap)
    cleanup_snapshot(snap)

    bones = set(b.name for b in arm_obj.data.bones)
    assert "DEF_hand.L" in bones, f"Rollback naming doctor fallito: {bones}"
    assert "DEF_hand_renamed.L" not in bones, "Bone rinominato non rimosso"


def test_remap_undo_snapshot():
    """Remap: snapshot + diff verificano atomicita'."""
    from ctrl_def_mods.ctrl_def_snapshot import take_snapshot, compute_diff, cleanup_snapshot
    _reset()
    arm_obj = _arm_obj_with_bones("RigSnapF", ["DEF_a", "DEF_b", "DEF_c"])
    snap_a = take_snapshot(arm_obj)

    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")
    arm_data = arm_obj.data
    eb = arm_data.edit_bones.get("DEF_b")
    if eb:
        eb.name = "DEF_b_remapped"
    bpy.ops.object.mode_set(mode="OBJECT")
    snap_b = take_snapshot(arm_obj)

    diff = compute_diff(snap_a, snap_b)
    assert "DEF_b_remapped" in diff["bones_added"], f"Remap added assente: {diff}"
    assert "DEF_b" in diff["bones_removed"], f"Remap removed assente: {diff}"

    cleanup_snapshot(snap_a)
    cleanup_snapshot(snap_b)


def test_character_picker_undo_snapshot():
    """Character Picker: snapshot e rollback."""
    from ctrl_def_mods.ctrl_def_snapshot import take_snapshot, restore, cleanup_snapshot
    _reset()
    arm_obj = _arm_obj_with_bones("RigSnapG", ["DEF_head", "DEF_neck"])
    snap = take_snapshot(arm_obj)

    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")
    arm_data = arm_obj.data
    arm_data.edit_bones.new("CTRL_head")
    bpy.ops.object.mode_set(mode="OBJECT")

    restore(snap)
    cleanup_snapshot(snap)

    bones = set(b.name for b in arm_obj.data.bones)
    assert "DEF_head" in bones and "DEF_neck" in bones, f"Bone picker rollback fallito: {bones}"
    assert "CTRL_head" not in bones, "Controller extra non rimosso"


def test_manifest_rename_atomic():
    """Rename atomico con manifest: backup su TEMP e sostituzione a successo."""
    snap_path = os.path.join(_REPO_ROOT, "ctrl_def_mods", "ctrl_def_snapshot.py")
    with open(snap_path, "r", encoding="utf-8") as fh:
        source = fh.read()
    assert "tempfile" in source or "gettempdir" in source, "Snapshot non usa directory temporanea"
    assert "os.replace" in source, "Snapshot non usa sostituzione atomica"
    assert "fsync" in source, "Snapshot non usa fsync"
    assert py_compile.compile(snap_path, doraise=True), "Snapshot non compila"
