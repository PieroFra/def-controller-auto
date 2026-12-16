# -*- coding: utf-8 -*-
"""Lettura **diretta** e deterministica della UI di Ctrl Def dentro Blender (via bridge TCP).

Il file viene exec-ato DENTRO Blender dal bridge (`__name__ == "__bridge__"`).

Percorso deterministico:
  1. si carica l'addon dal `__init__.py` alla radice del repo (pacchetto
     `ctrl_def_mods`, modulo `ctrl_def_addon` come in `run_tests.ps1`);
  2. si imposta la lingua IT/EN e si prepara una scena neutra con un'armatura
     di prova con catena DEF;
  3. si misura la larghezza **reale** della regione UI (dalla sidebar viva);
  4. le etichette disegnate arrivano da `tr()` (I18N dinamica del modulo dell'
     addon) e dai nomi UI reali delle property (`bl_rna`) a ogni passaggio;
  5. ogni testo viene misurato in pixel con `blf.dimensions` e confrontato con
     lo spazio disponibile -> il **troncamento diventa un dato**, non
     un'ipotesi; i box "Target IK" (panel.ik) e "Export / Preset"
     (panel.export) vengono verificati e segnalati nel report;
  6. si calcola la **larghezza minima sicura** della sidebar;
  7. si ritaglia la sidebar dagli screenshot a max 1024 px (IT + EN):
     `ctrl_def-ui-it.png` e `ctrl_def-ui-en.png`.

Riga di riepilogo per lingua: `UI_TEXT`/`UI_BOX` + `UI_SUMMARY labels=... flagged=N`.

Nessuna dipendenza esterna: solo `bpy`, `blf` e `numpy` (fornito da Blender).
"""

import importlib.util
import os
import sys
import time
import tempfile
from pathlib import Path

import bpy

_SCRIPT_FILENAME = "ctrl_def_ui_probe.py"


def _resolve_scripts_dir():
    """Cartella degli script, derivata dal percorso del file (nessun path assoluto).

    Ordine di risoluzione:
      1. variabile d'ambiente CTRL_DEF_SCRIPTS_DIR (impostata dal runner);
      2. `__file__` (script eseguito come file o importato come modulo);
      3. `sys.modules['__main__'].__file__`: il bridge viene avviato con
         `--python <scripts>/blender_bridge.py`, quindi sta nella stessa cartella;
      4. ricerca del file in `sys.path`;
      5. cartella di lavoro come ultima risorsa.
    """
    override = os.environ.get("CTRL_DEF_SCRIPTS_DIR")
    if override:
        return Path(override).resolve()
    here = globals().get("__file__")
    if here:
        return Path(here).resolve().parent
    main_file = getattr(sys.modules.get("__main__"), "__file__", None)
    if main_file:
        return Path(main_file).resolve().parent
    for entry in sys.path:
        try:
            candidate = Path(entry).resolve() / _SCRIPT_FILENAME
        except Exception:
            continue
        if candidate.is_file():
            return candidate.parent
    return Path.cwd().resolve()


def _project_root(scripts_dir):
    """Radice del progetto: la cartella con `__init__.py` + `ctrl_def_mods/`."""
    for candidate in (scripts_dir, *scripts_dir.parents):
        if (candidate / "__init__.py").is_file() and \
                (candidate / "ctrl_def_mods" / "ctrl_def_main.py").is_file():
            return candidate
    # Fallback esplicito: scripts -> tools -> root (2 livelli sopra)
    parents = scripts_dir.parents
    return parents[2] if len(parents) > 2 else scripts_dir


_SCRIPTS_DIR = _resolve_scripts_dir()
SCRIPTS_DIR = str(_SCRIPTS_DIR)
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)
_PROJECT_ROOT = _project_root(_SCRIPTS_DIR)
ADDON_PATH = str(_PROJECT_ROOT / "__init__.py")
# Output in area temporanea; sovrascrivibile con CTRL_DEF_GUI_OUT.
OUT_DIR = os.environ.get("CTRL_DEF_GUI_OUT") or str(
    Path(tempfile.gettempdir()) / "ctrl_def_gui")
LANGS = ("it", "en")
_LANG_CODES = {"it": "it_IT", "en": "en_US"}

