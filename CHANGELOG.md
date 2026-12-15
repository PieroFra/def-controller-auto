# Changelog

All notable changes to CTRL_DEF (Auto Rig Layers) are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/)
and the project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.2.0] - 2026-12-15

### Added

- **6 Built-in Procedural Custom Shapes (`ctrl_def_mods/ctrl_def_shapes.py`):** pure `bpy` shared wireframe shapes (`CIRCLE`, `CUBE`, `SPHERE`, `ARROW`, `CROSS`, `DIAMOND`) stored in hidden `CTRL_Shapes` collection as out-of-the-box fallback when Bone Widget is not installed (`widget_provider`: `AUTO` / `BUILTIN` / `BONEWIDGET`), with `auto_widgets_on_generate` and `DIAMOND`/`SPHERE` auto-shapes for IK/Pole targets. Fresh rigs now pass `rig_score 30/30` (`2.1 OK`, `5.6 OK`) without optional extensions.
- **Native Blender 4.2+ Auto-Color Coding (`_apply_bone_color`):** automatic `BoneColor.palette` assignment by side and role (`THEME04` blue `.L`, `THEME01` red `.R`, `THEME09` yellow center, `THEME03` green `IK_*`, `THEME06` purple `IK_*_pole`/`POLE_*`), with `auto_color_sides` toggle.
- **Multi-Convention Side Detection & Mirroring (`_side_of`, `_mirror_name`):** full support for `.L/.R`, `.l/.r`, `_L/_R`, `_l/_r` (including Blender `.001` suffixes) and `Left`/`Right` word/camelCase tokens (`mixamorig:LeftArm`, `upperarm_l`, `armLeft`, `LEFT_ARM`) while avoiding false positives (`cleft`, `bright`, `lefty`, `leftover`, `rightful`).
- **1-Click Auto-Rig Templates (`ctrl_def.auto_rig_template`):** `AUTO_DETECT`, `MIXAMO`, `UNREAL_MANNEQUIN`, `RIGIFY_DEF` templates that detect skeleton conventions, generate controllers with built-in shapes and colors, bind deform bones, validate parent-child limb hierarchies, create up to 4 IK + Pole chains, and wire IK/FK switch drivers in one click.

### Fixed

- Multi-armature safety in `_purge_unused_shapes`: checks all armatures in `bpy.data.objects` before deleting shared `CTRL_DEF_SHAPE_*` objects.
- `_rig_check_2_1` and `_rig_check_5_6` skip hidden mechanical `MCH`/`ORG` bones so multi-layer pipelines score cleanly; `CTRLDEF_OT_create_widget` fallback also skips `MCH`/`ORG` bones.
- Guarded invalid (`<= 0` or `NaN`) widget scales and re-linked `CTRL_Shapes` collection if deleted by the user.

### Tests

- Added 8 new headless tests (`test_builtin_shapes_all_six`, `test_auto_color_sides_and_ik`, `test_rig_score_30_out_of_30_out_of_the_box`, `test_side_detection_and_mirror_multi_convention`, `test_auto_rig_template_mixamo`, `test_auto_rig_template_unreal_mannequin`, `test_auto_rig_template_rigify_def`, `test_v120_bug_hunt_fixes`).
- Local suite total: **87/87 checks passed, 0 failed** on Blender `5.2.0 LTS` (`VERIFY_OK`, UI probe `56` labels IT/EN `flagged=0`, `tight=0`).

## [1.1.1] - 2026-12-14

### Fixed

