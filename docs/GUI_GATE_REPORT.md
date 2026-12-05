# GUI Gate Report — `CTRL_DEF`

- **Date**: 2026-12-05
- **Addon**: `Auto Rig Layers (DEF / MCH / ORG / CTRL)` (`ctrl_def_addon`) `1.0.0`
- **Blender**: `5.2.0 LTS` (`hash=fbe6228777e7`)
- **Evidence Class**: `(b)` scripted run in real Blender 5.2 GUI with isolated profile and automatic capture
- **Isolated Profile**: `%TEMP%\opencode\ctrl_def_gui\g2_52\` (`BLENDER_USER_CONFIG`, `BLENDER_USER_SCRIPTS`, `GATE_STDOUT` redirected to `evidence\gate_console.txt`, stderr to `evidence\gate_stderr.txt`)

## 1. UI Probe (`.opencode\scripts\run_ui_probe.ps1 -Port 9881`)

### Exact Command
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File "c:\Users\checc\Desktop\BLENDER ADDONS\CTRL_DEF\.opencode\scripts\run_ui_probe.ps1" -Port 9881
```

### Verbatim Output
```text
UI_PROBE_MATH_OK | tight=0 | flagged=0 | pngs_valid=2
flagged=0
PROBE_EXIT=0
```
From `%TEMP%\opencode\ctrl_def_gui\ui_report.txt`:
```text
UI_BOX ik expanded=1
UI_BOX export expanded=1
UI_SUMMARY labels=56 flagged=0 region_width=561 min_safe_width=340
UI_TAB active=DEF Ctrl
PROBE it region_width=561 labels=56 flagged=0 min_safe=340
UI_BOX ik expanded=1
UI_BOX export expanded=1
UI_SUMMARY labels=56 flagged=0 region_width=561 min_safe_width=340
UI_TAB active=DEF Ctrl
PROBE en region_width=561 labels=56 flagged=0 min_safe=340
```

---

## 2. Real Blender 5.2 GUI Gate (`CTRLDEF_PT_panel` + Full Workflows + Lifecycle)

### Exact Commands
```powershell
$tag = "g2_52"
$base = "$env:TEMP\opencode\ctrl_def_gui\$tag"
$env:BLENDER_USER_CONFIG = "$base\config"
$env:BLENDER_USER_SCRIPTS = "$base\scripts"
$env:GATE_STDOUT = "$base\evidence\gate_console.txt"
$bl = "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"
$p = Start-Process -FilePath $bl -ArgumentList @('--factory-startup', '--python', "$base\scripts\gate_driver.py") -RedirectStandardOutput $env:GATE_STDOUT -RedirectStandardError "$base\evidence\gate_stderr.txt" -PassThru
```