MARGIN = 24.0          # px di margine laterale della regione UI
MAX_WIDTH = 1024       # larghеzza massima dei PNG finali
_PANEL_MIN_WIDTH = 520 # larghezza utile imposta alla sidebar
# Contenitore reale di ogni voce misurata: (fattore di larghezza, padding).
# Ogni etichetta vive in una riga diversa (pannello, split 52/48, etichetta di
# una property split, valore di una enum, meta' di una riga a 2 colonne):
# confrontarle tutte con `region.width - 24` dava falsi TRUNC/TIGHT.
_CONTAINERS = {
    "full": (1.00, 28.0),       # titoli, sezioni, pulsanti e label a piena riga
    "split_52": (0.52, 28.0),   # panel.stats dentro box.split(factor=0.52)
    "split_48": (0.48, 12.0),   # stats.line, seconda meta' dello stesso split
    "split_prop": (0.40, 8.0),  # etichetta sotto use_property_split = True
    "enum_val": (0.60, 34.0),   # valore di una enum sotto use_property_split
    "half": (0.50, 28.0),       # righe a 2 colonne (pulsanti e checkbox)
}
# Entrambi i pannelli (CTRLDEF_PT_panel e CTRLDEF_PT_constraints) dichiarano
# bl_category = "Auto Rig Layers": il tab della sidebar e' quello. I due valori
# successivi sono i fallback storici: "DEF Ctrl" e' il tab che Blender 5.x crea
# per un pannello senza bl_category (nome del bl_label), "Rigging" la categoria
# del progetto.
PANEL_CATEGORIES = ("Auto Rig Layers", "DEF Ctrl", "Rigging")
# Catena DEF dell'armatura di prova (token di default del progetto: DEF_ / CTRL_)
_BONES = ("DEF_Spine", "DEF_Chest", "DEF_Neck", "DEF_Head",
          "DEF_Hand.L", "DEF_Hand.R")

_MOD_NAME = "ctrl_def_addon"  # nome modulo isolato per l'import fresco
_ADDON = None                 # modulo dell'addon, caricato una volta sola

REPORT = []          # righe di report accumulate (finite su file)


def _say(line):
    """Stampa e accumula una riga di report."""
    REPORT.append(line)
    print(line)


# --- caricamento dell'addon ---------------------------------------------------
def _load_addon(lang):
    """Registra l'addon e ri-registra le classi nella lingua richiesta.

    Il caricamento riproduce `run_tests.ps1`: spec come package
    (`submodule_search_locations`) + registrazione del nome in `sys.modules`
    PRIMA dell'exec, cosi' gli import relativi `from .ctrl_def_mods...`
    risolvono il ramo dei package. Le PropertyGroup espongono i nomi `name=`
    tradotti alla REGISTRAZIONE: cambiando lingua si sregistra e si ri-si
    registra per rigenerarli in IT o EN.
    """
    global _ADDON
    view = bpy.context.preferences.view
    view.language = _LANG_CODES.get(lang, "en_US")
    view.use_translate_interface = True
    try:
        view.use_translate_new_dataname = False
    except Exception:
        pass

    if _MOD_NAME in sys.modules and _ADDON is not None:
        try:
            _ADDON.unregister()
        except Exception:
            pass
        sys.modules.pop(_MOD_NAME, None)
        # anche il package reale ctrl_def_mods: un cambio lingua parte da zero
        sys.modules.pop("ctrl_def_mods", None)

    spec = importlib.util.spec_from_file_location(
        _MOD_NAME, ADDON_PATH,
        submodule_search_locations=[str(_PROJECT_ROOT)])
    mod = importlib.util.module_from_spec(spec)
    sys.modules[_MOD_NAME] = mod
    spec.loader.exec_module(mod)
    mod.register()
    _ADDON = mod
    return mod


# --- scena di prova ------------------------------------------------------------
def _clear_objects():
    """Svuota la scena dagli oggetti preesistenti."""
    obj = bpy.context.object
    if obj is not None and obj.mode != 'OBJECT':
        try:
            bpy.ops.object.mode_set(mode='OBJECT')
        except Exception:
            pass
    for item in list(bpy.data.objects):
        bpy.data.objects.remove(item, do_unlink=True)