- IK/FK driver refresh (`ctrl_def_mods/ctrl_def_properties.py`): `_on_ik_fk_update` skips `IK_*_pole` bones when writing the `ik_fk` custom property and calls `obj.update_tag()` when any target changes, so moving `ik_fk_switch` updates `CTRL_DEF_IK` influence immediately without a manual depsgraph tag.
- IK target space UI forwarding (`ctrl_def_mods/ctrl_def_ui.py`): the panel button now passes `stg.ik_target_space` to `ctrl_def.set_ik_target_space`.
- Interactive dialogs and context resolution (`ctrl_def_mods/ctrl_def_operators.py`): added `invoke()` to `ctrl_def.manifest`, `ctrl_def.manifest_diff`, and `ctrl_def.remap`, plus `_remap_resolve_context` to resolve source and target armatures from the active selection when names are omitted.
- Parented `snap_fk_to_ik` and `AXIS_ANGLE` pose loading (`ctrl_def_mods/ctrl_def_operators.py`): `snap_fk_to_ik` computes `matrix_basis` relative to `bone.parent` when parented, and `load_pose` converts `AXIS_ANGLE` bones cleanly alongside `QUATERNION` and Euler modes.
- Empty `prefix_def` handling (`ctrl_def_mods/ctrl_def_shapes.py`, `ctrl_def_generation.py`, `ctrl_def_operators.py`, `ctrl_def_ui.py`): `_is_def_bone(bone, "")` returns `False` instead of matching every bone; generation, `_diagnose_def_selection`, `_rig_check_1_1`, `_rig_check_3_3`, and panel counts fall back to `use_deform` while excluding `MCH_`, `ORG_`, `IK_`, and `prefix_ctrl`.
- Duplicate operator entry (`ctrl_def_mods/ctrl_def_main.py`): removed the duplicate `CTRLDEF_OT_apply_ik_fk` entry from `_classes`.
- Portable test runner (`tools/scripts/run_tests.ps1`, `tests/run_blender.py`): derives the repository root dynamically instead of embedding a machine path.

### Tests

- Added `test_bug_hunt_ui_and_driver_fixes`, `test_realistic_biped_deformed_mesh_all_29_ops`, and `test_real_assets_rig_sintetici_and_audit_rig` in `tests/test_ctrl_def.py`.
- Local suite total: 79 checks passed, 0 failed (71 functional + 8 snapshot/diff; `ExpectedTotal = 79`).
- Blender 5.2.0 LTS UI probe (`flagged=0`, 56 labels IT/EN) and GUI gate passed (`17/17` steps plus unregister/register lifecycle, logged in `docs/GUI_GATE_REPORT.md`).

## [1.1.0] - 2026-12-08

### Added

- Flexible source mode (`source_mode`: `PREFIX` vs `SELECTED`): generate controller chains from any selected bones without requiring a `DEF_` prefix.
- Custom Bone Collection (`custom_collection_name`): assign generated chains to a user-specified Bone Collection (auto-created if missing) instead of hardcoding `CTRLS`.
- Native flexible constraint binder (ACTD integration): choose constraint type (`COPY_TRANSFORMS`, `COPY_ROTATION`, `COPY_LOCATION`, `COPY_SCALE`, `DAMPED_TRACK`, `TRACK_TO`, `CHILD_OF`), evaluation space (`WORLD`, `POSE`, `LOCAL`), `influence`, and optional 1-click `auto_bind_on_generate`.

## [1.0.0] - 2026-12-04

### Added

- IK Rig Check (`ctrl_def.rig_check`): read-only inspection of generated IK chains, reporting `CTRL_DEF_IK` constraints left on the chain root (legacy rigs `<= 0.5.2` where IK never bends), missing drivers and IK/FK switches, and orphan or dangling poles. The same report feeds into `ctrl_def.diagnose`.
- One-click migration (`ctrl_def.rig_migrate`): moves `CTRL_DEF_IK` constraints from the root to the chain tip while preserving target, subtarget, pole, `chain_count`, and `influence`, removes the stale driver from the old position, and recreates missing `ik_fk` custom properties and drivers. Idempotent, with a JSON report of modified items; migrates rigs generated from 0.2.0 onward.
- Preset compatibility (V2): keys of `_SETTINGS_KEYS` missing from a preset JSON fall back to their declared default with a warning listing them; unknown keys are ignored and named; invalid values (obsolete enum items, wrong types) are skipped without failing the rest of the file. Tested round-trip against `tests/fixtures/preset_0.5.2.json`.
- Multi-chain bake (V3): `ctrl_def.bake_ik_to_fk` bakes all chains selected in Pose Mode in one pass; snap and bake honor the current selection (when nothing is selected, all chains are processed for script compatibility).
- Scripted GUI gate in the release checklist (V4): releases pass a scripted gate in a real Blender window (isolated temporary profile) with verdict `GUI_GATE_OK`, in addition to headless suites and the UI probe.