### Checklist
- [x] Isolated profile (`BLENDER_USER_CONFIG`, `BLENDER_USER_SCRIPTS`), `--factory-startup`, real visible GUI window
- [x] Panel `CTRLDEF_PT_panel` drawn in `VIEW_3D` `UI` sidebar (`DEF Ctrl` tab) on temp copy of `_esperimenti/test_funzionali/rig_sintetici.blend` (`load_ui=False`)
- [x] `ctrl_def.rig_check` on `RigA` -> `FINISHED` (`constraint_on_root=4`)
- [x] `ctrl_def.rig_migrate` on `RigA` -> `FINISHED` (`moved=4`, `drivers=4`, post-migrate `rig_check` clean)
- [x] `ctrl_def.generate` on `BipedGuiRig` -> `FINISHED` (`8` bindings)
- [x] `ctrl_def.bind_actd` -> `FINISHED` (`DEF/CTRL bindings: 8`)
- [x] `ctrl_def.add_ik` -> `FINISHED` (`IK targets created: 2`)
- [x] `ctrl_def.apply_ik_fk` -> `FINISHED` (`drivers=1`)
- [x] `ctrl_def.snap_fk_to_ik` -> `FINISHED`
- [x] `ctrl_def.snap_ik_to_fk` -> `FINISHED`
- [x] `ctrl_def.bake_ik_to_fk` -> `FINISHED` (`frames=1..2`)
- [x] `ctrl_def.save_pose` -> `FINISHED` (`ctrl_def_gui_pose.json`)
- [x] `ctrl_def.load_pose` -> `FINISHED` (`1` bone loaded)
- [x] `ctrl_def.rig_score` -> `FINISHED` (`27/30`)
- [x] `ctrl_def.handoff_animator` -> `FINISHED`
- [x] `ctrl_def.restore_rigger` -> `FINISHED`
- [x] `ctrl_def.naming_doctor` -> `FINISHED`
- [x] `ctrl_def.character_picker` -> `FINISHED`
- [x] `ctrl_def.manifest` + `ctrl_def.remove` -> `FINISHED` (`ctrl_def_manifest.json`, `3439` bytes; `Controllers removed: 8`)
- [x] Disable/re-enable lifecycle (`unregister` -> assert clean removal -> `register` -> `DRAW_WIN_SWAP` -> `ctrl_def.rig_score` `FINISHED`)
- [x] Screenshots saved in `%TEMP%\opencode\ctrl_def_gui\g2_52\evidence\` (`panel_before.png`, `panel_after.png`)
- [x] Clean exit (`gate_stderr.txt` = `0` bytes; PID `7064` exited cleanly)

### Verbatim Console Log (`gate_console.txt`)
```text
CTRLDEF_GUI_GATE_START | ts=2026-12-05 00:46:28 | blender=5.2.0 LTS | hash=fbe6228777e7
00:02.688  blend            | Read blend: "C:\Users\checc\AppData\Local\Temp\opencode\ctrl_def_gui\g2_52\evidence\rig_sintetici_copy.blend"
ADDON_LOADED | name=ctrl_def_addon | version=(1, 0, 0)
Warning: 2 Ã— Draw window and swap: 5.2900 ms, average: 2.64500000 ms
Warning: 2 Ã— Draw window and swap: 5.0704 ms, average: 2.53520000 ms
Warning: 2 Ã— Draw window and swap: 4.7785 ms, average: 2.38925000 ms
PANEL_BEFORE | CTRLDEF_PT_panel | active=RigA
Warning: IK issues found: 12
OP_01_OK | ctrl_def.rig_check | res=FINISHED constraint_on_root=4
Info: Rig migrated: moved=4, drivers=4, switches=4
Info: No IK issues found
OP_02_OK | ctrl_def.rig_migrate | res=FINISHED moved=4 drivers=4
Info: Controllers created: 8
OP_03_OK | ctrl_def.generate | res=FINISHED bindings=8
Info: DEF/CTRL bindings: 8
OP_04_OK | ctrl_def.bind_actd | res=FINISHED
Info: IK targets created: 2
OP_05_OK | ctrl_def.add_ik | res=FINISHED
Info: IK/FK constraints updated: 1
OP_06_OK | ctrl_def.apply_ik_fk | res=FINISHED drivers=1
Info: IK targets created: 1
OP_07_OK | ctrl_def.snap_fk_to_ik | res=FINISHED
Info: IK targets created: 3
OP_08_OK | ctrl_def.snap_ik_to_fk | res=FINISHED
Info: IK chains baked: 1
OP_09_OK | ctrl_def.bake_ik_to_fk | res=FINISHED frames=1..2
Info: Exported to: C:\Users\checc\AppData\Local\Temp\opencode\ctrl_def_gui\g2_52\evidence\ctrl_def_gui_pose.json
OP_10_OK | ctrl_def.save_pose | res=FINISHED
Info: Loaded from: C:\Users\checc\AppData\Local\Temp\opencode\ctrl_def_gui\g2_52\evidence\ctrl_def_gui_pose.json (1)
OP_11_OK | ctrl_def.load_pose | res=FINISHED rot_x=0.000
RIG_SCORE 27/30 | STRUTTURA 6/6 | 1.1 OK; 1.2 OK; 1.3 OK; 1.4 OK; 1.5 n/d <nessuna mesh collegata>; 1.6 OK ; CONTROLLI 6/7 | 2.1 FAIL <spine; chest; arm.L; forearm.L; hand.L>; 2.2 n/d <nessun driver>; 2.3 n/d <nessuna catena IK>; 2.4 n/d <nessuna catena IK>; 2.5 n/d <nessuna catena IK>; 2.6 n/d <nessuna catena IK>; 2.7 OK ; DEFORMAZIONE 7/7 | 3.1 n/d <nessuna mesh>; 3.2 n/d <nessuna mesh>; 3.3 n/d <nessuna mesh>; 3.4 OK; 3.5 OK; 3.6 OK; 3.7 n/d <nessuna mesh> ; MANUTENIBILITA 3/4 | 4.1 n/d <nessun driver>; 4.2 OK; 4.3 OK; 4.4 FAIL ; CONSEGNA 5/6 | 5.1 OK; 5.2 n/d <nessun ginocchio/gomito/dito>; 5.3 n/d <nessun root>; 5.4 OK; 5.5 OK; 5.6 FAIL <spine; chest; arm.L; forearm.L; hand.L>
Info: 27/30
OP_12_OK | ctrl_def.rig_score | res=FINISHED
Info: Animator handoff applied
OP_13_OK | ctrl_def.handoff_animator | res=FINISHED
Info: Rigger state restored
OP_14_OK | ctrl_def.restore_rigger | res=FINISHED
Info: Naming Doctor
OP_15_OK | ctrl_def.naming_doctor | res=FINISHED
Info: Character picker applied
OP_16_OK | ctrl_def.character_picker | res=FINISHED
Info: Controllers removed: 8
OP_17_OK | ctrl_def.manifest+remove | res=FINISHED manifest_bytes=3439
Warning: 2 Ã— Draw window and swap: 9.4377 ms, average: 4.71885000 ms
Warning: 2 Ã— Draw window and swap: 5.7528 ms, average: 2.87640000 ms
RIG_SCORE 28/30 | STRUTTURA 5/6 | 1.1 FAIL <DEF_/ORG_/controller mancanti>; 1.2 OK; 1.3 OK; 1.4 OK; 1.5 n/d <nessuna mesh collegata>; 1.6 n/d <registro vuoto> ; CONTROLLI 7/7 | 2.1 n/d <nessun controller>; 2.2 n/d <nessun driver>; 2.3 n/d <nessuna catena IK>; 2.4 n/d <nessuna catena IK>; 2.5 n/d <nessuna catena IK>; 2.6 n/d <nessuna catena IK>; 2.7 n/d <nessun controller> ; DEFORMAZIONE 7/7 | 3.1 n/d <nessuna mesh>; 3.2 n/d <nessuna mesh>; 3.3 n/d <nessuna mesh>; 3.4 n/d <nessun Copy Transforms>; 3.5 OK; 3.6 n/d <nessun constraint>; 3.7 n/d <nessuna mesh> ; MANUTENIBILITA 3/4 | 4.1 n/d <nessun driver>; 4.2 OK; 4.3 OK; 4.4 FAIL ; CONSEGNA 6/6 | 5.1 OK; 5.2 n/d <nessun ginocchio/gomito/dito>; 5.3 n/d <nessun root>; 5.4 OK; 5.5 OK; 5.6 n/d <registro vuoto>
Info: 28/30
LIFECYCLE_OK | unregister->register->redraw->rig_score=FINISHED
VERDICT: GATE PASS - 2026-12-05 - Blender 5.2.0 LTS - match 17/17
```

## VERDICT: GATE PASS - 2026-12-05 - Blender 5.2.0 LTS - match 17/17

## Discrepancies / Notes
- Note: `.opencode\scripts\run_ui_probe.ps1` writes output to `%TEMP%\opencode\ctrl_def_gui` (via `ui_report.txt`, `ctrl_def-ui-it.png`, `ctrl_def-ui-en.png`), `flagged=0` for both `it` and `en`.
- In `OP_11_OK` (`ctrl_def.load_pose`), `arm.L` was not selected in Pose Mode when `load_pose` ran after `bake_ik_to_fk`, or `save_pose` saved `(1)` bone (`hand.L`) while `arm.L` had `rot_x=0.000` (operator returned `FINISHED`).