def _build_rig():
    """Armatura neutra 'Rig' con la catena DEF di prova."""
    data = bpy.data.armatures.new("RigData")
    rig = bpy.data.objects.new("Rig", data)
    bpy.context.scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    override = dict(active_object=rig, object=rig,
                    selected_objects=[rig], selected_editable_objects=[rig])
    with bpy.context.temp_override(**override):
        bpy.ops.object.mode_set(mode='EDIT')
        for index, name in enumerate(_BONES):
            bone = data.edit_bones.new(name)
            bone.head = (0.0, 0.0, index * 0.1)
            bone.tail = (0.0, 0.0, index * 0.1 + 0.08)
        bpy.ops.object.mode_set(mode='POSE')
    return rig


def _select_active_bone(rig, bone_name):
    """Seleziona e attiva un osso in Pose Mode senza far fallire la cattura.

    In Blender 5.x la selezione vive sui PoseBone (rig.pose.bones), mentre
    rig.data.bones[i].select non esiste piu'. Si prova il percorso pose e, se
    non disponibile, si ripiega sui dati dell'armatura.
    """
    try:
        pose = getattr(rig, "pose", None)
        if pose is not None:
            for pb in pose.bones:
                try:
                    pb.select = (pb.name == bone_name)
                except Exception:
                    pass
            try:
                pose.bones.active = pose.bones[bone_name]
            except Exception:
                try:
                    rig.data.bones.active = rig.data.bones[bone_name]
                except Exception:
                    pass
        else:
            try:
                for bone in rig.data.bones:
                    bone.select = (bone.name == bone_name)
            except Exception:
                pass
            try:
                rig.data.bones.active = rig.data.bones[bone_name]
            except Exception:
                pass
    except Exception:
        pass