### Fixed

- Dynamic IT/EN localization on IK and Browser dropdowns: `ik_pole_source`, `ik_target_space`, and `bone_layer_filter` previously used static lists evaluated once at import time, leaving dropdowns stuck in the startup language; they now use cached `_items_*` callbacks like the other enums.
- Orphan IK/FK driver cleanup after bake: removed the leftover F-curve pointing to the deleted constraint (now flagged by `rig_check`).
- Edge-case bug hunt (V4) across V1, V2, and V3: empty armatures, rigs without constraints, registries with missing bones or corrupt JSON, `rig_check`/`rig_migrate` on rigs without `DEF_` bones, `load_preset` on empty/corrupt/non-preset files, and `bake_ik_to_fk` with no active action, verified with 8 dedicated probes.

### Compatibility

- Preserved all properties, `bl_idname`s, Bone Collections, and registry keys: `0.5.x`/`0.6.x` presets and saved `.blend` files remain valid.

### Tests

- 69 tests green (61 functional + 8 snapshot/diff) on Blender 4.2 LTS and 5.2 (Ubuntu and Windows); UI probe `flagged=0` (IT/EN); GUI gate `GUI_GATE_OK | steps=14 | failed=0 | errors_warnings=0`.

## [0.6.0] - 2026-11-30

### Added

- IK/FK Switch (`ctrl_def.apply_ik_fk` and `ik_fk_switch` slider): opt-in driver on every `CTRL_DEF_IK` constraint influence, reading the `ik_fk` custom property on the IK target pose bone (pose domain, zero dependency cycles). Rig Score check 2.6 ("influence driven by a switch") passes on driven rigs.
- Snap FK to IK (`ctrl_def.snap_fk_to_ik`): moves the IK target (and pole, re-projected along the FK bend plane) onto the tip of the FK-posed chain so switching back to IK keeps the pose (round-trip tested).
- Pose Library CTRL (`ctrl_def.save_pose` / `ctrl_def.load_pose`): JSON pose save/load of CTRL controllers (rot/loc/scale, frame-agnostic) with optional linear blend (`factor` 0..1).
- Bone Browser: search field and layer filter (`DEF`/`MCH`/`ORG`/`CTRL`/`IK`/`Other`) in a collapsible panel section; registered controllers count toward the CTRL layer even with clean names; read-only.

### Fixed

- IK chains now bend as multi-bone chains: `add_ik` places the `CTRL_DEF_IK` constraint on the chain tip (Blender evaluates IK from effector up through ancestors). Until 0.5.2 the constraint sat on the root, where Blender sees a 1-bone chain, causing bent FK poses to jump ~0.4 m on Snap FK to IK. Re-running `add_ik` on an existing rig removes the stale root constraint.
- `apply_ik_fk` creates the IK/FK driver on every chain: the idempotency check previously compared only the constraint name (`CTRL_DEF_IK`, shared across chains), leaving second and later chains without drivers on multi-chain rigs.
- `save_pose` archives the visual (depsgraph-evaluated) pose rather than the stale FK basis values when IK is active, preventing ~0.5 m jumps on FK reload.

### Tests

- 55 tests green (4 new in this cycle: IK/FK driver, FK-to-IK round-trip, pose library round-trip + blend, bone browser filter; plus regressions `test_snap_fk_to_ik_bent_pose`, `test_ik_fk_driver_due_catene`, and `test_pose_library_ik_visual`).

