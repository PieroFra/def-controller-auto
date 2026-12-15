# Modulo main: registrazione delle classi e blocco di avvio.
import bpy
from bpy.props import PointerProperty

from .ctrl_def_generation import CTRLDEF_OT_generate
from .ctrl_def_operators import (CTRLDEF_OT_add_ik, CTRLDEF_OT_apply_ik_fk,
                                 CTRLDEF_OT_apply_preset,
                                 CTRLDEF_OT_auto_collection,
                                 CTRLDEF_OT_auto_rig_template,
                                 CTRLDEF_OT_bake_ik_to_fk, CTRLDEF_OT_bind_actd,
                                 CTRLDEF_OT_character_picker,
                                 CTRLDEF_OT_create_widget, CTRLDEF_OT_diagnose,
                                 CTRLDEF_OT_export_csv, CTRLDEF_OT_export_json,
                                 CTRLDEF_OT_handoff_animator,
                                 CTRLDEF_OT_load_preset, CTRLDEF_OT_load_pose,
                                 CTRLDEF_OT_manifest, CTRLDEF_OT_manifest_diff, CTRLDEF_OT_naming_doctor,
                                 CTRLDEF_OT_remove,
                                 CTRLDEF_OT_rig_check, CTRLDEF_OT_rig_migrate,
                                 CTRLDEF_OT_save_pose,
                                 CTRLDEF_OT_restore_rigger,
                                 CTRLDEF_OT_rig_score,
                                 CTRLDEF_OT_remap,
                                 CTRLDEF_OT_save_preset, CTRLDEF_OT_set_ik_target_space,
                                 CTRLDEF_OT_snap_ik_to_fk,
                                 CTRLDEF_OT_snap_fk_to_ik)
from .ctrl_def_properties import CTRLDEF_PG_settings
from .ctrl_def_ui import CTRLDEF_PT_constraints, CTRLDEF_PT_panel

# ===========================================================================
# Registrazione
# ===========================================================================
_classes = [
    CTRLDEF_PG_settings,
    CTRLDEF_OT_apply_preset,
    CTRLDEF_OT_auto_rig_template,
    CTRLDEF_OT_generate,
    CTRLDEF_OT_create_widget,
    CTRLDEF_OT_diagnose,
    CTRLDEF_OT_rig_score,
    CTRLDEF_OT_add_ik,
    CTRLDEF_OT_apply_ik_fk,
    CTRLDEF_OT_auto_collection,
    CTRLDEF_OT_character_picker,
    CTRLDEF_OT_handoff_animator,
    CTRLDEF_OT_restore_rigger,
    CTRLDEF_OT_set_ik_target_space,
    CTRLDEF_OT_snap_ik_to_fk,
    CTRLDEF_OT_snap_fk_to_ik,
    CTRLDEF_OT_remap,
    CTRLDEF_OT_bake_ik_to_fk,
    CTRLDEF_OT_export_json,
    CTRLDEF_OT_export_csv,
    CTRLDEF_OT_save_preset,
    CTRLDEF_OT_load_preset,
    CTRLDEF_OT_save_pose,
    CTRLDEF_OT_load_pose,
    CTRLDEF_OT_manifest,
    CTRLDEF_OT_manifest_diff,
    CTRLDEF_OT_naming_doctor,
    CTRLDEF_OT_bind_actd,
    CTRLDEF_OT_rig_check,
    CTRLDEF_OT_rig_migrate,
    CTRLDEF_OT_remove,
    CTRLDEF_PT_panel,
    CTRLDEF_PT_constraints,
]


def _register_class_safe(cls):
    """Registra una classe ignorando i doppi registri (reload dell'addon)."""
    if getattr(cls, "is_registered", False):
        return
    try:
        bpy.utils.register_class(cls)
    except ValueError as exc:
        if "already registered" not in str(exc):
            raise


def _unregister_class_safe(cls):
    """Annulla la registrazione di una classe ignorando quelle gia' assenti."""
    try:
        bpy.utils.unregister_class(cls)
    except (RuntimeError, ValueError):
        pass


def register():
    for cls in _classes:
        _register_class_safe(cls)
    if not hasattr(bpy.types.Scene, "ctrl_def_settings"):
        bpy.types.Scene.ctrl_def_settings = PointerProperty(type=CTRLDEF_PG_settings)


def unregister():
    if hasattr(bpy.types.Scene, "ctrl_def_settings"):
        del bpy.types.Scene.ctrl_def_settings
    for cls in reversed(_classes):
        _unregister_class_safe(cls)


if __name__ == "__main__":
    register()