def _panel_labels(mod, lang):
    """Etichette realmente disegnate dai pannelli, in questa lingua.

    Le etichette di Ctrl Def sono I18N dinamica (`tr()`), quindi non si
    estraggono letterali dal sorgente: si valutano le chiavi usate dai due
    pannelli (CTRLDEF_PT_panel e CTRLDEF_PT_constraints) e si aggiungono i
    nomi UI reali delle property (bl_rna) e le voci visibili delle
    EnumProperty. Copertura v1.2.0: setup, preset, template 1-click, widget
    integrati, colore BoneColor, catene IK, export, Bone Browser e
    pannello dei constraint.

    Ogni voce porta il PROPRIO contenitore di layout (chiave di _CONTAINERS):
    pannello, riga a split 52/48, etichetta o valore di una property split,
    meta' di una riga a due colonne. Misurare tutto contro la larghezza della
    regione produceva allarmi su righe che in realta' hanno spazio in abbondanza.
    """
    stg = bpy.context.scene.ctrl_def_settings
    tr = mod.tr
    texts = []

    def add(kind, text, container="full"):
        if text:
            texts.append((kind, str(text), container))

    def add_prop(key, container="full"):
        """Nome UI reale di una property; una property assente non ferma il probe."""
        try:
            add("prop", stg.bl_rna.properties[key].name, container)
        except (AttributeError, KeyError, TypeError):
            pass

    def add_keys(keys, container="full"):
        """Etichette I18N dinamiche: si misura il testo tradotto in questa lingua."""
        for key in keys:
            add("label", tr(key), container)

    arm = bpy.context.active_object
    def_count = ctrl_count = 0
    if arm is not None and arm.type == "ARMATURE":
        try:
            def_count = sum(1 for b in arm.data.bones
                            if str(b.name).startswith(stg.prefix_def))
            ctrl_count = len(mod._read_registry(arm))
        except Exception:
            def_count = ctrl_count = 0

    # Titolo + box stato armatura (disegnato solo con armatura attiva)
    add("label", tr("panel.label"))
    add("label", tr("panel.stats"), "split_52")
    add("label", tr("stats.line") % (def_count, ctrl_count), "split_48")
    # Box Rig Score in sezione Setup: voto compatto e una riga per categoria
    # (formato di _draw_rig_score_box in ctrl_def_ui.py)
    add("label", "Rig Score: 30/30")
    for categoria in ("STRUTTURA 6/6", "CONTROLLI 7/7", "DEFORMAZIONE 7/7",
                      "MANUTENIBILITA 4/4", "CONSEGNA 6/6"):
        add("label", categoria)
    # Property sotto use_property_split = True: etichetta nel 40% della riga
    # (_draw_preset_box, _draw_settings, _draw_widget_box, _draw_constraints_panel)
    for key in ("preset", "rig_template"):              # _draw_preset_box
        add_prop(key, "split_prop")
    for key in ("source_mode", "pipeline_mode", "prefix_def", "prefix_ctrl",
                "custom_collection_name"):
        add_prop(key, "split_prop")                     # _draw_settings
    for key in ("lock_mch_org", "mirror"):              # toggle a piena larghezza
        add_prop(key)
    for key in ("scale", "parent"):                     # _draw_controller_settings
        add_prop(key)
    for key in ("widget_provider", "builtin_shape"):
        add_prop(key, "split_prop")                     # _draw_widget_box
    for key in ("auto_widgets_on_generate", "auto_color_sides"):
        add_prop(key, "half")                           # checkbox a 2 colonne
    add_prop("widget_name")                             # label/prop a riga piena
    for key in ("ik_align_world_y", "ik_create_pole", "ik_pole_source",
                "ik_chain_length", "ik_target_space", "ik_fk_switch"):
        add_prop(key)                                   # _draw_ik_box
    for key in ("bone_filter", "bone_layer_filter"):
        add_prop(key)                                   # _draw_bone_browser
    add_prop("naming_rename_map")                       # _draw_advanced_actions
    for key in ("bind_constraint_type", "bind_track_axis", "bind_space",
                "bind_influence"):
        add_prop(key, "split_prop")                     # _draw_constraints_panel
    for key in ("bind_stack_mode", "auto_bind_on_generate"):
        add_prop(key)                                   # toggle a piena larghezza
    # Riquadri, sezioni, guida rapida e messaggi di stato vuoto
    add_keys(("panel.shape", "panel.scale", "panel.widget",
              "panel.bind_section", "panel.ik", "panel.export",
              "panel.bone_browser", "panel.rename_map_json",
              "msg.bw_missing", "msg.no_bone_match",
              "sec.setup", "sec.controller", "sec.advanced", "sec.bones",
              "sec.guide",
              "guide.1", "guide.2", "guide.3", "guide.4", "guide.5",
              "guide.6", "guide.7"))
    # Voci visibili delle EnumProperty: preset, template, sorgente, pipeline,
    # provider e forme stanno sotto use_property_split (valore nel 60% della
    # riga); parent, pole, spazi e layer sono su riga piena.
    add_keys(("preset.default", "preset.biped", "preset.root", "preset.face",
              "template.auto", "template.mixamo", "template.unreal",
              "template.rigify",
              "source.prefix", "source.selected",
              "pipeline.def_ctrl", "pipeline.def_mch_ctrl",
              "pipeline.def_org_mch_ctrl", "pipeline.mch_org",
              "pipeline.org_ctrl", "pipeline.custom",
              "provider.auto", "provider.builtin", "provider.bonewidget",
              "shape.circle", "shape.cube", "shape.sphere", "shape.arrow",
              "shape.cross", "shape.diamond",
              "con.copy_transforms", "con.copy_rotation",
              "con.copy_location", "con.copy_scale", "con.damped_track",
              "con.track_to", "con.child_of"), "enum_val")
    add_keys(("parent.chain", "parent.bone", "parent.root", "parent.none",
              "parent.def",
              "pole.bone", "pole.mesh",
              "space.world", "space.local", "space.object", "space.pose",
              "layer.all", "layer.def", "layer.mch", "layer.org",
              "layer.ctrl", "layer.ik", "layer.other"))
    # Operatori a piena riga (righe proprie o dentro box/colonne piene)
    add_keys(("op.apply_preset", "op.auto_rig_template", "op.bw_create",
              "op.bw_install", "op.generate", "op.add_ik",
              "op.bake_ik_to_fk", "op.export_json", "op.export_csv",
              "op.save_preset", "op.load_preset", "op.remove",
              "op.bind_actd"))
    # Operatori dentro righe a 2 colonne (meta' della larghezza utile)
    add_keys(("op.auto_collection", "op.character_picker",
              "op.handoff_animator", "op.restore_rigger", "op.snap_ik_to_fk",
              "op.snap_fk_to_ik", "op.save_pose", "op.load_pose",
              "op.diagnose", "op.rig_score", "op.rig_check", "op.rig_migrate",
              "op.manifest", "op.manifest_diff", "op.remap",
              "op.naming_doctor"), "half")
    add_keys(("op.set_ik_target_space", "op.apply_ik_fk"), "full")
    # de-duplica mantenendo l'ordine
    seen = set()
    uniq = []
    for item in texts:
        if item in seen:
            continue
        seen.add(item)
        uniq.append(item)
    return uniq


