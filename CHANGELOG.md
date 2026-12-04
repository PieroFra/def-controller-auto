# Changelog — CTRL_DEF (Auto Rig Layers)

Tutte le modifiche notevoli di questo progetto verranno documentate in questo
file. Il formato si basa su [Keep a Changelog](https://keepachangelog.com/).

## [1.0.0] - 2026-12-04

### Added
- IK Rig Check (`ctrl_def.rig_check`): ispezione di sola lettura delle catene IK generate — constraint `CTRL_DEF_IK` lasciato sul root della catena (eredita ≤ 0.5.2, dove l'IK non piega mai), driver e switch IK/FK mancanti, pole orfani o pendenti. Lo stesso report entra come sezione dedicata in `ctrl_def.diagnose`.
- Migrazione one-click (`ctrl_def.rig_migrate`): sposta i vincoli `CTRL_DEF_IK` dal root alla punta della catena preservando target, subtarget, pole, `chain_count` e `influence`, rimuove il driver orfano della vecchia posizione, ricrea custom property `ik_fk` e driver dove mancano; idempotente e con report JSON di ciò che ha toccato. Ogni rig generato dalla 0.2.0 in poi è migrabile a un click.
- Compatibilità dei preset (V2): le chiavi di `_SETTINGS_KEYS` assenti da un JSON di preset tornano al default dichiarato con un avviso che le elenca; le chiavi sconosciute vengono ignorate e nominate; i valori invalidi (enum obsoleti, tipi sbagliati) vengono saltati senza far fallire il resto. Fixture versionata `tests/fixtures/preset_0.5.2.json` testata round-trip.
- Bake multi-catena (V3, chiude il fuori perimetro 0.6): `ctrl_def.bake_ik_to_fk` cuoce tutte le catene selezionate in Pose Mode in un colpo; snap e bake rispettano la selezione (senza selezione valgono tutte, comportamento precedente per script e flussi).
- Gate GUI nella checklist di release (V4): ogni release passa un gate scriptato in una finestra Blender reale (profilo isolato temporaneo) con verdetto verbatim `GUI_GATE_OK`, oltre ai test headless e al probe UI.

### Fixed
- I18N dinamica completata anche sulle enum IK/Browser: `ik_pole_source`, `ik_target_space` e `bone_layer_filter` usavano liste statiche valutate una sola volta all'import, quindi cambiando lingua le tendine restavano nella lingua di avvio; ora usano callback `_items_*` con cache come tutte le altre.
- Pulizia del driver IK/FK orfano dopo il bake: il driver puntava al constraint rimosso e restava come fcurve fantasma sull'armatura (segnalato da rig_check).
- Caccia bug edge case (V4) su V1+V2+V3: armature vuote, rig senza constraint, registro con bone mancanti o JSON corrotto, `rig_check`/`rig_migrate` su rig senza DEF, `load_preset` su file vuoto/corrotto/non-preset, `bake_ik_to_fk` senza action attiva — nessun crash, comportamenti di fallback verificati con 8 probe dedicati.

### Compatibility
- Nessun rename o rimozione di proprietà, `bl_idname`, Bone Collection o chiavi di registro: i preset `0.5.x`/`0.6.x` e i `.blend` salvati restano validi.

### Tests
- 69 test verdi (61 funzionali + 8 snapshot/diff), Blender 4.2 LTS e 5.2, ubuntu + windows; probe UI `flagged=0` IT/EN; gate GUI `GUI_GATE_OK | steps=14 | failed=0 | errors_warnings=0`.

## [0.6.0] - 2026-11-30

### Added
- IK/FK Switch (`ctrl_def.apply_ik_fk` + `ik_fk_switch` slider): opt-in driver on every `CTRL_DEF_IK` constraint influence, reading the `ik_fk` custom property of the IK target pose bone (pose domain, no dependency cycles). The Rig Score check 2.6 ("influence driven by a switch") turns OK on driven rigs.
- Snap FK to IK (`ctrl_def.snap_fk_to_ik`): moves the IK target (and pole, re-projected along the FK bend plane) onto the tip of the FK-posed chain, so switching back to IK keeps the pose (round-trip tested).
- Pose Library CTRL (`ctrl_def.save_pose` / `ctrl_def.load_pose`): JSON pose save/load of the CTRL controllers (rot/loc/scale, frame-agnostic) with optional linear blend (`factor` 0..1).
- Bone Browser: search field and layer filter (DEF/MCH/ORG/CTRL/IK/Other) in a collapsible panel section; registered controllers count as CTRL layer even with clean names; read-only, the rig is never touched.

### Fixed
- IK chains now work as real chains: `add_ik` places the `CTRL_DEF_IK` constraint on the chain tip (Blender semantics: the IK chain is effector + ancestors). Until 0.5.2 the constraint sat on the root, where Blender sees a chain of one bone: the "IK" degenerated to a single root rotation and never bent, so bent FK poses could not survive a Snap FK to IK (the tip jumped ~0.4 m). Re-running `add_ik` on an existing rig removes the stale root constraint. Found by the visual test of the 0.6.0 cycle, verified in the live GUI against plain Blender chains.
- `apply_ik_fk` now creates the IK/FK driver on every chain: the idempotency check compared only the constraint name (`CTRL_DEF_IK`, identical on every chain), so with two or more IK chains the second and later ones got no driver and the switch did not control them. Found by a multi-chain probe (two chains, 1 driver).
- `save_pose` now archives the visual pose: with IK active the controllers' basis stays at the stale FK values while the visible pose is driven by the constraint, so the pose library saved a pose nobody could see (loading it back in FK moved the tip ~0.5 m). The pose is now read from the evaluated depsgraph and converted to the basis-equivalent values. Found by the hunt probe (pose saved during IK).

### Tests
- 55 tests green (4 new in this cycle: IK/FK driver, FK->IK round-trip, pose library round-trip + blend, bone browser filter; plus regressions `test_snap_fk_to_ik_bent_pose`, `test_ik_fk_driver_due_catene` and `test_pose_library_ik_visual`).

## [0.5.2] - 2026-11-22

### Fixed
- Rig Score ignores not-applicable checks, so a healthy rig reaches the full score.
- Rig Score false positives: DEF prefixes matched case-insensitively, use_deform judged on real weights, driver targets and pose bone custom properties count as references.
- Naming Doctor works with a mesh active and has a sidebar field for the rename map.
- Rig Score box shows one category per row, no truncated labels.

### Changed
- Sidebar guide extended to 7 steps.

### Tests
- 40 tests green.

## [0.5.1] - 2026-11-22

### Fixed
- Rig Score box and Naming Doctor work when a mesh is active (armature resolved via modifier/parent/selection).
- Empty rename_map is a successful no-op.
- Hardening of `_resolve_armature`/`_nd_validate_map`/mode restore.

## [0.5.0] - 2026-11-18

### Added
- Rig Health Score (`ctrl_def.rig_score`): 30 checks in 5 categories with a synthetic score out of 30.
- Remap (`ctrl_def.remap`): transfer controller poses from a source rig to a target rig using the DEF->CTRL mapping.
- Manifest + Diff (`ctrl_def.manifest` / `ctrl_def.manifest_diff`): structural JSON snapshot of the rig plus a diff command that warns about drift before regenerating.
- Auto-Collection (`ctrl_def.auto_collection`): automatic controller collections.
- Handoff Animator (`ctrl_def.handoff_animator`) and Restore Rigger (`ctrl_def.restore_rigger`): one-click handoff to the animator with a reversible restore.
- Naming Doctor Safe Rename (`ctrl_def.naming_doctor`): batch rename of DEF/CTRL bones with safe updates.
- Character Picker auto (`ctrl_def.character_picker`): automatic character picker with 7 groups.

### Fixed
- 5 post-functional-test fixes (manifest_diff baseline order and CANCELLED state, rig_score, auto_collection, character_picker Face/IK keywords, i18n).
- Complete i18n of the UI labels.
- Rig Health Score: added the 30th real check (custom shape on controllers, CONSEGNA category); now 30 measured voices out of /30, gate fix6-g1.

### Changed
- GUI redesign (v0.5.0): ergonomic reorganization of the panel.

### Fixed
- Depsgraph warning fix.

### Verified
- Gates: fix6-g1 (rig_score 30th check), harden-g2 (registry JSON dict/batch O(N) hardening, try/finally mode_set, bake_ok guard, 4.2/5.2 selection compatibility, empty collection cleanup), opt-gui-g2 (registry cache O(1), depsgraph warning fix, ergonomic GUI redesign v0.5.0), coll-polish-g2 (automatic DEF collection on generate and IK collection on add_ik, hide handoff on MCH/ORG bones, pruning of empty collections on remove, GUI operator ctrl_def.character_picker), auto-suite-35-g2 (test count alignment 35, ExpectedTotal in verify config), zero-leak-g1 (dependency cycle fix on `parent=ROOT` with multi-layer pipelines, orphaned widget Mesh datablock cleanup). 35 tests green.

### Tests
- 35 tests green.

## [0.4.0] - 2026-11-16

### Added
- Snap IK to FK: snap the IK chains back onto the FK pose in one click.
- Bake IK to FK: bake the IK result onto the FK controls with keyframes.
- Space switching for IK targets: World, Local and Object target spaces.
- IK chains up to 8 bones per chain.
- Pole direction source (`ik_pole_source`): BONE (default, bend vector of the chain) or MESH (pole direction derived from the mesh vertices).
- Remap (`ctrl_def.remap`): transfer controller poses from a source rig to a target rig using the DEF->CTRL mapping, free equivalent of the paid Remap module of competitors.
- Manifest + Diff (`ctrl_def.manifest` / `ctrl_def.manifest_diff`): structural JSON snapshot of the rig (registry, hierarchy, constraints, IK, deform) plus a diff command that warns about drift before regenerating.
- Auto Collection (`ctrl_def.auto_collection`): organize bones into the CTRLS/IK/DEF collections idempotently.
- Handoff Animator (`ctrl_def.handoff_animator`) and Restore Rigger (`ctrl_def.restore_rigger`): one-click handoff to the animator (CTRLS visible, DEF hidden, MCH/ORG locked) with a reversible restore.
- Naming Doctor Safe Rename (`ctrl_def.naming_doctor`): batch rename of DEF/CTRL bones, safely updating the registry, constraints, widget shapes, IK targets and parents.

- Character Picker auto (`ctrl_def.character_picker`): automatic character picker with 7 groups (Root / Spine / Arms / Legs / Face / IK / Pole) derived from the bone hierarchy and mirror naming.

### Fixed
- manifest_diff (gate fix1-g1): baseline-order of the manifest no longer produces a false drift; CANCELLED operation state handled correctly.
- rig_score (gate fix2-g1): eliminated false positive scores in sections 1.5, 5.1, 5.2 and 3.5.
- auto_collection (gate fix3-g1): MCH/ORG bones handled correctly and unassignment idempotent.
- character_picker (gate fix4-g1): Italian keyword for the head, Face group assignment and IK suffix recognized.
- i18n (gate fix5-g1): 22 missing translation keys added to the Italian and English dictionaries; new `test_i18n_complete` guards the coverage.

### Verified
- Gates: snap-f-g3, bake-g3, space-h-g2, module-c-g1, module-a-g5, module-b-g2, module-c3-g2, module-d4-g3, module-e5-g3, module-f6-g3, module-g7-g1, fix1-g1 (manifest_diff), fix2-g1 (rig_score), fix3-g1 (auto_collection), fix4-g1 (character_picker), fix5-g1 (i18n). 28 tests green.

## [0.3.3] - 2026-11-13

### Changed
- Packaging: repeatable package_release.ps1 build with verified clean install in an isolated Blender profile.
- Added a new end-to-end check covering the controller bone rename path.

## [0.3.2] - 2026-11-05

### Fixed
- Packaging: zip con `__init__.py` completo e package `ctrl_def_mods` incluso.

## [0.3.1] - 2026-11-05

### Fixed
- Bump di versione per nuovo upload su Blender Extensions (nessuna modifica funzionale rispetto a 0.3.0).

## [0.3.0] - 2026-11-04

### Added
- Pipeline multi-layer di rigging (`DEF -> ORG -> MCH -> CTRL` e varianti: `DEF -> MCH -> CTRL`, `MCH -> ORG`, `ORG -> CTRL`, `Custom`) con collezioni `ORG`/`MCH` automatiche, auto-nascoste e con lock di Location/Rotation/Scale (`lock_mch_org`).
- Target IK allineati al World `+Y` (`ik_align_world_y = True`, `roll = 0.0`) in punta alla catena, con Pole Target automatico (`ik_create_pole`) lungo il vettore di piega gomito/ginocchio.
- Pulsante 1-click "Vincola DEF ai CTRL (ACTD)" (`ctrl_def.bind_actd`): catena di constraint multi-hop (`DEF <- ORG <- MCH <- CTRL`) con zero Dependency Cycle; usa A.C.T.D. se presente, altrimenti applica constraint `COPY_TRANSFORMS` nativi dal registro proprietario.
- Creazione bone controller da bone con prefisso `DEF_`: naming pulito senza prefisso (standard Blender/Rigify) o prefisso personalizzabile (es. `CTRL_`), orientamento e roll identici, gerarchia predefinita "Catena CTRL (FK)" con `use_deform = False`.
- Assegnazione automatica di custom shape geometriche (Cerchio, Cubo, Sfera, Freccia, Croce) e colori palette tema Blender (Rosso, Verde, Blu).
- Raggruppamento automatico nella Bone Collection `CTRL` con scelta della gerarchia di parentela (Catena CTRL FK, Bone genitore, Root, Nessuno, DEF stesso).
- Mirroring automatico delle coppie simmetriche (`.L` / `.R`).
- Tracciamento nel registro JSON sull'armatura con rimozione pulita in un click.
- Preset veloci integrati (Default, Arto Bipede, Root Controller, Faccia).
- Piena sinergia con Auto Copy Transforms DEF (A.C.T.D.) e pacchetto modulare `ctrl_def_mods\`.