## [0.5.2] - 2026-11-22

### Fixed

- Rig Score ignores not-applicable checks so a healthy rig reaches the full score.
- Rig Score false positives: `DEF` prefixes matched case-insensitively, `use_deform` judged on real weights, and driver targets and pose bone custom properties count as references.
- Naming Doctor works with a mesh active and exposes a sidebar field for the rename map.
- Rig Score box displays one category per row without truncated labels.

### Changed

- Sidebar guide extended to 7 steps.

### Tests

- 40 tests green.

## [0.5.1] - 2026-11-22

### Fixed

- Rig Score box and Naming Doctor work when a mesh is active (armature resolved via modifier, parent, or selection).
- Empty `rename_map` succeeds as a no-op.
- Hardened `_resolve_armature`, `_nd_validate_map`, and mode restore.

## [0.5.0] - 2026-11-18

### Added

- Rig Health Score (`ctrl_def.rig_score`): 30 checks across 5 categories with a summary score out of 30.
- Remap (`ctrl_def.remap`): transfers controller poses from a source rig to a target rig using the DEF-to-CTRL mapping.
- Manifest + Diff (`ctrl_def.manifest` / `ctrl_def.manifest_diff`): structural JSON snapshot of the rig plus a diff command that warns about drift before regenerating.
- Auto-Collection (`ctrl_def.auto_collection`): automatic controller collections.
- Handoff Animator (`ctrl_def.handoff_animator`) and Restore Rigger (`ctrl_def.restore_rigger`): one-click handoff to the animator with reversible restore.
- Naming Doctor Safe Rename (`ctrl_def.naming_doctor`): batch rename of DEF/CTRL bones with safe updates.
- Character Picker auto (`ctrl_def.character_picker`): automatic character picker with 7 groups.

### Fixed

- Five post-test fixes (`manifest_diff` baseline order and `CANCELLED` state, `rig_score`, `auto_collection`, `character_picker` Face/IK keywords, and i18n).
- Complete i18n coverage for UI labels.
- Rig Health Score: added the 30th check (custom shape on controllers, Delivery category), bringing the score to 30 measured items (`fix6-g1`).
- Depsgraph warning fix.

### Changed

- Ergonomic panel reorganization (v0.5.0).

### Verified

- Gates passed: `fix6-g1`, `harden-g2` (registry JSON dict/batch O(N) hardening, `try/finally` `mode_set`, `bake_ok` guard, 4.2/5.2 selection compatibility, empty collection cleanup), `opt-gui-g2` (O(1) registry cache, depsgraph warning fix, GUI layout), `coll-polish-g2` (automatic DEF collection on generate and IK collection on `add_ik`, hide handoff on MCH/ORG bones, empty collection pruning on remove, `ctrl_def.character_picker`), `auto-suite-35-g2` (35 tests, `ExpectedTotal` aligned), `zero-leak-g1` (dependency cycle fix on `parent=ROOT` with multi-layer pipelines, orphaned widget Mesh datablock cleanup).

### Tests

- 35 tests green.

## [0.4.0] - 2026-11-16

### Added

- Snap IK to FK: snap IK chains back onto the FK pose in one click.
- Bake IK to FK: bake the IK result onto FK controls with keyframes.
- Space switching for IK targets: World, Local, and Object target spaces.
- IK chains up to 8 bones per chain.
- Pole direction source (`ik_pole_source`): `BONE` (default, chain bend vector) or `MESH` (derived from mesh vertices).
- Remap (`ctrl_def.remap`): transfer controller poses from a source rig to a target rig using the DEF-to-CTRL mapping.
- Manifest + Diff (`ctrl_def.manifest` / `ctrl_def.manifest_diff`): structural JSON snapshot of the rig (registry, hierarchy, constraints, IK, deform) plus a drift diff command.
- Auto Collection (`ctrl_def.auto_collection`): idempotent organization of bones into `CTRLS`/`IK`/`DEF` collections.
- Handoff Animator (`ctrl_def.handoff_animator`) and Restore Rigger (`ctrl_def.restore_rigger`): one-click animator handoff (`CTRLS` visible, `DEF` hidden, `MCH`/`ORG` locked) with reversible restore.
- Naming Doctor Safe Rename (`ctrl_def.naming_doctor`): batch rename of DEF/CTRL bones, updating the registry, constraints, widget shapes, IK targets, and parents.
- Character Picker auto (`ctrl_def.character_picker`): 7-group picker (Root / Spine / Arms / Legs / Face / IK / Pole) derived from bone hierarchy and mirror naming.