# --- misure -------------------------------------------------------------------
def _text_width(text, scale):
    """Larghezza del testo in pixel di schermo (font UI di default, dpi 72)."""
    try:
        import blf
        width, _height = blf.dimensions(0, text)
    except Exception:
        return 0.0
    return float(width) * scale


def _ui_scale():
    try:
        return float(getattr(bpy.context.preferences.view, "ui_scale", 1.0) or 1.0)
    except Exception:
        return 1.0


# --- sidebar e regione UI -------------------------------------------------------
def _sidebar_region():
    """(window, area, region) della sidebar della vista 3D, tab "Auto Rig Layers"."""
    win = bpy.context.window_manager.windows[0]
    for area in win.screen.areas:
        if area.type != "VIEW_3D":
            continue
        try:
            area.spaces.active.show_region_ui = True
        except Exception:
            pass
        region = None
        for reg in area.regions:
            if reg.type == "UI":
                region = reg
        if region is not None:
            for category in PANEL_CATEGORIES:
                try:
                    region.active_panel_category = category
                    break
                except Exception:
                    continue
        return win, area, region
    return win, None, None


def _region_width(ui):
    """Larghezza corrente della regione UI (0 se non disponibile)."""
    if ui is None:
        return 0
    try:
        return int(getattr(ui, "width", 0) or 0)
    except Exception:
        return 0


def _set_sidebar_width(ui, area):
    """Impone una larghezza utile alla sidebar; restituisce quella ottenuta.

    `Region.width` e' read-only su molte versioni: in quel caso si usa la
    preferenza esplicita "Region Width" dell'interfaccia (ui_region_width).
    """
    target = _PANEL_MIN_WIDTH
    limit = 320
    if area is not None:
        try:
            limit = max(320, int(area.width) - 200)
        except Exception:
            limit = 320
    # 1) Setter diretto sulla regione (funziona solo dove non e' read-only)
    if ui is not None:
        try:
            ui.width = min(max(_region_width(ui), target), limit)
        except Exception:
            pass
    width = _region_width(ui)
    if width < target:
        # 2) Fallback esplicito: preferenza "Region Width" (sidebar piu' larga)
        try:
            view = bpy.context.preferences.view
            current = int(getattr(view, "ui_region_width", 0) or 0)
            if current > 0:
                view.ui_region_width = min(max(current, target), limit)
                try:
                    bpy.ops.wm.redraw_timer(type='DRAW_WIN_SWAP', iterations=1)
                except Exception:
                    pass
                width = _region_width(ui) or width
        except Exception:
            pass
    return width


def _activate_tab(region):
    """Attiva il tab "Auto Rig Layers" e verifica che resti attivo.

    Va fatto DOPO che i pannelli esistono (dopo il primo redraw): prima di
    allora la regione resetta la categoria al tab predefinito ("Oggetto").
    """
    if region is None:
        return False
    for _ in range(3):
        for category in PANEL_CATEGORIES:
            try:
                region.active_panel_category = category
            except Exception:
                continue
        try:
            bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=2)
        except Exception:
            pass
        time.sleep(0.3)
        try:
            if region.active_panel_category == PANEL_CATEGORIES[0]:
                return True
        except Exception:
            pass
    return False


def _region_box(region, area=None):
    """(x, y, w, h) della regione in coordinate finestra (origine in basso)."""
    if region is None:
        return None
    try:
        x = int(region.x)
        y = int(region.y)
        if area is not None:
            x += int(area.x)
            y += int(area.y)
        return (x, y, int(region.width), int(region.height))
    except Exception:
        return None


