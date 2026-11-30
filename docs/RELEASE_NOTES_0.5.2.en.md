# Auto Rig Layers (CTRL_DEF) 0.5.2

This release makes the rig score clearer, fixes armature resolution in cases
that used to produce false positives, and adds a built-in guide in two
languages.

## Rig Score always visible

The rig score now shows in the Setup panel even before the first run: a
placeholder tells you the action exists, so you don't have to guess from the
operator bar. After the run the real score replaces it.

The score stays split into 5 categories, one per row, instead of a single
compact row: you can see at a glance which item weighs least.

## More reliable armature detection

Active armature resolution now follows three paths in order: first the
Armature modifier of a selected object, then the Armature parent, finally
direct selection. Before 0.5.2, a rig with the mesh active and the armature
only as parent or only as modifier could go undetected.

This closes three false positives of the analysis, affecting checks
1.2, 1.4 and 1.5: valid armatures were marked as insufficient when the active
object was not the armature itself.

## Naming Doctor with a persistent map

The Naming Doctor now writes the rename map to a JSON file and shows it in
the sidebar: every proposed entry stays visible and verifiable before and
after applying. With an empty map the operator does nothing and leaves the
rig untouched: no empty renames, no error message.

## Built-in guide

A 7-step guide, in Italian and English, walks you through first use: from
recognizing DEF_ bones to finished controllers. It opens from the sidebar,
no need to read the README.

## Compatibility

Compatible with Blender 4.2 and 5.2 (minimum 4.2.0). The test suite passes
40 out of 40 checks.

## Package

Artifact: `dist\ctrl_def-0.5.2.zip` (83,575 bytes), SHA256
`7f0ebdee40aea9b3dfc679f395f5352e755f910d7b4f8ad420b6900d4c48e94b`.
Contains 14 entries: `__init__.py`, `blender_manifest.toml`, `README.md`,
`README.it.md`, `LICENSE` and the 9 modules of `ctrl_def_mods/`. The manifest
declares `version = "0.5.2"` and `blender_version_min = "4.2.0"`.