### Fixed

- `manifest_diff` (`fix1-g1`): baseline order no longer produces false drift; `CANCELLED` state handled cleanly.
- `rig_score` (`fix2-g1`): eliminated false positive scores in sections 1.5, 5.1, 5.2, and 3.5.
- `auto_collection` (`fix3-g1`): MCH/ORG bones handled accurately and unassignment is idempotent.
- `character_picker` (`fix4-g1`): Italian keyword for head, Face group assignment, and IK suffix recognized.
- i18n (`fix5-g1`): added 22 missing translation keys to Italian and English dictionaries; guarded by `test_i18n_complete`.

### Verified

- Gates passed: `snap-f-g3`, `bake-g3`, `space-h-g2`, `module-c-g1`, `module-a-g5`, `module-b-g2`, `module-c3-g2`, `module-d4-g3`, `module-e5-g3`, `module-f6-g3`, `module-g7-g1`, `fix1-g1` through `fix5-g1`. 28 tests green.

## [0.3.3] - 2026-11-13

### Changed

- Packaging: repeatable `package_release.ps1` build with verified clean install in an isolated Blender profile.
- Added an end-to-end check covering the controller bone rename path.

## [0.3.2] - 2026-11-05

### Fixed

- Packaging: ZIP includes complete `__init__.py` and `ctrl_def_mods` package.

## [0.3.1] - 2026-11-05

### Fixed

- Version bump for Blender Extensions upload (no functional changes over 0.3.0).

## [0.3.0] - 2026-11-04

### Added

- Multi-layer rigging pipeline (`DEF -> ORG -> MCH -> CTRL` and variants: `DEF -> MCH -> CTRL`, `MCH -> ORG`, `ORG -> CTRL`, `Custom`) with auto-hidden `ORG`/`MCH` collections and Location/Rotation/Scale locks (`lock_mch_org`).
- World `+Y`-aligned IK targets (`ik_align_world_y = True`, `roll = 0.0`) at the chain tip, with automatic Pole Target (`ik_create_pole`) along the elbow/knee bend vector.
- One-click "Bind DEF to CTRL (ACTD)" (`ctrl_def.bind_actd`): multi-hop constraint chain (`DEF <- ORG <- MCH <- CTRL`) with zero dependency cycles; uses A.C.T.D. when installed or falls back to native `COPY_TRANSFORMS` constraints from the internal registry.
- Controller bone creation from `DEF_` bones: clean naming without prefix (Blender/Rigify convention) or custom prefix (e.g. `CTRL_`), matching orientation and roll, default FK chain hierarchy (`use_deform = False`).
- Automatic shared geometric custom shapes (Circle, Cube, Sphere, Arrow, Cross) and Blender theme palette colors (Red, Green, Blue).
- Automatic grouping in the `CTRL` Bone Collection with selectable parent hierarchy (CTRL FK Chain, Parent Bone, Root, None, Same DEF).
- Automatic mirroring of symmetrical pairs (`.L` / `.R`).
- JSON registry tracking on the armature with one-click clean removal.
- Built-in quick presets (Default, Biped Arm, Root Controller, Face).
- Direct integration with Auto Copy Transforms DEF (A.C.T.D.) and modular `ctrl_def_mods\` package layout.