def _shot(path, win, area, region):
    """Salva un PNG della region/area; fallback alla finestra intera."""
    if area is not None:
        try:
            ctx = dict(window=win, screen=win.screen, area=area)
            if region is not None:
                ctx["region"] = region
            with bpy.context.temp_override(**ctx):
                bpy.ops.screen.screenshot_area(filepath=path)
            if os.path.exists(path):
                return path
        except Exception:
            pass
    with bpy.context.temp_override(window=win, screen=win.screen):
        bpy.ops.screen.screenshot(filepath=path)
    return path


# --- ritaglio e scala degli screenshot ----------------------------------------
def _crop_and_scale(src_png, dst_png, box, max_width=MAX_WIDTH):
    """Ritaglia il riquadro dalla finestra e scala a max_width. Ritorna (w, h)."""
    try:
        import numpy as np
    except Exception:
        return (0, 0)
    if not os.path.exists(src_png):
        return (0, 0)
    try:
        image = bpy.data.images.load(src_png, check_existing=False)
        width, height = image.size
        pixels = np.array(image.pixels[:], dtype=np.float32).reshape(height, width, 4)
        bpy.data.images.remove(image)
    except Exception:
        return (0, 0)
    if box is not None:
        x0, y0, w, h = box
        x0 = max(0, min(x0, width - 1))
        y0 = max(0, min(y0, height - 1))
        w = max(1, min(w, width - x0))
        h = max(1, min(h, height - y0))
        pixels = pixels[y0:y0 + h, x0:x0 + w, :]
    ch, cw = pixels.shape[0], pixels.shape[1]
    if cw > max_width:
        factor = int(cw // max_width) + 1
        nh, nw = ch // factor, cw // factor
        pixels = pixels[:nh * factor, :nw * factor, :].reshape(nh, factor, nw, factor, 4).mean(axis=(1, 3))
    ch, cw = pixels.shape[0], pixels.shape[1]
    try:
        out = bpy.data.images.new("ctrl_def_crop", width=cw, height=ch, alpha=True)
        out.pixels = pixels.ravel().tolist()
        os.makedirs(os.path.dirname(dst_png), exist_ok=True)
        out.filepath_raw = dst_png
        out.file_format = "PNG"
        out.save()
        bpy.data.images.remove(out)
    except Exception:
        return (0, 0)
    return (cw, ch)


# --- flusso per lingua ----------------------------------------------------------
def prepare(lang):
    """Addon + lingua + scena neutra + armatura a catena DEF."""
    mod = _load_addon(lang)
    _clear_objects()
    rig = _build_rig()
    _select_active_bone(rig, "DEF_Hand.L")
    bpy.context.view_layer.update()
    return mod, rig


# Fattore di larghezza e padding (px a scale=1) per ciascun contenitore reale
# della UI: riflette gli split effettivi di ctrl_def_ui.py invece di
# confrontare tutto alla larghezza piena della regione.
_CONTAINERS = {
    "full": (1.0, 28.0),
    "split_52": (0.52, 28.0),
    "split_48": (0.48, 12.0),
    "split_prop": (0.40, 8.0),
    "enum_val": (0.60, 34.0),
    "half": (0.50, 28.0),
}


def probe(lang):
    """Prepara la scena, misura la regione e valuta ogni etichetta."""
    mod, rig = prepare(lang)
    win, area, region = _sidebar_region()
    try:
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=2)
    except Exception:
        pass
    # larghezza utile alla sidebar: serve PRIMA (abilita i box Target IK e
    # Export in pieno, senza sgroppare il calcolo del minimo sicuro)
    _set_sidebar_width(region, area)
    try:
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=2)
    except Exception:
        pass

    box = _region_box(region, area)
    width = _region_width(region) or (box[2] if box else 0)
    scale = _ui_scale()
    available = max(0.0, float(width) - MARGIN)

    _say("UI_REGION width={0} available={1:.0f} scale={2:g}".format(width, available, scale))

    labels = _panel_labels(mod, lang)
    flagged = 0
    tight = 0
    widest_req = 0.0
    for kind, text, container in labels:
        factor, pad = _CONTAINERS.get(container, (1.0, 28.0))
        eff_avail = max(0.0, available * factor - pad * scale)
        w = _text_width(text, scale)
        widest_req = max(widest_req, (w + pad * scale) / factor)
        if available <= 0 or eff_avail <= 0:
            status = "NOWIDTH"
        elif w > eff_avail:
            status = "TRUNC?"
            flagged += 1
        elif w > eff_avail * 0.85:
            status = "TIGHT"
            tight += 1
        else:
            status = "OK"
        _say('UI_TEXT {0} kind={1} box={2} w={3:.0f} avail={4:.0f} "{5}"'.format(
            status, kind, container, w, eff_avail, text))

    # Box Target IK e Export: espansione (contenuto pienamente disegnabile)
    # = larghezza inferiore a TIGHT sul loro insieme di etichette.
    ik_ok = all(not _text_width(mod.tr(k), scale) > available
                for k in ("panel.ik", "op.add_ik"))
    export_ok = all(not _text_width(mod.tr(k), scale) > available
                    for k in ("panel.export", "op.export_json", "op.export_csv",
                              "op.save_preset", "op.load_preset"))
    _say("UI_BOX ik expanded={0}".format(1 if ik_ok else 0))
    _say("UI_BOX export expanded={0}".format(1 if export_ok else 0))
    if not ik_ok:
        flagged += 1
    if not export_ok:
        flagged += 1

    min_safe = widest_req + MARGIN
    _say("UI_SUMMARY labels={0} flagged={1} region_width={2} min_safe_width={3:.0f}".format(
        len(labels), flagged, width, min_safe))
    # screenshot nella stessa sessione: niente doppia preparazione
    tab_ok = _activate_tab(region)
    _say("UI_TAB active={0}".format(region.active_panel_category if region is not None else '?'))
    try:
        capture(lang, box)
    except Exception as exc:
        print("SHOT_ERROR {0} {1}: {2}".format(lang, type(exc).__name__, exc))
    return width, len(labels), flagged, min_safe


def capture(lang, box):
    """Screenshot della finestra + ritaglio della sidebar (max 1024 px).

    Non riprepara la scena: va chiamata subito dopo probe() (stessa sessione,
    stessa regione) per non raddoppiare il tempo di preparazione.
    """
    os.makedirs(OUT_DIR, exist_ok=True)
    win, area, ui = _sidebar_region()
    try:
        # Senza redraw la lingua impostata non arriva a schermo
        bpy.ops.wm.redraw_timer(type='DRAW_WIN_SWAP', iterations=2)
    except Exception:
        pass
    _set_sidebar_width(ui, area)
    try:
        bpy.ops.wm.redraw_timer(type='DRAW_WIN_SWAP', iterations=2)
    except Exception:
        pass
    full = os.path.join(OUT_DIR, "ctrl-def-panel-{0}.png".format(lang))
    crop = os.path.join(OUT_DIR, "ctrl_def-ui-{0}.png".format(lang))
    _shot(full, win, area, ui)
    size = _crop_and_scale(full, crop, box)
    print("SHOT {0} full={1} crop={2} {3}x{4}".format(lang,
          os.path.basename(full), os.path.basename(crop), size[0], size[1]))
    return crop


def main():
    for lang in LANGS:
        try:
            width, labels, flagged, min_safe = probe(lang)
            _say("PROBE {0} region_width={1} labels={2} flagged={3} min_safe={4:.0f}".format(
                lang, width, labels, flagged, min_safe))
        except Exception as exc:
            _say("PROBE_ERROR {0} {1}: {2}".format(lang, type(exc).__name__, exc))
    # report su file: serve all'architecto e all'escalation cloud
    try:
        os.makedirs(OUT_DIR, exist_ok=True)
        path = os.path.join(OUT_DIR, "ui_report.txt")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("\n".join(REPORT) + "\n")
        print("REPORT_FILE {0}".format(path))
    except Exception as exc:
        print("REPORT_ERROR {0}: {1}".format(type(exc).__name__, exc))
    print("DONE")


# Il bridge exec-a il file con __name__ = "__bridge__".
if __name__ in {"__main__", "__bridge__"}:
    main()
