# tests/test_ctrl_def.py — suite funzionale ed end-to-end per CTRL_DEF
# Eseguito dentro Blender (headless) da run_tests.ps1

import bpy
import importlib.util
import json
import math
import os
import re
import sys
import tempfile
from mathutils import Matrix, Vector

# Percorso dell'addon (entry point del package) per il caricamento diretto
_REPO_ROOT = os.path.abspath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
_PATH_ADDON = os.path.join(_REPO_ROOT, "__init__.py")

# La radice del repo sta su sys.path: l'addon non tocca piu' sys.path (la
# policy delle Blender Extensions lo vieta), quindi la preparazione del
# percorso e' compito della suite.
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)


def _addon_module():
    """Modulo dell'addon: quello del runner se presente, altrimenti dal file.

    Il caricamento da file avviene come package reale (submodule_search_locations
    e registrazione in sys.modules) e senza register(): serve solo per leggere
    bl_info e le funzioni pure (_read_registry, _mirror_name, ...).
    """
    mod = sys.modules.get("ctrl_def_addon")
    if mod is not None and isinstance(getattr(mod, "bl_info", None), dict):
        return mod
    spec = importlib.util.spec_from_file_location(
        "ctrl_def_addon", _PATH_ADDON, submodule_search_locations=[_REPO_ROOT])
    mod = importlib.util.module_from_spec(spec)
    sys.modules["ctrl_def_addon"] = mod
    spec.loader.exec_module(mod)
    return mod


def _versione_manifest():
    """Versione "X.Y.Z" letta da blender_manifest.toml: sorgente indipendente da bl_info.

    Il manifest e' la fonte per l'Extensions; bl_info deve coincidere con lui
    (lo controlla anche scripts/build_monolith.py prima della build).
    """
    percorso = os.path.join(_REPO_ROOT, "blender_manifest.toml")
    with open(percorso, "r", encoding="utf-8") as file_toml:
        trovata = re.search(r'^version\s*=\s*"(\d+\.\d+\.\d+)"', file_toml.read(), re.M)
    assert trovata, f"campo 'version' assente in {percorso}"
    return trovata.group(1)


def _reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _new_armature(name):
    arm_data = bpy.data.armatures.new(name + "Data")
    arm_obj = bpy.data.objects.new(name, arm_data)
    bpy.context.scene.collection.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    arm_obj.select_set(True)
    return arm_obj, arm_data


def _add_bone(arm_data, name, head, tail, parent_name=None, select=True):
    eb = arm_data.edit_bones.new(name)
    eb.head = Vector(head)
    eb.tail = Vector(tail)
    eb.select = select
    if parent_name is not None:
        eb.parent = arm_data.edit_bones[parent_name]
        eb.use_connect = False
    return eb


def _build_chain(arm_data):
    """Catena DEF_arm.L -> DEF_forearm.L -> DEF_hand.L in Edit Mode."""
    _add_bone(arm_data, "DEF_arm.L", (0.0, 0.0, 1.0), (0.0, 0.0, 1.5))
    _add_bone(arm_data, "DEF_forearm.L", (0.0, 0.0, 1.5), (0.0, 0.0, 2.0), "DEF_arm.L")
    _add_bone(arm_data, "DEF_hand.L", (0.0, 0.0, 2.0), (0.0, 0.0, 2.2), "DEF_forearm.L")


def _funzioni_selezione_posa():
    """(setter, getter) dell'addon per la selezione dei pose bone.

    Il package non riesporta i due helper in __init__: si leggono dal modulo
    ctrl_def_operators gia' caricato, cosi' il test scrive e legge lo stato
    con la stessa sorgente di _selected_ctrl_chains invece di toccare a mano
    la copia Bone (che su Blender 5.2 lascia pbone.select a False).
    """
    mod = _addon_module()
    nome_mod = mod.__package__ + ".ctrl_def_mods.ctrl_def_operators"
    operatori = sys.modules.get(nome_mod)
    if operatori is None:
        operatori = importlib.import_module(nome_mod)
    return operatori._set_pose_bone_selected, operatori._pose_bone_selected


def _posa_bone_select(pbone, stato=True):
    """Imposta la selezione con la funzione dell'addon.

    L'alias RNA PoseBone.select non esiste piu': si delega a
    _set_pose_bone_selected, che scrive pbone.select e la copia Bone quando
    esistono. Scrivere solo su bone.select lasciava la lettura dell'addon su
    pbone.select a False, quindi _selected_ctrl_chains leggeva [].
    """
    if pbone is None:
        return
    setter, _ = _funzioni_selezione_posa()
    setter(pbone, bool(stato))


def _seleziona_posa(arm_obj, nomi=None, stato=True):
    """Imposta la selezione dei pose bone con fallback tra versioni Blender.

    Da Blender 5.0 la selezione vive sul pose bone; in 4.x resta sul Bone.
    Si impostano entrambi gli stati perche' in headless il pose bone puo'
    non riflettere la copia Bone (e viceversa). Con nomi=None agisce su tutti
    i pose bone dell'armatura.
    """
    if nomi is None:
        bersagli = list(arm_obj.pose.bones)
    else:
        bersagli = [arm_obj.pose.bones[nm] for nm in nomi]
    for pbone in bersagli:
        _posa_bone_select(pbone, stato)
    bpy.context.view_layer.update()


def _seleziona_def(arm_obj, nomi):
    """Allinea la selezione dei DEF su pose bone ed edit bone.

    Blender 5.x riallinea la selezione degli edit bone a quella dei pose bone
    quando si entra in Edit Mode: senza questo passaggio generate legge uno
    stato vecchio e rifiuta con "No DEF bones selected". Stessa sorgente del
    blocco IK, che seleziona i controller in Pose Mode.
    """
    bpy.ops.object.mode_set(mode='POSE')
    _seleziona_posa(arm_obj, None, False)
    _seleziona_posa(arm_obj, nomi, True)
    # Passaggio da Edit Mode: la selezione arriva anche sugli edit bone
    bpy.ops.object.mode_set(mode='EDIT')
    for ebone in arm_obj.data.edit_bones:
        ebone.select = ebone.name in nomi
    bpy.ops.object.mode_set(mode='OBJECT')


def _walk_up(bone):
    """Risale la gerarchia restituendo la lista dei nomi visitati."""
    names = []
    cur = bone
    while cur is not None:
        names.append(cur.name)
        cur = cur.parent
    return names


def test_registration_elements():
    # Scena pulita: le suite girano in ordine alfabetico e test_presets lascia
    # stg.parent = "BONE", quindi qui si riparte dai valori di default.
    _reset()
    assert hasattr(bpy.types, "CTRLDEF_PT_panel"), "Panel CTRLDEF_PT_panel non registrato"
    assert hasattr(bpy.ops.ctrl_def, "generate"), "Operatore ctrl_def.generate mancante"
    assert hasattr(bpy.ops.ctrl_def, "remove"), "Operatore ctrl_def.remove mancante"
    assert hasattr(bpy.ops.ctrl_def, "bind_actd"), "Operatore ctrl_def.bind_actd mancante"
    assert hasattr(bpy.ops.ctrl_def, "diagnose"), "Operatore ctrl_def.diagnose mancante"
    assert hasattr(bpy.ops.ctrl_def, "create_widget"), \
        "Operatore ctrl_def.create_widget mancante"
    assert hasattr(bpy.types.Scene, "ctrl_def_settings"), "Scene.ctrl_def_settings mancante"
    stg = bpy.context.scene.ctrl_def_settings
    assert stg.prefix_ctrl == "", f"prefix_ctrl deve essere vuoto di default, trovato {stg.prefix_ctrl!r}"
    assert stg.parent == "CHAIN", f"parent di default deve essere CHAIN, trovato {stg.parent!r}"
    assert stg.prefix_def == "DEF_", f"prefix_def di default inatteso: {stg.prefix_def!r}"
    # Pipeline e opzioni dei layer meccanici: default storici invariati
    assert stg.pipeline_mode == "DEF_CTRL", \
        f"pipeline_mode di default inatteso: {stg.pipeline_mode!r}"
    assert stg.lock_mch_org is True, "lock_mch_org deve essere attivo di default"
    assert stg.ik_align_world_y is True, "ik_align_world_y deve essere attivo di default"
    assert stg.ik_create_pole is False, "ik_create_pole deve essere disattivo di default"
    # Metadati allineati a blender_manifest.toml (maintainer) e versione del manifest
    mod = _addon_module()
    assert mod is not None, "Modulo dell'addon non trovato: impossibile leggere bl_info"
    bl_info = mod.bl_info
    assert bl_info["author"] == "Pierfrancesco Diodato", \
        f"bl_info['author'] inatteso: {bl_info['author']!r}"
    versione_attesa = _versione_manifest()
    assert ".".join(str(n) for n in bl_info["version"]) == versione_attesa, \
        f"bl_info['version'] {bl_info['version']!r} diversa dal manifest {versione_attesa!r}"
    # Nome e categoria esposti, bl_idname non devono cambiare
    assert bl_info["name"] == "Auto Rig Layers (DEF / MCH / ORG / CTRL)", \
        f"bl_info['name'] inatteso: {bl_info['name']!r}"
    assert bl_info["category"] == "Rigging", f"bl_info['category'] cambiata: {bl_info['category']!r}"
    # Le box della Sidebar (IK ed Export) devono restare presenti e chiamabili
    assert callable(getattr(mod, "_draw_ik_box", None)), \
        "Funzione _draw_ik_box mancante o non chiamabile nel modulo"
    assert callable(getattr(mod, "_draw_export_box", None)), \
        "Funzione _draw_export_box mancante o non chiamabile nel modulo"
    # Mirror: il separatore originale va preservato (_, .)
    assert mod._mirror_name("DEF_hand_L") == "DEF_hand_R", \
        f"Mirror di DEF_hand_L: {mod._mirror_name('DEF_hand_L')!r} invece di 'DEF_hand_R'"
    assert mod._mirror_name("DEF_hand.R") == "DEF_hand.L", \
        f"Mirror di DEF_hand.R: {mod._mirror_name('DEF_hand.R')!r} invece di 'DEF_hand.L'"
    assert mod._mirror_name("DEF_hand") == "DEF_hand", "Un nome centrale non deve essere specchiato"
    # Localizzazione: le due lingue devono esistere e differire davvero
    assert mod.tr("op.generate", "it") == "Genera Controller", \
        f"tr('op.generate', 'it') inatteso: {mod.tr('op.generate', 'it')!r}"
    assert mod.tr("op.generate", "en") == "Generate Controllers", \
        f"tr('op.generate', 'en') inatteso: {mod.tr('op.generate', 'en')!r}"
    # Chiavi aggiunte per le EnumProperty e i messaggi dell'operatore di bind
    for chiave in ("msg.no_registered", "msg.bound", "msg.bw_missing",
                   "op.bw_create", "op.bw_install",
                   "parent.chain",
                   "parent.chain_tip", "parent.bone", "parent.bone_tip",
                   "parent.root", "parent.root_tip", "parent.none",
                   "parent.none_tip", "parent.def", "parent.def_tip",
                   "preset.default", "preset.biped", "preset.root", "preset.face",
                   "op.diagnose", "msg.diag_ok", "msg.diag_issues",
                   "sec.setup", "sec.controller", "sec.advanced", "sec.guide",
                   "guide.1", "guide.2", "guide.3", "guide.4", "guide.5",
                   "guide.6", "guide.7"):
        for lingua in ("it", "en"):
            assert chiave in mod._I18N[lingua], f"Chiave {chiave!r} assente in _I18N[{lingua!r}]"
    assert mod.tr("msg.no_registered", "it") == "Nessun controller registrato", \
        f"msg.no_registered IT inatteso: {mod.tr('msg.no_registered', 'it')!r}"
    assert mod.tr("msg.no_registered", "en") == "No registered controllers", \
        f"msg.no_registered EN inatteso: {mod.tr('msg.no_registered', 'en')!r}"
    assert mod.tr("op.diagnose", "it") == "Diagnostica Rig", \
        f"op.diagnose IT inatteso: {mod.tr('op.diagnose', 'it')!r}"
    assert mod.tr("op.diagnose", "en") == "Diagnose Rig", \
        f"op.diagnose EN inatteso: {mod.tr('op.diagnose', 'en')!r}"
    assert mod.tr("msg.diag_ok", "it") == "Diagnostica OK: nessun problema rilevato", \
        f"msg.diag_ok IT inatteso: {mod.tr('msg.diag_ok', 'it')!r}"
    assert mod.tr("msg.diag_issues", "en") == "Issues found", \
        f"msg.diag_issues EN inatteso: {mod.tr('msg.diag_issues', 'en')!r}"
    # Titoli di sezione e guida rapida: presenti in IT/EN, corti per la sidebar
    assert mod.tr("sec.setup", "it") == "1 · Setup", \
        f"sec.setup IT inatteso: {mod.tr('sec.setup', 'it')!r}"
    assert mod.tr("sec.guide", "en") == "Guide", \
        f"sec.guide EN inatteso: {mod.tr('sec.guide', 'en')!r}"
    for passo in ("guide.1", "guide.2", "guide.3", "guide.4", "guide.5",
                  "guide.6", "guide.7"):
        for lingua in ("it", "en"):
            testo = mod.tr(passo, lingua)
            assert testo and testo != passo, \
                f"Chiave {passo!r} senza traduzione in {lingua!r}: {testo!r}"
            assert len(testo) <= 28, \
                f"Testo di {passo!r} in {lingua!r} troppo lungo ({len(testo)}): {testo!r}"
    # Verifica stringa esatta delle sette voci della guida, in IT e in EN
    guide_it = {
        "guide.1": "1 Armatura con bone DEF_",
        "guide.2": "2 Scegli widget e scala",
        "guide.3": "3 Genera i controller",
        "guide.4": "4 Vincola DEF ai CTRL (ACTD)",
        "guide.5": "5 IK e pole in Pose Mode",
        "guide.6": "6 Controlla con Rig Score",
        "guide.7": "7 Handoff o export",
    }
    guide_en = {
        "guide.1": "1 Armature with DEF_ bones",
        "guide.2": "2 Pick widget and size",
        "guide.3": "3 Generate controllers",
        "guide.4": "4 Bind DEF to CTRL (ACTD)",
        "guide.5": "5 IK and pole in Pose Mode",
        "guide.6": "6 Check with Rig Score",
        "guide.7": "7 Handoff or export",
    }
    for passo, atteso in guide_it.items():
        assert mod.tr(passo, "it") == atteso, \
            f"{passo} IT inatteso: {mod.tr(passo, 'it')!r} invece di {atteso!r}"
    for passo, atteso in guide_en.items():
        assert mod.tr(passo, "en") == atteso, \
            f"{passo} EN inatteso: {mod.tr(passo, 'en')!r} invece di {atteso!r}"
    # Callback delle EnumProperty: con items dinamici il default e' l'indice 0,
    # quindi la prima voce deve restare quella storica di default.
    assert mod._items_parent(None, None)[0][0] == "CHAIN", \
        f"Prima voce di _items_parent: {mod._items_parent(None, None)[0][0]!r} invece di 'CHAIN'"
    assert mod._items_preset(None, None)[0][0] == "DEFAULT", \
        f"Prima voce di _items_preset: {mod._items_preset(None, None)[0][0]!r} invece di 'DEFAULT'"
    # Come per parent e preset, la prima voce della pipeline e' il default storico
    assert mod._items_pipeline(None, None)[0][0] == "DEF_CTRL", \
        f"Prima voce di _items_pipeline: {mod._items_pipeline(None, None)[0][0]!r} invece di 'DEF_CTRL'"
    # Tooltip dinamici: IT ed EN devono avere esattamente le stesse chiavi,
    # altrimenti una delle due lingue mostra la chiave grezza nel mouseover.
    assert set(mod._I18N["it"].keys()) == set(mod._I18N["en"].keys()), \
        ("Chiavi IT/EN non simmetriche: solo IT=%r solo EN=%r" % (
            sorted(set(mod._I18N["it"]) - set(mod._I18N["en"])),
            sorted(set(mod._I18N["en"]) - set(mod._I18N["it"]))))
    assert mod.tr("op.create", "en") == "Create Controllers", \
        f"op.create EN inatteso: {mod.tr('op.create', 'en')!r}"
    # Ogni proprieta' del pannello ha il proprio tooltip in entrambe le lingue
    for _chiave_prop in ("tip.prop.prefix_def", "tip.prop.prefix_ctrl",
                         "tip.prop.scale", "tip.prop.parent",
                         "tip.prop.mirror", "tip.prop.preset",
                         "tip.prop.pipeline", "tip.prop.lock_mch_org",
                         "tip.prop.ik_align_y", "tip.prop.ik_pole"):
        for _lingua in ("it", "en"):
            _testo_prop = mod.tr(_chiave_prop, _lingua)
            assert _testo_prop and _testo_prop != _chiave_prop, \
                f"Tooltip {_chiave_prop!r} assente in {_lingua!r}: {_testo_prop!r}"
    # Gli 11 operatori devono esporre description() bilingue: si forza la lingua
    # sostituendo tr() nello spazio dei nomi del modulo che definisce la classe.
    _nomi_op = ("generate", "apply_preset", "remove", "bind_actd", "diagnose",
                "export_json", "export_csv", "save_preset", "load_preset",
                "add_ik", "create_widget")
    for _nome_op in _nomi_op:
        _cls_op = getattr(mod, "CTRLDEF_OT_" + _nome_op, None)
        assert _cls_op is not None, f"Classe CTRLDEF_OT_{_nome_op} mancante"
        _chiave_tip = "tip.op." + _nome_op
        _globs_op = _cls_op.description.__func__.__globals__
        _tr_op_reale = _globs_op["tr"]
        _testi = {}
        try:
            for _lingua in ("it", "en"):
                _globs_op["tr"] = lambda k, _l=_lingua: mod.tr(k, _l)
                _testi[_lingua] = _cls_op.description(bpy.context, None)
        finally:
            _globs_op["tr"] = _tr_op_reale
        for _lingua in ("it", "en"):
            assert _testi[_lingua] and _testi[_lingua] != _chiave_tip, \
                f"description() di CTRLDEF_OT_{_nome_op} vuota in {_lingua!r}: {_testi[_lingua]!r}"
            assert _testi[_lingua] == mod.tr(_chiave_tip, _lingua), \
                (f"description() di CTRLDEF_OT_{_nome_op} in {_lingua!r}: "
                 f"{_testi[_lingua]!r} invece di {mod.tr(_chiave_tip, _lingua)!r}")
        assert _testi["it"] != _testi["en"], \
            f"Tooltip di CTRLDEF_OT_{_nome_op} identico in IT ed EN: {_testi['it']!r}"
    # Il colore non e' piu' una proprieta' di CTRL_DEF: lo gestisce Bone Widget.
    # Come per 'shape', la rimozione va verificata (nessun controllo morto).
    assert not hasattr(mod, "_items_color"), \
        "La callback _items_color non deve piu' esistere (colore delegato a Bone Widget)"
    for chiave_morta in ("color.none", "color.red", "color.green", "color.blue",
                         "panel.color"):
        for lingua in ("it", "en"):
            assert chiave_morta not in mod._I18N[lingua], \
                f"Chiave morta {chiave_morta!r} ancora presente in _I18N[{lingua!r}]"
    # Etichette delle callback in IT ed EN: si forza la lingua sostituendo tr()
    # nello spazio dei nomi del modulo che definisce _items_parent (package).
    _globs_props = mod._items_parent.__globals__
    _tr_reale = _globs_props["tr"]

    def _tr_forzato(lingua):
        return lambda chiave, lang=None: _tr_reale(chiave, lingua)

    try:
        _globs_props["tr"] = _tr_forzato("it")
        voci_it = {voce[0]: voce[1] for voce in mod._items_parent(None, None)}
        _globs_props["tr"] = _tr_forzato("en")
        voci_en = {voce[0]: voce[1] for voce in mod._items_parent(None, None)}
    finally:
        _globs_props["tr"] = _tr_reale
    assert voci_it.get("CHAIN") == "Catena CTRL (FK)", f"_items_parent IT: {voci_it}"
    assert voci_it.get("ROOT") == "Root", f"_items_parent IT (ROOT): {voci_it}"
    assert voci_en.get("CHAIN") == "CTRL Chain (FK)", f"_items_parent EN: {voci_en}"
    assert voci_en.get("ROOT") == "Root", f"_items_parent EN (ROOT): {voci_en}"
    # I widget sono delegati a Bone Widget: l'etichetta del campo lo dichiara
    assert mod.tr("panel.shape", "it") == "Widget (Bone Widget)", \
        f"panel.shape IT inatteso: {mod.tr('panel.shape', 'it')!r}"
    assert mod.tr("panel.shape", "en") == "Widget (Bone Widget)", \
        f"panel.shape EN inatteso: {mod.tr('panel.shape', 'en')!r}"
    assert mod.tr("msg.bw_missing", "it") == "Installa Bone Widget per i widget", \
        f"msg.bw_missing IT inatteso: {mod.tr('msg.bw_missing', 'it')!r}"
    assert mod.tr("msg.bw_missing", "en") == "Install Bone Widget for the widgets", \
        f"msg.bw_missing EN inatteso: {mod.tr('msg.bw_missing', 'en')!r}"
    # Titolo del riquadro Bone Widget nella sezione 2 · Controller
    assert mod.tr("panel.widget", "it") == "Widget", \
        f"panel.widget IT inatteso: {mod.tr('panel.widget', 'it')!r}"
    assert mod.tr("panel.widget", "en") == "Widget", \
        f"panel.widget EN inatteso: {mod.tr('panel.widget', 'en')!r}"
    # Le altre callback espongono le stesse 5/4 voci attese
    assert [v[0] for v in mod._items_parent(None, None)] == ["CHAIN", "BONE", "ROOT", "NONE", "DEF"], \
        f"Voci di _items_parent inattese: {[v[0] for v in mod._items_parent(None, None)]}"
    assert [v[0] for v in mod._items_preset(None, None)] == ["DEFAULT", "BIPED_LIMB", "ROOT_CTRL", "FACE"], \
        f"Voci di _items_preset inattese: {[v[0] for v in mod._items_preset(None, None)]}"
    # execute di generate scomposto in helper di modulo
    for nome_helper in ("_collect_def_bones", "_create_ctrl_edit_bones",
                        "_assign_ctrl_parents", "_configure_ctrl_pose_bones",
                        "_pipeline_steps"):
        assert callable(getattr(mod, nome_helper, None)), \
            f"Helper di generazione {nome_helper} mancante o non chiamabile nel modulo"
    # Delegati a Bone Widget, dispatcher rimosso: i widget esterni non hanno
    # geometria interna da costruire, serve solo il ponte verso l'estensione
    for nome_helper in ("_bonewidget_available", "_bonewidget_create",
                        "_apply_preset_values",
                        "_remove_registered_bones", "_draw_stats_box",
                        "_draw_preset_box", "_draw_settings", "_draw_actions",
                        "_draw_controller_settings", "_draw_advanced_actions",
                        "_draw_guide", "_section", "_draw_widget_box",
                        "_purge_unused_shapes", "_ensure_armature_mode",
                        "_configure_actd_settings", "_count_actd_bindings_for_arm",
                        "_apply_native_bindings", "_register_class_safe",
                        "_unregister_class_safe", "_diagnose_def_selection"):
        assert callable(getattr(mod, nome_helper, None)), \
            f"Helper {nome_helper} mancante o non chiamabile nel modulo"
    # register() deve essere idempotente: una seconda chiamata non tocca
    # Scene.ctrl_def_settings, che deve restare usabile
    mod.register()
    assert hasattr(bpy.types.Scene, "ctrl_def_settings"), \
        "Scene.ctrl_def_settings sparito dopo una seconda chiamata a register()"
    stg_dopo = bpy.context.scene.ctrl_def_settings
    assert stg_dopo is not None, "Scene.ctrl_def_settings non accessibile dopo register() ripetuto"
    assert stg_dopo.prefix_def == "DEF_", \
        f"prefix_def alterato da register() ripetuto: {stg_dopo.prefix_def!r}"
    # Il campo del widget e' una stringa con default "Circle" (nome del widget
    # fornito da Bone Widget): la vecchia enum interna non deve piu' esistere.
    assert stg_dopo.widget_name == "Circle", \
        f"widget_name di default inatteso: {stg_dopo.widget_name!r}"
    assert not hasattr(stg_dopo, "shape"), \
        "La vecchia proprieta' enum 'shape' non deve piu' esistere (widget delegati)"
    assert not hasattr(stg_dopo, "color"), \
        "La vecchia proprieta' enum 'color' non deve piu' esistere (colore delegato a Bone Widget)"
    # La rotazione del widget la gestisce Bone Widget: nessun controllo morto
    assert not hasattr(stg_dopo, "shape_rot"), \
        "shape_rot non deve piu' esistere: la rotazione e' delegata a Bone Widget"
    # Senza Bone Widget il ponte ritorna False, senza sollevare eccezioni
    if not mod._bonewidget_available():
        assert mod._bonewidget_create(None, [], "Circle", 1.0) is False, \
            "Senza Bone Widget _bonewidget_create deve restituire False"
    # Il sotto-modulo bpy.ops.bonewidget e' pigro: hasattr(...) risponde sempre
    # True. La disponibilita' deve dipendere dalla classe registrata.
    chiavi_addon = tuple(bpy.context.preferences.addons.keys())
    if not hasattr(bpy.types, "BONEWIDGET_OT_create_widget") and \
            not any(k == "bone_widget" or k.endswith(".bone_widget")
                    or k == "bonewidget" or k.endswith(".bonewidget")
                    for k in chiavi_addon):
        assert mod._bonewidget_available() is False, \
            "Bone Widget assente ma _bonewidget_available() dice True " \
            "(falso positivo di bpy.ops.bonewidget pigro)"
    assert isinstance(getattr(mod, "_ITEMS_CACHE", None), list), \
        "_ITEMS_CACHE deve esistere ed essere una lista (anti garbage-collection)"
    voci_cache = mod._items_parent(None, None)
    assert voci_cache in mod._ITEMS_CACHE, \
        "L'elenco restituito da _items_parent non e' trattenuto in _ITEMS_CACHE"
    voci_preset_cache = mod._items_preset(None, None)
    assert voci_preset_cache in mod._ITEMS_CACHE, \
        "L'elenco restituito da _items_preset non e' trattenuto in _ITEMS_CACHE"
    voci_pipe_cache = mod._items_pipeline(None, None)
    assert voci_pipe_cache in mod._ITEMS_CACHE, \
        "L'elenco restituito da _items_pipeline non e' trattenuto in _ITEMS_CACHE"
    # Architettura Moduli + Package: lo script di build e gli 8 moduli
    # funzionali devono esistere su disco accanto all'entry point __init__.py
    radice_addon = os.path.abspath(
        os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
    percorso_build = os.path.join(radice_addon, "scripts", "build_monolith.py")
    assert os.path.isfile(percorso_build), f"Script di build mancante: {percorso_build}"
    percorso_package = os.path.join(radice_addon, "ctrl_def_mods", "__init__.py")
    assert os.path.isfile(percorso_package), f"Package ctrl_def_mods mancante: {percorso_package}"
    moduli_attesi = ("ctrl_def_i18n.py", "ctrl_def_registry.py",
                     "ctrl_def_shapes.py", "ctrl_def_properties.py",
                     "ctrl_def_generation.py", "ctrl_def_operators.py",
                     "ctrl_def_ui.py", "ctrl_def_main.py")
    assert len(moduli_attesi) == 8, f"Elenco dei moduli inatteso: {len(moduli_attesi)} voci"
    for nome_modulo in moduli_attesi:
        percorso_modulo = os.path.join(radice_addon, "ctrl_def_mods", nome_modulo)
        assert os.path.isfile(percorso_modulo), f"Modulo dell'addon mancante: {percorso_modulo}"
    # L'entry point resta leggero: bl_info vive qui e non in un modulo header
    percorso_entry = os.path.join(radice_addon, "__init__.py")
    with open(percorso_entry, "r", encoding="utf-8") as file_entry:
        righe_entry = file_entry.readlines()
    assert len(righe_entry) < 120, \
        f"__init__.py deve restare un entry point leggero: {len(righe_entry)} righe"
    assert not os.path.isfile(os.path.join(radice_addon, "ctrl_def_mods", "ctrl_def_header.py")), \
        "ctrl_def_header.py non deve piu' esistere: bl_info vive nell'entry point"


def test_naming_pulito_e_prefisso():
    # 1. Naming pulito di default: DEF_hand.L -> hand.L, senza deformazione
    _reset()
    arm_obj, arm_data = _new_armature("RigNaming")
    bpy.ops.object.mode_set(mode='EDIT')
    _add_bone(arm_data, "DEF_hand.L", (0.0, 0.0, 1.0), (0.0, 0.5, 1.0))
    bpy.ops.object.mode_set(mode='OBJECT')
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Generazione fallita con status: {res}"
    assert "hand.L" in arm_data.bones, f"Controller 'hand.L' non creato: {[b.name for b in arm_data.bones]}"
    assert "CTRL_hand.L" not in arm_data.bones, "Con prefix_ctrl vuoto non deve comparire 'CTRL_hand.L'"
    ctrl_bone = arm_data.bones["hand.L"]
    assert ctrl_bone.use_deform is False, "Il controller deve avere use_deform == False"
    assert ctrl_bone.parent is None, "Senza DEF genitore il controller non deve avere parent"
    # I controller non hanno piu' shape interne: i widget li crea Bone Widget
    assert any(o.name.startswith("CTRL_DEF_SHAPE_") for o in bpy.data.objects), \
        f"v1.2.0 deve creare shape integrata di default: {[o.name for o in bpy.data.objects]}"
    assert bpy.data.collections.get("CTRL_Shapes") is not None, \
        "v1.2.0 deve creare la collezione nascosta CTRL_Shapes"
    reg = json.loads(arm_obj.get("_ctrl_def_generated", "{}"))
    assert reg.get("hand.L", {}).get("def") == "DEF_hand.L", f"Registry errato: {reg}"

    # 2. Naming con prefisso esplicito: DEF_hand.L -> CTRL_hand.L
    _reset()
    bpy.context.scene.ctrl_def_settings.prefix_ctrl = "CTRL_"
    arm_obj, arm_data = _new_armature("RigPrefisso")
    bpy.ops.object.mode_set(mode='EDIT')
    _add_bone(arm_data, "DEF_hand.L", (0.0, 0.0, 1.0), (0.0, 0.5, 1.0))
    bpy.ops.object.mode_set(mode='OBJECT')
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Generazione con prefisso fallita: {res}"
    assert "CTRL_hand.L" in arm_data.bones, "Con prefix_ctrl='CTRL_' il nome atteso e' CTRL_hand.L"
    assert arm_data.bones["CTRL_hand.L"].use_deform is False, "CTRL_hand.L deve avere use_deform == False"
    reg = json.loads(arm_obj.get("_ctrl_def_generated", "{}"))
    assert reg.get("CTRL_hand.L", {}).get("def") == "DEF_hand.L", f"Registry errato con prefisso: {reg}"

    # 3. Mirror con un solo lato: esiste .L e non .R -> non crasha, crea solo .L
    _reset()
    bpy.context.scene.ctrl_def_settings.mirror = True
    arm_obj, arm_data = _new_armature("RigMirrorSoloL")
    bpy.ops.object.mode_set(mode='EDIT')
    _add_bone(arm_data, "DEF_arm.L", (0.0, 0.0, 1.0), (0.0, 0.0, 1.5))
    bpy.ops.object.mode_set(mode='OBJECT')
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Mirror con solo .L fallito: {res}"
    assert "arm.L" in arm_data.bones, f"Controller arm.L assente: {[b.name for b in arm_data.bones]}"
    assert "arm.R" not in arm_data.bones, "Con mirror=True non deve nascere un .R inesistente"
    assert len(arm_data.bones) == 2, \
        f"Attesi solo DEF_arm.L + arm.L, trovati: {[b.name for b in arm_data.bones]}"

    # 4. Nomi con separatore underscore: DEF_arm_L + DEF_arm_R con mirror=True
    _reset()
    bpy.context.scene.ctrl_def_settings.mirror = True
    arm_obj, arm_data = _new_armature("RigMirrorUnderscore")
    bpy.ops.object.mode_set(mode='EDIT')
    _add_bone(arm_data, "DEF_arm_L", (0.0, 0.0, 1.0), (0.0, 0.0, 1.5))
    _add_bone(arm_data, "DEF_arm_R", (0.0, 0.0, -1.0), (0.0, 0.0, -1.5))
    bpy.ops.object.mode_set(mode='OBJECT')
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Mirror con separatore _ fallito: {res}"
    for nm in ("arm_L", "arm_R"):
        assert nm in arm_data.bones, \
            f"Controller {nm} assente (separatore _ non preservato?): {[b.name for b in arm_data.bones]}"
    for nm in ("arm.L", "arm.R"):
        assert nm not in arm_data.bones, f"Non deve comparire {nm} partendo da nomi con _"
    reg = json.loads(arm_obj.get("_ctrl_def_generated", "{}"))
    assert reg.get("arm_L", {}).get("def") == "DEF_arm_L", f"Registry errato per arm_L: {reg}"
    assert reg.get("arm_R", {}).get("def") == "DEF_arm_R", f"Registry errato per arm_R: {reg}"

    # 5. Widget separati dai controller: ctrl_def.generate NON crea widget,
    # solo ctrl_def.create_widget delega a Bone Widget (quando disponibile).
    # Il pose bone deve restare senza shape creata da CTRL_DEF: la shape la
    # mette Bone Widget, altrimenti resta vuota senza errori bloccanti.
    _reset()
    mod = _addon_module()
    assert mod is not None, "Modulo dell'addon non disponibile per il test dei widget"
    gen_mod = sys.modules.get(mod.CTRLDEF_OT_generate.__module__)
    assert gen_mod is not None, "Modulo di generazione non trovato in sys.modules"
    assert not hasattr(gen_mod, "_bonewidget_create"), \
        "La generazione non deve piu' delegare i widget a Bone Widget"
    ops_mod = sys.modules.get(mod.CTRLDEF_OT_create_widget.__module__)
    assert ops_mod is not None, "Modulo operatori non trovato in sys.modules"
    assert callable(getattr(ops_mod, "_bonewidget_create", None)), \
        "Helper _bonewidget_create mancante nel modulo operatori"
    chiamate = []

    def _spia_bonewidget(arm, nomi, widget, scala):
        """Registra la delega e non assegna shape: non spetta ai test."""
        chiamate.append((arm.name, list(nomi), widget, scala))
        return True

    originale_bw = ops_mod._bonewidget_create
    originale_avail = ops_mod._bonewidget_available
    ops_mod._bonewidget_create = _spia_bonewidget
    try:
        stg = bpy.context.scene.ctrl_def_settings
        stg.widget_name = "Cube"
        stg.scale = 1.0
        stg.widget_provider = "BONEWIDGET"
        arm_obj, arm_data = _new_armature("RigWidget")
        bpy.ops.object.mode_set(mode='EDIT')
        _add_bone(arm_data, "DEF_hand.L", (0.0, 0.0, 1.0), (0.0, 0.5, 1.0))
        bpy.ops.object.mode_set(mode='OBJECT')
        res = bpy.ops.ctrl_def.generate()
        assert res == {'FINISHED'}, f"Generazione con widget_name fallita: {res}"
        assert chiamate == [], \
            f"ctrl_def.generate non deve creare widget Bone Widget, chiamate: {chiamate}"
        # Provider BONEWIDGET con Bone Widget assente: il wrapper rifiuta senza toccare nulla
        ops_mod._bonewidget_available = lambda: False
        res_no_bw = bpy.ops.ctrl_def.create_widget()
        assert res_no_bw == {'CANCELLED'}, \
            f"create_widget BONEWIDGET senza Bone Widget deve annullarsi: {res_no_bw}"
        assert chiamate == [], \
            f"create_widget BONEWIDGET senza Bone Widget ha delegato comunque: {chiamate}"
        # Provider AUTO con Bone Widget assente: fallback alle forme integrate
        stg.widget_provider = "AUTO"
        stg.builtin_shape = "CUBE"
        res_auto_fb = bpy.ops.ctrl_def.create_widget()
        assert res_auto_fb == {'FINISHED'}, \
            f"create_widget AUTO fallback fallito: {res_auto_fb}"
        assert arm_obj.pose.bones["hand.L"].custom_shape is not None, \
            "Fallback AUTO deve assegnare custom_shape integrata"
        assert arm_obj.pose.bones["hand.L"].custom_shape.name == "CTRL_DEF_SHAPE_CUBE"
        # Ripulisce shape per testare la delega a Bone Widget presente
        arm_obj.pose.bones["hand.L"].custom_shape = None
        # Bone Widget presente: il wrapper delega il widget sui controller
        stg.widget_provider = "BONEWIDGET"
        ops_mod._bonewidget_available = lambda: True
        res_widget = bpy.ops.ctrl_def.create_widget()
    finally:
        ops_mod._bonewidget_create = originale_bw
        ops_mod._bonewidget_available = originale_avail
    assert res_widget == {'FINISHED'}, \
        f"create_widget con Bone Widget attivo fallito: {res_widget}"
    assert len(chiamate) == 1, \
        f"_bonewidget_create chiamato {len(chiamate)} volte invece di 1"
    arm_chiamata, nomi_chiamati, widget_chiamato, scala_chiamata = chiamate[0]
    assert arm_chiamata == arm_obj.name, \
        f"La delega del widget non punta all'armatura generata: {arm_chiamata!r}"
    assert nomi_chiamati == ["hand.L"], \
        f"Nomi passati a _bonewidget_create: {nomi_chiamati}"
    assert widget_chiamato == "Cube", \
        f"Widget passato a _bonewidget_create: {widget_chiamato!r}"
    assert abs(scala_chiamata - 1.0) < 1e-6, \
        f"Scala passata a _bonewidget_create: {scala_chiamata}"
    pbone_hand = arm_obj.pose.bones.get("hand.L")
    assert pbone_hand is not None, "Controller hand.L non creato con widget_name impostato"
    assert pbone_hand.custom_shape is None, \
        ("In modalita' BONEWIDGET spia, CTRL_DEF non deve assegnare custom_shape: "
         f"trovato {pbone_hand.custom_shape!r}")


def test_parent_chain_fk():
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    arm_obj, arm_data = _new_armature("RigCatena")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Generazione catena fallita: {res}"
    for nm in ("arm.L", "forearm.L", "hand.L"):
        assert nm in arm_data.bones, f"Controller {nm} non creato"
    # FK tra controller: nessun controller figlio di un DEF
    assert arm_data.bones["arm.L"].parent is None, "arm.L non deve avere parent (radice DEF)"
    for parent_nm, child_nm in (("arm.L", "forearm.L"), ("forearm.L", "hand.L")):
        child = arm_data.bones[child_nm]
        assert child.parent is not None, f"{child_nm} deve essere figlio di {parent_nm}"
        assert child.parent.name == parent_nm, f"Parent di {child_nm}: atteso {parent_nm}, trovato {child.parent.name}"
    # Nessun anello nella gerarchia (zero Dependency Cycle)
    for nm in ("arm.L", "forearm.L", "hand.L"):
        path = _walk_up(arm_data.bones[nm])
        assert len(path) == len(set(path)), f"Anello di gerarchia rilevato per {nm}: {path}"
        assert all(not p.startswith("DEF_") for p in path), f"{nm} dipende da un bone DEF: {path}"

    # Rigenerazione con un altro widget: i controller restano validi e nessuna
    # mesh di shape viene creata da CTRL_DEF (i widget sono di Bone Widget)
    stg.widget_name = "Cube"
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Rigenerazione con widget Cube fallita: {res}"
    nomi = ("arm.L", "forearm.L", "hand.L")
    for nm in nomi:
        assert nm in arm_data.bones, f"Controller {nm} sparito dopo la rigenerazione"
    assert any(o.name.startswith("CTRL_DEF_SHAPE_") for o in bpy.data.objects), \
        f"v1.2.0 deve creare shape integrata di default: {[o.name for o in bpy.data.objects]}"
    assert bpy.data.collections.get("CTRL_Shapes") is not None, \
        "v1.2.0 deve creare la collezione nascosta CTRL_Shapes"
    # Bone collection dei controller: "CTRLS", non piu' "CTRL"
    assert arm_data.collections.get("CTRL") is None, \
        "La bone collection dei controller non deve piu' chiamarsi CTRL"
    bcoll = arm_data.collections.get("CTRLS")
    assert bcoll is not None, "Bone collection CTRLS mancante"
    ossa_col = {b.name for b in bcoll.bones}
    for nm in nomi:
        assert nm in ossa_col, f"{nm} non e' iscritto alla bone collection CTRLS: {ossa_col}"

    # Doppia esecuzione: idempotente, non duplica bone ne' shape interne
    ossa = len(arm_data.bones)
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Seconda generazione fallita: {res}"
    assert len(arm_data.bones) == ossa, \
        f"Seconda generazione ha duplicato i bone: {ossa} -> {len(arm_data.bones)}"
    assert sum(1 for o in bpy.data.objects if o.name.startswith("CTRL_DEF_SHAPE_")) == 1, \
        "La seconda generazione deve riutilizzare l'oggetto CTRL_DEF_SHAPE_* senza duplicarlo"
    reg = json.loads(arm_obj.get("_ctrl_def_generated", "{}"))
    assert len(reg) == 3, f"Registry duplicato dopo doppia esecuzione: {reg}"

    # Selezione parziale: DEF_arm.L -> DEF_forearm.L -> DEF_hand.L con il
    # bone centrale non selezionato
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    stg.widget_name = "Circle"
    arm_obj, arm_data = _new_armature("RigParziale")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    # Solo DEF_arm.L e DEF_hand.L selezionati: DEF_forearm.L resta fuori
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_hand.L"))
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Selezione parziale fallita: {res}"
    assert "arm.L" in arm_data.bones, "arm.L non creato con selezione parziale"
    assert "hand.L" in arm_data.bones, "hand.L non creato con selezione parziale"
    assert "forearm.L" not in arm_data.bones, \
        "forearm.L creato pur non essendo selezionato il suo DEF"
    reg = json.loads(arm_obj.get("_ctrl_def_generated", "{}"))
    assert set(reg.keys()) == {"arm.L", "hand.L"}, f"Registry inatteso: {reg}"
    for nm in ("arm.L", "hand.L"):
        path = _walk_up(arm_data.bones[nm])
        assert len(path) == len(set(path)), f"Anello di gerarchia con selezione parziale: {path}"

    # Registry corrotto: la lettura non solleva eccezioni e ritorna {}
    mod = _addon_module()
    assert mod is not None, "Modulo dell'addon non disponibile per _read_registry"
    valido = json.loads(arm_obj.get("_ctrl_def_generated", "{}"))
    arm_obj["_ctrl_def_generated"] = "{bad json"
    assert mod._read_registry(arm_obj) == {}, "Registry corrotto non gestito: atteso {}"
    arm_obj["_ctrl_def_generated"] = json.dumps(valido)

    # Cancellazione manuale di un controller in Edit Mode prima di remove():
    # non deve crashare e deve pulire il registry
    bpy.ops.object.mode_set(mode='EDIT')
    ebone = arm_data.edit_bones.get("hand.L")
    assert ebone is not None, "Controller hand.L assente prima della cancellazione manuale"
    arm_data.edit_bones.remove(ebone)
    bpy.ops.object.mode_set(mode='OBJECT')
    res = bpy.ops.ctrl_def.remove()
    assert res == {'FINISHED'}, f"remove() fallito dopo cancellazione manuale: {res}"
    reg = json.loads(arm_obj.get("_ctrl_def_generated", "{}"))
    assert reg == {}, f"Registry non pulito dopo remove(): {reg}"
    assert "arm.L" not in arm_data.bones, "arm.L non rimosso da remove()"
    assert "DEF_arm.L" in arm_data.bones, "remove() non deve toccare i bone DEF"
    # Nessun controller residuo: nessuna shape interna deve restare in scena
    residui = [o.name for o in bpy.data.objects
               if o.name.startswith("CTRL_DEF_SHAPE_")]
    assert residui == [], \
        f"Shape interne non eliminate da remove(): {residui}"


def test_bind_actd_rotazione():
    _reset()
    bpy.context.scene.ctrl_def_settings.parent = "CHAIN"
    arm_obj, arm_data = _new_armature("RigBind")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Generazione catena fallita: {res}"
    res_bind = bpy.ops.ctrl_def.bind_actd()
    assert res_bind == {'FINISHED'}, f"bind_actd fallito con status: {res_bind}"
    # Il DEF deve avere almeno un constraint COPY_TRANSFORMS verso il proprio CTRL
    pb_def = arm_obj.pose.bones["DEF_arm.L"]
    copies = [c for c in pb_def.constraints if c.type == 'COPY_TRANSFORMS']
    assert copies, "Nessun constraint COPY_TRANSFORMS creato su DEF_arm.L"
    assert any(c.subtarget == "arm.L" for c in copies), \
        f"Constraint non puntato al controller arm.L: {[c.subtarget for c in copies]}"
    # Rotazione del controller in Pose Mode: il DEF deve seguire esattamente.
    # In headless la matrice dei constraint si legge solo dall'oggetto valutato.
    bpy.ops.object.mode_set(mode='POSE')
    pb_ctrl = arm_obj.pose.bones["arm.L"]
    pb_ctrl.rotation_mode = 'XYZ'
    pb_ctrl.rotation_euler = (0.0, 0.0, math.radians(30.0))
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    arm_eval = arm_obj.evaluated_get(dg)
    pb_def_eval = arm_eval.pose.bones["DEF_arm.L"]
    pb_ctrl_eval = arm_eval.pose.bones["arm.L"]
    rest_rot = arm_data.bones["DEF_arm.L"].matrix_local.to_3x3()
    delta = (pb_def_eval.matrix.to_3x3() @ rest_rot.inverted()).to_quaternion()
    angolo = math.degrees(delta.angle)
    assert abs(angolo - 30.0) < 0.01, f"DEF_arm.L ruotato di {angolo:.4f} gradi invece di 30 (Dependency Cycle?)"
    diff = pb_def_eval.matrix - pb_ctrl_eval.matrix
    err = max(abs(diff[r][c]) for r in range(4) for c in range(4))
    bpy.ops.object.mode_set(mode='OBJECT')
    assert err < 1e-4, f"Matrice di DEF_arm.L diversa dal controller, delta={err}"

    # Fase D: round-trip di export mappa CTRL->DEF (JSON/CSV) e preset utente.
    # Gli operatori girano senza file browser impostando filepath direttamente.
    cartella = tempfile.mkdtemp(prefix="ctrl_def_export_")
    percorso_json = os.path.join(cartella, "ctrl_def_mapping.json")
    percorso_csv = os.path.join(cartella, "ctrl_def_mapping.csv")
    percorso_preset = os.path.join(cartella, "ctrl_def_preset.json")
    # PR03: un controller registrato e poi cancellato a mano in Edit Mode non
    # deve finire nell'export: _prepare_export pota il registry prima di leggerlo
    mod = _addon_module()
    bpy.ops.object.mode_set(mode='EDIT')
    fantasma = arm_data.edit_bones.new("ghost.L")
    fantasma.head = (0.0, 0.0, 3.0)
    fantasma.tail = (0.0, 0.0, 3.2)
    bpy.ops.object.mode_set(mode='OBJECT')
    mod._mark_generated(arm_obj, "ghost.L", "DEF_ghost.L")
    assert "ghost.L" in mod._read_registry(arm_obj), \
        "Il controller orfano non e' finito nel registry prima dell'export"
    bpy.ops.object.mode_set(mode='EDIT')
    arm_data.edit_bones.remove(arm_data.edit_bones["ghost.L"])
    bpy.ops.object.mode_set(mode='OBJECT')
    res_json = bpy.ops.ctrl_def.export_json(filepath=percorso_json)
    assert res_json == {'FINISHED'}, f"export_json fallito: {res_json}"
    assert os.path.isfile(percorso_json), f"JSON di export non creato: {percorso_json}"
    with open(percorso_json, "r", encoding="utf-8") as file_json:
        mappa = json.load(file_json)
    assert mappa.get("armature") == arm_obj.name, \
        f"armature nel JSON: {mappa.get('armature')!r} invece di {arm_obj.name!r}"
    versione_attesa = _versione_manifest()
    assert mappa.get("version") == versione_attesa, \
        f"version nel JSON: {mappa.get('version')!r} invece di {versione_attesa!r}"
    assert mappa["mapping"]["arm.L"]["def"] == "DEF_arm.L", \
        f"Mappatura arm.L errata nel JSON: {mappa['mapping'].get('arm.L')!r}"
    assert set(mappa["mapping"].keys()) == {"arm.L", "forearm.L", "hand.L"}, \
        f"Chiavi della mappatura inattese: {sorted(mappa['mapping'].keys())}"
    assert "ghost.L" not in mappa["mapping"], \
        f"Il controller cancellato a mano e' finito nell'export: {sorted(mappa['mapping'].keys())}"
    registro_potato = json.loads(arm_obj.get("_ctrl_def_generated", "{}"))
    assert "ghost.L" not in registro_potato, \
        f"export_json non ha potato il controller cancellato a mano: {sorted(registro_potato.keys())}"

    res_csv = bpy.ops.ctrl_def.export_csv(filepath=percorso_csv)
    assert res_csv == {'FINISHED'}, f"export_csv fallito: {res_csv}"
    assert os.path.isfile(percorso_csv), f"CSV di export non creato: {percorso_csv}"
    with open(percorso_csv, "r", encoding="utf-8", newline="") as file_csv:
        righe_csv = file_csv.read().splitlines()
    assert righe_csv[0] == "ctrl,def,use_deform", \
        f"Intestazione CSV inattesa: {righe_csv[0]!r}"
    assert len(righe_csv) == 4, f"Righe CSV attese 4 (intestazione + 3), trovate {righe_csv}"
    riga_arm = [r for r in righe_csv[1:] if r.startswith("arm.L,")]
    assert riga_arm == ["arm.L,DEF_arm.L,1"], \
        f"Riga CSV di arm.L inattesa: {riga_arm}"

    # Preset utente: salva lo stato corrente, lo altera e lo ricarica dal file
    stg = bpy.context.scene.ctrl_def_settings
    stg.widget_name = "Cube"
    stg.scale = 0.8
    stg.prefix_ctrl = "CTRL_"
    res_save = bpy.ops.ctrl_def.save_preset(filepath=percorso_preset)
    assert res_save == {'FINISHED'}, f"save_preset fallito: {res_save}"
    assert os.path.isfile(percorso_preset), f"Preset non creato: {percorso_preset}"
    with open(percorso_preset, "r", encoding="utf-8") as file_preset:
        preset = json.load(file_preset)
    for chiave in ("prefix_def", "prefix_ctrl", "widget_name", "scale",
                   "parent", "mirror"):
        assert chiave in preset, f"Chiave {chiave!r} assente nel preset: {preset}"
    assert preset["widget_name"] == "Cube", \
        f"widget_name salvato errato: {preset['widget_name']!r}"
    assert "color" not in preset, \
        f"Il preset non deve contenere la chiave morta 'color': {preset}"
    assert "shape" not in preset, \
        f"Il preset non deve piu' contenere la vecchia chiave 'shape': {preset}"
    assert "shape_rot" not in preset, \
        f"Il preset non deve contenere la chiave morta 'shape_rot': {preset}"
    assert abs(preset["scale"] - 0.8) < 1e-4, f"scale salvata errata: {preset['scale']!r}"
    stg.widget_name = "Circle"
    stg.scale = 1.0
    stg.prefix_ctrl = ""
    stg.mirror = True
    res_load = bpy.ops.ctrl_def.load_preset(filepath=percorso_preset)
    assert res_load == {'FINISHED'}, f"load_preset fallito: {res_load}"
    assert stg.widget_name == "Cube", \
        f"widget_name non ripristinato dal preset: {stg.widget_name!r}"
    assert abs(stg.scale - 0.8) < 1e-4, f"scale non ripristinata dal preset: {stg.scale}"
    assert stg.prefix_ctrl == "CTRL_", \
        f"prefix_ctrl non ripristinato dal preset: {stg.prefix_ctrl!r}"
    assert stg.mirror is False, f"mirror non ripristinato dal preset: {stg.mirror}"
    # Fallback legacy: un preset salvato da una versione precedente puo'
    # contenere "shape_rot" (controllo rimosso). Va ignorato, non fa fallire.
    with open(percorso_preset, "w", encoding="utf-8") as file_legacy:
        json.dump({"prefix_ctrl": "LEGACY_", "widget_name": "Sphere",
                   "scale": 1.5, "shape_rot": [90.0, 0.0, 0.0]}, file_legacy)
    res_legacy = bpy.ops.ctrl_def.load_preset(filepath=percorso_preset)
    assert res_legacy == {'FINISHED'}, \
        f"load_preset di un JSON legacy con shape_rot deve riuscire: {res_legacy}"
    assert stg.widget_name == "Sphere", \
        f"Chiavi note non applicate da un preset legacy: {stg.widget_name!r}"
    assert abs(stg.scale - 1.5) < 1e-4, \
        f"scale non applicata da un preset legacy: {stg.scale}"
    assert stg.prefix_ctrl == "LEGACY_", \
        f"prefix_ctrl non applicato da un preset legacy: {stg.prefix_ctrl!r}"
    assert not hasattr(stg, "shape_rot"), \
        "shape_rot non deve ricomparire caricando un preset legacy"
    for percorso in (percorso_json, percorso_csv, percorso_preset):
        if os.path.isfile(percorso):
            os.remove(percorso)
    os.rmdir(cartella)

    # Fase E: target IK rapido sulla catena di 3 controller arm.L ->
    # forearm.L -> hand.L gia' generata sopra (parent CHAIN).
    # La selezione si legge in Pose Mode sull'armatura attiva: si usa la stessa
    # funzione dell'addon, cosi' test e operatore partono dallo stesso stato.
    mod = _addon_module()
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    for nm in ("arm.L", "forearm.L", "hand.L"):
        pbone = arm_obj.pose.bones.get(nm)
        assert pbone is not None, f"Controller {nm} assente prima di add_ik"
    registro_ik = mod._read_registry(arm_obj)
    for nm in ("arm.L", "forearm.L", "hand.L"):
        assert nm in registro_ik, f"Controller {nm} non registrato prima di add_ik: {sorted(registro_ik)}"
    _seleziona_posa(arm_obj, ("arm.L", "forearm.L", "hand.L"), True)
    # Stessa sorgente di lettura dell'operatore: _pose_bone_selected dell'addon.
    _, legge_selezione = _funzioni_selezione_posa()
    for nm in ("arm.L", "forearm.L", "hand.L"):
        pbone = arm_obj.pose.bones[nm]
        assert legge_selezione(pbone) is True, \
            f"Pose bone {nm} non selezionato dopo _seleziona_posa"
    # Con il default (ik_chain_length=2) una catena di 3 viene scartata:
    # _selected_ctrl_chains la ignora e add_ik segnala WARNING (CANCELLED).
    stg_ik = bpy.context.scene.ctrl_def_settings
    assert getattr(stg_ik, "ik_chain_length", 2) == 2, \
        f"ik_chain_length di default inatteso: {getattr(stg_ik, 'ik_chain_length', None)!r}"
    assert mod._selected_ctrl_chains(arm_obj) == [], \
        "Con ik_chain_length=2 la catena di 3 non deve essere accettata"
    assert mod._selected_ctrl_chains(arm_obj, max_chain_length=8) == \
        [["arm.L", "forearm.L", "hand.L"]], \
        "La catena di 3 deve restare leggibile alzando il limite"
    res_ik_warn = bpy.ops.ctrl_def.add_ik()
    assert res_ik_warn == {'CANCELLED'}, \
        f"add_ik su catena troppo lunga (default 2): {res_ik_warn} invece di {{'CANCELLED'}}"
    # Si alza il limite a 3 e si procede con la catena di 3
    stg_ik.ik_chain_length = 3
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    _seleziona_posa(arm_obj, ("arm.L", "forearm.L", "hand.L"), True)
    catene_lette = mod._selected_ctrl_chains(arm_obj)
    assert catene_lette == [["arm.L", "forearm.L", "hand.L"]], \
        f"_selected_ctrl_chains ha letto {catene_lette} invece della catena di 3"
    res_ik = bpy.ops.ctrl_def.add_ik()
    assert res_ik == {'FINISHED'}, f"add_ik fallito con status: {res_ik}"
    bone_ik = arm_data.bones.get("IK_hand.L")
    assert bone_ik is not None, "Target IK_hand.L non creato da add_ik"
    assert bone_ik.use_deform is False, "Il target IK non deve deformare la mesh"
    # Fase H: con ik_align_world_y attivo (default) il target e' orientato
    # esattamente lungo +Y globale, con roll zero e nessuna inclinazione.
    dir_ik = (bone_ik.tail_local - bone_ik.head_local).normalized()
    assert abs(dir_ik.x) < 1e-4 and abs(dir_ik.y - 1.0) < 1e-4 and abs(dir_ik.z) < 1e-4, \
        f"Target IK_hand.L non allineato a +Y globale: {tuple(round(c, 6) for c in dir_ik)}"
    assert arm_data.bones.get("IK_hand.L_pole") is None, \
        "Target pole creato senza richiesta (pole=False)"
    con_ik = arm_obj.pose.bones["hand.L"].constraints.get("CTRL_DEF_IK")
    assert con_ik is not None, "Constraint CTRL_DEF_IK mancante sulla punta hand.L"
    assert con_ik.type == 'IK', f"Constraint CTRL_DEF_IK di tipo {con_ik.type!r} invece di 'IK'"
    assert con_ik.target == arm_obj, "Il constraint IK deve puntare all'armatura stessa"
    assert con_ik.subtarget == "IK_hand.L", \
        f"subtarget del constraint IK: {con_ik.subtarget!r} invece di 'IK_hand.L'"
    assert con_ik.chain_count == 3, \
        f"chain_count del constraint IK: {con_ik.chain_count} invece di 3"
    assert con_ik.use_tail is True, "use_tail del constraint IK non attivo"
    # Nessun controller selezionato: l'operatore rifiuta l'operazione.
    # Il rifiuto arriva con report ERROR, quindi bpy.ops rilancia RuntimeError:
    # va intercettato, altrimenti il verdetto CANCELLED non e' osservabile.
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    _seleziona_posa(arm_obj, None, False)
    assert mod._selected_ctrl_chains(arm_obj) == [], \
        "La catena resta leggibile con tutti i controller deselezionati"
    res_ik_vuoto = None
    try:
        res_ik_vuoto = bpy.ops.ctrl_def.add_ik()
    except RuntimeError as exc:
        assert "No 2-3 controller chain selected" in str(exc), \
            f"Messaggio di rifiuto inatteso da add_ik: {exc}"
        res_ik_vuoto = {'CANCELLED'}
    assert res_ik_vuoto == {'CANCELLED'}, \
        f"add_ik senza controller selezionati: {res_ik_vuoto} invece di {{'CANCELLED'}}"
    # Una catena di 2 anelli (forearm.L -> hand.L) e' supportata
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    _seleziona_posa(arm_obj, ("forearm.L", "hand.L"), True)
    assert mod._selected_ctrl_chains(arm_obj) == [["forearm.L", "hand.L"]], \
        f"Catena di 2 letta da _selected_ctrl_chains: {mod._selected_ctrl_chains(arm_obj)}"
    res_ik_due = bpy.ops.ctrl_def.add_ik()
    assert res_ik_due == {'FINISHED'}, f"add_ik su catena di 2 anelli: {res_ik_due}"
    con_ik_due = arm_obj.pose.bones["hand.L"].constraints.get("CTRL_DEF_IK")
    assert con_ik_due is not None, "Constraint CTRL_DEF_IK mancante su hand.L (catena di 2)"
    assert con_ik_due.chain_count == 2, \
        f"chain_count della catena di 2: {con_ik_due.chain_count} invece di 2"

    # IK01/IK02: remove() deve portare via anche i target IK (compreso _pole)
    # e i constraint rimasti a puntare ai controller rimossi.
    mod._add_ik_target_chain(arm_obj, "IK", ["arm.L", "forearm.L", "hand.L"],
                             pole=True)
    assert arm_data.bones.get("IK_hand.L_pole") is not None, \
        "Target IK_hand.L_pole non creato con pole=True"
    assert arm_obj.pose.bones["hand.L"].constraints["CTRL_DEF_IK"].pole_subtarget \
        == "IK_hand.L_pole", "pole_subtarget del constraint IK non punta al target pole"
    res_remove_ik = bpy.ops.ctrl_def.remove()
    assert res_remove_ik == {'FINISHED'}, \
        f"remove() fallito con target IK presenti: {res_remove_ik}"
    assert arm_data.bones.get("IK_hand.L") is None, \
        "remove() ha lasciato il target IK_hand.L orfano"
    assert arm_data.bones.get("IK_hand.L_pole") is None, \
        "remove() ha lasciato il target IK_hand.L_pole orfano"
    nomi_rimossi = ("arm.L", "forearm.L", "hand.L", "IK_hand.L", "IK_hand.L_pole")
    for pbone in arm_obj.pose.bones:
        for con in pbone.constraints:
            assert con.name not in ("CTRL_DEF_COPY_TRANSFORMS", "CTRL_DEF_IK"), \
                f"Constraint {con.name} sopravvissuto su {pbone.name} dopo remove()"
            assert getattr(con, "subtarget", "") not in nomi_rimossi, \
                f"Constraint {con.name} su {pbone.name} punta ancora a " \
                f"{getattr(con, 'subtarget', '')!r} dopo remove()"
    assert mod._read_registry(arm_obj) == {}, \
        f"Registry non vuoto dopo remove(): {mod._read_registry(arm_obj)}"
    bpy.ops.object.mode_set(mode='OBJECT')

    # Fase I: pipeline multi-layer DEF -> ORG -> MCH -> CTRL end-to-end.
    # Ogni step consuma i bone dello step precedente: i tre layer devono nascere
    # con le rispettive Bone Collection, restare bloccati e trasmettere la
    # rotazione del controller fino al DEF, senza anelli di dipendenza.
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.pipeline_mode = "DEF_ORG_MCH_CTRL"
    arm_obj, arm_data = _new_armature("RigMultiLayer")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res_multi = bpy.ops.ctrl_def.generate()
    assert res_multi == {'FINISHED'}, f"Generazione multi-layer fallita: {res_multi}"
    nomi_multi = ("arm.L", "forearm.L", "hand.L")
    for base in nomi_multi:
        for prefisso in ("ORG_", "MCH_", ""):
            nome_layer = prefisso + base
            assert nome_layer in arm_data.bones, \
                f"Layer {nome_layer!r} non creato dalla pipeline DEF_ORG_MCH_CTRL"
    coll_org = arm_data.collections.get("ORG")
    coll_mch = arm_data.collections.get("MCH")
    coll_ctrl = arm_data.collections.get("CTRLS")
    assert coll_org is not None, "Bone Collection ORG mancante"
    assert coll_mch is not None, "Bone Collection MCH mancante"
    assert coll_ctrl is not None, "Bone Collection CTRLS mancante"
    assert coll_org.is_visible is False, \
        "La collection ORG deve restare nascosta con lock_mch_org attivo"
    assert coll_mch.is_visible is False, \
        "La collection MCH deve restare nascosta con lock_mch_org attivo"
    ossa_org = {b.name for b in coll_org.bones}
    ossa_mch = {b.name for b in coll_mch.bones}
    ossa_ctrl = {b.name for b in coll_ctrl.bones}
    for base in nomi_multi:
        assert "ORG_" + base in ossa_org, \
            f"ORG_{base} non iscritto nella collection ORG: {sorted(ossa_org)}"
        assert "MCH_" + base in ossa_mch, \
            f"MCH_{base} non iscritto nella collection MCH: {sorted(ossa_mch)}"
        assert base in ossa_ctrl, \
            f"{base} non iscritto nella collection CTRLS: {sorted(ossa_ctrl)}"
        for prefisso in ("ORG_", "MCH_"):
            pb_mecc = arm_obj.pose.bones.get(prefisso + base)
            assert pb_mecc is not None, f"Pose bone {prefisso + base} mancante"
            assert all(pb_mecc.lock_location) and all(pb_mecc.lock_rotation) \
                and all(pb_mecc.lock_scale), \
                f"{prefisso + base} non bloccato su location/rotation/scale"
    # Il bind deve coprire ogni hop della catena, non solo l'ultimo
    res_multi_bind = bpy.ops.ctrl_def.bind_actd()
    assert res_multi_bind == {'FINISHED'}, f"bind_actd multi-layer fallito: {res_multi_bind}"
    for sorgente, destinazione in (("MCH_arm.L", "arm.L"),
                                   ("ORG_arm.L", "MCH_arm.L"),
                                   ("DEF_arm.L", "ORG_arm.L")):
        con_multi = arm_obj.pose.bones[sorgente].constraints.get("CTRL_DEF_COPY_TRANSFORMS")
        assert con_multi is not None, f"Constraint COPY_TRANSFORMS mancante su {sorgente}"
        assert con_multi.subtarget == destinazione, \
            f"Constraint di {sorgente} punta a {con_multi.subtarget!r} invece di {destinazione!r}"
    # Rotazione del controller finale: ogni hop deve trasmetterla al DEF
    bpy.ops.object.mode_set(mode='POSE')
    pb_ctrl_multi = arm_obj.pose.bones["arm.L"]
    pb_ctrl_multi.rotation_mode = 'XYZ'
    pb_ctrl_multi.rotation_euler = (0.0, 0.0, math.radians(25.0))
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    arm_eval = arm_obj.evaluated_get(dg)
    for nome_hop in ("MCH_arm.L", "ORG_arm.L", "DEF_arm.L"):
        pb_hop = arm_eval.pose.bones[nome_hop]
        rest_hop = arm_data.bones[nome_hop].matrix_local.to_3x3()
        delta_hop = (pb_hop.matrix.to_3x3() @ rest_hop.inverted()).to_quaternion()
        angolo_hop = math.degrees(delta_hop.angle)
        assert abs(angolo_hop - 25.0) < 0.01, \
            (f"{nome_hop} ruotato di {angolo_hop:.4f} gradi invece di 25 "
             "lungo la catena multi-hop (Dependency Cycle?)")
    diff_multi = arm_eval.pose.bones["DEF_arm.L"].matrix - arm_eval.pose.bones["arm.L"].matrix
    err_multi = max(abs(diff_multi[r][c]) for r in range(4) for c in range(4))
    assert err_multi < 1e-4, \
        f"Catena DEF_ORG_MCH_CTRL non propagata (delta={err_multi}): Dependency Cycle?"
    # remove(): i tre layer devono sparire, i DEF restano intatti
    bpy.ops.object.mode_set(mode='OBJECT')
    res_multi_remove = bpy.ops.ctrl_def.remove()
    assert res_multi_remove == {'FINISHED'}, \
        f"remove() multi-layer fallito: {res_multi_remove}"
    for base in nomi_multi:
        for prefisso in ("ORG_", "MCH_", ""):
            nome_layer = prefisso + base
            assert arm_data.bones.get(nome_layer) is None, \
                f"remove() ha lasciato il layer {nome_layer!r}"
        assert arm_data.bones.get("DEF_" + base) is not None, \
            f"remove() ha rimosso il bone DEF_{base}: i DEF devono restare intatti"
    assert mod._read_registry(arm_obj) == {}, \
        f"Registry non vuoto dopo remove() multi-layer: {mod._read_registry(arm_obj)}"


def test_presets():
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    # PR01/PR02: il preset utente vive nelle impostazioni di scena, quindi si
    # salva e si carica anche senza armatura e senza controller generati.
    cartella_preset = tempfile.mkdtemp(prefix="ctrl_def_preset_vuoto_")
    percorso_vuoto = os.path.join(cartella_preset, "ctrl_def_preset.json")
    stg.widget_name = "Arrow"
    stg.scale = 1.7
    res_save_vuoto = bpy.ops.ctrl_def.save_preset(filepath=percorso_vuoto)
    assert res_save_vuoto == {'FINISHED'}, \
        f"save_preset fallito a registro vuoto: {res_save_vuoto}"
    stg.widget_name = "Circle"
    stg.scale = 1.0
    res_load_vuoto = bpy.ops.ctrl_def.load_preset(filepath=percorso_vuoto)
    assert res_load_vuoto == {'FINISHED'}, \
        f"load_preset fallito a registro vuoto (serve solo la scena): {res_load_vuoto}"
    assert stg.widget_name == "Arrow" and abs(stg.scale - 1.7) < 1e-4, \
        f"Preset non applicato a registro vuoto: {stg.widget_name!r}, {stg.scale}"
    # Un file di mappatura non e' un preset: va rifiutato, non applicato a meta'
    with open(percorso_vuoto, "w", encoding="utf-8") as file_mappa:
        json.dump({"version": "0.2.0", "armature": "Rig",
                   "mapping": {"arm.L": {"def": "DEF_arm.L"}}}, file_mappa)
    stg.widget_name = "Circle"
    res_mappa = None
    try:
        res_mappa = bpy.ops.ctrl_def.load_preset(filepath=percorso_vuoto)
    except RuntimeError:
        # Il report ERROR dell'operatore arriva come RuntimeError via bpy.ops
        res_mappa = {'CANCELLED'}
    assert res_mappa == {'CANCELLED'}, \
        f"load_preset di un file di mappatura: {res_mappa} invece di {{'CANCELLED'}}"
    assert stg.widget_name == "Circle", \
        f"load_preset ha applicato un file di mappatura: widget {stg.widget_name!r}"
    os.remove(percorso_vuoto)
    os.rmdir(cartella_preset)
    # GC EnumProperty + update=: cambiare la tendina Preset applica subito i
    # valori, senza dover premere un secondo bottone
    stg.widget_name = "Circle"
    stg.scale = 1.0
    stg.parent = "CHAIN"
    stg.mirror = False
    stg.preset = "BIPED_LIMB"
    assert stg.widget_name == "Cube", \
        f"preset non applicato dall'update della tendina: {stg.widget_name!r}"
    assert abs(stg.scale - 0.8) < 1e-4, \
        f"scale non applicata dall'update della tendina: {stg.scale}"
    assert stg.parent == "CHAIN", \
        f"parent non applicato dall'update della tendina: {stg.parent!r}"
    assert stg.mirror is True, \
        f"mirror non applicato dall'update della tendina: {stg.mirror}"
    attesi = {
        "DEFAULT": ("Circle", 1.0, "CHAIN", False),
        "BIPED_LIMB": ("Cube", 0.8, "CHAIN", True),
        "ROOT_CTRL": ("Arrow", 2.0, "ROOT", False),
        "FACE": ("Sphere", 0.3, "BONE", True),
    }
    for nome, (widget, scale, parent, mirror) in attesi.items():
        stg.preset = nome
        # Con update= la tendina applica subito i valori
        assert (stg.widget_name, stg.parent, stg.mirror) == (widget, parent, mirror) \
            and abs(stg.scale - scale) < 1e-4, \
            f"Preset {nome} non applicato dall'update della tendina: " \
            f"{stg.widget_name!r}, {stg.scale}, {stg.parent!r}, {stg.mirror}"
        res = bpy.ops.ctrl_def.apply_preset()
        assert res == {'FINISHED'}, f"apply_preset fallito per {nome}: {res}"
        assert stg.widget_name == widget, \
            f"Preset {nome}: widget_name {stg.widget_name!r} invece di {widget!r}"
        assert abs(stg.scale - scale) < 1e-4, f"Preset {nome}: scale {stg.scale} invece di {scale}"
        assert stg.parent == parent, f"Preset {nome}: parent {stg.parent!r} invece di {parent!r}"
        assert stg.mirror is mirror, f"Preset {nome}: mirror {stg.mirror} invece di {mirror}"
        # Il colore non fa piu' parte dei preset (lo gestisce Bone Widget)
        assert not hasattr(stg, "color"), \
            f"Preset {nome}: la proprieta' morta 'color' non deve esistere"
    # Nessun preset deve promettere una rotazione del widget che CTRL_DEF non fa
    mod_preset = _addon_module()
    for nome, valori in mod_preset._PRESETS.items():
        assert "shape_rot" not in valori, \
            f"Preset {nome}: la chiave morta 'shape_rot' non deve esistere: {valori}"
        assert "color" not in valori, \
            f"Preset {nome}: la chiave morta 'color' non deve esistere: {valori}"
    stg_preset = bpy.context.scene.ctrl_def_settings
    assert not hasattr(stg_preset, "shape_rot"), \
        "shape_rot non deve piu' esistere nelle impostazioni dopo apply_preset"

    # Fase B: Diagnostica Pre-Flight (ctrl_def.diagnose + _diagnose_def_selection)
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    mod = _addon_module()
    assert callable(getattr(mod, "_diagnose_def_selection", None)), \
        "Helper _diagnose_def_selection mancante o non chiamabile nel modulo"

    # Caso pulito: coppia DEF_arm.L/.R completa, parent CHAIN, nessuna collisione
    arm_obj, arm_data = _new_armature("RigDiagPulita")
    bpy.ops.object.mode_set(mode='EDIT')
    _add_bone(arm_data, "DEF_arm.L", (0.0, 0.0, 1.0), (0.0, 0.0, 1.5))
    _add_bone(arm_data, "DEF_arm.R", (0.0, 0.0, -1.0), (0.0, 0.0, -1.5))
    bpy.ops.object.mode_set(mode='OBJECT')
    diag = mod._diagnose_def_selection(arm_obj, stg)
    assert diag["zero_length"] == [], f"Bone sani segnalati come lunghezza zero: {diag}"
    assert diag["missing_mirror"] == [], f"Specchiate mancanti in una coppia completa: {diag}"
    assert diag["name_collisions"] == [], f"Collisioni inesistenti segnalate: {diag}"
    assert diag["parent_def_cycle"] is False, f"parent_def_cycle inatteso: {diag}"
    res = bpy.ops.ctrl_def.diagnose()
    assert res == {'FINISHED'}, f"ctrl_def.diagnose fallito: {res}"
    salvata = json.loads(arm_obj["_ctrl_def_last_diagnosis"])
    # La sezione rig_check (V1) e' aggiunta dall'operatore alla diagnosi pura
    # DEF: il confronto con _diagnose_def_selection riguarda le sue sole
    # chiavi, quella in piu' deve essere la sezione rig_check a righe vuote.
    sezione = salvata.pop("rig_check", None)
    assert sezione == {"constraint_on_root": [], "missing_driver": [],
                       "missing_switch": [], "orphan_poles": []}, \
        f"Sezione rig_check inattesa nella diagnostica: {sezione}"
    assert salvata == diag, f"Riepilogo JSON diverso dalla diagnosi: {salvata} != {diag}"

    # Mirror=True con .R mancante: va segnalata solo la controparte assente
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.mirror = True
    arm_obj, arm_data = _new_armature("RigDiagMirror")
    bpy.ops.object.mode_set(mode='EDIT')
    _add_bone(arm_data, "DEF_arm.L", (0.0, 0.0, 1.0), (0.0, 0.0, 1.5))
    bpy.ops.object.mode_set(mode='OBJECT')
    diag = mod._diagnose_def_selection(arm_obj, stg)
    assert diag["missing_mirror"] == ["DEF_arm.R"], \
        f"Controparte mancante attesa ['DEF_arm.R'], trovata {diag['missing_mirror']}"
    # In Edit Mode la diagnosi legge edit_bones e deve dare lo stesso esito
    bpy.ops.object.mode_set(mode='EDIT')
    diag_edit = mod._diagnose_def_selection(arm_obj, stg)
    bpy.ops.object.mode_set(mode='OBJECT')
    assert diag_edit == diag, f"Diagnosi diversa in Edit Mode: {diag_edit} != {diag}"

    # Collisione: esiste gia' un bone "arm.L" non-DEF e non registrato
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    arm_obj, arm_data = _new_armature("RigDiagCollisione")
    bpy.ops.object.mode_set(mode='EDIT')
    _add_bone(arm_data, "DEF_arm.L", (0.0, 0.0, 1.0), (0.0, 0.0, 1.5))
    _add_bone(arm_data, "arm.L", (0.0, 0.0, 2.0), (0.0, 0.0, 2.5))
    bpy.ops.object.mode_set(mode='OBJECT')
    diag = mod._diagnose_def_selection(arm_obj, stg)
    assert diag["name_collisions"] == ["arm.L"], \
        f"Collisione attesa ['arm.L'], trovata {diag['name_collisions']}"
    # Un controller gia' registrato non e' una collisione
    mod._mark_generated(arm_obj, "arm.L", "DEF_arm.L")
    diag = mod._diagnose_def_selection(arm_obj, stg)
    assert diag["name_collisions"] == [], \
        f"Un controller registrato non deve risultare in collisione: {diag['name_collisions']}"
    mod._forget_generated(arm_obj, "arm.L")

    # Parent "DEF": rischio Dependency Cycle segnalato anche nel riepilogo JSON
    stg.parent = "DEF"
    diag = mod._diagnose_def_selection(arm_obj, stg)
    assert diag["parent_def_cycle"] is True, f"parent='DEF' non segnalato: {diag}"
    res = bpy.ops.ctrl_def.diagnose()
    assert res == {'FINISHED'}, f"ctrl_def.diagnose fallito con parent DEF: {res}"
    salvata = json.loads(arm_obj["_ctrl_def_last_diagnosis"])
    assert salvata["parent_def_cycle"] is True, f"Riepilogo JSON senza parent_def_cycle: {salvata}"
    assert salvata["name_collisions"] == ["arm.L"], \
        f"Riepilogo JSON senza la collisione attesa: {salvata}"


def test_rinomina_bone_mantiene_shape_e_constraint():
    # Rinominare un bone via bone.name: il custom_shape resta sullo stesso
    # oggetto, il subtarget del constraint segue il nuovo nome, i conteggi
    # non cambiano e il vecchio nome non risolve piu' nessun bone.
    _reset()
    arm_obj, arm_data = _new_armature("RigRinomina")
    bpy.ops.object.mode_set(mode='EDIT')
    _add_bone(arm_data, "A", (0.0, 0.0, 1.0), (0.0, 0.0, 1.5))
    _add_bone(arm_data, "B", (0.0, 0.0, 1.5), (0.0, 0.0, 2.0), "A")
    bpy.ops.object.mode_set(mode='OBJECT')
    forma = bpy.data.objects.new("WidgetRinomina", bpy.data.meshes.new("WidgetRinomina"))
    bpy.context.scene.collection.objects.link(forma)
    pb_b = arm_obj.pose.bones["B"]
    pb_b.custom_shape = forma
    con = pb_b.constraints.new('COPY_LOCATION')
    con.target = arm_obj
    con.subtarget = "A"
    ossa_prima = len(arm_data.bones)
    vincoli_prima = sum(len(pb.constraints) for pb in arm_obj.pose.bones)
    assert ossa_prima == 2, f"Ossa attese prima della rinomina: 2, trovate {ossa_prima}"
    assert vincoli_prima == 1, f"Vincoli attesi prima della rinomina: 1, trovati {vincoli_prima}"

    arm_data.bones["A"].name = "A_renamed"

    pb_b = arm_obj.pose.bones["B"]
    assert pb_b.custom_shape is not None, "custom_shape di B perso dopo la rinomina di A"
    assert pb_b.custom_shape.name == "WidgetRinomina", \
        f"custom_shape di B cambiato dopo la rinomina: {pb_b.custom_shape.name!r}"
    assert pb_b.custom_shape == forma, "custom_shape di B non punta piu' allo stesso oggetto"
    assert len(pb_b.constraints) == 1, \
        f"Constraint di B cambiati dopo la rinomina: {len(pb_b.constraints)}"
    assert pb_b.constraints[0].subtarget == "A_renamed", \
        f"Subtarget del constraint di B non seguito la rinomina: {pb_b.constraints[0].subtarget!r}"
    assert len(arm_data.bones) == ossa_prima, \
        f"Conteggio ossa cambiato dopo la rinomina: {ossa_prima} -> {len(arm_data.bones)}"
    vincoli_dopo = sum(len(pb.constraints) for pb in arm_obj.pose.bones)
    assert vincoli_dopo == vincoli_prima, \
        f"Conteggio vincoli cambiato dopo la rinomina: {vincoli_prima} -> {vincoli_dopo}"
    accesso_vecchio_nome_fallito = False
    try:
        arm_data.bones["A"]
    except KeyError:
        accesso_vecchio_nome_fallito = True
    assert accesso_vecchio_nome_fallito, \
        "L'accesso alle ossa per il vecchio nome 'A' non ha sollevato KeyError"


def test_snap_ik_to_fk():
    # Fase F (v0.4.0): snap IK->FK. L'operatore ctrl_def.snap_ik_to_fk non
    # esiste ancora: il test e' Red finche' non viene implementato.
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    arm_obj, arm_data = _new_armature("RigSnapIK")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Generazione catena fallita: {res}"

    mod = _addon_module()
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    for nm in ("arm.L", "forearm.L", "hand.L"):
        pbone = arm_obj.pose.bones.get(nm)
        assert pbone is not None, f"Controller {nm} assente prima di add_ik"
    registro_ik = mod._read_registry(arm_obj)
    for nm in ("arm.L", "forearm.L", "hand.L"):
        assert nm in registro_ik, \
            f"Controller {nm} non registrato prima di add_ik: {sorted(registro_ik)}"
    _seleziona_posa(arm_obj, ("arm.L", "forearm.L", "hand.L"), True)
    stg.ik_chain_length = 3
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    _seleziona_posa(arm_obj, ("arm.L", "forearm.L", "hand.L"), True)
    catene_lette = mod._selected_ctrl_chains(arm_obj)
    assert catene_lette == [["arm.L", "forearm.L", "hand.L"]], \
        f"_selected_ctrl_chains ha letto {catene_lette} invece della catena di 3"
    res_ik = bpy.ops.ctrl_def.add_ik()
    assert res_ik == {'FINISHED'}, f"add_ik fallito con status: {res_ik}"
    bone_ik = arm_data.bones.get("IK_hand.L")
    assert bone_ik is not None, "Target IK_hand.L non creato da add_ik"

    # Posizione arbitraria del target IK per piegare la catena.
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    pb_ik = arm_obj.pose.bones["IK_hand.L"]
    pb_ik.location = (0.4, 0.1, -0.2)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    arm_eval = arm_obj.evaluated_get(dg)
    pos_ik = arm_eval.pose.bones["hand.L"].matrix.translation.copy()

    # Snap IK -> FK: i controller FK devono assumere la posa della catena IK.
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    _seleziona_posa(arm_obj, ("arm.L", "forearm.L", "hand.L"), True)
    res_snap = bpy.ops.ctrl_def.snap_ik_to_fk()
    assert res_snap == {'FINISHED'}, f"snap_ik_to_fk fallito con status: {res_snap}"

    # I valori FK sono stati scritti: con il constraint IK mutato la posa
    # della catena deve restare identica a quella IK.
    con_ik = arm_obj.pose.bones["hand.L"].constraints.get("CTRL_DEF_IK")
    assert con_ik is not None, \
        "Il constraint IK CTRL_DEF_IK e' stato rimosso da snap_ik_to_fk"
    con_ik.mute = True
    bpy.context.view_layer.update()
    dg2 = bpy.context.evaluated_depsgraph_get()
    dg2.update()
    arm_eval2 = arm_obj.evaluated_get(dg2)
    pos_fk = arm_eval2.pose.bones["hand.L"].matrix.translation.copy()
    con_ik.mute = False
    err_pos = (pos_fk - pos_ik).length
    assert err_pos < 1e-3, \
        f"Snap non ha scritto i valori FK: errore posizione {err_pos:.6f}"

    bpy.ops.object.mode_set(mode='OBJECT')


def test_auto_collection():
    # M4 (v0.5.0): Auto-Organizzazione Collection. L'operatore
    # ctrl_def.auto_collection non esiste ancora: il test e' Red finche'
    # non viene implementato.
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    stg.ik_create_pole = True
    arm_obj, arm_data = _new_armature("RigAutoColl")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Generazione catena fallita: {res}"

    mod = _addon_module()
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    for nm in ("arm.L", "forearm.L", "hand.L"):
        assert arm_obj.pose.bones.get(nm) is not None, \
            f"Controller {nm} assente prima di add_ik"
    _seleziona_posa(arm_obj, ("arm.L", "forearm.L", "hand.L"), True)
    stg.ik_chain_length = 3
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    _seleziona_posa(arm_obj, ("arm.L", "forearm.L", "hand.L"), True)
    res_ik = bpy.ops.ctrl_def.add_ik()
    assert res_ik == {'FINISHED'}, f"add_ik fallito con status: {res_ik}"
    assert arm_data.bones.get("IK_hand.L") is not None, \
        "Target IK_hand.L non creato da add_ik"
    assert arm_data.bones.get("IK_hand.L_pole") is not None, \
        "Pole IK_hand.L_pole non creato da add_ik"

    bpy.ops.object.mode_set(mode='OBJECT')
    bpy.context.view_layer.update()

    # Snapshot prima della chiamata: nessuna delle collection IK/DEF esiste.
    assert arm_data.collections.get("CTRLS") is not None, "CTRLS mancante prima di auto_collection"
    res_ac = bpy.ops.ctrl_def.auto_collection()
    assert res_ac == {'FINISHED'}, f"auto_collection fallito con status: {res_ac}"

    # 1) Esistenza delle collection CTRLS/IK/DEF.
    for cname in ("CTRLS", "IK", "DEF"):
        assert arm_data.collections.get(cname) is not None, \
            f"Bone collection {cname} mancante dopo auto_collection"

    # 2) Appartenenza dei bone alle collection giuste.
    coll_ctrls = arm_data.collections.get("CTRLS")
    ossa_ctrls = {b.name for b in coll_ctrls.bones}
    for nm in ("arm.L", "forearm.L", "hand.L"):
        assert nm in ossa_ctrls, \
            f"{nm} non e' in CTRLS dopo auto_collection: {sorted(ossa_ctrls)}"

    coll_ik = arm_data.collections.get("IK")
    ossa_ik = {b.name for b in coll_ik.bones}
    assert "IK_hand.L" in ossa_ik, \
        f"IK_hand.L non e' in IK dopo auto_collection: {sorted(ossa_ik)}"
    assert "IK_hand.L_pole" in ossa_ik, \
        f"IK_hand.L_pole non e' in IK dopo auto_collection: {sorted(ossa_ik)}"

    coll_def = arm_data.collections.get("DEF")
    ossa_def = {b.name for b in coll_def.bones}
    for nm in ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"):
        assert nm in ossa_def, \
            f"{nm} non e' in DEF dopo auto_collection: {sorted(ossa_def)}"

    # 3) Idempotenza: secondo richiamo non duplica collection ne' membership.
    snap_ctrls = frozenset(ossa_ctrls)
    snap_ik = frozenset(ossa_ik)
    snap_def = frozenset(ossa_def)
    n_coll = len(arm_data.collections)
    res_ac2 = bpy.ops.ctrl_def.auto_collection()
    assert res_ac2 == {'FINISHED'}, f"Secondo auto_collection fallito: {res_ac2}"
    assert len(arm_data.collections) == n_coll, \
        f"auto_collection ha duplicato collection: {n_coll} -> {len(arm_data.collections)}"
    assert frozenset(b.name for b in arm_data.collections.get("CTRLS").bones) == snap_ctrls, \
        "Membership CTRLS cambiata al secondo richiamo"
    assert frozenset(b.name for b in arm_data.collections.get("IK").bones) == snap_ik, \
        "Membership IK cambiata al secondo richiamo"
    assert frozenset(b.name for b in arm_data.collections.get("DEF").bones) == snap_def, \
        "Membership DEF cambiata al secondo richiamo"

    bpy.ops.object.mode_set(mode='OBJECT')


def test_auto_collection_mch_org_unassign():
    # Difetto 3: auto_collection organizza solo CTRLS/IK/DEF. Mancano le
    # collection MCH e ORG (ossa MCH_/ORG_ restano fuori) e un controller
    # finito per errore in DEF non viene spostato in CTRLS: resta nella
    # collection sbagliata. Il test e' Red sul comportamento attuale.
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    stg.pipeline_mode = "DEF_ORG_MCH_CTRL"
    arm_obj, arm_data = _new_armature("RigAutoCollMchOrg")
    bpy.ops.object.mode_set(mode='EDIT')
    _add_bone(arm_data, "ORG_spine", (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
    _add_bone(arm_data, "MCH_arm.L", (0.0, 0.0, 1.0), (0.0, 0.0, 1.5))
    _add_bone(arm_data, "hand.L", (0.0, 0.0, 1.5), (0.0, 0.0, 1.7))
    bpy.ops.object.mode_set(mode='OBJECT')
    bpy.context.view_layer.update()

    mod = _addon_module()
    # hand.L e' un controller registrato: deve finire in CTRLS.
    mod._write_registry(arm_obj, {"hand.L": {"def": "DEF_hand.L"}})

    # Errore di partenza: il controller e' nella collection sbagliata (DEF).
    coll_def_iniziale = arm_data.collections.new("DEF")
    coll_def_iniziale.assign(arm_data.bones["hand.L"])
    nomi_coll_hand = {c.name for c in arm_data.bones["hand.L"].collections}
    assert "DEF" in nomi_coll_hand, \
        f"Setup errato: hand.L non e' in DEF prima del test: {sorted(nomi_coll_hand)}"

    res_ac = bpy.ops.ctrl_def.auto_collection()
    assert res_ac == {'FINISHED'}, f"auto_collection fallito con status: {res_ac}"
    bpy.context.view_layer.update()

    def _ossa(cname):
        coll = arm_data.collections.get(cname)
        assert coll is not None, f"Bone collection {cname} mancante dopo auto_collection"
        return {b.name for b in coll.bones}

    # 1) Esistenza delle collection, comprese MCH e ORG. IK e' assente perche'
    #    vuota: auto_collection elimina le collection gestite senza bone.
    for cname in ("CTRLS", "DEF", "MCH", "ORG"):
        _ossa(cname)
    coll_ik = arm_data.collections.get("IK")
    assert coll_ik is None or len(list(coll_ik.bones)) > 0, \
        "IK e' rimasta vuota dopo auto_collection"

    # 2) Le ossa MCH_/ORG_ finiscono nelle rispettive collection.
    ossa_org = _ossa("ORG")
    assert "ORG_spine" in ossa_org, \
        f"ORG_spine non e' in ORG dopo auto_collection: {sorted(ossa_org)}"
    ossa_mch = _ossa("MCH")
    assert "MCH_arm.L" in ossa_mch, \
        f"MCH_arm.L non e' in MCH dopo auto_collection: {sorted(ossa_mch)}"

    # 3) hand.L e' in CTRLS e non resta nella collection sbagliata DEF.
    ossa_ctrls = _ossa("CTRLS")
    assert "hand.L" in ossa_ctrls, \
        f"hand.L non e' in CTRLS dopo auto_collection: {sorted(ossa_ctrls)}"
    ossa_def = _ossa("DEF")
    assert "hand.L" not in ossa_def, \
        f"hand.L e' rimasto in DEF dopo auto_collection: {sorted(ossa_def)}"
    nomi_coll_hand = {c.name for c in arm_data.bones["hand.L"].collections}
    assert "DEF" not in nomi_coll_hand, \
        f"hand.L ha ancora la collection sbagliata DEF: {sorted(nomi_coll_hand)}"

    # 4) Idempotenza: il secondo richiamo non duplica collezioni ne' membership.
    snap_org = frozenset(ossa_org)
    snap_mch = frozenset(ossa_mch)
    snap_ctrls = frozenset(ossa_ctrls)
    snap_def = frozenset(ossa_def)
    n_coll = len(arm_data.collections)
    res_ac2 = bpy.ops.ctrl_def.auto_collection()
    assert res_ac2 == {'FINISHED'}, f"Secondo auto_collection fallito: {res_ac2}"
    assert len(arm_data.collections) == n_coll, \
        f"auto_collection ha duplicato collection: {n_coll} -> {len(arm_data.collections)}"
    assert frozenset(_ossa("ORG")) == snap_org, \
        "Membership ORG cambiata al secondo richiamo"
    assert frozenset(_ossa("MCH")) == snap_mch, \
        "Membership MCH cambiata al secondo richiamo"
    assert frozenset(_ossa("CTRLS")) == snap_ctrls, \
        "Membership CTRLS cambiata al secondo richiamo"
    assert frozenset(_ossa("DEF")) == snap_def, \
        "Membership DEF cambiata al secondo richiamo"

    bpy.ops.object.mode_set(mode='OBJECT')


def test_handoff_animatore():
    # M5 (v0.5.0): Handoff Animatore One-Click. L'operatore
    # ctrl_def.handoff_animator (e il suo inverso ctrl_def.restore_rigger)
    # non esiste ancora: il test e' Red finche' non viene implementato.
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    stg.pipeline_mode = "DEF_ORG_MCH_CTRL"
    arm_obj, arm_data = _new_armature("RigHandoff")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Generazione fallita: {res}"
    res_ac = bpy.ops.ctrl_def.auto_collection()
    assert res_ac == {'FINISHED'}, f"auto_collection fallito: {res_ac}"

    mod = _addon_module()
    mod._ensure_armature_mode(bpy.context, arm_obj, 'OBJECT')
    bpy.context.view_layer.update()

    coll_nomi = ("CTRLS", "DEF", "MCH", "ORG")
    vis_originale = {}
    for cn in coll_nomi:
        coll = arm_data.collections.get(cn)
        if coll is not None:
            vis_originale[cn] = bool(getattr(coll, "is_visible", True))
    lock_originale = {}
    for cn in ("MCH", "ORG"):
        coll = arm_data.collections.get(cn)
        if coll is None:
            continue
        for b in coll.bones:
            pb = arm_obj.pose.bones.get(b.name)
            if pb is None:
                continue
            lock_originale[b.name] = (
                tuple(getattr(pb, "lock_location", (False, False, False))),
                tuple(getattr(pb, "lock_rotation", (False, False, False))),
                bool(getattr(pb, "lock_rotation_w", False)),
                tuple(getattr(pb, "lock_scale", (False, False, False))),
            )

    res_h = bpy.ops.ctrl_def.handoff_animator()
    assert res_h == {'FINISHED'}, f"handoff_animator fallito: {res_h}"

    coll_ctrls = arm_data.collections.get("CTRLS")
    assert coll_ctrls is not None, "Collection CTRLS assente dopo handoff"
    assert bool(getattr(coll_ctrls, "is_visible", False)) is True, "CTRLS non visibile dopo handoff_animator"
    for b in coll_ctrls.bones:
        pb = arm_obj.pose.bones.get(b.name)
        assert pb is not None, f"Pose bone {b.name} assente"
        try:
            _posa_bone_select(pb, True)
        except Exception as exc:
            raise AssertionError(f"{b.name} non selezionabile: {exc}")

    coll_def = arm_data.collections.get("DEF")
    assert coll_def is not None, "Collection DEF assente dopo handoff"
    assert bool(getattr(coll_def, "is_visible", True)) is False, "DEF non nascosta dopo handoff_animator"

    for cn in ("MCH", "ORG"):
        coll = arm_data.collections.get(cn)
        if coll is None:
            continue
        for b in coll.bones:
            pb = arm_obj.pose.bones.get(b.name)
            assert pb is not None, f"Pose bone {b.name} assente"
            assert tuple(getattr(pb, "lock_location", ())) == (True, True, True), f"{b.name} lock_location non bloccato"
            assert tuple(getattr(pb, "lock_rotation", ())) == (True, True, True), f"{b.name} lock_rotation non bloccato"
            assert bool(getattr(pb, "lock_rotation_w", False)) is True, f"{b.name} lock_rotation_w non bloccato"
            assert tuple(getattr(pb, "lock_scale", ())) == (True, True, True), f"{b.name} lock_scale non bloccato"

    res_r = bpy.ops.ctrl_def.restore_rigger()
    assert res_r == {'FINISHED'}, f"restore_rigger fallito: {res_r}"

    mod._ensure_armature_mode(bpy.context, arm_obj, 'OBJECT')
    bpy.context.view_layer.update()

    for cn in coll_nomi:
        coll = arm_data.collections.get(cn)
        if coll is None or cn not in vis_originale:
            continue
        assert bool(getattr(coll, "is_visible", None)) == vis_originale[cn], "Visibilita di " + cn + " non ripristinata"
    for nome, stato in lock_originale.items():
        pb = arm_obj.pose.bones.get(nome)
        if pb is None:
            continue
        attuale = (
            tuple(getattr(pb, "lock_location", ())),
            tuple(getattr(pb, "lock_rotation", ())),
            bool(getattr(pb, "lock_rotation_w", False)),
            tuple(getattr(pb, "lock_scale", ())),
        )
        assert attuale == stato, "Lock di " + nome + " non ripristinato"

    bpy.ops.object.mode_set(mode='OBJECT')

def _registra_addon_se_mancante():
    """Carica e registra ../__init__.py se l'addon non e' ancora caricato.

    Serve per l'esecuzione diretta:
    blender --background --factory-startup --python tests/test_ctrl_def.py
    """
    if hasattr(bpy.ops.ctrl_def, "generate"):
        return None
    mod = _addon_module()
    mod.register()
    return mod


def test_bake_ik_to_fk():
    # Fase G (v0.4.0): bake IK->FK. L'operatore ctrl_def.bake_ik_to_fk non
    # esiste ancora: il test e' Red finche' non viene implementato.
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    arm_obj, arm_data = _new_armature("RigBakeIK")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Generazione catena fallita: {res}"

    mod = _addon_module()
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    for nm in ("arm.L", "forearm.L", "hand.L"):
        pbone = arm_obj.pose.bones.get(nm)
        assert pbone is not None, f"Controller {nm} assente prima di add_ik"
    registro_ik = mod._read_registry(arm_obj)
    for nm in ("arm.L", "forearm.L", "hand.L"):
        assert nm in registro_ik, \
            f"Controller {nm} non registrato prima di add_ik: {sorted(registro_ik)}"
    _seleziona_posa(arm_obj, ("arm.L", "forearm.L", "hand.L"), True)
    stg.ik_chain_length = 3
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    _seleziona_posa(arm_obj, ("arm.L", "forearm.L", "hand.L"), True)
    catene_lette = mod._selected_ctrl_chains(arm_obj)
    assert catene_lette == [["arm.L", "forearm.L", "hand.L"]], \
        f"_selected_ctrl_chains ha letto {catene_lette} invece della catena di 3"
    res_ik = bpy.ops.ctrl_def.add_ik()
    assert res_ik == {'FINISHED'}, f"add_ik fallito con status: {res_ik}"
    bone_ik = arm_data.bones.get("IK_hand.L")
    assert bone_ik is not None, "Target IK_hand.L non creato da add_ik"

    # Posizione arbitraria del target IK per piegare la catena.
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    pb_ik = arm_obj.pose.bones["IK_hand.L"]
    pb_ik.location = (0.4, 0.1, -0.2)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    arm_eval = arm_obj.evaluated_get(dg)
    pos_ik = arm_eval.pose.bones["hand.L"].matrix.translation.copy()
    rot_ik = arm_eval.pose.bones["hand.L"].matrix.to_quaternion().copy()

    # Bake IK -> FK: il constraint IK viene rimosso e i controller FK
    # conservano la posa/rotazione baked.
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    res_bake = bpy.ops.ctrl_def.bake_ik_to_fk()
    assert res_bake == {'FINISHED'}, f"bake_ik_to_fk fallito con status: {res_bake}"

    con_ik = arm_obj.pose.bones["hand.L"].constraints.get("CTRL_DEF_IK")
    assert con_ik is None, \
        "Il constraint IK CTRL_DEF_IK non e' stato rimosso da bake_ik_to_fk"

    bpy.context.view_layer.update()
    dg2 = bpy.context.evaluated_depsgraph_get()
    dg2.update()
    arm_eval2 = arm_obj.evaluated_get(dg2)
    pos_baked = arm_eval2.pose.bones["hand.L"].matrix.translation.copy()
    rot_baked = arm_eval2.pose.bones["hand.L"].matrix.to_quaternion().copy()
    err_pos = (pos_baked - pos_ik).length
    assert err_pos < 1e-3, \
        f"Bake non ha conservato la posizione: errore {err_pos:.6f}"
    err_rot = (rot_baked.rotation_difference(rot_ik)).angle
    assert err_rot < 1e-3, \
        f"Bake non ha conservato la rotazione: errore {err_rot:.6f} rad"

    bpy.ops.object.mode_set(mode='OBJECT')


def _matrici_vicine(m1, m2, tolleranza=1e-6):
    for riga in range(4):
        for colonna in range(4):
            if abs(m1[riga][colonna] - m2[riga][colonna]) > tolleranza:
                return False
    return True


def _frames_animazione(dati_animazione):
    fotogrammi = set()
    if dati_animazione is None or getattr(dati_animazione, "action", None) is None:
        return fotogrammi
    azione = dati_animazione.action
    # Blender 4.2 - 4.x: azione legacy, le curve stanno direttamente su
    # action.fcurves (le azioni layered arrivano con le Blender 5.x).
    for fcurve in getattr(azione, "fcurves", []):
        for punto in getattr(fcurve, "keyframe_points", []):
            fotogrammi.add(int(round(punto.co[0])))
    for layer in getattr(azione, "layers", []):
        for strip in getattr(layer, "strips", []):
            for channelbag in getattr(strip, "channelbags", []):
                for fcurve in getattr(channelbag, "fcurves", []):
                    for punto in getattr(fcurve, "keyframe_points", []):
                        fotogrammi.add(int(round(punto.co[0])))
    return fotogrammi


def test_snap_selezione_vuota():
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    arm_obj, arm_data = _new_armature("RigSnapSelVuota")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Generazione catena fallita: {res}"

    mod = _addon_module()
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    basis_prima = {}
    for nm in ("arm.L", "forearm.L", "hand.L"):
        pbone = arm_obj.pose.bones.get(nm)
        if pbone is not None:
            basis_prima[nm] = pbone.matrix_basis.copy()

    _seleziona_posa(arm_obj, None, False)
    bpy.context.view_layer.update()

    res_snap = None
    try:
        res_snap = bpy.ops.ctrl_def.snap_ik_to_fk()
    except RuntimeError as exc:
        assert "No 2-3 controller chain selected" in str(exc), \
            f"Messaggio di rifiuto inatteso da snap_ik_to_fk: {exc}"
        res_snap = {'CANCELLED'}
    assert res_snap == {'CANCELLED'}, \
        f"snap_ik_to_fk con selezione vuota: atteso CANCELLED, ottenuto {res_snap}"

    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    for nm in ("arm.L", "forearm.L", "hand.L"):
        pbone = arm_obj.pose.bones.get(nm)
        if pbone is None or nm not in basis_prima:
            continue
        assert _matrici_vicine(basis_prima[nm], pbone.matrix_basis), \
            f"matrix_basis di {nm} mutata dopo snap CANCELLED"

    bpy.ops.object.mode_set(mode='OBJECT')


def test_snap_catena_non_registrata():
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    arm_obj, arm_data = _new_armature("RigSnapRegVuoto")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Generazione catena fallita: {res}"

    mod = _addon_module()
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    basis_prima = {}
    for nm in ("arm.L", "forearm.L", "hand.L"):
        pbone = arm_obj.pose.bones.get(nm)
        if pbone is not None:
            basis_prima[nm] = pbone.matrix_basis.copy()

    mod._write_registry(arm_obj, {})
    _seleziona_posa(arm_obj, None, False)
    bpy.context.view_layer.update()

    res_snap = None
    try:
        res_snap = bpy.ops.ctrl_def.snap_ik_to_fk()
    except RuntimeError as exc:
        assert "No registered controllers" in str(exc), \
            f"Messaggio di rifiuto inatteso da snap_ik_to_fk: {exc}"
        res_snap = {'CANCELLED'}
    assert res_snap == {'CANCELLED'}, \
        f"snap_ik_to_fk con registro vuoto: atteso CANCELLED, ottenuto {res_snap}"

    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    for nm in ("arm.L", "forearm.L", "hand.L"):
        pbone = arm_obj.pose.bones.get(nm)
        if pbone is None or nm not in basis_prima:
            continue
        assert _matrici_vicine(basis_prima[nm], pbone.matrix_basis), \
            f"matrix_basis di {nm} mutata dopo snap CANCELLED"

    bpy.ops.object.mode_set(mode='OBJECT')


def test_snap_armatura_senza_ik():
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    arm_obj, arm_data = _new_armature("RigSnapSenzaIK")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Generazione catena fallita: {res}"

    mod = _addon_module()
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    basis_prima = {}
    for nm in ("arm.L", "forearm.L", "hand.L"):
        pbone = arm_obj.pose.bones.get(nm)
        if pbone is not None:
            basis_prima[nm] = pbone.matrix_basis.copy()

    _seleziona_posa(arm_obj, None, False)
    bpy.context.view_layer.update()

    res_snap = None
    try:
        res_snap = bpy.ops.ctrl_def.snap_ik_to_fk()
    except RuntimeError as exc:
        assert "No 2-3 controller chain selected" in str(exc), \
            f"Messaggio di rifiuto inatteso da snap_ik_to_fk: {exc}"
        res_snap = {'CANCELLED'}
    assert res_snap == {'CANCELLED'}, \
        f"snap_ik_to_fk senza IK: atteso CANCELLED, ottenuto {res_snap}"

    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    for nm in ("arm.L", "forearm.L", "hand.L"):
        pbone = arm_obj.pose.bones.get(nm)
        if pbone is None or nm not in basis_prima:
            continue
        assert _matrici_vicine(basis_prima[nm], pbone.matrix_basis), \
            f"matrix_basis di {nm} mutata dopo snap CANCELLED"

    bpy.ops.object.mode_set(mode='OBJECT')


def test_snap_preserva_constraint_roll_ordine():
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    arm_obj, arm_data = _new_armature("RigSnapRoll")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    arm_data.edit_bones["DEF_forearm.L"].roll = 0.6
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Generazione catena fallita: {res}"

    mod = _addon_module()
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    for nm in ("arm.L", "forearm.L", "hand.L"):
        _posa_bone_select(arm_obj.pose.bones.get(nm), True)
    stg.ik_chain_length = 3
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    for nm in ("arm.L", "forearm.L", "hand.L"):
        _posa_bone_select(arm_obj.pose.bones.get(nm), True)
    catene_lette = mod._selected_ctrl_chains(arm_obj)
    assert catene_lette == [["arm.L", "forearm.L", "hand.L"]], \
        f"_selected_ctrl_chains ha letto {catene_lette} invece della catena di 3"
    res_ik = bpy.ops.ctrl_def.add_ik()
    assert res_ik == {'FINISHED'}, f"add_ik fallito con status: {res_ik}"

    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    arm_eval = arm_obj.evaluated_get(dg)
    rot_prima = arm_eval.pose.bones["hand.L"].matrix.to_quaternion().copy()

    pb0 = arm_obj.pose.bones["hand.L"]
    con_prima = pb0.constraints.get("CTRL_DEF_IK")
    assert con_prima is not None, "Constraint IK assente prima dello snap"
    stato_constraint = (con_prima.name, con_prima.chain_count,
                        con_prima.subtarget, con_prima.use_tail,
                        con_prima.target, con_prima.pole_subtarget)

    _seleziona_posa(arm_obj, ("arm.L", "forearm.L", "hand.L"), True)
    res_snap = bpy.ops.ctrl_def.snap_ik_to_fk()
    assert res_snap == {'FINISHED'}, f"snap_ik_to_fk fallito con status: {res_snap}"

    con_dopo = arm_obj.pose.bones["hand.L"].constraints.get("CTRL_DEF_IK")
    assert con_dopo is not None, "Constraint IK rimosso da snap_ik_to_fk"
    # Il constraint deve restare lo stesso oggetto logico (stessi parametri)
    stato_dopo = (con_dopo.name, con_dopo.chain_count,
                  con_dopo.subtarget, con_dopo.use_tail,
                  con_dopo.target, con_dopo.pole_subtarget)
    assert stato_dopo == stato_constraint, \
        f"Constraint IK mutato da snap: {stato_constraint} -> {stato_dopo}"

    bpy.context.view_layer.update()
    dg2 = bpy.context.evaluated_depsgraph_get()
    dg2.update()
    arm_eval2 = arm_obj.evaluated_get(dg2)
    rot_dopo = arm_eval2.pose.bones["hand.L"].matrix.to_quaternion().copy()
    err_rot = rot_prima.rotation_difference(rot_dopo).angle
    assert err_rot < 1e-3, \
        f"Snap non ha preservato la rotazione: errore {err_rot:.6f} rad"

    bpy.ops.object.mode_set(mode='OBJECT')


def test_bake_frame_range():
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    arm_obj, arm_data = _new_armature("RigBakeRange")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Generazione catena fallita: {res}"

    mod = _addon_module()
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    for nm in ("arm.L", "forearm.L", "hand.L"):
        _posa_bone_select(arm_obj.pose.bones.get(nm), True)
    stg.ik_chain_length = 3
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    for nm in ("arm.L", "forearm.L", "hand.L"):
        _posa_bone_select(arm_obj.pose.bones.get(nm), True)
    catene_lette = mod._selected_ctrl_chains(arm_obj)
    assert catene_lette == [["arm.L", "forearm.L", "hand.L"]], \
        f"_selected_ctrl_chains ha letto {catene_lette} invece della catena di 3"
    res_ik = bpy.ops.ctrl_def.add_ik()
    assert res_ik == {'FINISHED'}, f"add_ik fallito con status: {res_ik}"

    scn = bpy.context.scene
    scn.frame_start = 10
    scn.frame_end = 20
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    scn.frame_set(10)
    pb_ik = arm_obj.pose.bones["IK_hand.L"]
    pb_ik.location = (0.2, 0.1, -0.1)
    pb_ik.keyframe_insert(data_path="location", frame=10)
    scn.frame_set(20)
    pb_ik.location = (0.5, 0.2, -0.3)
    pb_ik.keyframe_insert(data_path="location", frame=20)
    scn.frame_set(10)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    arm_eval = arm_obj.evaluated_get(dg)
    pos_ik_iniziale = arm_eval.pose.bones["hand.L"].matrix.translation.copy()

    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    _seleziona_posa(arm_obj, ("arm.L", "forearm.L", "hand.L"), True)
    res_bake = bpy.ops.ctrl_def.bake_ik_to_fk()
    assert res_bake == {'FINISHED'}, f"bake_ik_to_fk fallito con status: {res_bake}"

    fotogrammi = _frames_animazione(arm_obj.animation_data)
    assert fotogrammi, "Nessun keyframe prodotto dal bake nel range"
    assert min(fotogrammi) >= 10, \
        f"Keyframe fuori range (min={min(fotogrammi)})"
    assert max(fotogrammi) <= 20, \
        f"Keyframe fuori range (max={max(fotogrammi)})"
    assert 10 in fotogrammi and 20 in fotogrammi, \
        f"Keyframe mancanti agli estremi del range: {sorted(fotogrammi)}"

    scn.frame_set(10)
    bpy.context.view_layer.update()
    dg2 = bpy.context.evaluated_depsgraph_get()
    dg2.update()
    arm_eval2 = arm_obj.evaluated_get(dg2)
    pos_baked = arm_eval2.pose.bones["hand.L"].matrix.translation.copy()
    err_pos = (pos_baked - pos_ik_iniziale).length
    assert err_pos < 1e-3, \
        f"Posa iniziale non corretta dopo bake: errore {err_pos:.6f}"

    bpy.ops.object.mode_set(mode='OBJECT')


def test_bake_doppia_esecuzione():
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    arm_obj, arm_data = _new_armature("RigBakeDoppio")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Generazione catena fallita: {res}"

    mod = _addon_module()
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    for nm in ("arm.L", "forearm.L", "hand.L"):
        _posa_bone_select(arm_obj.pose.bones.get(nm), True)
    stg.ik_chain_length = 3
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    for nm in ("arm.L", "forearm.L", "hand.L"):
        _posa_bone_select(arm_obj.pose.bones.get(nm), True)
    catene_lette = mod._selected_ctrl_chains(arm_obj)
    assert catene_lette == [["arm.L", "forearm.L", "hand.L"]], \
        f"_selected_ctrl_chains ha letto {catene_lette} invece della catena di 3"
    res_ik = bpy.ops.ctrl_def.add_ik()
    assert res_ik == {'FINISHED'}, f"add_ik fallito con status: {res_ik}"

    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    pb_ik = arm_obj.pose.bones["IK_hand.L"]
    pb_ik.location = (0.4, 0.1, -0.2)
    bpy.context.view_layer.update()

    scn = bpy.context.scene
    scn.frame_start = 1
    scn.frame_end = 1
    _seleziona_posa(arm_obj, ("arm.L", "forearm.L", "hand.L"), True)
    res_bake = bpy.ops.ctrl_def.bake_ik_to_fk()
    assert res_bake == {'FINISHED'}, f"Primo bake fallito con status: {res_bake}"

    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    arm_eval = arm_obj.evaluated_get(dg)
    pos_prima = arm_eval.pose.bones["hand.L"].matrix.translation.copy()

    _seleziona_posa(arm_obj, ("arm.L", "forearm.L", "hand.L"), True)
    res_bake2 = None
    try:
        res_bake2 = bpy.ops.ctrl_def.bake_ik_to_fk()
    except RuntimeError as exc:
        assert "No 2-3 controller chain selected" in str(exc), \
            f"Messaggio di rifiuto inatteso da bake_ik_to_fk: {exc}"
        res_bake2 = {'CANCELLED'}
    assert res_bake2 == {'CANCELLED'}, \
        f"Secondo bake: atteso CANCELLED, ottenuto {res_bake2}"

    bpy.context.view_layer.update()
    dg2 = bpy.context.evaluated_depsgraph_get()
    dg2.update()
    arm_eval2 = arm_obj.evaluated_get(dg2)
    pos_dopo = arm_eval2.pose.bones["hand.L"].matrix.translation.copy()
    err_pos = (pos_dopo - pos_prima).length
    assert err_pos < 1e-3, \
        f"Posa mutata dal secondo bake: errore {err_pos:.6f}"

    bpy.ops.object.mode_set(mode='OBJECT')


def test_set_ik_target_space():
    # Fase H (v0.4.0): space switching del target IK. L'operatore
    # ctrl_def.set_ik_target_space e la proprieta' ik_target_space non
    # esistono ancora: il test e' Red finche' non vengono implementati.
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    arm_obj, arm_data = _new_armature("RigSpaceIK")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Generazione catena fallita: {res}"

    mod = _addon_module()
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    for nm in ("arm.L", "forearm.L", "hand.L"):
        pbone = arm_obj.pose.bones.get(nm)
        assert pbone is not None, f"Controller {nm} assente prima di add_ik"
    registro_ik = mod._read_registry(arm_obj)
    for nm in ("arm.L", "forearm.L", "hand.L"):
        assert nm in registro_ik, \
            f"Controller {nm} non registrato prima di add_ik: {sorted(registro_ik)}"
    _seleziona_posa(arm_obj, ("arm.L", "forearm.L", "hand.L"), True)
    stg.ik_chain_length = 3
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    _seleziona_posa(arm_obj, ("arm.L", "forearm.L", "hand.L"), True)
    catene_lette = mod._selected_ctrl_chains(arm_obj)
    assert catene_lette == [["arm.L", "forearm.L", "hand.L"]], \
        f"_selected_ctrl_chains ha letto {catene_lette} invece della catena di 3"
    res_ik = bpy.ops.ctrl_def.add_ik()
    assert res_ik == {'FINISHED'}, f"add_ik fallito con status: {res_ik}"
    bone_ik = arm_data.bones.get("IK_hand.L")
    assert bone_ik is not None, "Target IK_hand.L non creato da add_ik"

    # Posizione arbitraria del target IK per piegare la catena.
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    pb_ik = arm_obj.pose.bones["IK_hand.L"]
    pb_ik.location = (0.4, 0.1, -0.2)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    arm_eval = arm_obj.evaluated_get(dg)
    posa_prima = arm_eval.pose.bones["hand.L"].matrix.copy()

    # Space switch: il target IK passa in spazio LOCAL senza rompere la posa
    # world della catena IK.
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    res_space = bpy.ops.ctrl_def.set_ik_target_space(space='LOCAL')
    assert res_space == {'FINISHED'}, \
        f"set_ik_target_space fallito con status: {res_space}"
    assert getattr(stg, "ik_target_space", None) == 'LOCAL', \
        f"ik_target_space non aggiornata: {getattr(stg, 'ik_target_space', None)!r}"

    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    dg2 = bpy.context.evaluated_depsgraph_get()
    dg2.update()
    arm_eval2 = arm_obj.evaluated_get(dg2)
    posa_dopo = arm_eval2.pose.bones["hand.L"].matrix.copy()
    err = max(abs(posa_prima[r][c] - posa_dopo[r][c])
             for r in range(4) for c in range(4))
    assert err < 1e-3, \
        f"Posa world della catena IK mutata dal cambio di space: errore {err:.6f}"

    bpy.ops.object.mode_set(mode='OBJECT')


def test_ik_pole_mesh_source():
    # Modulo C (v0.4.x): auto-fit pole dalla direzione della mesh.
    # Con ik_pole_source='MESH' il pole va calcolato dai vertici della mesh
    # deformata associata all'armatura, non dalla sola bend_dir del bone.
    # Red: la proprieta' ik_pole_source e la logica MESH non esistono ancora.
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    arm_obj, arm_data = _new_armature("RigPoleMesh")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Generazione catena fallita: {res}"

    # Mesh semplice (quad) associata all'armatura, spostata su +X rispetto
    # alla catena: la direzione dei vertici deve guidare il pole.
    mesh_data = bpy.data.meshes.new("MeshPole")
    mesh_obj = bpy.data.objects.new("MeshPole", mesh_data)
    bpy.context.scene.collection.objects.link(mesh_obj)
    verts = [(1.0, 0.0, 1.2), (1.0, 1.0, 1.2),
             (1.0, 1.0, 2.0), (1.0, 0.0, 2.0)]
    mesh_data.from_pydata(verts, [], [(0, 1, 2, 3)])
    mesh_data.update()
    mod_arm = mesh_obj.modifiers.new(name="Armature", type='ARMATURE')
    mod_arm.object = arm_obj
    mesh_obj.parent = arm_obj

    mod = _addon_module()
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    for nm in ("arm.L", "forearm.L", "hand.L"):
        pbone = arm_obj.pose.bones.get(nm)
        assert pbone is not None, f"Controller {nm} assente prima di add_ik"
    _seleziona_posa(arm_obj, ("arm.L", "forearm.L", "hand.L"), True)
    stg.ik_chain_length = 3
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    _seleziona_posa(arm_obj, ("arm.L", "forearm.L", "hand.L"), True)
    assert mod._selected_ctrl_chains(arm_obj) == [["arm.L", "forearm.L", "hand.L"]], \
        "La catena di 3 deve essere leggibile prima di add_ik"
    stg.ik_create_pole = True
    # Nuova proprieta' (non esiste ancora -> Red)
    assert hasattr(stg, "ik_pole_source"), \
        "Proprieta' ik_pole_source mancante su CTRLDEF_PG_settings"
    stg.ik_pole_source = 'MESH'
    assert getattr(stg, "ik_pole_source", None) == 'MESH', \
        f"ik_pole_source non impostata a MESH: {getattr(stg, 'ik_pole_source', None)!r}"

    res_ik = bpy.ops.ctrl_def.add_ik()
    assert res_ik == {'FINISHED'}, f"add_ik fallito con status: {res_ik}"
    pole = arm_data.bones.get("IK_hand.L_pole")
    assert pole is not None, "Target IK_hand.L_pole non creato da add_ik con pole=True"
    # Il pole deve puntare nella direzione dei vertici della mesh (+X), non
    # nella sola bend_dir del bone (che e' lungo Y).
    assert pole.head_local.x > 0.1, \
        f"Pole non allineato ai vertici della mesh (+X): head={tuple(round(c, 6) for c in pole.head_local)}"

    bpy.ops.object.mode_set(mode='OBJECT')


def test_rig_health_score():
    # Modulo A: Rig Health Score integrato (voto 30esimi). L'operatore
    # ctrl_def.rig_score non esiste ancora: il test e' Red finche' non viene
    # implementato. Produce un report con voto/30 e ripartizione per categoria
    # (STRUTTURA, CONTROLLI, DEFORMAZIONE, MANUTENIBILITA, CONSEGNA).
    _reset()
    arm_obj, arm_data = _new_armature("RigHealthScore")
    bpy.ops.object.mode_set(mode='EDIT')
    # Bone DEF valido (deform)
    eb = _add_bone(arm_data, "DEF_arm.L", (0.0, 0.0, 1.0), (0.0, 0.0, 1.5))
    eb.use_deform = True
    # Violazione: bone non-deform con nome sbagliato (controller senza custom shape)
    eb2 = _add_bone(arm_data, "bad_controller", (0.0, 0.0, 2.0), (0.0, 0.0, 2.2))
    eb2.use_deform = False
    # Violazione: controller senza custom shape (nessuna shape assegnata)
    eb3 = _add_bone(arm_data, "CTRL_noshape.L", (0.0, 0.0, 2.5), (0.0, 0.0, 2.7))
    eb3.use_deform = False
    bpy.ops.object.mode_set(mode='OBJECT')
    bpy.context.view_layer.objects.active = arm_obj
    arm_obj.select_set(True)

    import io
    import re
    import sys

    buf = io.StringIO()
    stdout_precedente = sys.stdout
    sys.stdout = buf
    try:
        res = bpy.ops.ctrl_def.rig_score()
    finally:
        sys.stdout = stdout_precedente
    catturato = buf.getvalue()

    # Il report puo' anche essere memorizzato sull'armatura (pattern diagnose):
    # si concatena per coprire entrambe le implementazioni possibili.
    testo = catturato
    for chiave in ("_ctrl_def_last_rig_score", "_ctrl_def_rig_score",
                   "ctrl_def_rig_score", "_ctrl_def_last_score"):
        valore = arm_obj.get(chiave)
        if valore is not None:
            testo = testo + "\n" + str(valore)

    assert res == {'FINISHED'}, f"ctrl_def.rig_score non FINISHED: {res}"

    assert re.search(r"\d+\s*/\s*30", testo), \
        f"Voto numerico /30 non trovato nel report: {testo!r}"

    # Regola del punteggio: solo i FAIL tolgono punti, i check NON TROVATO
    # compaiono come "n/d" e non abbassano il voto. Il totale resta 30.
    report_mem = arm_obj.get("_ctrl_def_last_rig_score")
    assert report_mem, "rig_score non ha memorizzato il report sull'armatura"
    assert "n/d" in report_mem, \
        f"Nessuna voce NON TROVATO resa come n/d nel report: {report_mem!r}"
    assert "NON TROVATO" not in report_mem, \
        f"Lo stato NON TROVATO deve comparire come n/d: {report_mem!r}"
    voto = re.search(r"RIG_SCORE\s+(\d+)/(\d+)", report_mem)
    assert voto is not None, f"Voto RIG_SCORE X/30 assente: {report_mem!r}"
    assert int(voto.group(2)) == 30, \
        f"Totale diverso da 30: {voto.group(2)} <- {report_mem!r}"
    n_fail = len(re.findall(r"\d+\.\d+\s+FAIL\b", report_mem))
    assert int(voto.group(1)) == 30 - n_fail, \
        f"Punteggio {voto.group(1)} incoerente: 30 - {n_fail} FAIL " \
        f"= {30 - n_fail} <- {report_mem!r}"

    varianti = {
        "STRUTTURA": ("STRUTTURA",),
        "CONTROLLI": ("CONTROLLI",),
        "DEFORMAZIONE": ("DEFORMAZIONE",),
        "MANUTENIBILITA": ("MANUTENIBILITA", "MANUTENIBILITÀ", "MANUTENIBILITA'"),
        "CONSEGNA": ("CONSEGNA",),
    }
    testo_upper = testo.upper()
    presenti = [nome for nome, vars_ in varianti.items()
                if any(v in testo_upper for v in vars_)]
    assert len(presenti) >= 2, \
        f"Attese almeno 2 categorie su 5, trovate {presenti}: {testo!r}"


def test_rig_score_no_false_fail():
    # Difetto 2 del report _esperimenti\report_test_funzionali.md: rig_score
    # marca come FAIL bone sani. Un rig corretto ha ORG_/MCH_ e i pole IK
    # referenziati solo dai constraint (pole_subtarget), i DEF appena generati
    # senza bone collection e i LIMIT_ROTATION sui controller, non sui DEF.
    # Red finche' 1.5, 5.1 e 5.2 non smettono di penalizzare questi casi.
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.prefix_def = "DEF_"
    stg.prefix_ctrl = ""
    stg.parent = "CHAIN"
    stg.mirror = False
    stg.ik_create_pole = True
    stg.ik_chain_length = 2

    def_bones = [
        ("DEF_root", (0, 0, 0), (0, 0.15, 0), None),
        ("DEF_pelvis", (0, 0, 0.90), (0, 0, 1.05), "DEF_root"),
        ("DEF_spine", (0, 0, 1.05), (0, 0, 1.30), "DEF_pelvis"),
        ("DEF_chest", (0, 0, 1.30), (0, 0, 1.55), "DEF_spine"),
        ("DEF_neck", (0, 0, 1.55), (0, 0, 1.65), "DEF_chest"),
        ("DEF_head", (0, 0, 1.65), (0, 0.05, 1.90), "DEF_neck"),
        ("DEF_upperarm.L", (-0.20, 0, 1.50), (-0.20, 0, 1.20), "DEF_chest"),
        ("DEF_forearm.L", (-0.20, 0, 1.20), (-0.20, 0, 0.90), "DEF_upperarm.L"),
        ("DEF_hand.L", (-0.20, 0, 0.90), (-0.20, 0, 0.70), "DEF_forearm.L"),
        ("DEF_finger.L", (-0.20, 0, 0.70), (-0.20, 0.02, 0.55), "DEF_hand.L"),
        ("DEF_thigh.L", (-0.10, 0, 0.90), (-0.10, 0, 0.50), "DEF_pelvis"),
        ("DEF_shin.L", (-0.10, 0, 0.50), (-0.10, 0, 0.12), "DEF_thigh.L"),
        ("DEF_foot.L", (-0.10, 0, 0.12), (-0.10, 0.20, 0.08), "DEF_shin.L"),
        ("DEF_toe.L", (-0.10, 0.20, 0.08), (-0.10, 0.30, 0.08), "DEF_foot.L"),
    ]
    nomi_def = [n for (n, _h, _t, _p) in def_bones]

    arm_obj, arm_data = _new_armature("RigScoreNoFalseFail")
    bpy.ops.object.mode_set(mode='EDIT')
    for (nome, testa, coda, genitore) in def_bones:
        eb = _add_bone(arm_data, nome, testa, coda, genitore)
        eb.use_deform = True
    # Bone meccanici: ORG_/MCH_ non deformano e restano senza figli (foglia).
    eb_org = _add_bone(arm_data, "ORG_spine", (0.35, 0, 1.05), (0.35, 0, 1.30), "DEF_root")
    eb_org.use_deform = False
    eb_mch = _add_bone(arm_data, "MCH_arm.L", (0.45, 0, 1.50), (0.45, 0, 1.20), "DEF_root")
    eb_mch.use_deform = False
    bpy.ops.object.mode_set(mode='OBJECT')

    # Controller generati dai DEF: nasce la collection CTRLS, i DEF restano fuori.
    _seleziona_def(arm_obj, nomi_def)
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Generazione controller fallita: {res}"

    # Custom shape su ogni controller (check 2.1 sano).
    bpy.ops.mesh.primitive_cube_add(size=0.08, location=(0.0, 0.0, 1.0))
    shape_obj = bpy.context.active_object
    shape_obj.name = "ShapeCtrlScore"
    bpy.context.view_layer.objects.active = arm_obj
    mod = _addon_module()
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    registry = mod._read_registry(arm_obj)
    for ctrl_name in registry:
        pbone = arm_obj.pose.bones.get(ctrl_name)
        if pbone is not None:
            pbone.custom_shape = shape_obj

    # Catena IK con pole: il pole e' referenziato solo da pole_subtarget.
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    _seleziona_posa(arm_obj, ("upperarm.L", "forearm.L", "thigh.L", "shin.L"), True)
    bpy.context.view_layer.update()
    res_ik = bpy.ops.ctrl_def.add_ik()
    assert res_ik == {'FINISHED'}, f"add_ik fallito: {res_ik}"

    # LIMIT_ROTATION sui controller di dita/piede, non sui bone DEF.
    for ctrl_name in ("finger.L", "toe.L"):
        pbone = arm_obj.pose.bones.get(ctrl_name)
        assert pbone is not None, f"Controller {ctrl_name} assente dopo generate"
        pbone.constraints.new('LIMIT_ROTATION')

    # Driver sulla influence IK (check 2.2/2.6/4.1 sani).
    fcurve = arm_obj.driver_add(
        'pose.bones["forearm.L"].constraints["CTRL_DEF_IK"].influence')
    fcurve.driver.expression = "1 - 0.5"

    bpy.ops.object.mode_set(mode='OBJECT')

    # Bone collection per i meccanici: nessuna collection vuota (check 5.1).
    for coll_name, bone_name in (("MCH", "MCH_arm.L"), ("ORG", "ORG_spine")):
        coll = arm_data.collections.get(coll_name)
        if coll is None:
            coll = arm_data.collections.new(coll_name)
        coll.assign(arm_data.bones[bone_name])

    # Mesh pesata: ogni DEF ha il suo vertex group, i pesi sommano 1.
    bpy.ops.mesh.primitive_cube_add(size=1.2, location=(0.0, 0.0, 1.0))
    mesh_obj = bpy.context.active_object
    mesh_obj.name = "BodyMeshScore"
    modificatore = mesh_obj.modifiers.new("Armature", 'ARMATURE')
    modificatore.object = arm_obj
    for nome in nomi_def:
        mesh_obj.vertex_groups.new(name=nome)
    mesh_obj.vertex_groups["DEF_spine"].add(
        list(range(len(mesh_obj.data.vertices))), 1.0, 'REPLACE')

    bpy.context.view_layer.objects.active = arm_obj
    arm_obj.select_set(True)

    res_score = bpy.ops.ctrl_def.rig_score()
    assert res_score == {'FINISHED'}, f"rig_score non FINISHED: {res_score}"
    report = arm_obj.get("_ctrl_def_last_rig_score")
    assert report, "rig_score non ha memorizzato il report sull'armatura"

    def dettaglio_codice(codice):
        trovato = re.search(
            r"%s\s+(OK|FAIL|NON TROVATO|n/d)\s*(?:<([^>]*)>)?" % re.escape(codice),
            report)
        assert trovato is not None, f"Check {codice} assente dal report: {report!r}"
        return trovato.group(1), (trovato.group(2) or "")

    # 1.5: i bone meccanici e i pole IK non sono "morti" su un rig corretto.
    stato_15, det_15 = dettaglio_codice("1.5")
    for nome in ("ORG_spine", "MCH_arm.L", "IK_forearm.L_pole"):
        assert nome not in det_15, \
            f"Check 1.5 segnala come morto il bone sano {nome}: {stato_15} <{det_15}>"

    # 5.1: i DEF appena generati senza collection non vanno penalizzati.
    stato_51, det_51 = dettaglio_codice("5.1")
    assert "DEF_" not in det_51, \
        f"Check 5.1 penalizza i DEF senza collection: {stato_51} <{det_51}>"

    # 5.2: i LIMIT non sono pretesi sui bone DEF di dita/piedi.
    stato_52, det_52 = dettaglio_codice("5.2")
    for nome in ("DEF_finger.L", "DEF_toe.L"):
        assert nome not in det_52, \
            f"Check 5.2 pretende un LIMIT sul bone deformante {nome}: {stato_52} <{det_52}>"

    # Il punteggio non deve calare per questi falsi positivi.
    voto = re.search(r"(\d+)\s*/\s*30", report)
    assert voto is not None, f"Voto /30 assente nel report: {report!r}"
    assert int(voto.group(1)) >= 26, \
        f"Punteggio troppo basso per un rig corretto: {voto.group(1)}/30 <- {report!r}"


def test_rig_checks_igiene_pesi_e_riferimenti():
    # Check 1.4 (igiene del naming), 1.2 (pesi/deform) e 1.5 (bone referenziati
    # da driver e custom property delle pose bone) con i criteri nuovi.
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.prefix_def = "DEF_"
    stg.prefix_ctrl = ""

    arm_obj, arm_data = _new_armature("RigChecksIgiene")
    bpy.ops.object.mode_set(mode='EDIT')

    # --- 1.4: nomi sani (prefisso senza distinzione di maiuscole) ---
    for nome in ("DEF_Pelvis", "def_pelvis", "DEF_braccio.L"):
        _add_bone(arm_data, nome, (0, 0, 0), (0, 0, 0.2)).use_deform = False
    # --- 1.4: difetti di igiene, ognuno deve comparire nel dettaglio ---
    _add_bone(arm_data, "DEF Spazio", (0, 0, 0.3), (0, 0, 0.5)).use_deform = False
    _add_bone(arm_data, "DEF__doppio", (0, 0, 0.6), (0, 0, 0.8)).use_deform = False
    bordo = _add_bone(arm_data, "DEF_bordo", (0, 0, 0.9), (0, 0, 1.1))
    bordo.name = "DEF_bordo "  # spazio al bordo: preservato da Blender
    bordo.use_deform = False
    _add_bone(arm_data, "DEFsbagliato", (0, 0, 1.2), (0, 0, 1.4)).use_deform = False

    # --- 1.2: pesi contro use_deform ---
    # Pesato ma con deform spento: rompe la deformazione.
    _add_bone(arm_data, "DEF_off_pesato", (0, 0, 1.5), (0, 0, 1.7)).use_deform = False
    # Deform acceso e nessun peso, fuori dai bone previsti: difetto.
    _add_bone(arm_data, "CTRL_deform_orfano", (0, 0, 1.8), (0, 0, 2.0)).use_deform = True
    # DEF e organici senza pesi non sono difetti: i pesi arrivano dopo.
    _add_bone(arm_data, "DEF_deform_senza_pesi", (0, 0, 2.1), (0, 0, 2.3)).use_deform = True
    _add_bone(arm_data, "ORG_deform_organico", (0, 0, 2.4), (0, 0, 2.6)).use_deform = True

    # --- 1.5: osso di switch referenziato fuori dai constraint ---
    _add_bone(arm_data, "SWITCH_POWER_BODY", (0, 0, 2.7), (0, 0, 2.9)).use_deform = False
    _add_bone(arm_data, "SWITCH_DRIVER_PATH", (0, 0, 3.0), (0, 0, 3.2)).use_deform = False
    _add_bone(arm_data, "SWITCH_CP_PROP", (0, 0, 3.3), (0, 0, 3.5)).use_deform = False
    _add_bone(arm_data, "MORTO_leaf", (0, 0, 3.6), (0, 0, 3.8)).use_deform = False
    bpy.ops.object.mode_set(mode='OBJECT')

    # Mesh armaturata: solo DEF_off_pesato ha un peso reale > 0.
    bpy.ops.mesh.primitive_cube_add(size=0.5, location=(0.0, 0.0, 0.5))
    mesh_obj = bpy.context.active_object
    mesh_obj.name = "MeshRigChecks"
    modificatore = mesh_obj.modifiers.new("Armature", 'ARMATURE')
    modificatore.object = arm_obj
    gruppo = mesh_obj.vertex_groups.new(name="DEF_off_pesato")
    gruppo.add(list(range(len(mesh_obj.data.vertices))), 1.0, 'REPLACE')

    # Driver: una variabile punta SWITCH_POWER_BODY, un data_path punta
    # SWITCH_DRIVER_PATH. Una custom property nomina SWITCH_CP_PROP.
    fcurve = arm_obj.driver_add("rotation_euler", 0)
    variabile = fcurve.driver.variables.new()
    variabile.name = "switch"
    variabile.type = 'TRANSFORMS'
    variabile.targets[0].id = arm_obj
    variabile.targets[0].bone_target = "SWITCH_POWER_BODY"
    variabile.targets[0].transform_type = 'LOC_X'
    variabile.targets[0].transform_space = 'LOCAL_SPACE'
    arm_obj.driver_add('pose.bones["SWITCH_DRIVER_PATH"].location', 0)
    arm_obj.pose.bones["SWITCH_CP_PROP"]["switch_target"] = "SWITCH_CP_PROP"

    ops = importlib.import_module("ctrl_def_addon.ctrl_def_mods.ctrl_def_operators")

    # 1.4: sani OK, i quattro nomi sporchi esatti nel dettaglio.
    stato_14, det_14 = ops._rig_check_1_4(arm_obj, bpy.context)
    assert stato_14 == "FAIL", f"check 1.4 non segnala i nomi sporchi: {stato_14}"
    assert sorted(det_14.split("; ")) == sorted(
        ["DEF Spazio", "DEF__doppio", "DEF_bordo ", "DEFsbagliato"]), \
        f"Check 1.4: difetti di igiene inattesi: {det_14!r}"
    for sano in ("DEF_Pelvis", "def_pelvis", "DEF_braccio.L"):
        assert sano not in det_14, f"Check 1.4 boccia il nome sano {sano}: {det_14!r}"

    # 1.2: esattamente i due casi che rompono la deformazione.
    stato_12, det_12 = ops._rig_check_1_2(arm_obj, bpy.context)
    assert stato_12 == "FAIL", f"check 1.2 non segnala i pesi rotti: {stato_12}"
    assert sorted(det_12.split("; ")) == sorted(
        ["DEF_off_pesato", "CTRL_deform_orfano"]), \
        f"Check 1.2: casi di deform inattesi: {det_12!r}"
    for previsto in ("DEF_deform_senza_pesi", "ORG_deform_organico"):
        assert previsto not in det_12, \
            f"Check 1.2 boccia il bone previsto {previsto}: {det_12!r}"

    # 1.5: si parte da un'armatura fresca. I bone di igiene creati per 1.4 e
    # 1.2 sono foglie non referenziate e verrebbero segnalati come morti,
    # rompendo l'assert esatto sul solo MORTO_leaf.
    bpy.context.view_layer.objects.active = arm_obj
    arm_obj.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    for eb in list(arm_data.edit_bones):
        if eb.name not in ("SWITCH_POWER_BODY", "SWITCH_DRIVER_PATH",
                           "SWITCH_CP_PROP", "MORTO_leaf"):
            arm_data.edit_bones.remove(eb)
    bpy.ops.object.mode_set(mode='OBJECT')

    # 1.5: gli switch referenziati restano vivi, solo MORTO_leaf e' morto.
    stato_15, det_15 = ops._rig_check_1_5(arm_obj, bpy.context)
    assert stato_15 == "FAIL", f"check 1.5 non segnala il bone morto: {stato_15}"
    assert det_15 == "MORTO_leaf", \
        f"Check 1.5: osso morto errato {det_15!r} (atteso solo MORTO_leaf)"


def test_rig_score_box_una_categoria_per_riga():
    # Il box Rig Score disegna una categoria per riga: nessun nome troncato
    # su due colonne, e al massimo 3 voci FAIL.
    _reset()
    mod = _addon_module()
    ui_mod = sys.modules.get(mod.__name__ + ".ctrl_def_mods.ctrl_def_ui")
    assert ui_mod is not None, "Sottomodulo ctrl_def_ui non caricato"

    class _RigaFinta:
        """Riga finta che registra le etichette disegnate."""

        def __init__(self, righe):
            self.etichette = []
            righe.append(self)

        def label(self, text="", icon="NONE"):
            self.etichette.append(text)

    class _LayoutFinto:
        """UILayout finto: ogni row() e' una riga registrata a parte."""

        def __init__(self):
            self.righe = []

        def box(self):
            return self

        def row(self, align=False):
            return _RigaFinta(self.righe)

    riepilogo = {
        "score": 27,
        "total": 30,
        "score_text": "27/30",
        "categories": [("STRUTTURA", "6/6"), ("CONTROLLI", "7/7"),
                       ("DEFORMAZIONE", "5/7"), ("MANUTENIBILITA", "4/4"),
                       ("CONSEGNA", "5/6")],
        "fails": ["3.1 <spalla>", "3.2 <gomito>", "1.2 <peso>",
                  "2.4 <shape>", "5.2 <limite>"],
    }
    layout = _LayoutFinto()
    ui_mod._draw_rig_score_box(layout, riepilogo)

    # Una sola etichetta per riga: mai due colonne nella sidebar.
    assert all(len(riga.etichette) == 1 for riga in layout.righe), \
        f"Righe con piu' etichette (troncamento a due colonne): " \
        f"{[r.etichette for r in layout.righe]!r}"
    etichette = [riga.etichette[0] for riga in layout.righe]
    assert etichette[0] == "Rig Score: 27/30", \
        f"Riga del voto errata: {etichette[0]!r}"
    for nome, punteggio in riepilogo["categories"]:
        attesa = "%s %s" % (nome, punteggio)
        assert attesa in etichette, \
            f"Categoria non disegnata per intero: {attesa!r} in {etichette!r}"
    fail = [voce for voce in etichette if voce.startswith("FAIL ")]
    assert len(fail) == 3, \
        f"Attese al massimo 3 voci FAIL, disegnate {len(fail)}: {fail!r}"


def test_remap_animazione():
    # M2: Remap animazione tra due rig usando la mappa DEF->CTRL.
    # L'operatore ctrl_def.remap non esiste ancora: il test e' Red.
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"

    # Rig sorgente: controller senza prefisso (arm.L, forearm.L, hand.L)
    src_obj, src_data = _new_armature("RigRemapSrc")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(src_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(src_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Generazione sorgente fallita: {res}"

    # Rig destinazione: stesso schema DEF, controller con prefisso CTRL_
    # (CTRL_arm.L, CTRL_forearm.L, CTRL_hand.L) -> nomi controller diversi
    stg.prefix_ctrl = "CTRL_"
    dst_obj, dst_data = _new_armature("RigRemapDst")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(dst_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(dst_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Generazione destinazione fallita: {res}"
    stg.prefix_ctrl = ""

    # Registra la mappa: i controller sono gia' registrati da generate
    # (registry _ctrl_def_generated su ciascuna armatura).
    mod = _addon_module()
    assert mod is not None, "Modulo dell'addon non disponibile per il remap"

    # Posa sul rig sorgente: ruota il controller radice di 30 gradi.
    mod._ensure_armature_mode(bpy.context, src_obj, 'POSE')
    bpy.context.view_layer.update()
    pb_src = src_obj.pose.bones["arm.L"]
    pb_src.rotation_mode = 'XYZ'
    pb_src.rotation_euler = (0.0, 0.0, math.radians(30.0))
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    src_eval = src_obj.evaluated_get(dg)
    matrici_src = {}
    for nm in ("arm.L", "forearm.L", "hand.L"):
        matrici_src[nm] = src_eval.pose.bones[nm].matrix.copy()

    # Remap: trasferisce la posa dal rig sorgente al rig destinazione.
    bpy.context.view_layer.objects.active = dst_obj
    dst_obj.select_set(True)
    src_obj.select_set(True)
    res_remap = bpy.ops.ctrl_def.remap(source_armature=src_obj.name,
                                       target_armature=dst_obj.name)
    assert res_remap == {'FINISHED'}, f"remap fallito: {res_remap}"

    # Verifica: la posa del rig destinazione corrisponde alla sorgente.
    mod._ensure_armature_mode(bpy.context, dst_obj, 'POSE')
    bpy.context.view_layer.update()
    dg2 = bpy.context.evaluated_depsgraph_get()
    dg2.update()
    dst_eval = dst_obj.evaluated_get(dg2)
    coppie = (("arm.L", "CTRL_arm.L"),
              ("forearm.L", "CTRL_forearm.L"),
              ("hand.L", "CTRL_hand.L"))
    for nome_src, nome_dst in coppie:
        mat_dst = dst_eval.pose.bones[nome_dst].matrix.copy()
        mat_s = matrici_src[nome_src]
        err = max(abs(mat_s[r][c] - mat_dst[r][c])
                 for r in range(4) for c in range(4))
        assert err < 1e-3, \
            f"Posa non remappata su {nome_dst}: errore {err:.6f}"

    bpy.ops.object.mode_set(mode='OBJECT')


def test_manifest_diff():
    # M3 (v0.5.0): Manifest+Diff. Gli operatori ctrl_def.manifest e
    # ctrl_def.manifest_diff non esistono ancora: il test e' Red.
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    arm_obj, arm_data = _new_armature("RigManifest")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Generazione catena fallita: {res}"

    mod = _addon_module()
    cartella = tempfile.mkdtemp(prefix="ctrl_def_manifest_")
    percorso_a = os.path.join(cartella, "manifest_a.json")
    percorso_b = os.path.join(cartella, "manifest_b.json")

    # Snapshot iniziale della struttura del rig generato.
    res_manifest_a = bpy.ops.ctrl_def.manifest(filepath=percorso_a)
    assert res_manifest_a == {'FINISHED'}, \
        f"manifest (snapshot A) fallito: {res_manifest_a}"
    assert os.path.isfile(percorso_a), f"Snapshot A non creato: {percorso_a}"

    # Modifica strutturale: aggiunta di un controller registrato.
    bpy.ops.object.mode_set(mode='EDIT')
    fantasma = arm_data.edit_bones.new("extra.L")
    fantasma.head = Vector((0.0, 0.0, 3.0))
    fantasma.tail = Vector((0.0, 0.0, 3.2))
    bpy.ops.object.mode_set(mode='OBJECT')
    mod._mark_generated(arm_obj, "extra.L", "DEF_extra.L")
    assert "extra.L" in mod._read_registry(arm_obj), \
        "Il controller aggiunto non e' finito nel registry"

    # Diff: deve segnalare l'aggiunta.
    res_diff_add = bpy.ops.ctrl_def.manifest_diff(filepath=percorso_b,
                                                  baseline=percorso_a)
    assert res_diff_add == {'FINISHED'}, \
        f"manifest_diff (aggiunta) fallito: {res_diff_add}"
    diff_add = None
    for chiave in ("_ctrl_def_last_manifest_diff", "_ctrl_def_manifest_diff",
                   "ctrl_def_manifest_diff", "_ctrl_def_last_diff"):
        valore = arm_obj.get(chiave)
        if valore is not None:
            diff_add = valore
            break
    assert diff_add is not None, "manifest_diff non ha memorizzato alcun diff"
    testo_diff = diff_add if isinstance(diff_add, str) else json.dumps(diff_add)
    assert ("extra.L" in testo_diff
            or "added" in testo_diff.lower()
            or "aggiunt" in testo_diff.lower()), \
        f"Il diff non segnala l'aggiunta del controller: {testo_diff!r}"

    # Due snapshot identici (senza modifiche strutturali) -> diff vuoto.
    # Un cambio di posa tra i due snapshot non deve produrre drift, perche'
    # lo snapshot e' strutturale (non valori di posa).
    percorso_c = os.path.join(cartella, "manifest_c.json")
    percorso_d = os.path.join(cartella, "manifest_d.json")
    res_manifest_c = bpy.ops.ctrl_def.manifest(filepath=percorso_c)
    assert res_manifest_c == {'FINISHED'}, \
        f"manifest (snapshot C) fallito: {res_manifest_c}"
    bpy.ops.object.mode_set(mode='POSE')
    pb_ctrl = arm_obj.pose.bones.get("arm.L")
    if pb_ctrl is not None:
        pb_ctrl.rotation_mode = 'XYZ'
        pb_ctrl.rotation_euler = (0.0, 0.0, math.radians(15.0))
    bpy.context.view_layer.update()
    bpy.ops.object.mode_set(mode='OBJECT')
    res_manifest_d = bpy.ops.ctrl_def.manifest(filepath=percorso_d)
    assert res_manifest_d == {'FINISHED'}, \
        f"manifest (snapshot D) fallito: {res_manifest_d}"
    res_diff_empty = bpy.ops.ctrl_def.manifest_diff(filepath=percorso_d,
                                                   baseline=percorso_c)
    assert res_diff_empty == {'FINISHED'}, \
        f"manifest_diff (identici) fallito: {res_diff_empty}"
    diff_empty = None
    for chiave in ("_ctrl_def_last_manifest_diff", "_ctrl_def_manifest_diff",
                   "ctrl_def_manifest_diff", "_ctrl_def_last_diff"):
        valore = arm_obj.get(chiave)
        if valore is not None:
            diff_empty = valore
            break
    if diff_empty is not None:
        testo_empty = diff_empty if isinstance(diff_empty, str) else json.dumps(diff_empty)
        assert testo_empty.strip() in ("", "{}", "[]", "null", "None"), \
            f"Due snapshot identici hanno prodotto drift: {testo_empty!r}"

    bpy.ops.object.mode_set(mode='OBJECT')


def test_manifest_diff_edge_cases():
    """Casi limite di ctrl_def.manifest_diff (bug di _esperimenti/report_test_funzionali.md).

    Caso 1: filepath == baseline. Se il file viene scritto prima di leggere la
    baseline il diff e' sempre vuoto: si accetta un diff non vuoto (drift
    segnalato) oppure un rifiuto esplicito con CANCELLED.
    Caso 2: baseline inesistente. Deve rientrare CANCELLED senza eccezione e
    senza lasciare il file di output scritto a meta.
    """
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    arm_obj, arm_data = _new_armature("RigManifestEdge")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Generazione catena fallita: {res}"

    mod = _addon_module()
    assert mod is not None, "Modulo dell'addon non disponibile per manifest_diff"

    cartella = tempfile.mkdtemp(prefix="ctrl_def_manifest_edge_")
    percorso_a = os.path.join(cartella, "manifest_a.json")

    # Snapshot di partenza: baseline valida su disco.
    res_a = bpy.ops.ctrl_def.manifest(filepath=percorso_a)
    assert res_a == {'FINISHED'}, f"manifest (snapshot A) fallito: {res_a}"
    assert os.path.isfile(percorso_a), f"Snapshot A non creato: {percorso_a}"

    # Drift strutturale: controller aggiunto e registrato (stessa modifica
    # del test principale, cosi' il diff atteso non e' vuoto).
    bpy.ops.object.mode_set(mode='EDIT')
    fantasma = arm_data.edit_bones.new("edge_extra.L")
    fantasma.head = Vector((0.0, 0.0, 4.0))
    fantasma.tail = Vector((0.0, 0.0, 4.2))
    bpy.ops.object.mode_set(mode='OBJECT')
    mod._mark_generated(arm_obj, "edge_extra.L", "DEF_edge_extra.L")
    assert "edge_extra.L" in mod._read_registry(arm_obj), \
        "Il controller aggiunto non e' finito nel registry"
    bpy.context.view_layer.objects.active = arm_obj
    arm_obj.select_set(True)

    # Caso 1: filepath e baseline sono lo stesso file.
    eccezione_stesso = None
    res_stesso = None
    try:
        res_stesso = bpy.ops.ctrl_def.manifest_diff(filepath=percorso_a,
                                                    baseline=percorso_a)
    except RuntimeError as exc:
        eccezione_stesso = exc
    assert eccezione_stesso is None, \
        f"manifest_diff (filepath == baseline) ha sollevato RuntimeError: {eccezione_stesso}"
    assert res_stesso in ({'FINISHED'}, {'CANCELLED'}), \
        f"manifest_diff (filepath == baseline) con esito inatteso: {res_stesso}"

    if res_stesso == {'CANCELLED'}:
        # Rifiuto esplicito ammesso, ma il file di baseline non deve restare
        # troncato a meta: deve essere ancora JSON valido e leggibile.
        try:
            with open(percorso_a, "r", encoding="utf-8") as f:
                json.load(f)
        except (OSError, ValueError) as exc:
            raise AssertionError(
                "manifest_diff (filepath == baseline) ha lasciato la baseline "
                f"illeggibile dopo il rifiuto: {exc}"
            )
    else:
        diff_stesso = None
        for chiave in ("_ctrl_def_last_manifest_diff", "_ctrl_def_manifest_diff",
                       "ctrl_def_manifest_diff", "_ctrl_def_last_diff"):
            valore = arm_obj.get(chiave)
            if valore is not None:
                diff_stesso = valore
                break
        assert diff_stesso is not None, \
            "manifest_diff (filepath == baseline) non ha memorizzato alcun diff"
        testo_stesso = diff_stesso if isinstance(diff_stesso, str) else json.dumps(diff_stesso)
        assert testo_stesso.strip() not in ("", "{}", "[]", "null", "None"), \
            ("Il drift strutturale non e' segnalato quando filepath == baseline: "
             f"diff={testo_stesso!r}")

    # Caso 2: baseline inesistente. Deve essere un CANCELLED pulito, non
    # un'eccezione, e non deve lasciare il file di output scritto a meta.
    percorso_inesistente = os.path.join(cartella, "baseline_assente.json")
    assert not os.path.isfile(percorso_inesistente), \
        f"La baseline di prova esiste gia': {percorso_inesistente}"
    percorso_out = os.path.join(cartella, "manifest_out.json")
    assert not os.path.isfile(percorso_out), f"Il file di output esiste gia': {percorso_out}"

    eccezione_mancante = None
    res_mancante = None
    try:
        res_mancante = bpy.ops.ctrl_def.manifest_diff(filepath=percorso_out,
                                                      baseline=percorso_inesistente)
    except RuntimeError as exc:
        eccezione_mancante = exc
    assert eccezione_mancante is None, \
        ("Baseline mancante: eccezione invece di CANCELLED "
         f"({eccezione_mancante})")
    assert res_mancante == {'CANCELLED'}, \
        f"Baseline mancante: atteso CANCELLED, ottenuto {res_mancante}"
    assert not os.path.isfile(percorso_out), \
        ("Baseline mancante: il file di output e' stato scritto a meta "
         f"({percorso_out}) nonostante il CANCELLED")

    bpy.ops.object.mode_set(mode='OBJECT')


def test_naming_doctor_safe_rename():
    # M6 (v0.5.0): Naming Doctor Safe Rename. L'operatore/funzione
    # ctrl_def.naming_doctor non esiste ancora: il test e' Red.
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    stg.ik_create_pole = True
    stg.ik_chain_length = 3
    arm_obj, arm_data = _new_armature("RigNamingDoctor")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Generazione fallita: {res}"

    mod = _addon_module()
    assert mod is not None, "Modulo dell'addon non disponibile per il naming doctor"

    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    _seleziona_posa(arm_obj, ("arm.L", "forearm.L", "hand.L"), True)
    stg.ik_chain_length = 3
    res_ik = bpy.ops.ctrl_def.add_ik()
    assert res_ik == {'FINISHED'}, f"add_ik fallito: {res_ik}"
    assert arm_data.bones.get("IK_hand.L") is not None, "Target IK_hand.L non creato"
    assert arm_data.bones.get("IK_hand.L_pole") is not None, "Pole IK_hand.L_pole non creato"

    forma = bpy.data.objects.new("WidgetNamingDoctor", bpy.data.meshes.new("WidgetNamingDoctor"))
    bpy.context.scene.collection.objects.link(forma)
    arm_obj.pose.bones["arm.L"].custom_shape = forma

    bpy.context.view_layer.objects.active = arm_obj
    arm_obj.select_set(True)

    rename_map = {
        "arm.L": "arm_ctrl.L",
        "DEF_arm.L": "DEF_arm_new.L",
        "IK_hand.L": "IK_hand_ctrl.L",
        "IK_hand.L_pole": "IK_hand_pole_ctrl.L",
    }
    res_nd = mod.naming_doctor(arm_obj, rename_map)
    assert res_nd == {'FINISHED'}, f"naming_doctor fallito: {res_nd}"

    reg = mod._read_registry(arm_obj)
    assert "arm_ctrl.L" in reg, f"Registry senza 'arm_ctrl.L': {reg}"
    assert reg["arm_ctrl.L"].get("def") == "DEF_arm_new.L", \
        f"Registry def non aggiornato: {reg}"
    assert "arm.L" not in reg, f"Vecchia chiave 'arm.L' ancora nel registry: {reg}"

    assert "arm_ctrl.L" in arm_data.bones, "Controller rinominato assente"
    assert "DEF_arm_new.L" in arm_data.bones, "DEF rinominato assente"
    assert "IK_hand_ctrl.L" in arm_data.bones, "Target IK rinominato assente"
    assert "IK_hand_pole_ctrl.L" in arm_data.bones, "Pole IK rinominato assente"
    for vecchio in ("arm.L", "DEF_arm.L", "IK_hand.L", "IK_hand.L_pole"):
        assert vecchio not in arm_data.bones, \
            f"Vecchio nome ancora presente dopo la rinomina: {vecchio}"

    pb_ctrl = arm_obj.pose.bones["arm_ctrl.L"]
    assert pb_ctrl.custom_shape is not None, "custom_shape perso dopo la rinomina"
    assert pb_ctrl.custom_shape == forma, "custom_shape non punta piu' allo stesso oggetto"

    con_ik = None
    for pb in arm_obj.pose.bones:
        for con in pb.constraints:
            if getattr(con, "subtarget", "") in ("IK_hand_ctrl.L", "IK_hand.L"):
                con_ik = con
    assert con_ik is not None, "Constraint IK non trovato dopo la rinomina"
    assert con_ik.subtarget == "IK_hand_ctrl.L", \
        f"subtarget IK non aggiornato: {con_ik.subtarget!r}"
    if getattr(con_ik, "pole_subtarget", None) is not None:
        assert con_ik.pole_subtarget == "IK_hand_pole_ctrl.L", \
            f"pole_subtarget IK non aggiornato: {con_ik.pole_subtarget!r}"

    for bone in arm_data.bones:
        parent = bone.parent
        if parent is not None:
            assert parent.name not in ("arm.L", "DEF_arm.L", "IK_hand.L",
                                       "IK_hand.L_pole"), \
                f"Parent stale su {bone.name}: {parent.name}"

    assert "forearm.L" in arm_data.bones, "forearm.L assente prima del test di conflitto"
    assert "hand.L" in arm_data.bones, "hand.L assente prima del test di conflitto"
    try:
        res_conflict = mod.naming_doctor(arm_obj, {"forearm.L": "hand.L"})
    except Exception:
        res_conflict = {'CANCELLED'}
    assert res_conflict in ({'CANCELLED'}, False, None), \
        f"Conflitto non rifiutato: {res_conflict!r}"
    assert "forearm.L" in arm_data.bones, "forearm.L sovrascritto/rimosso dal conflitto"
    assert "hand.L" in arm_data.bones, "hand.L alterato dal conflitto"

    bpy.ops.object.mode_set(mode='OBJECT')


def test_character_picker_auto():
    # M7 (v0.5.0): Character Picker auto. La funzione di modulo
    # ctrl_def.character_picker non esiste ancora: il test e' Red.
    # Contratto atteso: character_picker(arm_obj) rientra {'FINISHED'} e
    # pubblica il mapping gruppo -> bone nelle Bone Collection dell'armatura,
    # con i gruppi Root / Spine / Braccia / Gambe / Faccia / IK / Pole.
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    stg.ik_create_pole = True
    stg.ik_chain_length = 3
    arm_obj, arm_data = _new_armature("RigCharacterPicker")
    bpy.ops.object.mode_set(mode='EDIT')

    # Scheletro DEF completo: root, spine, braccia, gambe e faccia.
    _add_bone(arm_data, "DEF_root", (0.0, 0.0, 0.0), (0.0, 0.0, 0.2))
    _add_bone(arm_data, "DEF_spine", (0.0, 0.0, 0.9), (0.0, 0.0, 1.2), "DEF_root")
    _add_bone(arm_data, "DEF_chest", (0.0, 0.0, 1.2), (0.0, 0.0, 1.5), "DEF_spine")
    _add_bone(arm_data, "DEF_neck", (0.0, 0.0, 1.5), (0.0, 0.0, 1.65), "DEF_chest")
    _add_bone(arm_data, "DEF_head", (0.0, 0.0, 1.65), (0.0, 0.0, 1.85), "DEF_neck")
    for lato, segno in (("L", 1.0), ("R", -1.0)):
        _add_bone(arm_data, "DEF_arm." + lato,
                  (segno * 0.2, 0.0, 1.5), (segno * 0.5, 0.0, 1.5), "DEF_chest")
        _add_bone(arm_data, "DEF_forearm." + lato,
                  (segno * 0.5, 0.0, 1.5), (segno * 0.8, 0.0, 1.5), "DEF_arm." + lato)
        _add_bone(arm_data, "DEF_hand." + lato,
                  (segno * 0.8, 0.0, 1.5), (segno * 0.95, 0.0, 1.5), "DEF_forearm." + lato)
        _add_bone(arm_data, "DEF_thigh." + lato,
                  (segno * 0.15, 0.0, 0.9), (segno * 0.15, 0.0, 0.5), "DEF_root")
        _add_bone(arm_data, "DEF_shin." + lato,
                  (segno * 0.15, 0.0, 0.5), (segno * 0.15, 0.0, 0.1), "DEF_thigh." + lato)
        _add_bone(arm_data, "DEF_foot." + lato,
                  (segno * 0.15, 0.0, 0.1), (segno * 0.15, 0.0, 0.02), "DEF_shin." + lato)
    _add_bone(arm_data, "DEF_jaw", (0.0, 0.1, 1.7), (0.0, 0.2, 1.6), "DEF_head")
    bpy.ops.object.mode_set(mode='OBJECT')

    nomi_def = [b.name for b in arm_data.bones if b.name.startswith("DEF_")]
    _seleziona_def(arm_obj, nomi_def)
    res_gen = bpy.ops.ctrl_def.generate()
    assert res_gen == {'FINISHED'}, f"Generazione scheletro fallita: {res_gen}"

    mod = _addon_module()
    assert mod is not None, "Modulo dell'addon non disponibile per il character picker"

    # Catene IK con pole: braccia e gambe, entrambi i lati.
    catene = (("arm.L", "forearm.L", "hand.L"),
              ("arm.R", "forearm.R", "hand.R"),
              ("thigh.L", "shin.L", "foot.L"),
              ("thigh.R", "shin.R", "foot.R"))
    for catena in catene:
        mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
        _seleziona_posa(arm_obj, None, False)
        _seleziona_posa(arm_obj, catena, True)
        res_ik = bpy.ops.ctrl_def.add_ik()
        assert res_ik == {'FINISHED'}, f"add_ik fallito su {catena}: {res_ik}"
    for target in ("IK_hand.L", "IK_hand.R", "IK_foot.L", "IK_foot.R"):
        assert arm_data.bones.get(target) is not None, f"Target {target} non creato"
        assert arm_data.bones.get(target + "_pole") is not None, \
            f"Pole {target}_pole non creato"

    bpy.context.view_layer.objects.active = arm_obj
    arm_obj.select_set(True)
    assert hasattr(mod, "character_picker"), \
        "M7: funzione di modulo ctrl_def.character_picker assente"

    res = mod.character_picker(arm_obj)
    assert res == {'FINISHED'}, f"character_picker fallito: {res}"

    # Mapping gruppo -> bone pubblicato sulle Bone Collection dell'armatura.
    gruppi = {}
    for coll in arm_data.collections:
        gruppi[coll.name] = {b.name for b in arm_data.bones
                             if coll.name in (c.name for c in b.collections)}

    richiesti = ("Root", "Spine", "Braccia", "Gambe", "Faccia", "IK", "Pole")
    mancanti = [g for g in richiesti if g not in gruppi]
    assert not mancanti, \
        f"Gruppi mancanti: {mancanti} (trovati: {sorted(gruppi)})"
    for nome_gruppo in richiesti:
        assert gruppi[nome_gruppo], f"Gruppo {nome_gruppo} vuoto"

    assert "root" in gruppi["Root"], f"root assente da Root: {gruppi['Root']}"
    assert {"spine", "chest"} <= gruppi["Spine"], \
        f"Catena spine incompleta: {gruppi['Spine']}"
    assert {"arm.L", "forearm.L", "hand.L",
            "arm.R", "forearm.R", "hand.R"} <= gruppi["Braccia"], \
        f"Braccia incomplete: {gruppi['Braccia']}"
    assert {"thigh.L", "shin.L", "foot.L",
            "thigh.R", "shin.R", "foot.R"} <= gruppi["Gambe"], \
        f"Gambe incomplete: {gruppi['Gambe']}"
    assert "jaw" in gruppi["Faccia"], f"Faccia senza jaw: {gruppi['Faccia']}"
    assert {"IK_hand.L", "IK_hand.R", "IK_foot.L", "IK_foot.R"} <= gruppi["IK"], \
        f"Target IK mancanti dal gruppo IK: {gruppi['IK']}"
    assert {"IK_hand.L_pole", "IK_hand.R_pole",
            "IK_foot.L_pole", "IK_foot.R_pole"} <= gruppi["Pole"], \
        f"Pole mancanti dal gruppo Pole: {gruppi['Pole']}"

    # Mirror: ogni controller .L/.R finisce nello stesso gruppo della controparte.
    for nome_gruppo in ("Braccia", "Gambe", "IK", "Pole"):
        for nome in sorted(gruppi[nome_gruppo]):
            if nome.endswith(".L"):
                specchio = nome[:-2] + ".R"
            elif nome.endswith(".R"):
                specchio = nome[:-2] + ".L"
            else:
                continue
            assert specchio in gruppi[nome_gruppo], \
                f"Mirror rotto in {nome_gruppo}: {nome} senza {specchio}"

    bpy.ops.object.mode_set(mode='OBJECT')


def test_character_picker_keywords_it():
    # Difetto 4 del report test funzionali: il character picker classifica solo
    # con keyword inglesi e riconosce i target IK solo col prefisso "IK_".
    # Contratto atteso: le keyword italiane (braccio, gamba, mano, testa)
    # portano ai distretti giusti, "head" sta in Faccia, un target con
    # suffisso "_ik" finisce in IK (non in Gambe) e il suo pole in Pole.
    _reset()
    arm_obj, arm_data = _new_armature("RigCharacterPickerKeywordsIT")
    bpy.ops.object.mode_set(mode='EDIT')
    _add_bone(arm_data, "braccio.L", (0.5, 0.0, 1.4), (0.8, 0.0, 1.4))
    _add_bone(arm_data, "gamba.R", (-0.15, 0.0, 0.9), (-0.15, 0.0, 0.5))
    _add_bone(arm_data, "testa", (0.0, 0.0, 1.65), (0.0, 0.0, 1.85))
    _add_bone(arm_data, "mano.L", (0.8, 0.0, 1.4), (0.95, 0.0, 1.4))
    _add_bone(arm_data, "head", (0.0, 0.0, 1.85), (0.0, 0.0, 2.05))
    _add_bone(arm_data, "foot_ik.L", (0.15, 0.2, 0.05), (0.15, 0.35, 0.05))
    _add_bone(arm_data, "foot_ik.L_pole", (0.15, 0.2, 0.4), (0.15, 0.35, 0.4))
    # Nomi con separatore punto e keyword italiane dei rig avanzati: il
    # tokenizzatore deve spezzare anche "." e "radice" vale come "root".
    _add_bone(arm_data, "coscia.01.L", (0.15, 0.0, 0.9), (0.15, 0.0, 0.5))
    _add_bone(arm_data, "spine.002", (0.0, 0.0, 1.2), (0.0, 0.0, 1.4))
    _add_bone(arm_data, "collo", (0.0, 0.0, 1.55), (0.0, 0.0, 1.65))
    _add_bone(arm_data, "dito.01.R", (-0.8, 0.0, 1.4), (-0.9, 0.0, 1.4))
    _add_bone(arm_data, "radice", (0.0, 0.0, 0.0), (0.0, 0.0, 0.2))
    bpy.ops.object.mode_set(mode='OBJECT')

    mod = _addon_module()
    assert mod is not None, "Modulo dell'addon non disponibile per il character picker"
    assert hasattr(mod, "character_picker"), \
        "M7: funzione di modulo ctrl_def.character_picker assente"

    bpy.context.view_layer.objects.active = arm_obj
    arm_obj.select_set(True)
    res = mod.character_picker(arm_obj)
    assert res == {'FINISHED'}, f"character_picker fallito: {res}"

    def gruppi_di(nome):
        bone = arm_data.bones.get(nome)
        assert bone is not None, f"Bone di prova assente: {nome}"
        return {c.name for c in bone.collections}

    attesi = {
        "braccio.L": "Braccia",
        "gamba.R": "Gambe",
        "testa": "Faccia",
        "mano.L": "Braccia",
        "head": "Faccia",
        "foot_ik.L": "IK",
        "foot_ik.L_pole": "Pole",
        "coscia.01.L": "Gambe",
        "spine.002": "Spine",
        "collo": "Spine",
        "dito.01.R": "Braccia",
        "radice": "Root",
    }
    for nome, gruppo in attesi.items():
        gruppi = gruppi_di(nome)
        assert gruppo in gruppi, \
            f"{nome} non finito in {gruppo}: gruppi trovati {sorted(gruppi)}"

    # I distretti specifici non devono ricadere nel fallback della colonna.
    for nome in ("braccio.L", "mano.L", "head"):
        assert "Spine" not in gruppi_di(nome), \
            f"{nome} lasciato in Spine: {sorted(gruppi_di(nome))}"
    for nome in ("foot_ik.L",):
        assert "Gambe" not in gruppi_di(nome), \
            f"{nome} lasciato in Gambe: {sorted(gruppi_di(nome))}"

    # Idempotenza: secondo richiamo senza duplicati ne' assegnazioni cambiate.
    coll_prima = sorted(c.name for c in arm_data.collections)
    prima = {nome: gruppi_di(nome) for nome in attesi}
    res2 = mod.character_picker(arm_obj)
    assert res2 == {'FINISHED'}, f"Secondo character_picker fallito: {res2}"
    coll_dopo = sorted(c.name for c in arm_data.collections)
    assert coll_dopo == coll_prima, \
        f"Collection duplicate al secondo richiamo: {coll_prima} -> {coll_dopo}"
    for nome in attesi:
        assert gruppi_di(nome) == prima[nome], \
            f"Assegnazione cambiata al secondo richiamo per {nome}: " \
            f"{sorted(prima[nome])} -> {sorted(gruppi_di(nome))}"


def test_i18n_complete():
    """Ogni chiave letterale passata a tr("...") deve esistere in IT ed EN.

    Scansiona i sorgenti del package: se una chiave usata nel codice manca da
    _I18N[lingua], tr() restituisce la chiave grezza in UI. Il test elenca le
    mancanze per lingua e fallisce finche' restano.
    """
    mod = _addon_module()
    assert mod is not None, "Modulo dell'addon non disponibile per il test i18n"
    assert hasattr(mod, "_I18N"), "Struttura _I18N non esposta dal modulo i18n"
    diz_it = mod._I18N["it"]
    diz_en = mod._I18N["en"]

    cartella_pkg = os.path.join(_REPO_ROOT, "ctrl_def_mods")
    sorgenti = [os.path.join(_REPO_ROOT, "__init__.py")]
    sorgenti += sorted(
        os.path.join(cartella_pkg, nome)
        for nome in os.listdir(cartella_pkg)
        if nome.endswith(".py"))
    assert sorgenti, f"Nessun sorgente .py trovato in {cartella_pkg}"

    # Solo chiavi letterali: tr("panel.ik") va controllata, tr(variabile) no.
    schema_tr = re.compile(r"""\btr\(\s*(["'])([A-Za-z0-9_.\-]+)\1""")
    chiavi_usate = set()
    for percorso in sorgenti:
        with open(percorso, "r", encoding="utf-8") as file_py:
            testo = file_py.read()
        for trovato in schema_tr.finditer(testo):
            chiavi_usate.add(trovato.group(2))
    assert chiavi_usate, "Nessuna chiamata tr(\"...\") trovata nei sorgenti del package"

    mancanti_it = sorted(chiave for chiave in chiavi_usate if chiave not in diz_it)
    mancanti_en = sorted(chiave for chiave in chiavi_usate if chiave not in diz_en)
    print("I18N chiavi_usate=%d mancanti_it=%d mancanti_en=%d" % (
        len(chiavi_usate), len(mancanti_it), len(mancanti_en)))
    print("I18N mancanti IT:", mancanti_it)
    print("I18N mancanti EN:", mancanti_en)

    assert not mancanti_it, \
        ("%d chiavi usate con tr() assenti dal dizionario IT: %r" % (
            len(mancanti_it), mancanti_it))
    assert not mancanti_en, \
        ("%d chiavi usate con tr() assenti dal dizionario EN: %r" % (
            len(mancanti_en), mancanti_en))


def test_registry_hardening_and_batch():
    """Registry robusto a JSON di forma sbagliata e scrittura batch O(N).

    Un JSON valido ma non dizionario ("[]", "123", "null") o con valori non
    dizionario faceva crashare .items()/.get() in generate e remove: la
    lettura deve degradare a {} senza eccezioni. I due helper batch devono
    iscrivere e rimuovere piu' voci con una sola lettura/scrittura del JSON.
    """
    mod = _addon_module()
    assert mod is not None, "Modulo dell'addon non disponibile per il registry"
    for grezzo in ("[]", "123", "null", '{"a": 5}', "{bad"):
        _reset()
        stg = bpy.context.scene.ctrl_def_settings
        stg.parent = "CHAIN"
        stg.pipeline_mode = "DEF_CTRL"
        stg.prefix_ctrl = ""
        arm_obj, arm_data = _new_armature("RigRegistry")
        bpy.ops.object.mode_set(mode='EDIT')
        _build_chain(arm_data)
        bpy.ops.object.mode_set(mode='OBJECT')
        arm_obj["_ctrl_def_generated"] = grezzo
        assert mod._read_registry(arm_obj) == {}, \
            f"Registry {grezzo!r} non degradato a {{}}: {mod._read_registry(arm_obj)}"

        _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
        res = bpy.ops.ctrl_def.generate()
        assert res == {'FINISHED'}, \
            f"generate fallito con registry {grezzo!r}: {res}"
        assert arm_obj.mode == 'OBJECT', \
            f"generate ha lasciato l'armatura in {arm_obj.mode} con {grezzo!r}"
        assert set(mod._read_registry(arm_obj)) == {"arm.L", "forearm.L", "hand.L"}, \
            f"Registry non riscritto correttamente da generate con {grezzo!r}: " \
            f"{mod._read_registry(arm_obj)}"

        arm_obj["_ctrl_def_generated"] = grezzo
        res_remove = bpy.ops.ctrl_def.remove()
        assert res_remove == {'FINISHED'}, \
            f"remove fallito con registry {grezzo!r}: {res_remove}"
        assert arm_obj.mode == 'OBJECT', \
            f"remove ha lasciato l'armatura in {arm_obj.mode} con {grezzo!r}"
        assert mod._read_registry(arm_obj) == {}, \
            f"Registry non pulito da remove con {grezzo!r}: {mod._read_registry(arm_obj)}"
        # I DEF di partenza restano: remove tocca solo i controller registrati
        assert "DEF_arm.L" in arm_data.bones, \
            f"remove ha rimosso un DEF con registry {grezzo!r}"

    # Helper batch: iscrizione multi-voce in un colpo solo
    voci = {"x.L": {"def": "DEF_x.L"},
            "y.L": {"def": "DEF_y.L", "role": "MCH"}}
    mod._mark_generated_batch(arm_obj, voci)
    assert mod._read_registry(arm_obj) == voci, \
        f"_mark_generated_batch non ha scritto le voci attese: {mod._read_registry(arm_obj)}"
    # Il JSON salvato e' davvero un dizionario serializzato
    grezzo_su_disco = json.loads(arm_obj.get("_ctrl_def_generated", "{}"))
    assert isinstance(grezzo_su_disco, dict) and set(grezzo_su_disco) == set(voci), \
        f"JSON su disco inatteso dopo il batch: {grezzo_su_disco!r}"
    # Nessuna voce: il registro resta invariato e nessuna eccezione
    mod._mark_generated_batch(arm_obj, {})
    assert mod._read_registry(arm_obj) == voci, \
        "_mark_generated_batch con voci vuote ha alterato il registro"

    # Helper batch: rimozione multi-voce, i nomi assenti non sollevano
    mod._forget_generated_batch(arm_obj, ["x.L", "manca.L"])
    assert mod._read_registry(arm_obj) == {"y.L": voci["y.L"]}, \
        f"_forget_generated_batch ha lasciato voci inattese: {mod._read_registry(arm_obj)}"


def test_operators_hardening_complex():
    """Hardening operatori: collection vuote, check 1.1/5.1 e registry corrotto.

    Su un rig DEF_CTRL (senza ORG_/MCH_) auto_collection non deve lasciare
    collection MCH/ORG vuote, il check 1.1 non deve dare falso FAIL grazie al
    registro controller e il check 5.1 deve passare. remove, con una proprieta'
    registro corrotta, deve ripulirla a "{}" senza sollevare.
    """
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    stg.pipeline_mode = "DEF_CTRL"
    stg.prefix_ctrl = ""
    arm_obj, arm_data = _new_armature("RigHardening30")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"generate fallito sul rig DEF_CTRL: {res}"
    bpy.context.view_layer.update()

    mod = _addon_module()
    assert mod is not None, "Modulo dell'addon non disponibile"
    import importlib
    ops = importlib.import_module("ctrl_def_addon.ctrl_def_mods.ctrl_def_operators")
    assert set(mod._read_registry(arm_obj)) == {"arm.L", "forearm.L", "hand.L"}, \
        f"Registry inatteso dopo generate: {mod._read_registry(arm_obj)}"

    res_ac = bpy.ops.ctrl_def.auto_collection()
    assert res_ac == {'FINISHED'}, f"auto_collection fallito: {res_ac}"
    bpy.context.view_layer.update()

    # Nessuna collection gestita MCH/ORG deve restare vuota.
    for cname in ("MCH", "ORG"):
        coll = arm_data.collections.get(cname)
        assert coll is None or len(list(coll.bones)) > 0, \
            f"Collection {cname} vuota dopo auto_collection su rig DEF_CTRL"
    for cname in ("CTRLS", "DEF"):
        coll = arm_data.collections.get(cname)
        assert coll is not None and len(list(coll.bones)) > 0, \
            f"Collection {cname} mancante o vuota dopo auto_collection"

    # Check 1.1: DEF_ + controller registrati bastano, niente falso FAIL.
    ok11, msg11 = ops._rig_check_1_1(arm_obj, bpy.context)
    assert ok11 == "OK", f"check 1.1 in falso FAIL su rig DEF_CTRL: {msg11}"
    # Check 5.1: nessun bone fuori collection e nessuna collection vuota.
    ok51, msg51 = ops._rig_check_5_1(arm_obj, bpy.context)
    assert ok51 == "OK", f"check 5.1 fallito dopo auto_collection: {msg51}"

    # Registry corrotto: remove ripulisce la proprieta' a "{}" e non solleva.
    arm_obj["_ctrl_def_generated"] = "{bad"
    assert mod._read_registry(arm_obj) == {}, \
        "Il registry corrotto non e' stato degradato a {} in lettura"
    res_rm = bpy.ops.ctrl_def.remove()
    assert res_rm == {'FINISHED'}, f"remove fallito con registry corrotto: {res_rm}"
    assert arm_obj.mode == 'OBJECT', \
        f"remove ha lasciato l'armatura in {arm_obj.mode}"
    assert arm_obj.get("_ctrl_def_generated") == "{}", \
        f"Proprieta' registro non ripulita: {arm_obj.get('_ctrl_def_generated')!r}"
    assert mod._read_registry(arm_obj) == {}, \
        f"Registry non vuoto dopo remove: {mod._read_registry(arm_obj)}"


def test_ui_and_depsgraph_optimization():
    """Cache del registro, pulizia constraint prima di remove e draw della UI.

    La cache deve evitare il json.loads a ogni redraw restituendo copie shallow,
    invalidarsi quando il testo del registro cambia e su _write_registry.
    remove deve togliere i constraint (COPY_TRANSFORMS/IK) prima di cancellare
    i controller in Edit Mode: sono quelli che stampano i warning depsgraph
    OperationKey(BONE_DONE). Il pannello deve disegnare tutte le sezioni.
    """
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    stg.pipeline_mode = "DEF_CTRL"
    stg.prefix_ctrl = ""
    arm_obj, arm_data = _new_armature("RigUICache")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    mod = _addon_module()
    assert mod is not None, "Modulo dell'addon non disponibile"
    import importlib
    import inspect
    reg = importlib.import_module("ctrl_def_addon.ctrl_def_mods.ctrl_def_registry")
    ops = importlib.import_module("ctrl_def_addon.ctrl_def_mods.ctrl_def_operators")

    # --- 1. Micro-cache del registro -------------------------------------
    assert isinstance(reg._REGISTRY_CACHE, dict), "_REGISTRY_CACHE mancante"
    mod._mark_generated_batch(arm_obj, {"arm.L": {"def": "DEF_arm.L"}})
    reg._REGISTRY_CACHE.pop(id(arm_obj), None)
    primo = mod._read_registry(arm_obj)
    voce = reg._REGISTRY_CACHE.get(id(arm_obj))
    assert voce is not None, "_read_registry non popola la cache del registro"
    assert voce["raw"] == arm_obj.get("_ctrl_def_generated"), \
        f"La cache non conserva il testo grezzo: {voce.get('raw')!r}"
    assert voce["data"] == primo == {"arm.L": {"def": "DEF_arm.L"}}, \
        f"Cache con contenuto inatteso: {voce.get('data')!r}"
    # Copia shallow: mutare il risultato non deve corrompere la cache
    primo["sporca.L"] = {"def": "DEF_x.L"}
    secondo = mod._read_registry(arm_obj)
    assert "sporca.L" not in secondo, \
        f"La cache non e' restituita in copia shallow: {secondo!r}"
    assert set(secondo) == {"arm.L"}, f"Cache alterata dal chiamante: {secondo!r}"
    # Copia per livello: mutare il sub-dict {"def": ...} non corrompe la cache
    reg1 = mod._read_registry(arm_obj)
    reg1["arm.L"]["def"] = "MUTATO"
    assert mod._read_registry(arm_obj)["arm.L"]["def"] == "DEF_arm.L", \
        f"La cache condivide i sub-dict col chiamante: {mod._read_registry(arm_obj)!r}"
    # A parita' di testo il JSON non viene riprocessato
    chiamate = {"n": 0}
    vero_loads = reg.json.loads

    def _conta_loads(testo):
        chiamate["n"] += 1
        return vero_loads(testo)

    reg.json.loads = _conta_loads
    try:
        mod._read_registry(arm_obj)
        mod._read_registry(arm_obj)
    finally:
        reg.json.loads = vero_loads
    assert chiamate["n"] == 0, \
        f"json.loads rieseguito {chiamate['n']} volte a cache calda"
    # Testo diverso: la cache viene meno e il nuovo contenuto appare
    arm_obj["_ctrl_def_generated"] = json.dumps({"altro.L": {"def": "DEF_altro.L"}})
    assert set(mod._read_registry(arm_obj)) == {"altro.L"}, \
        "La cache non si rinnova quando il testo del registro cambia"
    # _write_registry invalida la voce
    mod._write_registry(arm_obj, {"w.L": {"def": "DEF_w.L"}})
    assert id(arm_obj) not in reg._REGISTRY_CACHE, \
        "_write_registry non invalida la cache del registro"
    assert set(mod._read_registry(arm_obj)) == {"w.L"}, \
        f"Lettura dopo _write_registry incoerente: {mod._read_registry(arm_obj)!r}"

    # --- 2. Ordine dei simboli del modulo operatori ----------------------
    percorso_ops = os.path.join(_REPO_ROOT, "ctrl_def_mods", "ctrl_def_operators.py")
    with open(percorso_ops, "r", encoding="utf-8") as file_ops:
        testo_ops = file_ops.read()
    assert testo_ops.index("_CP_GRUPPI = (") < testo_ops.index("def _rig_check_5_1("), \
        "_CP_GRUPPI deve essere definito prima di _rig_check_5_1"
    sorgente_nd = inspect.getsource(ops.naming_doctor)
    # Aggiornare il depsgraph prima di _nd_update_constraints lo farebbe
    # valutare con i subtarget ancora vecchi (warning "Failed to add relation"):
    # i constraint si riallineano prima, l'update arriva dopo.
    assert sorgente_nd.index("_nd_rename_bones(arm_obj") \
        < sorgente_nd.index("_nd_update_constraints(arm_obj") \
        < sorgente_nd.index("bpy.context.view_layer.update()"), \
        "naming_doctor deve aggiornare i constraint prima di view_layer.update()"

    # --- 3. Rig generato e vincolato -------------------------------------
    arm_obj["_ctrl_def_generated"] = "{}"
    reg._REGISTRY_CACHE.pop(id(arm_obj), None)
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"generate fallito: {res}"
    assert set(mod._read_registry(arm_obj)) == {"arm.L", "forearm.L", "hand.L"}, \
        f"Registry inatteso dopo generate: {mod._read_registry(arm_obj)!r}"
    res_bind = bpy.ops.ctrl_def.bind_actd()
    assert res_bind == {'FINISHED'}, f"bind_actd fallito: {res_bind}"
    constraints_prima = [c.name for pb in arm_obj.pose.bones for c in pb.constraints]
    assert "CTRL_DEF_COPY_TRANSFORMS" in constraints_prima, \
        f"Nessun COPY_TRANSFORMS prima di remove: {constraints_prima!r}"

    # --- 3b. Bone Collection complete fin da generate/add_ik -------------
    coll_def = arm_data.collections.get("DEF")
    assert coll_def is not None, "Collection DEF non creata da generate"
    nomi_def = {b.name for b in coll_def.bones}
    assert {"DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"} <= nomi_def, \
        f"Bone DEF non assegnati alla collection DEF: {nomi_def!r}"
    stg.ik_chain_length = 3
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    _seleziona_posa(arm_obj, ("arm.L", "forearm.L", "hand.L"), True)
    res_ik = bpy.ops.ctrl_def.add_ik()
    assert res_ik == {'FINISHED'}, f"add_ik fallito: {res_ik}"
    coll_ik = arm_data.collections.get("IK")
    assert coll_ik is not None, "Collection IK non creata da add_ik"
    assert "IK_hand.L" in {b.name for b in coll_ik.bones}, \
        f"Target IK non assegnato alla collection IK: {[b.name for b in coll_ik.bones]!r}"
    coll_ctrls = arm_data.collections.get("CTRLS")
    assert coll_ctrls is not None and \
        "IK_hand.L" in {b.name for b in coll_ctrls.bones}, \
        "add_ik ha tolto il target IK dalla collection CTRLS"
    # MCH/ORG di prova: handoff deve nasconderle e bloccare i pose bone
    for cn, nome_bone in (("MCH", "arm.L"), ("ORG", "forearm.L")):
        coll = arm_data.collections.get(cn)
        if coll is None:
            coll = arm_data.collections.new(cn)
        coll.assign(arm_data.bones[nome_bone])
    mod._ensure_armature_mode(bpy.context, arm_obj, 'OBJECT')
    res_h = bpy.ops.ctrl_def.handoff_animator()
    assert res_h == {'FINISHED'}, f"handoff_animator fallito: {res_h}"
    for cn in ("MCH", "ORG"):
        coll = arm_data.collections.get(cn)
        assert coll is not None and \
            bool(getattr(coll, "is_visible", True)) is False, \
            f"Collection {cn} non nascosta da handoff_animator"
    res_restore = bpy.ops.ctrl_def.restore_rigger()
    assert res_restore == {'FINISHED'}, f"restore_rigger fallito: {res_restore}"
    assert hasattr(bpy.ops.ctrl_def, "character_picker"), \
        "Operatore ctrl_def.character_picker non registrato"
    res_cp = bpy.ops.ctrl_def.character_picker()
    assert res_cp == {'FINISHED'}, f"character_picker fallito: {res_cp}"

    # --- 4. Draw completo del pannello -----------------------------------
    registro = {"labels": [], "props": [], "operators": [], "panels": []}

    class _SegnapostoOperatore:
        """Valore di ritorno di operator(): serve solo l'attributo url."""

    class _FakeLayout:
        """UILayout finto che registra le chiamate del draw (headless)."""

        def __init__(self):
            self.scale_y = 1.0

        def label(self, text="", icon="NONE"):
            registro["labels"].append(text)

        def prop(self, data, name, text="", slider=False):
            registro["props"].append(name)

        def operator(self, idname, text="", icon="NONE"):
            registro["operators"].append(idname)
            return _SegnapostoOperatore()

        def row(self, align=False):
            return _FakeLayout()

        def column(self, align=False):
            return _FakeLayout()

        def box(self):
            return _FakeLayout()

        def panel(self, chiave, default_closed=False):
            registro["panels"].append(chiave)
            return (_FakeLayout(), _FakeLayout())

    def _disegna():
        for chiave in ("labels", "props", "operators", "panels"):
            registro[chiave] = []
        finto = type("FintoPanel", (), {"layout": _FakeLayout()})()
        mod.CTRLDEF_PT_panel.draw(finto, bpy.context)
        if hasattr(mod, "CTRLDEF_PT_constraints"):
            mod.CTRLDEF_PT_constraints.draw(finto, bpy.context)

    _disegna()
    for chiave in ("sec.setup", "sec.controller", "sec.advanced", "sec.guide"):
        assert chiave in registro["panels"], \
            f"Sezione {chiave} non disegnata dal pannello: {registro['panels']!r}"
    assert mod.tr("panel.stats") in registro["labels"], \
        f"Riga di stato non disegnata: {registro['labels']!r}"
    attesa = mod.tr("stats.line") % (3, 3)
    assert attesa in registro["labels"], \
        f"Conteggi non disegnati: atteso {attesa!r} in {registro['labels']!r}"
    for idname in ("ctrl_def.generate", "ctrl_def.bind_actd",
                   "ctrl_def.auto_collection", "ctrl_def.handoff_animator",
                   "ctrl_def.restore_rigger", "ctrl_def.add_ik",
                   "ctrl_def.snap_ik_to_fk", "ctrl_def.bake_ik_to_fk",
                   "ctrl_def.set_ik_target_space", "ctrl_def.diagnose",
                   "ctrl_def.rig_score", "ctrl_def.manifest",
                   "ctrl_def.manifest_diff", "ctrl_def.remap",
                   "ctrl_def.naming_doctor", "ctrl_def.remove"):
        assert idname in registro["operators"], \
            f"Operatore {idname} non disegnato: {registro['operators']!r}"
    assert "ik_target_space" in registro["props"], \
        f"Prop ik_target_space non disegnata: {registro['props']!r}"
    # L'origine del pole target compare solo con ik_create_pole attivo
    stg.ik_create_pole = False
    _disegna()
    assert "ik_pole_source" not in registro["props"], \
        "ik_pole_source disegnata con ik_create_pole disattivo"
    stg.ik_create_pole = True
    _disegna()
    assert "ik_pole_source" in registro["props"], \
        f"ik_pole_source non disegnata con ik_create_pole attivo: {registro['props']!r}"
    stg.ik_create_pole = False

    # --- 4b. _purge_unused_shapes rimuove anche la Mesh orfana -----------
    mesh_orfana = bpy.data.meshes.new("CTRL_DEF_SHAPE_purge")
    obj_orfano = bpy.data.objects.new("CTRL_DEF_SHAPE_purge", mesh_orfana)
    bpy.context.scene.collection.objects.link(obj_orfano)
    nome_mesh_orfana = mesh_orfana.name
    nome_obj_orfano = obj_orfano.name
    assert mesh_orfana.users == 1, \
        f"Mesh di prova gia' condivisa: users={mesh_orfana.users}"
    ops._purge_unused_shapes(arm_obj)
    assert bpy.data.objects.get(nome_obj_orfano) is None, \
        "_purge_unused_shapes non ha rimosso l'oggetto widget inutilizzato"
    assert bpy.data.meshes.get(nome_mesh_orfana) is None, \
        "_purge_unused_shapes ha lasciato orfana in bpy.data.meshes la Mesh " \
        f"del widget {nome_mesh_orfana}"

    # --- 5. remove: constraint tolti prima della cancellazione dei bone ---
    osservato = {}
    originale_remove_bones = ops._remove_registered_bones

    def _spia_remove_bones(arm_arg, data_arg):
        osservato["constraints"] = [c.name for pb in arm_arg.pose.bones
                                    for c in pb.constraints]
        osservato["bone_prima"] = set(b.name for b in arm_arg.data.bones)
        return originale_remove_bones(arm_arg, data_arg)

    ops._remove_registered_bones = _spia_remove_bones
    try:
        res_rm = bpy.ops.ctrl_def.remove()
    finally:
        ops._remove_registered_bones = originale_remove_bones
    assert res_rm == {'FINISHED'}, f"remove fallito: {res_rm}"
    assert osservato["constraints"] == [], (
        "remove entra in Edit Mode con constraint ancora attivi "
        f"(warning depsgraph BONE_DONE): {osservato['constraints']!r}")
    assert {"arm.L", "forearm.L", "hand.L"} <= osservato["bone_prima"], \
        "La spia non ha visto i controller registrati prima della rimozione"
    bpy.context.view_layer.update()
    assert mod._read_registry(arm_obj) == {}, \
        f"Registry non vuoto dopo remove: {mod._read_registry(arm_obj)!r}"
    for pbone in arm_obj.pose.bones:
        for con in pbone.constraints:
            assert getattr(con, "name", "") not in (
                "CTRL_DEF_COPY_TRANSFORMS", "CTRL_DEF_IK"), \
                f"Constraint {con.name} superstite su {pbone.name}"
            assert getattr(con, "subtarget", "") not in (
                "arm.L", "forearm.L", "hand.L", "IK_arm.L", "IK_forearm.L",
                "IK_hand.L"), f"Constraint verso bone rimosso su {pbone.name}"
    assert "DEF_arm.L" in arm_data.bones, "remove ha toccato i DEF di partenza"

    # --- 6. remove: le collection gestite rimaste vuote spariscono -------
    for cn in ("CTRLS", "IK", "MCH", "ORG"):
        assert arm_data.collections.get(cn) is None, \
            f"Collection {cn} vuota superstite dopo remove"


def test_all_pipeline_and_parent_modes():
    """Matrice completa pipeline_mode x parent: nessuna collection vuota.

    Per ognuna delle 6 pipeline e dei 5 parenting si genera un controller per
    ogni bone sorgente e si verifica che ogni collection gestita nata dalla
    generazione contenga almeno un bone: in particolare non deve mai restare
    una "DEF" vuota sulle pipeline MCH_ORG e ORG_CTRL. Poi remove deve lasciare
    registro vuoto, zero controller registrati e zero collection gestite vuote.
    """
    _reset()
    mod = _addon_module()
    modi = ("DEF_CTRL", "DEF_MCH_CTRL", "DEF_ORG_MCH_CTRL",
            "MCH_ORG", "ORG_CTRL", "CUSTOM")
    genitori = ("CHAIN", "BONE", "ROOT", "NONE", "DEF")
    gestite = ("CTRLS", "IK", "DEF", "MCH", "ORG")
    # Attese esplicite per pipeline (numero di controller registrati, bone
    # collection nate): non si chiama _pipeline_steps, altrimenti il test
    # ripeterebbe il codice di produzione invece di verificarlo. Con i due
    # bone sorgente della matrice ogni step registra due controller. La
    # collection dei bone sorgente segue il prefisso della modalita': su
    # MCH_ORG i due sorgente finiscono in "MCH" e i due generati in "ORG",
    # su ORG_CTRL i sorgente in "ORG" e i controller in "CTRLS".
    attese_per_mode = {
        "DEF_CTRL": (2, ("DEF", "CTRLS")),
        "DEF_MCH_CTRL": (4, ("DEF", "MCH", "CTRLS")),
        "DEF_ORG_MCH_CTRL": (6, ("DEF", "ORG", "MCH", "CTRLS")),
        "MCH_ORG": (2, ("MCH", "ORG")),
        "ORG_CTRL": (2, ("ORG", "CTRLS")),
        "CUSTOM": (2, ("DEF", "CTRLS")),
    }
    for modo in modi:
        for genitore in genitori:
            _reset()
            stg = bpy.context.scene.ctrl_def_settings
            stg.pipeline_mode = modo
            stg.parent = genitore
            if modo == "CUSTOM":
                # CUSTOM non tocca i prefissi: si impostano a mano
                stg.prefix_def = "DEF_"
                stg.prefix_ctrl = ""
            prefix_def = stg.prefix_def
            etichetta = "%s/%s" % (modo, genitore)
            arm_obj, arm_data = _new_armature("RigMatrice")
            bpy.ops.object.mode_set(mode='EDIT')
            _add_bone(arm_data, prefix_def + "upper",
                      (0.0, 0.0, 1.0), (0.0, 0.0, 1.5))
            _add_bone(arm_data, prefix_def + "lower",
                      (0.0, 0.0, 1.5), (0.0, 0.0, 2.0), prefix_def + "upper")
            bpy.ops.object.mode_set(mode='OBJECT')
            sorgenti = (prefix_def + "upper", prefix_def + "lower")
            _seleziona_def(arm_obj, sorgenti)
            res = bpy.ops.ctrl_def.generate()
            assert res == {'FINISHED'}, f"generate fallito su {etichetta}: {res}"

            attesi, colls_attese = attese_per_mode[modo]
            data = mod._read_registry(arm_obj)
            assert len(data) == attesi, \
                f"{etichetta}: attesi {attesi} controller, trovati {len(data)}"
            for nome_coll in colls_attese:
                coll = arm_data.collections.get(nome_coll)
                assert coll is not None, \
                    f"{etichetta}: collection attesa {nome_coll} mai creata"
                assert len(coll.bones) > 0, \
                    f"{etichetta}: collection gestita vuota {nome_coll}"
            assert set(arm_data.collections.keys()) == set(colls_attese), \
                f"{etichetta}: collection create {sorted(arm_data.collections.keys())}" \
                f" invece di {sorted(colls_attese)}"
            for nome_src in sorgenti:
                assert arm_data.bones.get(nome_src) is not None, \
                    f"{etichetta}: bone sorgente {nome_src} perso da generate"

            if genitore == "ROOT" and modo in ("DEF_MCH_CTRL", "DEF_ORG_MCH_CTRL"):
                # Ogni layer ha la propria radice indipendente: agganciare il
                # genitore ROOT al DEF_root chiude un Dependency Cycle quando
                # bind_actd vincola DEF_root a MCH_root/ORG_root.
                radici = {
                    "DEF_MCH_CTRL": ("MCH_upper", "upper"),
                    "DEF_ORG_MCH_CTRL": ("ORG_upper", "MCH_upper", "upper"),
                }[modo]
                for nome_radice in radici:
                    bone_radice = arm_data.bones.get(nome_radice)
                    assert bone_radice is not None, \
                        f"{etichetta}: radice {nome_radice} mai generata"
                    assert bone_radice.parent is None, \
                        f"{etichetta}: radice {nome_radice} agganciata a " \
                        f"{bone_radice.parent.name} (ciclo con DEF_root)"

            res_rim = bpy.ops.ctrl_def.remove()
            assert res_rim == {'FINISHED'}, \
                f"remove fallito su {etichetta}: {res_rim}"
            assert mod._read_registry(arm_obj) == {}, \
                f"{etichetta}: registro non svuotato dopo remove"
            for nome_ctrl in data:
                assert arm_data.bones.get(nome_ctrl) is None, \
                    f"{etichetta}: controller {nome_ctrl} superstite dopo remove"
            for nome_coll in gestite:
                coll = arm_data.collections.get(nome_coll)
                if coll is None:
                    continue
                assert len(coll.bones) > 0, \
                    f"{etichetta}: collection gestita vuota superstite {nome_coll}"
            for nome_src in sorgenti:
                assert arm_data.bones.get(nome_src) is not None, \
                    f"{etichetta}: remove ha toccato il bone sorgente {nome_src}"


def test_export_json_csv_and_user_presets_roundtrip():
    """Preset utente v0.5 e export mappa dopo cancellazione manuale.

    Il preset deve serializzare e ripristinare anche ik_pole_source,
    ik_target_space e ik_chain_length; un JSON non-dict va rifiutato con
    CANCELLED e un enum obsoleto va saltato senza far fallire il caricamento.
    export_json/export_csv devono potato il registro (controller cancellato a
    mano in Edit Mode) prima di scrivere.
    """
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    cartella = tempfile.mkdtemp(prefix="ctrl_def_preset_v05_")
    percorso = os.path.join(cartella, "preset_v05.json")
    valori = {
        "pipeline_mode": "DEF_ORG_MCH_CTRL",
        "widget_name": "Sphere",
        "scale": 1.3,
        "parent": "BONE",
        "mirror": True,
        "lock_mch_org": False,
        "ik_align_world_y": False,
        "ik_create_pole": True,
        "ik_chain_length": 5,
        "ik_pole_source": "MESH",
        "ik_target_space": "OBJECT",
    }
    for chiave, valore in valori.items():
        setattr(stg, chiave, valore)
    res_save = bpy.ops.ctrl_def.save_preset(filepath=percorso)
    assert res_save == {'FINISHED'}, f"save_preset fallito: {res_save}"
    with open(percorso, "r", encoding="utf-8") as file_preset:
        salvato = json.load(file_preset)
    for chiave in ("ik_pole_source", "ik_target_space", "ik_chain_length",
                   "pipeline_mode"):
        assert chiave in salvato, \
            f"save_preset non serializza {chiave}: {sorted(salvato)}"

    # Azzera tutto e ricarica: ogni impostazione deve tornare com'era
    stg.widget_name = "Circle"
    stg.scale = 0.5
    stg.parent = "CHAIN"
    stg.mirror = False
    stg.lock_mch_org = True
    stg.ik_align_world_y = True
    stg.ik_create_pole = False
    stg.ik_chain_length = 1
    stg.ik_pole_source = "BONE"
    stg.ik_target_space = "WORLD"
    stg.pipeline_mode = "DEF_CTRL"
    res_load = bpy.ops.ctrl_def.load_preset(filepath=percorso)
    assert res_load == {'FINISHED'}, f"load_preset fallito: {res_load}"
    assert stg.widget_name == "Sphere", \
        f"widget_name non ripristinato: {stg.widget_name!r}"
    assert abs(stg.scale - 1.3) < 1e-4, f"scale non ripristinata: {stg.scale}"
    assert stg.parent == "BONE", f"parent non ripristinato: {stg.parent!r}"
    assert stg.mirror is True, f"mirror non ripristinato: {stg.mirror}"
    assert stg.lock_mch_org is False, f"lock_mch_org non ripristinato: {stg.lock_mch_org}"
    assert stg.ik_align_world_y is False, \
        f"ik_align_world_y non ripristinato: {stg.ik_align_world_y}"
    assert stg.ik_create_pole is True, \
        f"ik_create_pole non ripristinato: {stg.ik_create_pole}"
    assert stg.ik_chain_length == 5, \
        f"ik_chain_length non ripristinato: {stg.ik_chain_length}"
    assert stg.ik_pole_source == "MESH", \
        f"ik_pole_source non ripristinato: {stg.ik_pole_source!r}"
    assert stg.ik_target_space == "OBJECT", \
        f"ik_target_space non ripristinato: {stg.ik_target_space!r}"
    assert stg.pipeline_mode == "DEF_ORG_MCH_CTRL", \
        f"pipeline_mode non ripristinato: {stg.pipeline_mode!r}"

    # Enum obsoleto nel JSON: saltato, il resto del preset si applica
    percorso_invalido = os.path.join(cartella, "preset_invalido.json")
    with open(percorso_invalido, "w", encoding="utf-8") as file_inv:
        json.dump({"widget_name": "Cube",
                   "parent": "ENUM_OBSOLETO",
                   "ik_target_space": "PIANETA_X",
                   "ik_chain_length": 4}, file_inv)
    stg.parent = "ROOT"
    stg.ik_target_space = "LOCAL"
    res_inv = bpy.ops.ctrl_def.load_preset(filepath=percorso_invalido)
    assert res_inv == {'FINISHED'}, \
        f"load_preset con enum invalido non deve fallire: {res_inv}"
    assert stg.widget_name == "Cube", \
        f"valore valido non applicato accanto a un enum invalido: {stg.widget_name!r}"
    assert stg.ik_chain_length == 4, \
        f"ik_chain_length valido non applicato: {stg.ik_chain_length}"
    assert stg.parent == "ROOT", \
        f"enum invalido ha sporcato parent: {stg.parent!r}"
    assert stg.ik_target_space == "LOCAL", \
        f"enum invalido ha sporcato ik_target_space: {stg.ik_target_space!r}"

    # JSON non-dict: CANCELLED, nessuna impostazione toccata
    percorso_lista = os.path.join(cartella, "preset_lista.json")
    with open(percorso_lista, "w", encoding="utf-8") as file_lista:
        json.dump(["widget_name", "scale"], file_lista)
    prima = (stg.widget_name, stg.scale, stg.parent)
    # Il rifiuto e' un WARNING: bpy.ops restituisce CANCELLED, nessuna eccezione
    res_lista = bpy.ops.ctrl_def.load_preset(filepath=percorso_lista)
    assert res_lista == {'CANCELLED'}, \
        f"load_preset di un JSON non-dict: {res_lista} invece di {{'CANCELLED'}}"
    assert (stg.widget_name, stg.scale, stg.parent) == prima, \
        "load_preset ha applicato un JSON non-dict"

    # Export mappa dopo cancellazione manuale di un controller in Edit Mode
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.pipeline_mode = "DEF_CTRL"
    stg.prefix_def = "DEF_"
    stg.prefix_ctrl = ""
    stg.parent = "CHAIN"
    arm_obj, arm_data = _new_armature("RigExportPotato")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res_gen = bpy.ops.ctrl_def.generate()
    assert res_gen == {'FINISHED'}, f"Generazione fallita: {res_gen}"
    mod = _addon_module()
    assert "forearm.L" in mod._read_registry(arm_obj), \
        "Il controller forearm.L non e' registrato da generate"
    # Il registro resta stale finche' export non lo pota
    bpy.ops.object.mode_set(mode='EDIT')
    ebone = arm_data.edit_bones.get("forearm.L")
    assert ebone is not None, "Controller forearm.L assente prima della cancellazione"
    arm_data.edit_bones.remove(ebone)
    bpy.ops.object.mode_set(mode='OBJECT')
    assert "forearm.L" in mod._read_registry(arm_obj), \
        "La voce stale deve essere ancora nel registro prima dell'export"

    percorso_json = os.path.join(cartella, "mapping.json")
    res_json = bpy.ops.ctrl_def.export_json(filepath=percorso_json)
    assert res_json == {'FINISHED'}, f"export_json fallito: {res_json}"
    with open(percorso_json, "r", encoding="utf-8") as file_json:
        contenuto = json.load(file_json)
    assert set(contenuto["mapping"].keys()) == {"arm.L", "hand.L"}, \
        f"export_json non ha potato il registro: {sorted(contenuto['mapping'])}"
    assert "forearm.L" not in mod._read_registry(arm_obj), \
        "export_json non ha potato il registro sull'armatura"

    percorso_csv = os.path.join(cartella, "mapping.csv")
    res_csv = bpy.ops.ctrl_def.export_csv(filepath=percorso_csv)
    assert res_csv == {'FINISHED'}, f"export_csv fallito: {res_csv}"
    with open(percorso_csv, "r", encoding="utf-8") as file_csv:
        testo_csv = file_csv.read()
    assert "arm.L" in testo_csv and "hand.L" in testo_csv, \
        f"export_csv non contiene i controller sopravvissuti: {testo_csv!r}"
    assert "forearm.L" not in testo_csv, \
        f"export_csv contiene il controller cancellato: {testo_csv!r}"


def test_diagnose_preflight_edge_cases():
    """Diagnostica Pre-Flight: lunghezza zero, mirror orfano, collisione, rig pulito."""
    _reset()
    mod = _addon_module()
    assert callable(getattr(mod, "_diagnose_def_selection", None)), \
        "Helper _diagnose_def_selection mancante o non chiamabile nel modulo"

    # 1) Bone DEF di lunghezza < 1e-6: segnalato in Edit Mode, dove Blender
    # conserva la lunghezza esatta (in Object Mode la normalizza a ~2e-6)
    arm_obj, arm_data = _new_armature("RigDiagZeroLength")
    bpy.ops.object.mode_set(mode='EDIT')
    _add_bone(arm_data, "DEF_zero", (0.0, 0.0, 1.0), (0.0, 0.0, 1.0))
    _add_bone(arm_data, "DEF_sano", (0.0, 0.0, 2.0), (0.0, 0.0, 2.5))
    stg = bpy.context.scene.ctrl_def_settings
    diag = mod._diagnose_def_selection(arm_obj, stg)
    assert diag["zero_length"] == ["DEF_zero"], \
        f"Bone di lunghezza zero non segnalato: {diag}"
    res = bpy.ops.ctrl_def.diagnose()
    assert res == {'FINISHED'}, f"ctrl_def.diagnose fallito: {res}"
    salvata = json.loads(arm_obj["_ctrl_def_last_diagnosis"])
    assert salvata["zero_length"] == ["DEF_zero"], \
        f"Riepilogo JSON senza la lunghezza zero: {salvata}"
    bpy.ops.object.mode_set(mode='OBJECT')

    # 2) mirror attivo con .L senza .R: segnalata solo la controparte assente
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.mirror = True
    arm_obj, arm_data = _new_armature("RigDiagMirrorOrfano")
    bpy.ops.object.mode_set(mode='EDIT')
    _add_bone(arm_data, "DEF_arm.L", (0.0, 0.0, 1.0), (0.0, 0.0, 1.5))
    bpy.ops.object.mode_set(mode='OBJECT')
    diag = mod._diagnose_def_selection(arm_obj, stg)
    assert diag["missing_mirror"] == ["DEF_arm.R"], \
        f"Controparte mancante attesa ['DEF_arm.R'], trovata {diag['missing_mirror']}"
    assert diag["zero_length"] == [], f"zero_length inatteso: {diag}"

    # 3) Collisione con bone non-DEF esistente e parent="DEF"
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.mirror = False
    stg.parent = "DEF"
    arm_obj, arm_data = _new_armature("RigDiagCollisioneEdge")
    bpy.ops.object.mode_set(mode='EDIT')
    _add_bone(arm_data, "DEF_arm.L", (0.0, 0.0, 1.0), (0.0, 0.0, 1.5))
    _add_bone(arm_data, "arm.L", (0.0, 0.0, 2.0), (0.0, 0.0, 2.5))
    bpy.ops.object.mode_set(mode='OBJECT')
    diag = mod._diagnose_def_selection(arm_obj, stg)
    assert diag["name_collisions"] == ["arm.L"], \
        f"Collisione attesa ['arm.L'], trovata {diag['name_collisions']}"
    assert diag["parent_def_cycle"] is True, \
        f"parent='DEF' non segnalato: {diag}"
    res = bpy.ops.ctrl_def.diagnose()
    assert res == {'FINISHED'}, f"ctrl_def.diagnose fallito con parent DEF: {res}"
    salvata = json.loads(arm_obj["_ctrl_def_last_diagnosis"])
    assert salvata["parent_def_cycle"] is True, \
        f"Riepilogo JSON senza parent_def_cycle: {salvata}"
    assert salvata["name_collisions"] == ["arm.L"], \
        f"Riepilogo JSON senza la collisione attesa: {salvata}"

    # 4) Rig pulito: diagnosi vuota, quindi il report e' msg.diag_ok
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.mirror = False
    stg.parent = "CHAIN"
    arm_obj, arm_data = _new_armature("RigDiagPulitaEdge")
    bpy.ops.object.mode_set(mode='EDIT')
    _add_bone(arm_data, "DEF_arm.L", (0.0, 0.0, 1.0), (0.0, 0.0, 1.5))
    _add_bone(arm_data, "DEF_arm.R", (0.0, 0.0, -1.0), (0.0, 0.0, -1.5))
    bpy.ops.object.mode_set(mode='OBJECT')
    res = bpy.ops.ctrl_def.diagnose()
    assert res == {'FINISHED'}, f"ctrl_def.diagnose fallito su rig pulito: {res}"
    salvata = json.loads(arm_obj["_ctrl_def_last_diagnosis"])
    assert salvata == {"zero_length": [], "missing_mirror": [],
                       "name_collisions": [], "parent_def_cycle": False,
                       "rig_check": {"constraint_on_root": [],
                                     "missing_driver": [],
                                     "missing_switch": [],
                                     "orphan_poles": []}}, \
        f"Rig pulito con problemi segnalati (nessun msg.diag_ok): {salvata}"


def _mod_operatori():
    """Modulo ctrl_def_operators gia' caricato dall'addon (funzioni pure)."""
    mod = _addon_module()
    nome_mod = mod.__package__ + ".ctrl_def_mods.ctrl_def_operators"
    operatori = sys.modules.get(nome_mod)
    if operatori is None:
        operatori = importlib.import_module(nome_mod)
    return operatori


def _rig_con_ik_legacy(nome):
    """Rig con pattern legacy <= 0.5.2: target IK + CTRL_DEF_IK sul root.

    Catena DEF_arm.L -> DEF_forearm.L -> DEF_hand.L, controller generati con
    parent=CHAIN, vincolo IK aggiunto a mano sul pose bone 'arm.L'.
    """
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    arm_obj, arm_data = _new_armature(nome)
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Generazione catena fallita: {res}"
    bpy.ops.object.mode_set(mode='EDIT')
    eb = arm_data.edit_bones.new("IK_hand.L")
    eb.head = Vector((0.0, 0.5, 2.2))
    eb.tail = Vector((0.0, 1.0, 2.2))
    eb.use_deform = False
    bpy.ops.object.mode_set(mode='POSE')
    pb_root = arm_obj.pose.bones["arm.L"]
    con = pb_root.constraints.new('IK')
    con.name = "CTRL_DEF_IK"
    con.target = arm_obj
    con.subtarget = "IK_hand.L"
    con.chain_count = 3
    bpy.context.view_layer.update()
    return arm_obj


def test_rig_check_legacy_constraint_on_root():
    # V1 ciclo v1.0.0: rig costruito a mano con il pattern legacy (CTRL_DEF_IK
    # sul root della catena, eredita <= 0.5.2) -> rig_check lo rileva.
    arm_obj = _rig_con_ik_legacy("RigCheckLegacy")
    mod = _mod_operatori()
    finding = mod._rig_check_findings(arm_obj)
    assert "arm.L" in finding["constraint_on_root"], \
        f"Constraint legacy sul root non rilevato: {finding}"
    assert "hand.L" not in finding["constraint_on_root"], \
        f"La punta e' stata segnalata per errore: {finding}"
    # Il pattern legacy e' anche senza driver e senza switch: entrambe le
    # liste devono nominare il root, non la punta.
    assert finding["missing_driver"] == ["arm.L"], \
        f"Driver mancante non rilevato: {finding}"
    assert finding["missing_switch"] == ["arm.L"], \
        f"Switch mancante non rilevato: {finding}"
    assert finding["orphan_poles"] == [], f"Pole orfani inattesi: {finding}"
    # L'operatore e' di sola lettura e salva il report JSON sull'armatura
    res = bpy.ops.ctrl_def.rig_check()
    assert res == {'FINISHED'}, f"ctrl_def.rig_check fallito: {res}"
    salvato = json.loads(arm_obj["_ctrl_def_last_rig_check"])
    assert "arm.L" in salvato["constraint_on_root"], \
        f"Report JSON senza il root legacy: {salvato}"
    # il rig non e' stato toccato: il vincolo resta su arm.L
    assert arm_obj.pose.bones["arm.L"].constraints.get("CTRL_DEF_IK") is not None, \
        "rig_check ha spostato il vincolo (deve essere di sola lettura)"


def test_rig_check_driver_switch_mancanti():
    # V1: rig 0.6.0 con due catene ma driver/switch solo sulla prima
    # (regressione pre-fix multi-catena) -> rig_check rileva solo la seconda.
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    stg.ik_chain_length = 3
    arm_obj, arm_data = _new_armature("RigCheckDueCatene")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    ebs = arm_data.edit_bones
    leg = [("DEF_thigh.L", (0, 0.5, 0.0), (0, 0.5, -0.5)),
           ("DEF_shin.L", (0, 0.5, -0.5), (0, 0.5, -1.0)),
           ("DEF_foot.L", (0, 0.5, -1.0), (0.4, 0.5, -1.0))]
    padre = None
    for n, h, t in leg:
        eb = ebs.new(n)
        eb.head = Vector(h)
        eb.tail = Vector(t)
        eb.use_connect = False
        if padre is not None:
            eb.parent = padre
        padre = eb
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L",
                             "DEF_thigh.L", "DEF_shin.L", "DEF_foot.L"))
    assert bpy.ops.ctrl_def.generate() == {'FINISHED'}, "generate fallito"
    mod = _addon_module()
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    _seleziona_posa(arm_obj, None, False)
    _seleziona_posa(arm_obj, ("hand.L", "foot.L"), True)
    bpy.context.view_layer.update()
    assert bpy.ops.ctrl_def.add_ik() == {'FINISHED'}, "add_ik fallito"
    assert bpy.ops.ctrl_def.apply_ik_fk() == {'FINISHED'}, "apply_ik_fk fallito"
    # si toglie driver e switch alla seconda catena: simula un rig 0.6.0
    # generato prima del fix multi-catena
    percorso = 'pose.bones["foot.L"].constraints["CTRL_DEF_IK"].influence'
    assert arm_obj.driver_remove(percorso), "driver della seconda catena assente"
    del arm_obj.pose.bones["IK_foot.L"]["ik_fk"]
    operatori = _mod_operatori()
    finding = operatori._rig_check_findings(arm_obj)
    assert finding["missing_driver"] == ["foot.L"], \
        f"Driver mancante atteso solo su foot.L: {finding}"
    assert finding["missing_switch"] == ["foot.L"], \
        f"Switch mancante atteso solo su foot.L: {finding}"
    assert finding["constraint_on_root"] == [], \
        f"Catene corrette segnalate per errore: {finding}"


def test_rig_check_pole_orfano():
    # V1: pole target mai referenziato da un vincolo CTRL_DEF_IK (o subtarget
    # pendente verso un bone inesistente) -> rig_check lo rileva.
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    stg.ik_create_pole = True
    arm_obj, arm_data = _new_armature("RigCheckPole")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    assert bpy.ops.ctrl_def.generate() == {'FINISHED'}, "generate fallito"
    mod = _addon_module()
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    _seleziona_posa(arm_obj, None, False)
    _seleziona_posa(arm_obj, ("hand.L",), True)
    bpy.context.view_layer.update()
    assert bpy.ops.ctrl_def.add_ik() == {'FINISHED'}, "add_ik fallito"
    con = arm_obj.pose.bones["hand.L"].constraints.get("CTRL_DEF_IK")
    assert con is not None, "CTRL_DEF_IK assente su hand.L"
    assert con.pole_subtarget == "IK_hand.L_pole", \
        f"Pole subtarget inatteso: {con.pole_subtarget!r}"
    operatori = _mod_operatori()
    finding = operatori._rig_check_findings(arm_obj)
    assert finding["orphan_poles"] == [], \
        f"Pole referenziato segnalato per errore: {finding}"
    # il pole viene staccato dal vincolo: il bone resta senza referenze
    con.pole_subtarget = ""
    con.pole_target = None
    finding = operatori._rig_check_findings(arm_obj)
    assert "IK_hand.L_pole" in finding["orphan_poles"], \
        f"Pole orfano non rilevato: {finding}"
    # pole_subtarget pendente: punta a un bone inesistente
    con.pole_target = arm_obj
    con.pole_subtarget = "IK_pazzo_pole"
    finding = operatori._rig_check_findings(arm_obj)
    assert "IK_pazzo_pole" in finding["orphan_poles"], \
        f"Pole subtarget pendente non rilevato: {finding}"


def test_rig_check_migrate_roundtrip():
    # V1: migrazione idempotente. Legacy (constraint sul root, nessun driver,
    # nessuno switch) -> migrate sposta il vincolo sulla punta preservando
    # target/subtarget/chain_count/influence, ricrea driver e switch, e una
    # seconda migrate non tocca nulla. rig_check dopo migrate: pulito.
    arm_obj = _rig_con_ik_legacy("RigCheckMigra")
    con_root = arm_obj.pose.bones["arm.L"].constraints["CTRL_DEF_IK"]
    con_root.influence = 0.42
    operatori = _mod_operatori()
    report = operatori._rig_check_migrate(arm_obj)
    assert report["moved"] == ["arm.L"], f"Vincolo non spostato: {report}"
    assert len(report["drivers_added"]) == 1, f"Driver non ricreato: {report}"
    assert len(report["switches_added"]) == 1, f"Switch non ricreato: {report}"
    # il vincolo ora vive sulla punta, con le proprieta' preservate
    assert arm_obj.pose.bones["arm.L"].constraints.get("CTRL_DEF_IK") is None, \
        "Il vincolo legacy e' rimasto sul root"
    con = arm_obj.pose.bones["hand.L"].constraints.get("CTRL_DEF_IK")
    assert con is not None, "Vincolo non presente sulla punta dopo migrate"
    assert con.subtarget == "IK_hand.L", f"Subtarget perso: {con.subtarget!r}"
    assert con.target == arm_obj, "Target perso durante la migrazione"
    assert con.chain_count == 3, f"chain_count perso: {con.chain_count}"
    assert abs(con.influence - 0.42) < 1e-6, \
        f"influence non preservata: {con.influence}"
    # driver e switch ricreati con la logica di apply_ik_fk
    percorso = 'pose.bones["hand.L"].constraints["CTRL_DEF_IK"].influence'
    fcs = [fc for fc in arm_obj.animation_data.drivers
           if fc.data_path == percorso]
    assert len(fcs) == 1, f"Driver atteso solo sulla punta: {len(fcs)}"
    pb_ik = arm_obj.pose.bones.get("IK_hand.L")
    assert pb_ik is not None and "ik_fk" in pb_ik, \
        "Custom property ik_fk mancante sul target IK"
    # rig_check dopo migrate: zero finding migrabili
    finding = operatori._rig_check_findings(arm_obj)
    assert finding["constraint_on_root"] == [], \
        f"constraint_on_root ancora presente dopo migrate: {finding}"
    assert finding["missing_driver"] == [], \
        f"missing_driver ancora presente dopo migrate: {finding}"
    assert finding["missing_switch"] == [], \
        f"missing_switch ancora presente dopo migrate: {finding}"
    # idempotenza: la seconda migrate non modifica nulla
    report2 = operatori._rig_check_migrate(arm_obj)
    assert report2["moved"] == [], f"Seconda migrate ha spostato: {report2}"
    assert report2["drivers_added"] == [], \
        f"Seconda migrate ha aggiunto driver: {report2}"
    assert report2["switches_added"] == [], \
        f"Seconda migrate ha aggiunto switch: {report2}"
    n = sum(1 for fc in arm_obj.animation_data.drivers
            if "influence" in fc.data_path)
    assert n == 1, f"Driver duplicati dopo la seconda migrate: {n}"
    # l'operatore espone la migrazione e ne salva il report
    arm_obj.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj
    res = bpy.ops.ctrl_def.rig_migrate()
    assert res == {'FINISHED'}, f"ctrl_def.rig_migrate fallito: {res}"
    salvato = json.loads(arm_obj["_ctrl_def_last_rig_migrate"])
    assert salvato["moved"] == [], f"Report operatore non idempotente: {salvato}"


def test_diagnose_includes_rig_check():
    # V1: ctrl_def.diagnose include la sezione dedicata rig_check, con le
    # stesse chiavi dell'operatore ctrl_def.rig_check.
    arm_obj = _rig_con_ik_legacy("RigDiagRigCheck")
    res = bpy.ops.ctrl_def.diagnose()
    assert res == {'FINISHED'}, f"ctrl_def.diagnose fallito: {res}"
    salvata = json.loads(arm_obj["_ctrl_def_last_diagnosis"])
    assert "rig_check" in salvata, \
        f"Sezione rig_check assente dal report diagnostica: {salvata}"
    assert "arm.L" in salvata["rig_check"]["constraint_on_root"], \
        f"Pattern legacy non presente nella sezione rig_check: {salvata}"
    chiavi = set(salvata["rig_check"].keys())
    assert chiavi == {"constraint_on_root", "missing_driver",
                      "missing_switch", "orphan_poles"}, \
        f"Chiavi rig_check diverse da ctrl_def.rig_check: {chiavi}"


def test_end_to_end_full_production_workflow():
    """Workflow produttivo completo multi-layer, da generate a remove."""
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    stg.pipeline_mode = "DEF_ORG_MCH_CTRL"
    stg.ik_chain_length = 3
    stg.ik_create_pole = False
    stg.lock_mch_org = True
    mod = _addon_module()

    src_obj, src_data = _new_armature("RigPipelineSrc")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(src_data)
    # Due bone extra (non-DEF) per lo swap circolare del naming_doctor.
    # extraB.L ha un genitore diverso: dopo lo swap la gerarchia cambia
    # davvero e manifest_diff ha qualcosa da segnalare.
    _add_bone(src_data, "extraA.L", (1.0, 0.0, 1.0), (1.0, 0.0, 1.2))
    _add_bone(src_data, "extraB.L", (2.0, 0.0, 1.0), (2.0, 0.0, 1.2), "DEF_arm.L")
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(src_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res_gen = bpy.ops.ctrl_def.generate()
    assert res_gen == {'FINISHED'}, f"generate multi-layer fallito: {res_gen}"
    data = mod._read_registry(src_obj)
    assert len(data) == 9, \
        f"Attesi 9 controller (3 bone x 3 step), trovati {len(data)}: {sorted(data)}"
    for nome in ("arm.L", "forearm.L", "hand.L"):
        assert nome in data, f"Controller finale {nome} assente dal registro"

    # bind_actd: percorso nativo, i DEF seguono il controller finale
    res_bind = bpy.ops.ctrl_def.bind_actd()
    assert res_bind == {'FINISHED'}, f"bind_actd fallito: {res_bind}"
    for nome_def in ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"):
        pb = src_obj.pose.bones.get(nome_def)
        assert pb is not None, f"DEF {nome_def} assente dopo bind_actd"
        copie = [c for c in pb.constraints if c.type == 'COPY_TRANSFORMS']
        assert copie, f"{nome_def} non vincolato ai controller dopo bind_actd"

    # IK sulla catena FK
    mod._ensure_armature_mode(bpy.context, src_obj, 'POSE')
    _seleziona_posa(src_obj, None, False)
    _seleziona_posa(src_obj, ("arm.L", "forearm.L", "hand.L"), True)
    catene = mod._selected_ctrl_chains(src_obj)
    assert catene == [["arm.L", "forearm.L", "hand.L"]], \
        f"Catena FK letta male prima di add_ik: {catene}"
    res_ik = bpy.ops.ctrl_def.add_ik()
    assert res_ik == {'FINISHED'}, f"add_ik fallito: {res_ik}"
    assert src_data.bones.get("IK_hand.L") is not None, \
        "Target IK_hand.L non creato da add_ik"

    # Character picker
    bpy.context.view_layer.objects.active = src_obj
    src_obj.select_set(True)
    res_cp = mod.character_picker(src_obj)
    assert res_cp == {'FINISHED'}, f"character_picker fallito: {res_cp}"

    # Manifest baseline
    cartella = tempfile.mkdtemp(prefix="ctrl_def_e2e_")
    manifest_a = os.path.join(cartella, "manifest_a.json")
    manifest_b = os.path.join(cartella, "manifest_b.json")
    res_man = bpy.ops.ctrl_def.manifest(filepath=manifest_a)
    assert res_man == {'FINISHED'}, f"manifest fallito: {res_man}"
    assert os.path.isfile(manifest_a), f"Manifest non scritto: {manifest_a}"

    # naming_doctor con swap circolare A->B, B->A
    testa_a = src_data.bones["extraA.L"].head_local.copy()
    res_nd = mod.naming_doctor(src_obj,
                               {"extraA.L": "extraB.L", "extraB.L": "extraA.L"})
    assert res_nd == {'FINISHED'}, f"naming_doctor (swap) fallito: {res_nd}"
    assert (src_data.bones["extraB.L"].head_local - testa_a).length < 1e-6, \
        "Swap circolare non applicato: extraB.L non ha la testa del vecchio extraA.L"

    # manifest_diff: la rinomina cambia la gerarchia
    res_diff = bpy.ops.ctrl_def.manifest_diff(filepath=manifest_b,
                                              baseline=manifest_a)
    assert res_diff == {'FINISHED'}, f"manifest_diff fallito: {res_diff}"
    diff_grezzo = None
    for chiave in ("_ctrl_def_last_manifest_diff", "_ctrl_def_manifest_diff",
                   "ctrl_def_manifest_diff", "_ctrl_def_last_diff"):
        valore = src_obj.get(chiave)
        if valore is not None:
            diff_grezzo = valore
            break
    assert diff_grezzo is not None, "manifest_diff non ha memorizzato alcun diff"
    diff = json.loads(diff_grezzo) if isinstance(diff_grezzo, str) else diff_grezzo
    assert "hierarchy" in diff.get("changed", []), \
        f"Il diff non segnala il cambio di gerarchia: {diff}"

    # Handoff animatore: CTRL visibili, DEF nascosta
    bpy.context.view_layer.objects.active = src_obj
    res_handoff = bpy.ops.ctrl_def.handoff_animator()
    assert res_handoff == {'FINISHED'}, f"handoff_animator fallito: {res_handoff}"
    coll_def = src_data.collections.get("DEF")
    assert coll_def is not None, "Collection DEF assente dopo handoff"
    assert bool(getattr(coll_def, "is_visible", True)) is False, \
        "DEF non nascosta dopo handoff_animator"

    # Secondo rig identico e remap della posa
    dst_obj, dst_data = _new_armature("RigPipelineDst")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(dst_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(dst_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res_gen_dst = bpy.ops.ctrl_def.generate()
    assert res_gen_dst == {'FINISHED'}, \
        f"generate sul secondo rig fallito: {res_gen_dst}"
    bpy.context.view_layer.objects.active = dst_obj
    res_remap = bpy.ops.ctrl_def.remap(source_armature=src_obj.name,
                                       target_armature=dst_obj.name)
    assert res_remap == {'FINISHED'}, f"remap fallito: {res_remap}"

    # Bake IK -> FK sul rig sorgente
    bpy.context.view_layer.objects.active = src_obj
    src_obj.select_set(True)
    mod._ensure_armature_mode(bpy.context, src_obj, 'POSE')
    res_bake = bpy.ops.ctrl_def.bake_ik_to_fk()
    assert res_bake == {'FINISHED'}, f"bake_ik_to_fk fallito: {res_bake}"
    assert src_obj.pose.bones["hand.L"].constraints.get("CTRL_DEF_IK") is None, \
        "Il constraint IK e' rimasto dopo bake_ik_to_fk"

    # Restore rigger e rig_score
    bpy.context.view_layer.objects.active = src_obj
    res_restore = bpy.ops.ctrl_def.restore_rigger()
    assert res_restore == {'FINISHED'}, f"restore_rigger fallito: {res_restore}"
    res_score = bpy.ops.ctrl_def.rig_score()
    assert res_score == {'FINISHED'}, f"rig_score fallito: {res_score}"

    # Remove finale: registro vuoto, controller spariti, nessuna coll gestita vuota
    res_rim = bpy.ops.ctrl_def.remove()
    assert res_rim == {'FINISHED'}, f"remove finale fallito: {res_rim}"
    assert mod._read_registry(src_obj) == {}, \
        "Registro non svuotato dal remove finale"
    for nome_ctrl in data:
        assert src_data.bones.get(nome_ctrl) is None, \
            f"Controller {nome_ctrl} superstite dopo remove"
    for cn in ("CTRLS", "IK", "MCH", "ORG", "DEF"):
        coll = src_data.collections.get(cn)
        if coll is None:
            continue
        assert len(coll.bones) > 0, f"Collection gestita vuota dopo remove: {cn}"
    assert src_data.bones.get("DEF_arm.L") is not None, \
        "remove ha toccato i DEF di partenza"


def test_add_ik_pose_mode_and_single_tip():
    # add_ik da Pose Mode con il solo controller di punta selezionato: la
    # catena si ricostruisce dal registro (hand.L -> arm.L, forearm.L) e
    # l'armatura resta in Pose Mode con il target IK creato.
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    arm_obj, arm_data = _new_armature("RigPoseTip")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Generazione catena fallita: {res}"

    mod = _addon_module()
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    # Solo il controller di punta resta selezionato
    _seleziona_posa(arm_obj, None, False)
    _seleziona_posa(arm_obj, ("hand.L",), True)
    stg.ik_chain_length = 3
    bpy.context.view_layer.update()
    assert arm_obj.mode == 'POSE', \
        f"Precondizione: armatura in {arm_obj.mode} invece di POSE"

    res_ik = bpy.ops.ctrl_def.add_ik()
    assert res_ik == {'FINISHED'}, f"add_ik fallito con status: {res_ik}"
    bone_ik = arm_data.bones.get("IK_hand.L")
    assert bone_ik is not None, \
        "Target IK_hand.L non creato selezionando solo hand.L"
    # Il vincolo vive sulla punta della catena (semantica effector: la
    # catena Blender sale dai padri, quindi il constraint sta sul bone finale)
    pb_tip = arm_obj.pose.bones.get("hand.L")
    assert pb_tip is not None, "Controller hand.L assente dopo add_ik"
    con = pb_tip.constraints.get("CTRL_DEF_IK")
    assert con is not None, "Vincolo CTRL_DEF_IK assente su hand.L"
    assert con.chain_count == 3, \
        f"chain_count={con.chain_count} invece di 3"
    assert arm_obj.mode == 'POSE', \
        f"add_ik ha lasciato l'armatura in {arm_obj.mode} invece di POSE"
    pb_ik = arm_obj.pose.bones.get("IK_hand.L")
    assert pb_ik is not None, "Pose bone IK_hand.L assente dopo add_ik"
    # Lettura con la stessa funzione dell'addon (pose bone prima, Bone dopo).
    _, legge_selezione = _funzioni_selezione_posa()
    assert legge_selezione(pb_ik), \
        "Il target IK_hand.L non e' selezionato dopo add_ik"


def test_rig_score_ui_summary():
    # Riepilogo Rig Score in sidebar: il parser e' tollerante, il box legge
    # il report reale memorizzato sull'armatura e il pannello disegna pulito.
    _reset()
    mod = _addon_module()
    # Il sottomodulo UI e' gia' importato da __init__: si legge da sys.modules.
    ui_mod = sys.modules.get(mod.__name__ + ".ctrl_def_mods.ctrl_def_ui")
    assert ui_mod is not None, "Sottomodulo ctrl_def_ui non caricato"
    assert hasattr(ui_mod, "_parse_rig_score_summary"), \
        "Helper _parse_rig_score_summary assente in ctrl_def_ui"

    # 1) Input non validi: sempre None, mai eccezioni.
    for grezzo in (None, 123, b"RIG_SCORE 1/30", "", "   ", "testo qualunque"):
        assert ui_mod._parse_rig_score_summary(grezzo) is None, \
            f"Input non valido accettato: {grezzo!r}"

    # 2) Report reale prodotto dall'operatore.
    arm_obj, arm_data = _new_armature("RigScoreUI")
    bpy.ops.object.mode_set(mode='EDIT')
    eb = _add_bone(arm_data, "DEF_arm.L", (0.0, 0.0, 1.0), (0.0, 0.0, 1.5))
    eb.use_deform = True
    bpy.ops.object.mode_set(mode='OBJECT')
    bpy.context.view_layer.objects.active = arm_obj
    arm_obj.select_set(True)

    res = bpy.ops.ctrl_def.rig_score()
    assert res == {'FINISHED'}, f"rig_score non FINISHED: {res}"
    report = arm_obj.get("_ctrl_def_last_rig_score")
    assert report, "rig_score non ha memorizzato il report sull'armatura"

    riepilogo = ui_mod._parse_rig_score_summary(report)
    assert riepilogo is not None, f"Report reale non riconosciuto: {report!r}"
    voto = re.search(r"(\d+)\s*/\s*30", report)
    assert voto is not None, f"Voto /30 assente nel report: {report!r}"
    assert riepilogo["score"] == int(voto.group(1)), \
        f"Voto estratto errato: {riepilogo['score']} != {voto.group(1)}"
    assert riepilogo["total"] == 30, f"Totale errato: {riepilogo['total']}"
    assert riepilogo["score_text"] == "%s/30" % voto.group(1)
    # Le 5 categorie escono tutte, nell'ordine canonico del report.
    attese = ("STRUTTURA", "CONTROLLI", "DEFORMAZIONE", "MANUTENIBILITA",
              "CONSEGNA")
    assert tuple(nome for nome, _p in riepilogo["categories"]) == attese, \
        f"Categorie mancanti o disordinate: {riepilogo['categories']!r}"
    for _nome, punteggio_cat in riepilogo["categories"]:
        assert re.match(r"^\d+/\d+$", punteggio_cat), \
            f"Punteggio categoria malformato: {punteggio_cat!r}"
    # Le voci FAIL estratte coincidono con quelle del report.
    fail_report = re.findall(r"(\d+\.\d+)\s+FAIL", report)
    fail_estratte = [voce.split()[0] for voce in riepilogo["fails"]]
    assert fail_estratte == fail_report, \
        f"FAIL estratti {fail_estratte} != report {fail_report}"
    # Ogni FAIL con dettaglio conserva il formato "codice <dettaglio>".
    for voce in riepilogo["fails"]:
        assert re.match(r"^\d+\.\d+( <.+>)?$", voce), \
            f"Voce FAIL malformata: {voce!r}"

    # 3) Stringa corrotta con un voto ma senza categorie: None.
    assert ui_mod._parse_rig_score_summary(
        "RIG_SCORE 9/30 | roba senza categorie") is None, \
        "Stringa corrotta accettata dal parser"

    # 4) Il pannello disegna il box senza errori con l'armatura attiva.
    # Ogni etichetta porta con se' la sezione che la contiene: cosi' il test
    # verifica la POSIZIONE del box (Setup aperta), non solo la presenza.
    registro = {"labels": [], "props": [], "operators": [], "panels": [],
                "etichette_sezione": []}

    class _SegnapostoOperatoreUI:
        """Ritorno di operator(): serve solo l'attributo url in _draw_widget_box."""

    class _FakeLayoutUI:
        """UILayout finto che registra le chiamate del draw (headless)."""

        def __init__(self, sezione=None):
            self.scale_y = 1.0
            self.sezione = sezione

        def label(self, text="", icon="NONE"):
            registro["labels"].append(text)
            registro["etichette_sezione"].append((self.sezione, text))

        def prop(self, data, name, text="", slider=False):
            registro["props"].append(name)

        def operator(self, idname, text="", icon="NONE"):
            registro["operators"].append(idname)
            return _SegnapostoOperatoreUI()

        def row(self, align=False):
            return _FakeLayoutUI(self.sezione)

        def column(self, align=False):
            return _FakeLayoutUI(self.sezione)

        def box(self):
            return _FakeLayoutUI(self.sezione)

        def panel(self, chiave, default_closed=False):
            registro["panels"].append(chiave)
            return (_FakeLayoutUI(chiave), _FakeLayoutUI(chiave))

    finto = type("FintoPanelUI", (), {"layout": _FakeLayoutUI()})()
    mod.CTRLDEF_PT_panel.draw(finto, bpy.context)
    # Naming Doctor: la sidebar espone la mappa JSON nell'area Avanzate
    # (default "{}", nessun preset la contiene) e il pulsante la riceve.
    assert "naming_rename_map" in registro["props"], \
        f"Campo mappa JSON del Naming Doctor assente dalla sidebar: " \
        f"{registro['props']!r}"
    assert bpy.context.scene.ctrl_def_settings.naming_rename_map == "{}", \
        "Il campo mappa JSON del Naming Doctor non parte da \"{}\""
    assert "ctrl_def.naming_doctor" in registro["operators"], \
        "Pulsante Naming Doctor non disegnato nella sidebar"
    atteso = "Rig Score: %s/30" % voto.group(1)
    assert atteso in registro["labels"], \
        f"Riga voto non disegnata: {registro['labels']!r}"
    # Il box vive nella sezione 1 Setup (aperta di default) e li' appare una
    # sola volta: niente doppione in Avanzate, che resta chiusa di default.
    occorrenze = [(sez, testo) for sez, testo in registro["etichette_sezione"]
                  if testo == atteso]
    assert len(occorrenze) == 1, \
        f"Riga voto disegnata {len(occorrenze)} volte (attesa 1): {occorrenze!r}"
    assert occorrenze[0][0] == "sec.setup", \
        f"Box Rig Score fuori dalla sezione Setup: {occorrenze[0][0]!r}"
    assert not any(sez == "sec.advanced" and testo == atteso
                   for sez, testo in registro["etichette_sezione"]), \
        "Box Rig Score ancora duplicato nella sezione Avanzate"
    # Le categorie del report compaiono nelle etichette del box, in Setup.
    for nome, punteggio_cat in riepilogo["categories"]:
        etichetta = "%s %s" % (nome, punteggio_cat)
        assert etichetta in registro["labels"], \
            f"Categoria non disegnata: {etichetta!r}"
        assert ("sec.setup", etichetta) in registro["etichette_sezione"], \
            f"Categoria fuori dal box Setup: {etichetta!r}"

    # Il pulsante Rig Score resta in Avanzate insieme al campo mappa JSON.
    assert "ctrl_def.rig_score" in registro["operators"], \
        "Pulsante Rig Score sparito dalla sidebar"
    # L'etichetta della mappa e' quella chiara dell'i18n, non vuota.
    assert mod.tr("panel.rename_map_json"), \
        "Etichetta del campo mappa JSON vuota"


def test_rig_score_e_naming_doctor_su_mesh_attiva():
    # Con la mesh armaturata attiva (nessuna armatura selezionata) rig_score e
    # naming_doctor devono risolvere l'armatura come il pannello: modificatore
    # ARMATURE, poi parent, poi armatura selezionata. Prima fallivano CANCELLED.
    _reset()
    arm_obj, arm_data = _new_armature("RigSuMeshAttiva")
    bpy.ops.object.mode_set(mode='EDIT')
    eb = _add_bone(arm_data, "DEF_arm.L", (0.0, 0.0, 1.0), (0.0, 0.0, 1.5))
    eb.use_deform = True
    # Controller con registry: serve al secondo caso del naming doctor.
    eb_ctrl = _add_bone(arm_data, "arm.L", (0.0, 0.0, 1.35), (0.0, 0.0, 1.5))
    eb_ctrl.use_deform = False
    bpy.ops.object.mode_set(mode='OBJECT')

    # Mesh agganciata all'armatura solo dal modificatore: e' l'unico legame.
    mesh_data = bpy.data.meshes.new("MeshSuArmatura")
    mesh_obj = bpy.data.objects.new("MeshSuArmatura", mesh_data)
    bpy.context.scene.collection.objects.link(mesh_obj)
    mesh_data.from_pydata([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0),
                           (1.0, 0.0, 1.0), (0.0, 0.0, 1.0)], [], [(0, 1, 2, 3)])
    mesh_data.update()
    modificatore = mesh_obj.modifiers.new(name="Armature", type='ARMATURE')
    modificatore.object = arm_obj

    # Attiva la sole mesh: l'armatura non e' ne' attiva ne' selezionata.
    arm_obj.select_set(False)
    bpy.context.view_layer.objects.active = mesh_obj
    mesh_obj.select_set(True)

    res_score = bpy.ops.ctrl_def.rig_score()
    assert res_score == {'FINISHED'}, \
        f"rig_score non FINISHED con mesh attiva: {res_score}"
    report = arm_obj.get("_ctrl_def_last_rig_score")
    assert report, \
        "rig_score non ha memorizzato il report sull'armatura risolta dal modificatore"

    # Prima: mappa vuota passata esplicitamente. Senza argomento Blender
    # riuserebbe l'ultimo rename_map_json lasciato da un test precedente.
    res_nd = bpy.ops.ctrl_def.naming_doctor(rename_map_json="{}")
    assert res_nd == {'FINISHED'}, \
        f"naming_doctor non FINISHED con mesh attiva: {res_nd}"

    # Seconda: mappa vera non vuota, il rename deve avvenire davvero e il
    # registry (controller -> DEF) deve seguire i nuovi nomi.
    mod = _addon_module()
    assert mod is not None, "Modulo dell'addon non disponibile per il naming doctor"
    mod._write_registry(arm_obj, {"arm.L": {"def": "DEF_arm.L"}})
    mappa = {"arm.L": "arm_ctrl.L", "DEF_arm.L": "DEF_arm_new.L"}
    res_nd2 = bpy.ops.ctrl_def.naming_doctor(rename_map_json=json.dumps(mappa))
    assert res_nd2 == {'FINISHED'}, \
        f"naming_doctor non FINISHED con mappa non vuota: {res_nd2}"
    assert "arm_ctrl.L" in arm_data.bones, \
        f"Controller non rinominato: {[b.name for b in arm_data.bones]!r}"
    assert "DEF_arm_new.L" in arm_data.bones, \
        f"DEF non rinominato: {[b.name for b in arm_data.bones]!r}"
    for vecchio in ("arm.L", "DEF_arm.L"):
        assert vecchio not in arm_data.bones, \
            f"Vecchio nome ancora presente dopo la rinomina: {vecchio}"
    reg_nd = mod._read_registry(arm_obj)
    assert reg_nd == {"arm_ctrl.L": {"def": "DEF_arm_new.L"}}, \
        f"Registry non aggiornato dopo la rinomina: {reg_nd!r}"


def test_v110_impilazione_assi_track_e_child_of_inverse():
    # Impilazione multi-constraint (bind_stack_mode=True): COPY_ROTATION (solo X/Z)
    # + COPY_LOCATION (solo Y) + DAMPED_TRACK (-Y) convivono sullo stesso bone,
    # e CHILD_OF calcola inverse_matrix reale dal target senza salti.
    arm_obj, arm_data, stg = _v110_catena_due_def()
    try:
        assert bpy.ops.ctrl_def.generate() == {'FINISHED'}
        stg.bind_stack_mode = True
        stg.bind_constraint_type = "COPY_ROTATION"
        stg.bind_use_x, stg.bind_use_y, stg.bind_use_z = True, False, True
        assert bpy.ops.ctrl_def.bind_actd() == {'FINISHED'}

        stg.bind_constraint_type = "COPY_LOCATION"
        stg.bind_use_x, stg.bind_use_y, stg.bind_use_z = False, True, False
        assert bpy.ops.ctrl_def.bind_actd() == {'FINISHED'}

        stg.bind_constraint_type = "DAMPED_TRACK"
        stg.bind_track_axis = "TRACK_NEGATIVE_Y"
        assert bpy.ops.ctrl_def.bind_actd() == {'FINISHED'}

        pb = arm_obj.pose.bones["DEF_a"]
        nomi = sorted(c.name for c in pb.constraints if c.name.startswith("CTRL_DEF_"))
        assert nomi == [
            "CTRL_DEF_COPY_LOCATION",
            "CTRL_DEF_COPY_ROTATION",
            "CTRL_DEF_DAMPED_TRACK",
        ], f"Impilazione fallita: {nomi}"
        c_rot = pb.constraints["CTRL_DEF_COPY_ROTATION"]
        assert (c_rot.use_x, c_rot.use_y, c_rot.use_z) == (True, False, True)
        c_loc = pb.constraints["CTRL_DEF_COPY_LOCATION"]
        assert (c_loc.use_x, c_loc.use_y, c_loc.use_z) == (False, True, False)
        c_trk = pb.constraints["CTRL_DEF_DAMPED_TRACK"]
        assert c_trk.track_axis == "TRACK_NEGATIVE_Y"

        # CHILD_OF con inverse_matrix reale (ctrl_pb.matrix.inverted())
        stg.bind_stack_mode = False
        stg.bind_constraint_type = "CHILD_OF"
        assert bpy.ops.ctrl_def.bind_actd() == {'FINISHED'}
        c_ch = pb.constraints.get("CTRL_DEF_CHILD_OF")
        assert c_ch is not None
        expected_inv = arm_obj.pose.bones["CTRL_a"].matrix.inverted()
        for r in range(4):
            for col in range(4):
                assert abs(c_ch.inverse_matrix[r][col] - expected_inv[r][col]) < 1e-4

        # Remove pulisce tutto lo stack
        assert bpy.ops.ctrl_def.remove() == {'FINISHED'}
        assert _v110_constraint_ctrl_def(arm_obj) == []
    finally:
        _reset()


if __name__ == "__main__":
    _registra_addon_se_mancante()

def test_ik_fk_switch_driver():
    # M1 ciclo v0.6.0: ctrl_def.apply_ik_fk aggiunge a ogni vincolo CTRL_DEF_IK
    # un driver su influence che legge la custom property "ik_fk" del pose
    # bone target IK (0=FK, 1=IK). Idempotente. add_ik non crea driver da solo.
    # Nota: niente depsgraph re-eval in headless (update_tag a forza su prop
    # pilotate da driver crea dependency cycle): si verifica la struttura.
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    arm_obj, arm_data = _new_armature("RigIkFk")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Generazione catena fallita: {res}"
    mod = _addon_module()
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    _seleziona_posa(arm_obj, None, False)
    _seleziona_posa(arm_obj, ("hand.L",), True)
    stg.ik_chain_length = 3
    bpy.context.view_layer.update()
    res_ik = bpy.ops.ctrl_def.add_ik()
    assert res_ik == {'FINISHED'}, f"add_ik fallito: {res_ik}"
    pb_arm = arm_obj.pose.bones.get("hand.L")
    con = pb_arm.constraints.get("CTRL_DEF_IK")
    assert con is not None, "Vincolo CTRL_DEF_IK assente su hand.L"
    arm_drivers = arm_obj.animation_data.drivers if arm_obj.animation_data else []
    assert not any("influence" in fc.data_path for fc in arm_drivers),         "add_ik non deve creare il driver: va applicato con apply_ik_fk"

    res_sync = bpy.ops.ctrl_def.apply_ik_fk()
    assert res_sync == {'FINISHED'}, f"apply_ik_fk fallito: {res_sync}"
    fcs = [fc for fc in arm_obj.animation_data.drivers if "influence" in fc.data_path]
    assert len(fcs) == 1, f"Driver influence atteso 1, trovati {len(fcs)}"
    fc = fcs[0]
    assert fc.driver.is_valid, "Driver influence non valido"
    assert fc.driver.expression == "ikfk",         f"expression driver {fc.driver.expression!r} invece di 'ikfk'"
    var = fc.driver.variables[0]
    assert var.type == 'SINGLE_PROP' and var.targets[0].id_type == 'OBJECT',         "Variabile driver non SINGLE_PROP su OBJECT"
    assert var.targets[0].data_path == 'pose.bones["IK_hand.L"]["ik_fk"]',         f"data_path variabile {var.targets[0].data_path!r}"
    pb_ik = arm_obj.pose.bones.get("IK_hand.L")
    assert pb_ik is not None and abs(float(pb_ik.get("ik_fk", -1.0)) - 1.0) < 1e-6,         "Custom property ik_fk sul target IK mancante o non a 1.0"

    # lo switch di scena propaga sui target IK (callback update, no cycle)
    stg.ik_fk_switch = 0.0
    assert abs(float(pb_ik.get("ik_fk", 1.0))) < 1e-6,         "Callback ik_fk_switch non ha propagato 0.0 sul target IK"
    stg.ik_fk_switch = 1.0

    # apply_ik_fk ripetuto: idempotente, niente driver duplicati
    res_sync2 = bpy.ops.ctrl_def.apply_ik_fk()
    assert res_sync2 == {'FINISHED'}, f"apply_ik_fk(2) fallito: {res_sync2}"
    n = sum(1 for f in arm_obj.animation_data.drivers if "influence" in f.data_path)
    assert n == 1, f"Driver influence duplicati dopo apply_ik_fk: {n}"


def test_ik_fk_driver_due_catene():
    # Regressione fix 0.6.0: il check di idempotenza confrontava solo il NOME
    # del constraint (CTRL_DEF_IK e' identico su ogni catena), quindi con due
    # catene IK la seconda restava SENZA driver e lo switch ik_fk_switch non
    # la pilotava. Ogni catena deve avere il suo driver sul proprio pose bone.
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    stg.ik_chain_length = 3
    arm_obj, arm_data = _new_armature("RigDueIk")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    # seconda catena: gamba lungo -Z con piede lungo +X
    ebs = arm_data.edit_bones
    leg = [("DEF_thigh.L", (0, 0.5, 0.0), (0, 0.5, -0.5)),
           ("DEF_shin.L", (0, 0.5, -0.5), (0, 0.5, -1.0)),
           ("DEF_foot.L", (0, 0.5, -1.0), (0.4, 0.5, -1.0))]
    padre = None
    for n, h, t in leg:
        eb = ebs.new(n)
        eb.head = Vector(h)
        eb.tail = Vector(t)
        eb.use_connect = False
        if padre is not None:
            eb.parent = padre
        padre = eb
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L",
                             "DEF_thigh.L", "DEF_shin.L", "DEF_foot.L"))
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"generate fallito: {res}"
    mod = _addon_module()
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    _seleziona_posa(arm_obj, None, False)
    _seleziona_posa(arm_obj, ("hand.L", "foot.L"), True)
    bpy.context.view_layer.update()
    assert bpy.ops.ctrl_def.add_ik() == {'FINISHED'}, "add_ik fallito"
    for tip in ("hand.L", "foot.L"):
        con = arm_obj.pose.bones[tip].constraints.get("CTRL_DEF_IK")
        assert con is not None, f"CTRL_DEF_IK assente su {tip}"
    assert bpy.ops.ctrl_def.apply_ik_fk() == {'FINISHED'}, "apply_ik_fk fallito"
    percorsi = {fc.data_path for fc in arm_obj.animation_data.drivers
                if "influence" in fc.data_path}
    attesi = {'pose.bones["hand.L"].constraints["CTRL_DEF_IK"].influence',
              'pose.bones["foot.L"].constraints["CTRL_DEF_IK"].influence'}
    assert percorsi == attesi, \
        f"Driver attesi su entrambe le punte, trovati: {sorted(percorsi)}"
    # idempotenza: ripetere non duplica
    assert bpy.ops.ctrl_def.apply_ik_fk() == {'FINISHED'}
    n = sum(1 for fc in arm_obj.animation_data.drivers if "influence" in fc.data_path)
    assert n == 2, f"Driver duplicati dopo apply_ik_fk(2): {n}"
    # lo switch pilota ENTRAMBI i target IK
    stg.ik_fk_switch = 0.0
    for tip in ("IK_hand.L", "IK_foot.L"):
        pb_ik = arm_obj.pose.bones.get(tip)
        assert pb_ik is not None, f"Target {tip} assente"
        assert abs(float(pb_ik.get("ik_fk", 1.0))) < 1e-6, \
            f"ik_fk non propagato a 0.0 su {tip}"


def test_snap_fk_to_ik_roundtrip():
    # M2 ciclo v0.6.0: ctrl_def.snap_fk_to_ik sposta il target IK sulla punta
    # della catena posata in FK; dopo lo switch a IK la posa della punta resta
    # la stessa (round-trip stabile).
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    arm_obj, arm_data = _new_armature("RigSnapFk")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Generazione catena fallita: {res}"
    mod = _addon_module()
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    _seleziona_posa(arm_obj, None, False)
    _seleziona_posa(arm_obj, ("hand.L",), True)
    stg.ik_chain_length = 3
    bpy.context.view_layer.update()
    assert bpy.ops.ctrl_def.add_ik() == {'FINISHED'}
    assert bpy.ops.ctrl_def.apply_ik_fk() == {'FINISHED'}

    def _switch(val):
        # il driver legge la custom property ik_fk del target: si propaga
        # via callback e in headless serve update_tag esplicito
        stg.ik_fk_switch = val
        arm_obj.update_tag()
        bpy.context.view_layer.update()

    def _punta_tail_world():
        dg = bpy.context.evaluated_depsgraph_get()
        dg.update()
        arm_eval = arm_obj.evaluated_get(dg)
        pb = arm_eval.pose.bones["hand.L"]
        return arm_eval.matrix_world @ (pb.matrix @ Vector((0.0, pb.bone.length, 0.0)))

    # Posa FK: switch a 0 e rotazione del primo anello della catena
    _switch(0.0)
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    con_eval = arm_obj.evaluated_get(dg).pose.bones["hand.L"].constraints.get("CTRL_DEF_IK")
    assert con_eval is not None and con_eval.influence < 1e-6,         f"influence={getattr(con_eval, 'influence', None)} con switch a 0"
    pb_arm = arm_obj.pose.bones["arm.L"]
    # i pose bone nascono QUATERNION: senza XYZ la rotation_euler non agisce
    pb_arm.rotation_mode = "XYZ"
    pb_arm.rotation_euler = (0.6, 0.0, 0.15)
    bpy.context.view_layer.update()
    punta_fk = _punta_tail_world().copy()

    # Snap FK->IK e ritorno a IK: la punta deve restare dove l'ha messa il FK
    res_snap = bpy.ops.ctrl_def.snap_fk_to_ik()
    assert res_snap == {'FINISHED'}, f"snap_fk_to_ik fallito: {res_snap}"
    _switch(1.0)
    punta_ik = _punta_tail_world()
    delta = (punta_ik - punta_fk).length
    assert delta < 1e-3,         f"Round-trip FK->IK non stabile: delta={delta:.6f} m"


def test_snap_fk_to_ik_bent_pose():
    # Regressione fix 0.6.0: con il constraint sulla RADICE la catena Blender
    # e' un solo bone e l'IK non piega mai: una posa FK con piega interna
    # (rotazione del MEDIO della catena, non della radice) non era
    # riproducibile e la punta saltava di ~0.4 m dopo lo snap. Con il
    # constraint sulla PUNTA (effector) il round-trip deve tenere.
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    stg.ik_chain_length = 3
    arm_obj, arm_data = _new_armature("RigSnapBent")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    assert bpy.ops.ctrl_def.generate() == {'FINISHED'}, "generate fallito"
    mod = _addon_module()
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    _seleziona_posa(arm_obj, None, False)
    _seleziona_posa(arm_obj, ("hand.L",), True)
    bpy.context.view_layer.update()
    assert bpy.ops.ctrl_def.add_ik() == {'FINISHED'}, "add_ik fallito"
    # il constraint deve stare sulla PUNTA, con chain_count = lunghezza catena
    pb_tip = arm_obj.pose.bones.get("hand.L")
    con = pb_tip.constraints.get("CTRL_DEF_IK")
    assert con is not None and con.type == 'IK', "CTRL_DEF_IK assente su hand.L"
    assert con.chain_count == 3, f"chain_count={con.chain_count} invece di 3"
    assert bpy.ops.ctrl_def.apply_ik_fk() == {'FINISHED'}, "apply_ik_fk fallito"

    def _switch(val):
        stg.ik_fk_switch = val
        arm_obj.update_tag()
        bpy.context.view_layer.update()

    def _punta_tail_world():
        dg = bpy.context.evaluated_depsgraph_get()
        dg.update()
        arm_eval = arm_obj.evaluated_get(dg)
        pb = arm_eval.pose.bones["hand.L"]
        return arm_eval.matrix_world @ (pb.matrix @ Vector((0.0, pb.bone.length, 0.0)))

    # Posa FK con PIEGA INTERNA: si ruota forearm.L (il medio), non la radice
    _switch(0.0)
    pb_fore = arm_obj.pose.bones["forearm.L"]
    pb_fore.rotation_mode = "XYZ"
    pb_fore.rotation_euler = (0.55, 0.0, 0.0)
    bpy.context.view_layer.update()
    punta_fk = _punta_tail_world().copy()
    # sanita': la piega interna deve muovere davvero la punta
    punta_rest = Vector((0.0, 0.0, 2.2))
    assert (punta_fk - punta_rest).length > 0.1, \
        f"Posa FK non piegata: punta={tuple(punta_fk)}"

    # Snap + ritorno a IK: la punta deve restare dove l'ha messa il FK
    assert bpy.ops.ctrl_def.snap_fk_to_ik() == {'FINISHED'}, "snap_fk_to_ik fallito"
    _switch(1.0)
    punta_ik = _punta_tail_world()
    delta = (punta_ik - punta_fk).length
    assert delta < 1e-3, \
        f"Round-trip con posa piegata non stabile: delta={delta:.6f} m"

    # il constraint resta sulla punta e non migra sulla radice
    assert arm_obj.pose.bones["arm.L"].constraints.get("CTRL_DEF_IK") is None, \
        "CTRL_DEF_IK duplicato sulla radice dopo lo snap"


def test_pose_library_roundtrip():
    # M3 ciclo v0.6.0: save_pose/load_pose su JSON dei controller CTRL
    # (rot/loc/scale, frame-agnostic) con round-trip e blend 0.5.
    import os as _os
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    arm_obj, arm_data = _new_armature("RigPoseLib")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"Generazione catena fallita: {res}"

    pose_path = _os.path.join(tempfile.gettempdir(), "ctrl_def_pose_m3_test.json")
    # Posa iniziale: rotazione + traslazione su un controller
    pb = arm_obj.pose.bones.get("arm.L")
    assert pb is not None, "Controller arm.L assente"
    # i pose bone nascono QUATERNION: senza XYZ la rotation_euler non agisce
    pb.rotation_mode = "XYZ"
    rot_salvata = (0.4, 0.0, 0.2)
    loc_salvata = (0.01, 0.02, 0.03)
    pb.rotation_euler = rot_salvata
    pb.location = loc_salvata
    bpy.context.view_layer.update()

    res_save = bpy.ops.ctrl_def.save_pose(filepath=pose_path)
    assert res_save == {'FINISHED'}, f"save_pose fallito: {res_save}"
    assert _os.path.exists(pose_path), "File pose non creato"
    with open(pose_path, "r", encoding="utf-8") as f_in:
        contenuto = json.load(f_in)
    assert "bones" in contenuto and "arm.L" in contenuto["bones"], \
        "Il controller arm.L non e' nel JSON della pose"

    # Si sporca la posa: valori diversi da quelli salvati
    pb.rotation_euler = (0.0, 0.0, 0.0)  # XYZ resta dal set iniziale
    pb.location = (0.0, 0.0, 0.0)
    bpy.context.view_layer.update()

    # Round-trip pieno: factor 1.0 ripristina la posa salvata
    res_load = bpy.ops.ctrl_def.load_pose(filepath=pose_path)
    assert res_load == {'FINISHED'}, f"load_pose fallito: {res_load}"
    for i in range(3):
        assert abs(pb.rotation_euler[i] - rot_salvata[i]) < 1e-5, \
            f"rot[{i}]={pb.rotation_euler[i]} invece di {rot_salvata[i]}"
        assert abs(pb.location[i] - loc_salvata[i]) < 1e-5, \
            f"loc[{i}]={pb.location[i]} invece di {loc_salvata[i]}"

    # Blend 0.5: meta' tra la posa corrente (salvata) e l'identita'
    res_blend = bpy.ops.ctrl_def.load_pose(filepath=pose_path, factor=0.5)
    assert res_blend == {'FINISHED'}, f"load_pose blend fallito: {res_blend}"
    # Con factor 0.5 la posa di partenza era quella salvata: resta invariata
    for i in range(3):
        assert abs(pb.rotation_euler[i] - rot_salvata[i]) < 1e-5, \
            "Blend 0.5 da posa gia' salvata non e' idempotente"
    # Blend 0.5 dall'identita': meta' della posa salvata
    pb.rotation_euler = (0.0, 0.0, 0.0)
    bpy.context.view_layer.update()
    res_blend2 = bpy.ops.ctrl_def.load_pose(filepath=pose_path, factor=0.5)
    assert res_blend2 == {'FINISHED'}
    for i in range(3):
        assert abs(pb.rotation_euler[i] - rot_salvata[i] * 0.5) < 1e-5, \
            f"Blend 0.5: rot[{i}]={pb.rotation_euler[i]} atteso {rot_salvata[i] * 0.5}"

    try:
        _os.remove(pose_path)
    except OSError:
        pass


def test_pose_library_ik_visual():
    # Regressione fix 0.6.0: con l'IK attivo la basis dei controller resta
    # quella FK mentre la posa visiva e' guidata dal vincolo. save_pose deve
    # archiviare la posa VALUTATA (visiva), non la basis: altrimenti chi posa
    # in IK e salva si ritrova nel file una posa vecchia che non riproduce
    # cio' che vedeva (punta a ~0.5 m dalla posa visiva).
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    arm_obj, arm_data = _new_armature("RigPoseIk")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    assert bpy.ops.ctrl_def.generate() == {'FINISHED'}, "generate fallito"
    mod = _addon_module()
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    _seleziona_posa(arm_obj, None, False)
    _seleziona_posa(arm_obj, ("hand.L",), True)
    stg.ik_chain_length = 3
    bpy.context.view_layer.update()
    assert bpy.ops.ctrl_def.add_ik() == {'FINISHED'}, "add_ik fallito"
    assert bpy.ops.ctrl_def.apply_ik_fk() == {'FINISHED'}, "apply_ik_fk fallito"

    def _switch(val):
        stg.ik_fk_switch = val
        arm_obj.update_tag()
        bpy.context.view_layer.update()

    def _punta_tail_world():
        dg = bpy.context.evaluated_depsgraph_get()
        dg.update()
        arm_eval = arm_obj.evaluated_get(dg)
        pb = arm_eval.pose.bones["hand.L"]
        return arm_eval.matrix_world @ (pb.matrix @ Vector((0.0, pb.bone.length, 0.0)))

    # Posazione del target IK: posa visiva piegata con basis ancora a zero
    _switch(1.0)
    pb_ik = arm_obj.pose.bones["IK_hand.L"]
    pb_ik.location = (0.4, 0.1, -0.2)
    bpy.context.view_layer.update()
    punta_visiva = _punta_tail_world().copy()
    pb_fore = arm_obj.pose.bones["forearm.L"]
    pb_fore.rotation_mode = "XYZ"
    assert abs(pb_fore.rotation_euler[0]) < 1e-9, \
        "precondizione: basis FK ferma a zero durante l'IK"
    assert (punta_visiva - Vector((0.0, 0.0, 2.2))).length > 0.1, \
        "precondizione: la posa visiva IK e' piegata"

    import os as _os
    import tempfile as _tf
    pose_path = _os.path.join(_tf.gettempdir(), "ctrl_def_pose_ik_visual.json")
    assert bpy.ops.ctrl_def.save_pose(filepath=pose_path) == {'FINISHED'}, \
        "save_pose fallito con IK attivo"
    with open(pose_path, "r", encoding="utf-8") as f_in:
        contenuto = json.load(f_in)
    rot_forearm = contenuto["bones"]["forearm.L"]["rot"]
    assert abs(rot_forearm[0]) > 1e-3, \
        f"save_pose ha archiviato la basis stantia (rot={rot_forearm}) " \
        "invece della posa visiva IK"

    # Caricamento in FK: la posa visiva dell'IK deve tornare
    _switch(0.0)
    bpy.context.view_layer.update()
    assert bpy.ops.ctrl_def.load_pose(filepath=pose_path) == {'FINISHED'}, \
        "load_pose fallito"
    bpy.context.view_layer.update()
    punta_caricata = _punta_tail_world()
    delta = (punta_caricata - punta_visiva).length
    assert delta < 1e-3, \
        f"La pose library non riproduce la posa visiva IK: delta={delta:.6f} m"

    try:
        _os.remove(pose_path)
    except OSError:
        pass


def test_bone_browser_filter():
    # M4 ciclo v0.6.0: Bone Browser, filtro puro su nome + layer. I bone nel
    # registro contano come CTRL anche con nome pulito (pipeline DEF->CTRL);
    # i controller generati ordinano prima; il rig non viene mai toccato.
    mod = _addon_module()
    assert callable(getattr(mod, "_bone_browser_matches", None)), \
        "Funzione _bone_browser_matches non esportata dal monolite"
    assert callable(getattr(mod, "_bone_layer", None)), \
        "Funzione _bone_layer non esportata dal monolite"

    # Layer dal prefisso del nome
    assert mod._bone_layer("DEF_arm.L") == "DEF", "Layer atteso DEF"
    assert mod._bone_layer("MCH_leg.L") == "MCH", "Layer atteso MCH"
    assert mod._bone_layer("ORG_spine") == "ORG", "Layer atteso ORG"
    assert mod._bone_layer("CTRL_root") == "CTRL", "Layer atteso CTRL"
    assert mod._bone_layer("IK_hand.L") == "IK", "Layer atteso IK"
    assert mod._bone_layer("arm.L") == "OTHER", "Layer atteso OTHER per nome pulito"

    nomi = ["DEF_arm.L", "DEF_forearm.L", "arm.L", "forearm.L",
            "IK_hand.L", "MCH_leg.L", "head"]
    registro = {"arm.L": {"def": "DEF_arm.L"},
                "forearm.L": {"def": "DEF_forearm.L"},
                "head": {"def": "head_def"}}
    # Filtro vuoto + ALL: tutto, generati prima e in ordine alfabetico
    tutti = mod._bone_browser_matches(nomi, registro, "", "ALL")
    assert tutti == ["arm.L", "forearm.L", "head", "DEF_arm.L",
                     "DEF_forearm.L", "IK_hand.L", "MCH_leg.L"], \
        f"Ordinamento generati-prima errato: {tutti}"
    # Ricerca per testo, case insensitive
    # "forearm" contiene "arm": matcha anche, e i generati ordinano prima
    braccio = mod._bone_browser_matches(nomi, registro, "ARM", "ALL")
    assert braccio == ["arm.L", "forearm.L", "DEF_arm.L", "DEF_forearm.L"], \
        f"Filtro testo 'arm' errato: {braccio}"
    # Layer CTRL: i soli controller generati (nomi puliti inclusi)
    ctrls = mod._bone_browser_matches(nomi, registro, "", "CTRL")
    assert ctrls == ["arm.L", "forearm.L", "head"], \
        f"Layer CTRL deve includere i nomi puliti nel registro: {ctrls}"
    # Layer DEF: solo i prefissati
    defs = mod._bone_browser_matches(nomi, registro, "", "DEF")
    assert defs == ["DEF_arm.L", "DEF_forearm.L"], f"Filtro DEF errato: {defs}"
    # Layer IK
    iks = mod._bone_browser_matches(nomi, registro, "", "IK")
    assert iks == ["IK_hand.L"], f"Filtro IK errato: {iks}"
    # Nessun match: lista vuota (il box mostra l'avviso, senza toccare il rig)
    vuoto = mod._bone_browser_matches(nomi, registro, "zzz", "ALL")
    assert vuoto == [], "Filtro senza match deve restituire lista vuota"

    # Proprieta' di scena: default vuoto/ALL e fuori dai preset (_SETTINGS_KEYS)
    stg = bpy.context.scene.ctrl_def_settings
    assert stg.bone_filter == "", "bone_filter default non vuoto"
    assert stg.bone_layer_filter in ("ALL",), \
        f"bone_layer_filter default {stg.bone_layer_filter!r} invece di ALL"
    mod_ctrl = mod
    assert "bone_filter" not in getattr(mod_ctrl, "_SETTINGS_KEYS", ("bone_filter",)) or \
        not hasattr(mod_ctrl, "_SETTINGS_KEYS"), \
        "bone_filter non deve entrare nei preset utente"


def test_preset_v052_fixture_ripristina_default():
    """Compatibilita' preset (V2): la fixture 0.5.2 applicata a impostazioni
    sporche ripristina al default dichiarato le chiavi assenti dal JSON."""
    _reset()
    mod = _addon_module()
    stg = bpy.context.scene.ctrl_def_settings
    # Default dichiarati su CTRLDEF_PG_settings, letti da una scena factory
    # fresca: sono la fonte di verita' del test. Devono coincidere con il
    # specchio _SETTINGS_DEFAULTS del modulo, altrimenti il reset non e'
    # allineato alle dichiarazioni.
    default_freschi = {chiave: getattr(stg, chiave)
                       for chiave in mod._SETTINGS_KEYS}
    for chiave, valore in default_freschi.items():
        assert mod._SETTINGS_DEFAULTS[chiave] == valore, \
            (f"_SETTINGS_DEFAULTS['{chiave}']="
             f"{mod._SETTINGS_DEFAULTS[chiave]!r} deriva dal default "
             f"dichiarato {valore!r}")
    # Si sporcano tutte le proprieta' con valori non-default (pipeline_mode
    # prima dei prefissi: la sua callback di update li riscrive).
    stg.pipeline_mode = "DEF_ORG_MCH_CTRL"
    stg.prefix_def = "OS_"
    stg.prefix_ctrl = "CTRL_"
    stg.widget_name = "Sphere"
    stg.scale = 2.5
    stg.parent = "ROOT"
    stg.mirror = True
    stg.lock_mch_org = False
    stg.ik_align_world_y = False
    stg.ik_create_pole = True
    stg.ik_chain_length = 8
    stg.ik_pole_source = "MESH"
    stg.ik_target_space = "LOCAL"

    fixture = os.path.join(_REPO_ROOT, "tests", "fixtures", "preset_0.5.2.json")
    assert os.path.isfile(fixture), f"Fixture preset mancante: {fixture}"
    with open(fixture, "r", encoding="utf-8") as file_fixture:
        preset = json.load(file_fixture)
    assert 0 < len(preset) < len(mod._SETTINGS_KEYS), \
        "La fixture deve avere almeno una chiave mancante per esercitare il reset"
    res = bpy.ops.ctrl_def.load_preset(filepath=fixture)
    assert res == {'FINISHED'}, f"load_preset fixture fallito: {res}"
    for chiave, valore in preset.items():
        attuale = getattr(stg, chiave)
        # Le proprieta' float passano da float32: confronto con tolleranza
        if isinstance(valore, float) or isinstance(attuale, float):
            assert abs(attuale - valore) < 1e-5, \
                (f"chiave {chiave!r} del preset non applicata: "
                 f"{attuale!r} invece di {valore!r}")
        else:
            assert attuale == valore, \
                (f"chiave {chiave!r} del preset non applicata: "
                 f"{attuale!r} invece di {valore!r}")
    for chiave in mod._SETTINGS_KEYS:
        if chiave in preset:
            continue
        assert getattr(stg, chiave) == default_freschi[chiave], \
            (f"chiave {chiave!r} assente dal preset non e' tornata al default "
             f"dichiarato: {getattr(stg, chiave)!r} invece di "
             f"{default_freschi[chiave]!r}")


def test_preset_chiavi_sconosciute_ignorate():
    """Compatibilita' preset (V2): le chiavi sconosciute del JSON vengono
    ignorate senza crash e nominate nel report (metadati esclusi)."""
    _reset()
    mod = _addon_module()
    stg = bpy.context.scene.ctrl_def_settings
    cartella = tempfile.mkdtemp(prefix="ctrl_def_preset_sconosciute_")
    percorso = os.path.join(cartella, "preset_sconosciute.json")
    with open(percorso, "w", encoding="utf-8") as file_out:
        json.dump({"widget_name": "Cube", "scale": 1.7,
                   "shape_rot": [0.0, 0.5, 0.0], "legacy_color": "red",
                   "version": "0.5.2"}, file_out)
    res = bpy.ops.ctrl_def.load_preset(filepath=percorso)
    assert res == {'FINISHED'}, \
        f"load_preset con chiavi sconosciute non deve fallire: {res}"
    assert stg.widget_name == "Cube", \
        (f"valore valido non applicato accanto a chiavi sconosciute: "
         f"{stg.widget_name!r}")
    assert abs(stg.scale - 1.7) < 1e-4, \
        f"scale valida non applicata: {stg.scale}"
    # Le chiavi legacy/sconosciute non toccano nessuna proprieta'
    assert not hasattr(stg, "shape_rot"), \
        "una chiave sconosciuta non deve creare proprieta' sul PropertyGroup"

    # Il report puro nomina le sconosciute in ordine, senza contare i metadati
    # standard (version/_meta) e applicando le chiavi note restanti
    report = mod._apply_settings_values(stg, {
        "widget_name": "Sphere", "shape_rot": [0.0, 0.0, 0.0],
        "legacy_color": "red", "version": "0.5.2", "_meta": {"lang": "it"}})
    assert ("shape_rot" in report["unknown"]
            and "legacy_color" in report["unknown"]), \
        f"chiavi sconosciute non nominate nel report: {report['unknown']}"
    assert ("version" not in report["unknown"]
            and "_meta" not in report["unknown"]), \
        f"i metadati standard non sono chiavi sconosciute: {report['unknown']}"
    assert report["unknown"] == sorted(report["unknown"]), \
        f"elenco sconosciute non ordinato: {report['unknown']}"


def test_preset_completo_moderno_senza_avvisi():
    """Compatibilita' preset (V2): un preset completo moderno si applica con
    report pulito, senza chiavi mancanti, sconosciute o non valide."""
    _reset()
    mod = _addon_module()
    stg = bpy.context.scene.ctrl_def_settings
    valori = {"pipeline_mode": "DEF_MCH_CTRL", "prefix_def": "DEF_",
              "prefix_ctrl": "CTRL_", "widget_name": "Arrow", "scale": 1.4,
              "parent": "BONE", "mirror": True, "lock_mch_org": False,
              "ik_align_world_y": False, "ik_create_pole": True,
              "ik_chain_length": 4, "ik_pole_source": "MESH",
              "ik_target_space": "OBJECT", "version": "0.6.0"}
    cartella = tempfile.mkdtemp(prefix="ctrl_def_preset_moderno_")
    percorso = os.path.join(cartella, "preset_moderno.json")
    with open(percorso, "w", encoding="utf-8") as file_out:
        json.dump(valori, file_out)
    # Report puro: tutte le chiavi applicate, zero avvisi
    report = mod._apply_settings_values(stg, valori)
    assert report["reset_default"] == [], \
        ("un preset completo non deve ripristinare default: "
         f"{report['reset_default']}")
    assert report["unknown"] == [], \
        f"un preset moderno non ha chiavi sconosciute: {report['unknown']}"
    assert report["invalid"] == [], \
        f"un preset moderno non ha valori non validi: {report['invalid']}"
    assert sorted(report["applied"]) == sorted(mod._SETTINGS_KEYS), \
        f"chiavi applicate inattese: {report['applied']}"
    res = bpy.ops.ctrl_def.load_preset(filepath=percorso)
    assert res == {'FINISHED'}, f"load_preset moderno fallito: {res}"
    assert stg.widget_name == "Arrow" and abs(stg.scale - 1.4) < 1e-4, \
        f"preset moderno non applicato: {stg.widget_name!r} scale={stg.scale}"
    assert (stg.pipeline_mode == "DEF_MCH_CTRL"
            and stg.prefix_ctrl == "CTRL_"), \
        (f"pipeline/prefissi non applicati: {stg.pipeline_mode!r} "
         f"{stg.prefix_ctrl!r}")
    assert (stg.ik_pole_source == "MESH"
            and stg.ik_target_space == "OBJECT"), \
        (f"opzioni IK non applicate: {stg.ik_pole_source!r} "
         f"{stg.ik_target_space!r}")


# ===========================================================================
# V3 (ciclo v1.0.0) — Edge case IK/FK e bake totale
# ===========================================================================

def _rig_due_catene_v3(nome):
    """Rig con due catene IK generate (braccio lungo +Z, gamba lungo -Z).

    Restituisce (arm_obj, arm_data) con add_ik gia' eseguito su entrambe le
    punte (hand.L e foot.L) e i vincoli CTRL_DEF_IK verificati.
    """
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    stg.ik_chain_length = 3
    arm_obj, arm_data = _new_armature(nome)
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    ebs = arm_data.edit_bones
    gamba = [("DEF_thigh.L", (0, 0.5, 0.0), (0, 0.5, -0.5)),
             ("DEF_shin.L", (0, 0.5, -0.5), (0, 0.5, -1.0)),
             ("DEF_foot.L", (0, 0.5, -1.0), (0.4, 0.5, -1.0))]
    padre = None
    for n, h, t in gamba:
        eb = ebs.new(n)
        eb.head = Vector(h)
        eb.tail = Vector(t)
        eb.use_connect = False
        if padre is not None:
            eb.parent = padre
        padre = eb
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L",
                             "DEF_thigh.L", "DEF_shin.L", "DEF_foot.L"))
    assert bpy.ops.ctrl_def.generate() == {'FINISHED'}, "generate fallito"
    mod = _addon_module()
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    _seleziona_posa(arm_obj, None, False)
    _seleziona_posa(arm_obj, ("hand.L", "foot.L"), True)
    bpy.context.view_layer.update()
    assert bpy.ops.ctrl_def.add_ik() == {'FINISHED'}, "add_ik fallito"
    for tip in ("hand.L", "foot.L"):
        con = arm_obj.pose.bones[tip].constraints.get("CTRL_DEF_IK")
        assert con is not None, f"CTRL_DEF_IK assente su {tip}"
    return arm_obj, arm_data


def test_v3_1_snap_undo():
    """V3.1: undo dopo snap_ik_to_fk e snap_fk_to_ik.

    Entrambi gli operatori dichiarano REGISTER + UNDO, non lasciano side-effect
    fuori dallo stato undoable (nessun vincolo lasciato muto, il target non
    toccato da snap_ik_to_fk, i controller non toccati da snap_fk_to_ik) e il
    ripristino dello stato scritto riporta la posa valutata esattamente a
    quella precedente. In background bpy.ops.ed.undo non e' disponibile: la
    verifica simula l'undo riportando indietro i matrix_basis scritti.
    """
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    arm_obj, arm_data = _new_armature("RigV3Undo")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    assert bpy.ops.ctrl_def.generate() == {'FINISHED'}, "generate fallito"
    mod = _addon_module()
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    _seleziona_posa(arm_obj, None, False)
    _seleziona_posa(arm_obj, ("hand.L",), True)
    stg.ik_chain_length = 3
    bpy.context.view_layer.update()
    assert bpy.ops.ctrl_def.add_ik() == {'FINISHED'}, "add_ik fallito"

    # 1) REGISTER + UNDO dichiarati su entrambi gli operatori (l'identificatore
    # RNA registrato e' CTRL_DEF_OT_*: il prefisso del pacchetto diventa "_")
    for rna_name in ("CTRL_DEF_OT_snap_ik_to_fk", "CTRL_DEF_OT_snap_fk_to_ik"):
        cls = getattr(bpy.types, rna_name, None)
        assert cls is not None, f"classe {rna_name} non registrata"
        opzioni = set(getattr(cls, "bl_options", ()) or ())
        assert {'REGISTER', 'UNDO'} <= opzioni, \
            f"{rna_name}: bl_options={sorted(opzioni)} senza REGISTER+UNDO"

    def _eval_tr(nome):
        dg = bpy.context.evaluated_depsgraph_get()
        dg.update()
        return arm_obj.evaluated_get(dg).pose.bones[nome].matrix.translation.copy()

    def _basis_tutte():
        return {pb.name: pb.matrix_basis.copy() for pb in arm_obj.pose.bones}

    def _nessun_vincolo_muto():
        for pb in arm_obj.pose.bones:
            for con in pb.constraints:
                if con.type == 'IK' and getattr(con, "mute", False):
                    return False
        return True

    # --- snap_ik_to_fk: tocca solo i basis dei controller della catena ---
    pb_ik = arm_obj.pose.bones["IK_hand.L"]
    pb_ik.location = (0.4, 0.1, -0.2)
    bpy.context.view_layer.update()
    pre_vis = _eval_tr("hand.L")
    pre_basis = _basis_tutte()
    assert bpy.ops.ctrl_def.snap_ik_to_fk() == {'FINISHED'}, "snap_ik_to_fk fallito"
    bpy.context.view_layer.update()
    assert (_eval_tr("hand.L") - pre_vis).length < 1e-4, \
        "snap_ik_to_fk ha sporcato la posa visiva della catena"
    assert _nessun_vincolo_muto(), "snap_ik_to_fk ha lasciato vincoli IK muti"
    assert _matrici_vicine(_basis_tutte()["IK_hand.L"], pre_basis["IK_hand.L"]), \
        "snap_ik_to_fk ha mutato il basis del target IK"
    # mini-undo: si riportano indietro i basis scritti dall'operatore
    for pb in arm_obj.pose.bones:
        pb.matrix_basis = pre_basis[pb.name].copy()
    bpy.context.view_layer.update()
    assert (_eval_tr("hand.L") - pre_vis).length < 1e-4, \
        "il ripristino dello stato undoable non riporta la posa precedente"

    # --- snap_fk_to_ik: tocca solo il basis del target (e del pole) ---
    pre_vis2 = _eval_tr("hand.L")
    pre_basis2 = _basis_tutte()
    assert bpy.ops.ctrl_def.snap_fk_to_ik() == {'FINISHED'}, "snap_fk_to_ik fallito"
    bpy.context.view_layer.update()
    assert not _matrici_vicine(_basis_tutte()["IK_hand.L"], pre_basis2["IK_hand.L"]), \
        "snap_fk_to_ik non ha spostato il target IK"
    for n in ("arm.L", "forearm.L", "hand.L"):
        assert _matrici_vicine(_basis_tutte()[n], pre_basis2[n]), \
            f"snap_fk_to_ik ha mutato il basis del controller {n}"
    assert _nessun_vincolo_muto(), "snap_fk_to_ik ha lasciato vincoli IK muti"
    # mini-undo: il target torna dove era prima dell'operatore e la posa con lui
    arm_obj.pose.bones["IK_hand.L"].matrix_basis = pre_basis2["IK_hand.L"].copy()
    bpy.context.view_layer.update()
    assert (_eval_tr("hand.L") - pre_vis2).length < 1e-4, \
        "l'undo del target non ripristina esattamente la posa precedente"

    bpy.ops.object.mode_set(mode='OBJECT')


def test_v3_2_preset_pole_roundtrip():
    """V3.2: preset con ik_create_pole=True: round-trip save/load, add_ik con
    pole target creato e snap IK<->FK con pole attivo."""
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    arm_obj, arm_data = _new_armature("RigV3Pole")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    assert bpy.ops.ctrl_def.generate() == {'FINISHED'}, "generate fallito"
    # round-trip preset con pole attivo
    stg.ik_create_pole = True
    stg.ik_chain_length = 3
    cartella = tempfile.mkdtemp(prefix="ctrl_def_v3_pole_")
    percorso = os.path.join(cartella, "preset_pole.json")
    assert bpy.ops.ctrl_def.save_preset(filepath=percorso) == {'FINISHED'}, \
        "save_preset fallito"
    with open(percorso, "r", encoding="utf-8") as file_in:
        valori = json.load(file_in)
    assert valori.get("ik_create_pole") is True, \
        f"ik_create_pole non salvato nel preset: {valori.get('ik_create_pole')!r}"
    stg.ik_create_pole = False
    stg.ik_chain_length = 2
    assert bpy.ops.ctrl_def.load_preset(filepath=percorso) == {'FINISHED'}, \
        "load_preset fallito"
    assert stg.ik_create_pole is True and stg.ik_chain_length == 3, \
        (f"preset con pole non ripristinato: pole={stg.ik_create_pole} "
         f"len={stg.ik_chain_length}")
    # add_ik con pole attivo
    mod = _addon_module()
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    _seleziona_posa(arm_obj, None, False)
    _seleziona_posa(arm_obj, ("hand.L",), True)
    bpy.context.view_layer.update()
    assert bpy.ops.ctrl_def.add_ik() == {'FINISHED'}, "add_ik con pole fallito"
    assert arm_data.bones.get("IK_hand.L_pole") is not None, \
        "pole target non creato da add_ik"
    con = arm_obj.pose.bones["hand.L"].constraints.get("CTRL_DEF_IK")
    assert con is not None, "CTRL_DEF_IK assente dopo add_ik con pole"
    assert con.pole_target == arm_obj and con.pole_subtarget == "IK_hand.L_pole", \
        f"constraint senza pole: subtarget={getattr(con, 'pole_subtarget', None)!r}"

    def _punta():
        dg = bpy.context.evaluated_depsgraph_get()
        dg.update()
        ae = arm_obj.evaluated_get(dg)
        pb = ae.pose.bones["hand.L"]
        return ae.matrix_world @ (pb.matrix @ Vector((0.0, pb.bone.length, 0.0)))

    # snap IK -> FK con pole attivo: il riferimento al pole resta
    pb_ik = arm_obj.pose.bones["IK_hand.L"]
    pb_ik.location = (0.4, -0.3, -0.2)
    bpy.context.view_layer.update()
    assert bpy.ops.ctrl_def.snap_ik_to_fk() == {'FINISHED'}, \
        "snap_ik_to_fk con pole fallito"
    con_dopo = arm_obj.pose.bones["hand.L"].constraints.get("CTRL_DEF_IK")
    assert con_dopo is not None and con_dopo.pole_subtarget == "IK_hand.L_pole", \
        "snap_ik_to_fk ha perso il riferimento al pole"
    # snap FK -> IK con pole: posa FK piegata, ritorno a IK stabile
    con_dopo.influence = 0.0
    pb_fore = arm_obj.pose.bones["forearm.L"]
    pb_fore.rotation_mode = "XYZ"
    pb_fore.rotation_euler = (0.55, 0.0, 0.0)
    bpy.context.view_layer.update()
    punta_fk = _punta().copy()
    assert bpy.ops.ctrl_def.snap_fk_to_ik() == {'FINISHED'}, \
        "snap_fk_to_ik con pole fallito"
    con_dopo.influence = 1.0
    bpy.context.view_layer.update()
    delta = (_punta() - punta_fk).length
    assert delta < 1e-3, f"round-trip con pole non stabile: delta={delta:.6f}"
    con_fin = arm_obj.pose.bones["hand.L"].constraints.get("CTRL_DEF_IK")
    assert con_fin is not None and con_fin.pole_subtarget == "IK_hand.L_pole", \
        "pole perso dopo snap_fk_to_ik"

    bpy.ops.object.mode_set(mode='OBJECT')


def test_v3_3_catena_lunga():
    """V3.3: catene oltre 3 bone (5 controller): add_ik, snap IK->FK,
    snap FK->IK e rig_check senza troncare o fallire."""
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.parent = "CHAIN"
    stg.ik_chain_length = 5
    arm_obj, arm_data = _new_armature("RigV3Lunga")
    bpy.ops.object.mode_set(mode='EDIT')
    nomi_def = ["DEF_s1", "DEF_s2", "DEF_s3", "DEF_s4", "DEF_s5"]
    z = 0.0
    padre = None
    for n in nomi_def:
        eb = arm_data.edit_bones.new(n)
        eb.head = Vector((0.0, 0.0, z))
        eb.tail = Vector((0.0, 0.0, z + 0.4))
        eb.use_connect = False
        if padre is not None:
            eb.parent = padre
        padre = eb
        z += 0.4
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, nomi_def)
    assert bpy.ops.ctrl_def.generate() == {'FINISHED'}, "generate fallito"
    mod = _addon_module()
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    # con tutti e 5 i controller selezionati la catena si legge intera
    _seleziona_posa(arm_obj, ("s1", "s2", "s3", "s4", "s5"), True)
    bpy.context.view_layer.update()
    catene = mod._selected_ctrl_chains(arm_obj)
    assert catene == [["s1", "s2", "s3", "s4", "s5"]], \
        f"catena di 5 letta male: {catene}"
    # con il solo controller di punta selezionato add_ik risale i genitori
    _seleziona_posa(arm_obj, None, False)
    _seleziona_posa(arm_obj, ("s5",), True)
    bpy.context.view_layer.update()
    assert bpy.ops.ctrl_def.add_ik() == {'FINISHED'}, \
        "add_ik su catena di 5 fallito"
    con = arm_obj.pose.bones["s5"].constraints.get("CTRL_DEF_IK")
    assert con is not None and con.type == 'IK', \
        "CTRL_DEF_IK assente sulla catena lunga"
    assert con.chain_count == 5, f"chain_count={con.chain_count} invece di 5"
    assert arm_data.bones.get("IK_s5") is not None, \
        "target IK della catena lunga assente"
    operatori = sys.modules.get(mod.__package__ + ".ctrl_def_mods.ctrl_def_operators")
    if operatori is None:
        operatori = importlib.import_module(
            mod.__package__ + ".ctrl_def_mods.ctrl_def_operators")
    catene_ik = operatori._collect_ik_chains(arm_obj, mod._read_registry(arm_obj))
    assert catene_ik == [["s1", "s2", "s3", "s4", "s5"]], \
        f"_collect_ik_chains ha troncato la catena: {catene_ik}"

    def _punta():
        dg = bpy.context.evaluated_depsgraph_get()
        dg.update()
        ae = arm_obj.evaluated_get(dg)
        pb = ae.pose.bones["s5"]
        return ae.matrix_world @ (pb.matrix @ Vector((0.0, pb.bone.length, 0.0)))

    # snap IK -> FK: la catena di 5 resta esattamente nella posa IK
    pb_ik = arm_obj.pose.bones["IK_s5"]
    pb_ik.location = (0.5, 0.2, -0.3)
    bpy.context.view_layer.update()
    punta_ik = _punta().copy()
    _seleziona_posa(arm_obj, ("s1", "s2", "s3", "s4", "s5"), True)
    bpy.context.view_layer.update()
    assert bpy.ops.ctrl_def.snap_ik_to_fk() == {'FINISHED'}, \
        "snap_ik_to_fk su catena lunga fallito"
    bpy.context.view_layer.update()
    delta = (_punta() - punta_ik).length
    assert delta < 1e-3, f"snap_ik_to_fk ha mosso la catena lunga: {delta:.6f}"
    # snap FK -> IK: posa FK piegata al centro, ritorno a IK stabile
    con.influence = 0.0
    pb_s3 = arm_obj.pose.bones["s3"]
    pb_s3.rotation_mode = "XYZ"
    pb_s3.rotation_euler = (0.0, 0.5, 0.0)
    bpy.context.view_layer.update()
    punta_fk = _punta().copy()
    assert bpy.ops.ctrl_def.snap_fk_to_ik() == {'FINISHED'}, \
        "snap_fk_to_ik su catena lunga fallito"
    con.influence = 1.0
    bpy.context.view_layer.update()
    delta = (_punta() - punta_fk).length
    assert delta < 1e-3, \
        f"round-trip FK->IK su catena lunga non stabile: {delta:.6f}"
    # rig_check non fallisce sulla catena lunga
    res_rc = bpy.ops.ctrl_def.rig_check()
    assert res_rc == {'FINISHED'}, f"rig_check su catena lunga: {res_rc}"

    bpy.ops.object.mode_set(mode='OBJECT')


def test_v3_4_due_catene_snap_indipendenti():
    """V3.4: due catene IK con snap incrociato: lo snap di una catena non
    sporca ne' rompe l'altra; con entrambe selezionate agisce su entrambe."""
    arm_obj, arm_data = _rig_due_catene_v3("RigV3DueCatene")
    mod = _addon_module()
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    # pose diverse sulle due catene
    arm_obj.pose.bones["IK_hand.L"].location = (0.4, 0.1, -0.2)
    arm_obj.pose.bones["IK_foot.L"].location = (-0.3, 0.2, 0.1)
    bpy.context.view_layer.update()

    def _basis(nome):
        return arm_obj.pose.bones[nome].matrix_basis.copy()

    def _eval_tr(nome):
        dg = bpy.context.evaluated_depsgraph_get()
        dg.update()
        return arm_obj.evaluated_get(dg).pose.bones[nome].matrix.translation.copy()

    vis_braccio = _eval_tr("hand.L")
    vis_gamba = _eval_tr("foot.L")

    # --- snap IK->FK con solo la catena braccio selezionata ---
    _seleziona_posa(arm_obj, None, False)
    _seleziona_posa(arm_obj, ("arm.L", "forearm.L", "hand.L"), True)
    bpy.context.view_layer.update()
    assert bpy.ops.ctrl_def.snap_ik_to_fk() == {'FINISHED'}
    bpy.context.view_layer.update()
    assert (_eval_tr("foot.L") - vis_gamba).length < 1e-4, \
        "snap IK->FK del braccio ha mosso la gamba"
    assert (_eval_tr("hand.L") - vis_braccio).length < 1e-4, \
        "snap IK->FK non ha allineato il braccio alla sua posa IK"
    # il basis della gamba resta quello di riposo (identita'): nessuna
    # scrittura FK sulla catena non selezionata (il target IK_foot.L e'
    # posto dal test stesso, quindi non e' in riposo: lo copre la fase 2)
    for n in ("thigh.L", "shin.L", "foot.L"):
        pb = arm_obj.pose.bones[n]
        assert _matrici_vicine(pb.matrix_basis, Matrix()), \
            f"snap IK->FK del braccio ha scritto il basis di {n}"

    # --- snap FK->IK con solo il braccio selezionato: la gamba resta intatta ---
    con_a = arm_obj.pose.bones["hand.L"].constraints.get("CTRL_DEF_IK")
    con_a.influence = 0.0
    pb_fore = arm_obj.pose.bones["forearm.L"]
    pb_fore.rotation_mode = "XYZ"
    pb_fore.rotation_euler = (0.35, 0.0, 0.0)
    bpy.context.view_layer.update()
    pre_tutte = {pb.name: pb.matrix_basis.copy() for pb in arm_obj.pose.bones}
    punta_fk = _coda_world_v3(arm_obj, "hand.L")
    _seleziona_posa(arm_obj, None, False)
    _seleziona_posa(arm_obj, ("arm.L", "forearm.L", "hand.L"), True)
    bpy.context.view_layer.update()
    assert bpy.ops.ctrl_def.snap_fk_to_ik() == {'FINISHED'}
    con_a.influence = 1.0
    bpy.context.view_layer.update()
    for n, base in pre_tutte.items():
        if n in ("arm.L", "forearm.L", "hand.L", "IK_hand.L"):
            continue
        assert _matrici_vicine(_basis(n), base), \
            f"snap FK->IK del braccio ha mutato {n}"
    delta = (_coda_world_v3(arm_obj, "hand.L") - punta_fk).length
    assert delta < 1e-3, \
        f"round-trip FK->IK del braccio non stabile: {delta:.6f}"
    assert (_eval_tr("foot.L") - vis_gamba).length < 1e-4, \
        "snap FK->IK del braccio ha mosso la gamba"
    # il braccio e' ora nella posa FK del round-trip: si ricaptura il
    # baseline prima della fase con entrambe le catene
    vis_braccio = _eval_tr("hand.L")

    # --- entrambe le catene selezionate: lo snap agisce su entrambe ---
    _seleziona_posa(arm_obj, None, False)
    _seleziona_posa(arm_obj, ("arm.L", "forearm.L", "hand.L",
                              "thigh.L", "shin.L", "foot.L"), True)
    bpy.context.view_layer.update()
    assert bpy.ops.ctrl_def.snap_ik_to_fk() == {'FINISHED'}
    bpy.context.view_layer.update()
    # la gamba ora ha il basis scritto dalla sua posa IK (prima era a riposo)
    gamba_scritta = arm_obj.pose.bones["foot.L"].matrix_basis.copy()
    assert not _matrici_vicine(gamba_scritta, Matrix()), \
        "con entrambe le catene selezionate la gamba non e' stata allineata"
    assert (_eval_tr("foot.L") - vis_gamba).length < 1e-4, \
        "snap IK->FK con entrambe le catene ha mosso la gamba"
    assert (_eval_tr("hand.L") - vis_braccio).length < 1e-4, \
        "snap IK->FK con entrambe le catene ha mosso il braccio"
    # snap FK->IK su entrambe: i basis scritti coincidono con le pose IK,
    # quindi i target restano al loro posto e nessuna catena si muove
    pre_tutte2 = {pb.name: pb.matrix_basis.copy() for pb in arm_obj.pose.bones}
    assert bpy.ops.ctrl_def.snap_fk_to_ik() == {'FINISHED'}
    bpy.context.view_layer.update()
    for n, base in pre_tutte2.items():
        assert _matrici_vicine(_basis(n), base), \
            f"snap FK->IK su entrambe ha mutato inattesamente {n}"
    assert (_eval_tr("hand.L") - vis_braccio).length < 1e-4
    assert (_eval_tr("foot.L") - vis_gamba).length < 1e-4

    bpy.ops.object.mode_set(mode='OBJECT')


def _coda_world_v3(arm_obj, nome):
    """Tail world valutata del pose bone indicato."""
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    ae = arm_obj.evaluated_get(dg)
    pb = ae.pose.bones[nome]
    return ae.matrix_world @ (pb.matrix @ Vector((0.0, pb.bone.length, 0.0)))


def test_v3_5_bake_multicatena():
    """V3.5: bake_ik_to_fk su tutte le catene selezionate in un colpo.

    Con due catene IK e la sola catena braccio selezionata, il bake cuoce e
    libera SOLO il braccio (constraint e driver), lasciando la gamba intatta;
    la seconda passata libera la gamba. Con una sola catena il comportamento
    resta quello dei test esistenti (bake della catena selezionata).
    """
    arm_obj, arm_data = _rig_due_catene_v3("RigV3BakeMulti")
    mod = _addon_module()
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    bpy.context.view_layer.update()
    arm_obj.pose.bones["IK_hand.L"].location = (0.4, 0.1, -0.2)
    arm_obj.pose.bones["IK_foot.L"].location = (-0.3, 0.2, 0.1)
    bpy.context.view_layer.update()
    assert bpy.ops.ctrl_def.apply_ik_fk() == {'FINISHED'}, "apply_ik_fk fallito"

    def _eval_tr(nome):
        dg = bpy.context.evaluated_depsgraph_get()
        dg.update()
        return arm_obj.evaluated_get(dg).pose.bones[nome].matrix.translation.copy()

    vis_braccio = _eval_tr("hand.L")
    vis_gamba = _eval_tr("foot.L")
    scn = bpy.context.scene
    scn.frame_start = 1
    scn.frame_end = 1

    # --- bake con solo la catena braccio selezionata ---
    _seleziona_posa(arm_obj, None, False)
    _seleziona_posa(arm_obj, ("arm.L", "forearm.L", "hand.L"), True)
    bpy.context.view_layer.update()
    assert bpy.ops.ctrl_def.bake_ik_to_fk() == {'FINISHED'}, \
        "bake multi-catena fallito"
    assert arm_obj.pose.bones["hand.L"].constraints.get("CTRL_DEF_IK") is None, \
        "il bake non ha rimosso il constraint del braccio"
    percorsi = {fc.data_path for fc in arm_obj.animation_data.drivers}
    assert 'pose.bones["hand.L"].constraints["CTRL_DEF_IK"].influence' not in percorsi, \
        "driver IK/FK del braccio lasciato orfano dal bake"
    con_g = arm_obj.pose.bones["foot.L"].constraints.get("CTRL_DEF_IK")
    assert con_g is not None, \
        "il bake ha rimosso il constraint della catena NON selezionata"
    assert 'pose.bones["foot.L"].constraints["CTRL_DEF_IK"].influence' in percorsi, \
        "il bake ha rimosso il driver della catena NON selezionata"
    bpy.context.view_layer.update()
    assert (_eval_tr("hand.L") - vis_braccio).length < 1e-3, \
        "il bake non ha conservato la posa del braccio"
    assert (_eval_tr("foot.L") - vis_gamba).length < 1e-3, \
        "il bake ha mosso la gamba non selezionata"

    # --- seconda passata: bake della gamba restante ---
    _seleziona_posa(arm_obj, None, False)
    _seleziona_posa(arm_obj, ("thigh.L", "shin.L", "foot.L"), True)
    bpy.context.view_layer.update()
    assert bpy.ops.ctrl_def.bake_ik_to_fk() == {'FINISHED'}, \
        "bake della gamba fallito"
    assert arm_obj.pose.bones["foot.L"].constraints.get("CTRL_DEF_IK") is None, \
        "il bake non ha rimosso il constraint della gamba"
    percorsi2 = {fc.data_path for fc in arm_obj.animation_data.drivers}
    assert not any("influence" in p for p in percorsi2), \
        f"driver IK/FK orfani dopo il bake completo: {sorted(percorsi2)}"
    bpy.context.view_layer.update()
    assert (_eval_tr("foot.L") - vis_gamba).length < 1e-3, \
        "il bake della gamba non ha conservato la posa"

    bpy.ops.object.mode_set(mode='OBJECT')


def test_i18n_items_dinamiche_ik_e_browser():
    """I18N dinamica anche sulle enum IK/Browser (caccia bug v1.0.0, F5).

    ik_pole_source, ik_target_space e bone_layer_filter usavano liste statiche
    valutate una sola volta all'import: cambiando lingua le tendine restavano
    nella lingua di avvio, violando la i18n dinamica promessa dalla Fase A
    ("incluse le EnumProperty"). Ora devono usare callback _items_* con cache
    e seguire la lingua corrente.
    """
    mod = _addon_module()
    for nome in ("_items_ik_pole_source", "_items_ik_target_space",
                 "_items_bone_layer_filter"):
        assert hasattr(mod, nome), f"Callback {nome} mancante nel package"

    # Prime voci = default storici (con callback il default e' l'indice 0)
    assert mod._items_ik_pole_source(None, None)[0][0] == "BONE", \
        f"Prima voce ik_pole_source: {mod._items_ik_pole_source(None, None)!r}"
    assert mod._items_ik_target_space(None, None)[0][0] == "WORLD", \
        f"Prima voce ik_target_space: {mod._items_ik_target_space(None, None)!r}"
    assert mod._items_bone_layer_filter(None, None)[0][0] == "ALL", \
        f"Prima voce bone_layer_filter: {mod._items_bone_layer_filter(None, None)!r}"

    # La cache deve trattenere gli elenchi delle tre nuove callback (slot 3-5)
    cache = getattr(mod, "_ITEMS_CACHE", None) or \
        mod._items_ik_pole_source.__globals__["_ITEMS_CACHE"]
    assert len(cache) >= 6, f"Cache items incompleta: {len(cache)} celle"
    for slot in (3, 4, 5):
        assert cache[slot], f"Cella {slot} della cache items vuota"

    # Etichette IT/EN: si forza la lingua sostituendo tr() nello spazio dei
    # nomi del modulo che definisce le callback (pattern dei test esistenti).
    _globs_props = mod._items_ik_pole_source.__globals__
    _tr_reale = _globs_props["tr"]

    def _tr_forzato(lingua):
        return lambda chiave, lang=None: _tr_reale(chiave, lingua)

    try:
        _globs_props["tr"] = _tr_forzato("it")
        pole_it = {v[0]: v[1] for v in mod._items_ik_pole_source(None, None)}
        space_it = {v[0]: v[1] for v in mod._items_ik_target_space(None, None)}
        layer_it = {v[0]: v[1] for v in mod._items_bone_layer_filter(None, None)}
        _globs_props["tr"] = _tr_forzato("en")
        pole_en = {v[0]: v[1] for v in mod._items_ik_pole_source(None, None)}
        space_en = {v[0]: v[1] for v in mod._items_ik_target_space(None, None)}
        layer_en = {v[0]: v[1] for v in mod._items_bone_layer_filter(None, None)}
    finally:
        _globs_props["tr"] = _tr_reale

    assert pole_it.get("MESH") == "Mesh / Vuoto", f"pole MESH IT: {pole_it}"
    assert pole_en.get("MESH") == "Mesh / Empty", f"pole MESH EN: {pole_en}"
    assert space_it.get("WORLD") == "Mondo", f"space WORLD IT: {space_it}"
    assert space_en.get("WORLD") == "World", f"space WORLD EN: {space_en}"
    assert space_it.get("LOCAL") == "Locale", f"space LOCAL IT: {space_it}"
    assert space_en.get("LOCAL") == "Local", f"space LOCAL EN: {space_en}"
    assert layer_it.get("ALL") == "Tutti", f"layer ALL IT: {layer_it}"
    assert layer_en.get("ALL") == "All", f"layer ALL EN: {layer_en}"
    assert layer_it.get("OTHER") == "Altro", f"layer OTHER IT: {layer_it}"
    assert layer_en.get("OTHER") == "Other", f"layer OTHER EN: {layer_en}"
    # Voci attese complete
    assert [v[0] for v in mod._items_ik_target_space(None, None)] == \
        ["WORLD", "LOCAL", "OBJECT"], "Voci ik_target_space inattese"
    assert [v[0] for v in mod._items_bone_layer_filter(None, None)] == \
        ["ALL", "DEF", "MCH", "ORG", "CTRL", "IK", "OTHER"], \
        "Voci bone_layer_filter inattese"

    # Le tre proprieta' devono dichiarare la callback, non una lista statica:
    # si verifica sul sorgente del modulo proprieta'.
    percorso_props = os.path.join(_REPO_ROOT, "ctrl_def_mods",
                                  "ctrl_def_properties.py")
    with open(percorso_props, "r", encoding="utf-8") as file_props:
        sorgente = file_props.read()
    for callback in ("_items_ik_pole_source", "_items_ik_target_space",
                     "_items_bone_layer_filter"):
        assert ("items=" + callback) in sorgente, \
            f"{callback} non usata come items dinamico su ctrl_def_properties.py"


def test_bug_hunt_ui_and_driver_fixes():
    """Regressioni caccia bug v1.0.0: driver IK/FK senza update_tag manuale,
    space switching UI + multi-spazio, invoke su manifest/manifest_diff/remap,
    prefix_def vuoto e _is_def_bone."""
    _reset()
    mod = _addon_module()
    ops_mod = sys.modules[mod.__name__ + ".ctrl_def_mods.ctrl_def_operators"]
    ui_mod = sys.modules[mod.__name__ + ".ctrl_def_mods.ctrl_def_ui"]

    # 1) _on_ik_fk_update aggiorna il driver influence subito senza arm.update_tag() manuale
    arm_obj, arm_data = _new_armature("RigBugIkFk")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(arm_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    assert bpy.ops.ctrl_def.generate() == {'FINISHED'}
    stg = bpy.context.scene.ctrl_def_settings
    stg.ik_chain_length = 3
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    _seleziona_posa(arm_obj, ("arm.L", "forearm.L", "hand.L"), True)
    assert bpy.ops.ctrl_def.add_ik() == {'FINISHED'}
    assert bpy.ops.ctrl_def.apply_ik_fk() == {'FINISHED'}
    stg.ik_fk_switch = 0.0
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    inf0 = arm_obj.evaluated_get(dg).pose.bones["hand.L"].constraints["CTRL_DEF_IK"].influence
    assert inf0 < 1e-4, f"ik_fk_switch=0.0 non ha aggiornato influence: {inf0}"
    assert "ik_fk" not in (arm_obj.pose.bones.get("IK_hand.L_pole") or {}), \
        "ik_fk non deve finire sui pole"
    stg.ik_fk_switch = 1.0
    bpy.context.view_layer.update()
    dg2 = bpy.context.evaluated_depsgraph_get()
    dg2.update()
    inf1 = arm_obj.evaluated_get(dg2).pose.bones["hand.L"].constraints["CTRL_DEF_IK"].influence
    assert abs(inf1 - 1.0) < 1e-4, f"ik_fk_switch=1.0 non ha aggiornato influence: {inf1}"

    # 2) set_ik_target_space: UI passa stg.ik_target_space e posa resta invariata su WORLD->LOCAL->OBJECT->WORLD
    arm_obj.pose.bones["IK_hand.L"].location = (0.3, -0.2, -0.1)
    bpy.context.view_layer.update()
    dg3 = bpy.context.evaluated_depsgraph_get()
    dg3.update()
    mat0 = arm_obj.evaluated_get(dg3).pose.bones["hand.L"].matrix.copy()
    for sp in ("LOCAL", "OBJECT", "WORLD"):
        assert bpy.ops.ctrl_def.set_ik_target_space(space=sp) == {'FINISHED'}
        dg_s = bpy.context.evaluated_depsgraph_get()
        dg_s.update()
        mat_s = arm_obj.evaluated_get(dg_s).pose.bones["hand.L"].matrix.copy()
        err = max(abs(mat0[r][c] - mat_s[r][c]) for r in range(4) for c in range(4))
        assert err < 1e-3, f"set_ik_target_space({sp}) ha alterato la posa di hand.L: {err}"

    # UI draw deve inoltrare stg.ik_target_space al pulsante dell'operatore
    spazi_assegnati = []

    class _OpProxy:
        def __setattr__(self, k, v):
            if k == "space":
                spazi_assegnati.append(v)

    class _LayoutProxy:
        scale_y = 1.0
        def label(self, **kw): pass
        def prop(self, *a, **kw): pass
        def operator(self, idname, text="", icon="NONE"): return _OpProxy()
        def row(self, align=False): return self
        def column(self, align=False): return self
        def box(self): return self
        def panel(self, k, default_closed=False): return (self, self)

    stg.ik_target_space = "LOCAL"
    ui_mod.CTRLDEF_PT_panel.draw(type("P", (), {"layout": _LayoutProxy()})(), bpy.context)
    assert "LOCAL" in spazi_assegnati, f"UI non passa ik_target_space a set_ik_target_space: {spazi_assegnati}"

    # 3) manifest / manifest_diff / remap espongono invoke() per la UI
    assert "invoke" in ops_mod.CTRLDEF_OT_manifest.__dict__, "CTRLDEF_OT_manifest senza invoke()"
    assert "invoke" in ops_mod.CTRLDEF_OT_manifest_diff.__dict__, "CTRLDEF_OT_manifest_diff senza invoke()"
    assert "invoke" in ops_mod.CTRLDEF_OT_remap.__dict__, "CTRLDEF_OT_remap senza invoke()"

    # 4) remap senza nomi espliciti risolve sorgente selezionata -> destinazione attiva
    src_obj, src_data = _new_armature("RigBugRemapSrc")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(src_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    stg.prefix_ctrl = ""
    _seleziona_def(src_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    assert bpy.ops.ctrl_def.generate() == {'FINISHED'}
    mod._ensure_armature_mode(bpy.context, src_obj, 'POSE')
    src_obj.pose.bones["arm.L"].rotation_mode = 'XYZ'
    src_obj.pose.bones["arm.L"].rotation_euler = (0.25, 0.0, 0.0)
    bpy.context.view_layer.update()

    dst_obj, dst_data = _new_armature("RigBugRemapDst")
    bpy.ops.object.mode_set(mode='EDIT')
    _build_chain(dst_data)
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(dst_obj, ("DEF_arm.L", "DEF_forearm.L", "DEF_hand.L"))
    assert bpy.ops.ctrl_def.generate() == {'FINISHED'}

    bpy.ops.object.mode_set(mode='OBJECT')
    for o in bpy.data.objects:
        o.select_set(False)
    src_obj.select_set(True)
    dst_obj.select_set(True)
    bpy.context.view_layer.objects.active = dst_obj
    assert bpy.ops.ctrl_def.remap() == {'FINISHED'}, "remap senza argomenti da contesto fallito"
    dg_r = bpy.context.evaluated_depsgraph_get()
    dg_r.update()
    rot_dst = dst_obj.evaluated_get(dg_r).pose.bones["arm.L"].matrix.to_quaternion()
    rot_src = src_obj.evaluated_get(dg_r).pose.bones["arm.L"].matrix.to_quaternion()
    assert rot_dst.rotation_difference(rot_src).angle < 1e-3, "remap auto-resolve non ha copiato la posa"

    # 5) _is_def_bone(bone, "") e rig senza prefisso DEF_
    assert mod._is_def_bone(type("B", (), {"name": "CTRL_x"})(), "") is False, \
        "_is_def_bone con prefix vuoto non deve matchare tutto"
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.prefix_def = ""
    stg.prefix_ctrl = "CTRL_"
    arm_np, data_np = _new_armature("RigNoPrefix")
    bpy.ops.object.mode_set(mode='EDIT')
    _add_bone(data_np, "spine", (0, 0, 0), (0, 0, 0.5))
    _add_bone(data_np, "chest", (0, 0, 0.5), (0, 0, 1.0), "spine")
    bpy.ops.object.mode_set(mode='OBJECT')
    _seleziona_def(arm_np, ("spine", "chest"))
    assert bpy.ops.ctrl_def.generate() == {'FINISHED'}
    assert "CTRL_spine" in data_np.bones and "CTRL_chest" in data_np.bones
    assert bpy.ops.ctrl_def.bind_actd() == {'FINISHED'}
    assert bpy.ops.ctrl_def.rig_score() == {'FINISHED'}
    assert "DEF senza gruppo CTRL_" not in arm_np.get("_ctrl_def_last_rig_score", ""), \
        "rig_score 3.3 non deve trattare CTRL_ come DEF quando prefix_def=''"


def test_realistic_biped_deformed_mesh_all_29_ops():
    """E2E su scheletro bipede completo (spine, head, .L/.R braccia, dita, gambe)
    con mesh deformata, multi-layer DEF->ORG->MCH->CTRL, pose/IK multi-catena,
    legacy rig_check/rig_migrate, naming_doctor, remap, handoff/restore e remove."""
    _reset()
    mod = _addon_module()
    ops_mod = sys.modules[mod.__name__ + ".ctrl_def_mods.ctrl_def_operators"]
    stg = bpy.context.scene.ctrl_def_settings
    stg.pipeline_mode = "DEF_ORG_MCH_CTRL"
    stg.parent = "CHAIN"
    stg.ik_create_pole = True
    stg.ik_chain_length = 3

    arm_obj, arm_data = _new_armature("BipedMaster")
    bpy.ops.object.mode_set(mode='EDIT')
    specs = [
        ("DEF_root", (0, 0, 0), (0, 0.2, 0), None),
        ("DEF_pelvis", (0, 0, 0.90), (0, 0, 1.05), "DEF_root"),
        ("DEF_spine", (0, 0, 1.05), (0, 0, 1.30), "DEF_pelvis"),
        ("DEF_chest", (0, 0, 1.30), (0, 0, 1.55), "DEF_spine"),
        ("DEF_neck", (0, 0, 1.55), (0, 0, 1.65), "DEF_chest"),
        ("DEF_head", (0, 0, 1.65), (0, 0.02, 1.90), "DEF_neck"),
    ]
    for s, sg in (("L", 1.0), ("R", -1.0)):
        specs += [
            (f"DEF_clavicle.{s}", (sg * 0.05, 0, 1.50), (sg * 0.18, 0, 1.52), "DEF_chest"),
            (f"DEF_upperarm.{s}", (sg * 0.18, 0, 1.52), (sg * 0.45, -0.04, 1.45), f"DEF_clavicle.{s}"),
            (f"DEF_forearm.{s}", (sg * 0.45, -0.04, 1.45), (sg * 0.72, 0.02, 1.40), f"DEF_upperarm.{s}"),
            (f"DEF_hand.{s}", (sg * 0.72, 0.02, 1.40), (sg * 0.85, 0.02, 1.38), f"DEF_forearm.{s}"),
            (f"DEF_finger_index.{s}", (sg * 0.85, 0.04, 1.38), (sg * 0.93, 0.04, 1.36), f"DEF_hand.{s}"),
            (f"DEF_thigh.{s}", (sg * 0.10, 0, 0.90), (sg * 0.10, 0.04, 0.50), "DEF_pelvis"),
            (f"DEF_shin.{s}", (sg * 0.10, 0.04, 0.50), (sg * 0.10, 0.0, 0.12), f"DEF_thigh.{s}"),
            (f"DEF_foot.{s}", (sg * 0.10, 0.0, 0.12), (sg * 0.10, -0.18, 0.04), f"DEF_shin.{s}"),
            (f"DEF_toe.{s}", (sg * 0.10, -0.18, 0.04), (sg * 0.10, -0.26, 0.02), f"DEF_foot.{s}"),
        ]
    for n, h, t, p in specs:
        eb = _add_bone(arm_data, n, h, t, p)
        eb.use_deform = True
    bpy.ops.object.mode_set(mode='OBJECT')

    # Mesh deformata collegata all'armatura
    mesh_data = bpy.data.meshes.new("BipedBodyMesh")
    mesh_obj = bpy.data.objects.new("BipedBody", mesh_data)
    bpy.context.scene.collection.objects.link(mesh_obj)
    verts = [(0.45, -0.04, 1.45), (0.72, 0.02, 1.40), (0.85, 0.02, 1.38),
             (-0.45, -0.04, 1.45), (-0.72, 0.02, 1.40), (-0.85, 0.02, 1.38),
             (0.10, 0.0, 0.12), (-0.10, 0.0, 0.12)]
    mesh_data.from_pydata(verts, [], [(0, 1, 2), (3, 4, 5)])
    mesh_data.update()
    m_mod = mesh_obj.modifiers.new("Armature", 'ARMATURE')
    m_mod.object = arm_obj
    mesh_obj.vertex_groups.new(name="DEF_hand.L").add([0, 1, 2], 1.0, 'REPLACE')
    mesh_obj.vertex_groups.new(name="DEF_hand.R").add([3, 4, 5], 1.0, 'REPLACE')
    mesh_obj.vertex_groups.new(name="DEF_foot.L").add([6], 1.0, 'REPLACE')
    mesh_obj.vertex_groups.new(name="DEF_foot.R").add([7], 1.0, 'REPLACE')

    bpy.context.view_layer.objects.active = arm_obj
    arm_obj.select_set(True)
    assert bpy.ops.ctrl_def.generate() == {'FINISHED'}
    assert bpy.ops.ctrl_def.bind_actd() == {'FINISHED'}

    # Verifica deformazione reale della mesh quando il controller ruota
    mod._ensure_armature_mode(bpy.context, arm_obj, 'POSE')
    dg0 = bpy.context.evaluated_depsgraph_get()
    dg0.update()
    v2_before = mesh_obj.evaluated_get(dg0).data.vertices[2].co.copy()
    arm_obj.pose.bones["upperarm.L"].rotation_mode = 'XYZ'
    arm_obj.pose.bones["upperarm.L"].rotation_euler = (0.0, 0.0, 0.5)
    bpy.context.view_layer.update()
    dg1 = bpy.context.evaluated_depsgraph_get()
    dg1.update()
    v2_after = mesh_obj.evaluated_get(dg1).data.vertices[2].co.copy()
    assert (v2_after - v2_before).length > 0.05, "Mesh non deformata dal controller upperarm.L"
    arm_obj.pose.bones["upperarm.L"].rotation_euler = (0.0, 0.0, 0.0)
    bpy.context.view_layer.update()

    # IK multi-catena (braccio L/R, gamba L/R) con pole_source='MESH'
    stg.ik_pole_source = 'MESH'
    _seleziona_posa(arm_obj, None, False)
    _seleziona_posa(arm_obj, ("hand.L", "hand.R", "foot.L", "foot.R"), True)
    assert bpy.ops.ctrl_def.add_ik() == {'FINISHED'}
    assert bpy.ops.ctrl_def.apply_ik_fk() == {'FINISHED'}
    for tip in ("hand.L", "hand.R", "foot.L", "foot.R"):
        assert arm_data.bones.get("IK_" + tip) is not None
        assert arm_data.bones.get("IK_" + tip + "_pole") is not None

    # Snap IK->FK e FK->IK su singola catena selezionata (braccio.L)
    arm_obj.pose.bones["IK_hand.L"].location = (-0.1, -0.15, -0.1)
    bpy.context.view_layer.update()
    _seleziona_posa(arm_obj, None, False)
    _seleziona_posa(arm_obj, ("upperarm.L", "forearm.L", "hand.L"), True)
    assert bpy.ops.ctrl_def.snap_ik_to_fk() == {'FINISHED'}
    assert bpy.ops.ctrl_def.snap_fk_to_ik() == {'FINISHED'}

    # Bake selettivo: cuoce solo il braccio.L lasciando intatti hand.R/foot.L/foot.R
    bpy.context.scene.frame_start = 1
    bpy.context.scene.frame_end = 2
    assert bpy.ops.ctrl_def.bake_ik_to_fk() == {'FINISHED'}
    assert arm_obj.pose.bones["hand.L"].constraints.get("CTRL_DEF_IK") is None
    assert arm_obj.pose.bones["hand.R"].constraints.get("CTRL_DEF_IK") is not None

    # Export, pose, manifest, collection, picker, handoff/restore, score, diagnose
    tmpdir = tempfile.mkdtemp(prefix="ctrl_def_biped_")
    try:
        p_json = os.path.join(tmpdir, "map.json")
        p_csv = os.path.join(tmpdir, "map.csv")
        p_pose = os.path.join(tmpdir, "pose.json")
        p_man_a = os.path.join(tmpdir, "man_a.json")
        p_man_b = os.path.join(tmpdir, "man_b.json")
        p_pre = os.path.join(tmpdir, "preset.json")
        assert bpy.ops.ctrl_def.export_json(filepath=p_json) == {'FINISHED'}
        assert bpy.ops.ctrl_def.export_csv(filepath=p_csv) == {'FINISHED'}
        assert bpy.ops.ctrl_def.save_pose(filepath=p_pose) == {'FINISHED'}
        assert bpy.ops.ctrl_def.load_pose(filepath=p_pose, factor=0.5) == {'FINISHED'}
        assert bpy.ops.ctrl_def.save_preset(filepath=p_pre) == {'FINISHED'}
        assert bpy.ops.ctrl_def.load_preset(filepath=p_pre) == {'FINISHED'}
        assert bpy.ops.ctrl_def.manifest(filepath=p_man_a) == {'FINISHED'}
        assert bpy.ops.ctrl_def.auto_collection() == {'FINISHED'}
        assert bpy.ops.ctrl_def.character_picker() == {'FINISHED'}
        assert bpy.ops.ctrl_def.handoff_animator() == {'FINISHED'}
        assert bpy.ops.ctrl_def.restore_rigger() == {'FINISHED'}
        assert bpy.ops.ctrl_def.rig_score() == {'FINISHED'}
        assert bpy.ops.ctrl_def.diagnose() == {'FINISHED'}
        assert bpy.ops.ctrl_def.rig_check() == {'FINISHED'}
        assert bpy.ops.ctrl_def.naming_doctor(
            rename_map_json=json.dumps({"finger_index.L": "index_finger.L"})) == {'FINISHED'}
        assert bpy.ops.ctrl_def.manifest_diff(filepath=p_man_b, baseline=p_man_a) == {'FINISHED'}
        assert arm_obj.get("_ctrl_def_last_manifest_diff"), "manifest_diff non registrato dopo naming_doctor"
    finally:
        import shutil
        shutil.rmtree(tmpdir, ignore_errors=True)

    # Remove finale pulito
    bpy.ops.object.mode_set(mode='OBJECT')
    assert bpy.ops.ctrl_def.remove() == {'FINISHED'}
    assert mod._read_registry(arm_obj) == {}
    assert "DEF_hand.L" in arm_data.bones


def test_real_assets_rig_sintetici_and_audit_rig():
    """Esercizio in sola lettura sugli asset reali in _esperimenti (se presenti):
    migrazione legacy 0.5.2 di rig_sintetici.blend e audit di audit_rig.blend."""
    rig_sin = os.path.join(_REPO_ROOT, "_esperimenti", "test_funzionali", "rig_sintetici.blend")
    rig_aud = os.path.join(_REPO_ROOT, "_esperimenti", "audit_rig.blend")
    if not (os.path.isfile(rig_sin) and os.path.isfile(rig_aud)):
        return
    try:
        bpy.ops.wm.open_mainfile(filepath=rig_sin)
        arm_s = bpy.data.objects.get("RigA")
        assert arm_s is not None, "RigA assente in rig_sintetici.blend"
        bpy.context.view_layer.objects.active = arm_s
        arm_s.select_set(True)
        assert bpy.ops.ctrl_def.rig_check() == {'FINISHED'}
        chk_before = json.loads(arm_s["_ctrl_def_last_rig_check"])
        assert len(chk_before["constraint_on_root"]) == 4, f"Attesi 4 root IK in rig_sintetici: {chk_before}"
        assert bpy.ops.ctrl_def.rig_migrate() == {'FINISHED'}
        mig = json.loads(arm_s["_ctrl_def_last_rig_migrate"])
        assert len(mig["moved"]) == 4 and len(mig["drivers_added"]) == 4, f"Migrazione incompleta: {mig}"
        assert bpy.ops.ctrl_def.rig_check() == {'FINISHED'}
        chk_after = json.loads(arm_s["_ctrl_def_last_rig_check"])
        assert sum(len(v) for v in chk_after.values()) == 0, f"Residui dopo migrate: {chk_after}"
        bpy.ops.object.mode_set(mode='POSE')
        assert bpy.ops.ctrl_def.snap_fk_to_ik() == {'FINISHED'}
        assert bpy.ops.ctrl_def.snap_ik_to_fk() == {'FINISHED'}
        bpy.context.scene.frame_start = 1
        bpy.context.scene.frame_end = 2
        assert bpy.ops.ctrl_def.bake_ik_to_fk() == {'FINISHED'}

        bpy.ops.wm.open_mainfile(filepath=rig_aud)
        arm_a = bpy.data.objects.get("Armature")
        assert arm_a is not None, "Armature assente in audit_rig.blend"
        bpy.context.view_layer.objects.active = arm_a
        arm_a.select_set(True)
        assert bpy.ops.ctrl_def.diagnose() == {'FINISHED'}
        assert bpy.ops.ctrl_def.rig_check() == {'FINISHED'}
        assert bpy.ops.ctrl_def.rig_score() == {'FINISHED'}
        assert bpy.ops.ctrl_def.bind_actd() == {'FINISHED'}
        assert bpy.ops.ctrl_def.auto_collection() == {'FINISHED'}
        assert bpy.ops.ctrl_def.character_picker() == {'FINISHED'}
    finally:
        _reset()


def test_v110_flexible_chain_custom_collection_and_constraints():
    # v1.1.0: generazione da bone arbitrari senza DEF_, Bone Collection custom,
    # constraint flessibili nativi (COPY_ROTATION, DAMPED_TRACK, CHILD_OF) e
    # auto_bind_on_generate in un solo click.
    _reset()
    arm_obj, arm_data = _new_armature("FlexChainV110")
    bpy.ops.object.mode_set(mode='EDIT')
    b1 = _add_bone(arm_data, "Spine", (0, 0, 0), (0, 0, 0.5))
    b2 = _add_bone(arm_data, "Chest", (0, 0, 0.5), (0, 0, 1.0))
    b2.parent = b1
    b3 = _add_bone(arm_data, "Tail.001", (0, 0, 1.0), (0, 0, 1.5))
    b3.parent = b2
    for b in (b1, b2, b3):
        b.select = True
        b.select_head = True
        b.select_tail = True
    bpy.ops.object.mode_set(mode='OBJECT')

    stg = bpy.context.scene.ctrl_def_settings
    stg.source_mode = "SELECTED"
    stg.prefix_ctrl = "FK_"
    stg.custom_collection_name = "My_Custom_Chain"
    stg.bind_constraint_type = "COPY_ROTATION"
    stg.bind_space = "LOCAL"
    stg.bind_influence = 0.75
    stg.auto_bind_on_generate = True

    res = bpy.ops.ctrl_def.generate()
    assert res == {'FINISHED'}, f"generate v1.1.0 fallito: {res}"

    # 1. Nessuna collection DEF creata in modalita' SELECTED
    assert arm_data.collections.get("DEF") is None, "Collection DEF indesiderata in SELECTED"
    # 2. Custom Bone Collection creata e popolata
    bcoll = arm_data.collections.get("My_Custom_Chain")
    assert bcoll is not None, "Custom Bone Collection My_Custom_Chain non creata"
    for src in ("Spine", "Chest", "Tail.001"):
        ctrl_name = "FK_" + src
        assert ctrl_name in arm_data.bones, f"Controller {ctrl_name} mancante"
        assert bcoll.name in [c.name for c in arm_data.bones[ctrl_name].collections], \
            f"{ctrl_name} non assegnato a {bcoll.name}"
        pb = arm_obj.pose.bones[src]
        con = pb.constraints.get("CTRL_DEF_COPY_ROTATION")
        assert con is not None, f"Constraint COPY_ROTATION mancante su {src}"
        assert con.type == 'COPY_ROTATION'
        assert con.target == arm_obj and con.subtarget == ctrl_name
        assert con.owner_space == 'LOCAL' and con.target_space == 'LOCAL'
        assert abs(con.influence - 0.75) < 1e-4

    # 3. Cambio constraint a DAMPED_TRACK e CHILD_OF via bind_actd
    for ctype in ("DAMPED_TRACK", "CHILD_OF"):
        stg.bind_constraint_type = ctype
        stg.bind_influence = 0.5
        res_b = bpy.ops.ctrl_def.bind_actd()
        assert res_b == {'FINISHED'}, f"bind_actd {ctype} fallito: {res_b}"
        con = arm_obj.pose.bones["Spine"].constraints.get("CTRL_DEF_" + ctype)
        assert con is not None and con.type == ctype, f"Constraint {ctype} mancante"
        assert con.subtarget == "FK_Spine"
        assert abs(con.influence - 0.5) < 1e-4


def _v110_catena_due_def():
    """Armatura con DEF_a -> DEF_b e i due bone selezionati: (arm, arm_data, stg)."""
    _reset()
    arm_obj, arm_data = _new_armature("V110Reg")
    bpy.ops.object.mode_set(mode='EDIT')
    _add_bone(arm_data, "DEF_a", (0, 0, 0), (0, 0, 0.5))
    _add_bone(arm_data, "DEF_b", (0, 0, 0.5), (0, 0, 1.0), "DEF_a")
    bpy.ops.object.mode_set(mode='OBJECT')
    stg = bpy.context.scene.ctrl_def_settings
    stg.pipeline_mode = "DEF_CTRL"
    stg.source_mode = "PREFIX"
    stg.prefix_ctrl = "CTRL_"
    stg.mirror = False
    stg.custom_collection_name = ""
    stg.auto_bind_on_generate = False
    _seleziona_def(arm_obj, ("DEF_a", "DEF_b"))
    return arm_obj, arm_data, stg


def _v110_constraint_ctrl_def(arm_obj):
    """Elenca i constraint CTRL_DEF_* come (bone, nome, tipo, subtarget)."""
    trovati = []
    for pb in arm_obj.pose.bones:
        for c in pb.constraints:
            if c.name.startswith("CTRL_DEF_"):
                trovati.append((pb.name, c.name, c.type, c.subtarget))
    return trovati


def test_v110_bind_sostituisce_constraint_cambio_tipo():
    # Cambiare bind_constraint_type sullo stesso rig deve sostituire il
    # constraint CTRL_DEF_<tipo> precedente, non affiancarlo: due constraint
    # attivi sullo stesso DEF producono un doppio driving.
    arm_obj, arm_data, stg = _v110_catena_due_def()
    try:
        stg.auto_bind_on_generate = True
        stg.bind_constraint_type = "COPY_TRANSFORMS"
        stg.bind_influence = 1.0
        assert bpy.ops.ctrl_def.generate() == {'FINISHED'}, "generate fallito"
        stg.bind_constraint_type = "COPY_ROTATION"
        stg.bind_influence = 0.5
        assert bpy.ops.ctrl_def.bind_actd() == {'FINISHED'}, "bind fallito"
        for nome_def in ("DEF_a", "DEF_b"):
            nomi = [c.name for c in arm_obj.pose.bones[nome_def].constraints
                    if c.name.startswith("CTRL_DEF_")]
            assert nomi == ["CTRL_DEF_COPY_ROTATION"], \
                f"{nome_def}: constraint residui {nomi} dopo il cambio tipo"
            con = arm_obj.pose.bones[nome_def].constraints["CTRL_DEF_COPY_ROTATION"]
            assert abs(con.influence - 0.5) < 1e-4, f"influenza non aggiornata: {con.influence}"
    finally:
        _reset()


def test_v110_collisione_bone_esterno_non_dirottato():
    # In SELECTED con prefix_ctrl="" un bone pre-esistente che occupa il nome
    # controller atteso (CTRL_foo) non deve essere spostato ne' registrato:
    # la generazione crea un nome unico con suffisso .001.
    _reset()
    mod = _addon_module()
    arm_obj, arm_data = _new_armature("V110Coll")
    bpy.ops.object.mode_set(mode='EDIT')
    _add_bone(arm_data, "foo", (0, 5, 0), (0, 5, 0.4))
    _add_bone(arm_data, "CTRL_foo", (9, 9, 9), (9, 9, 9.4), select=False)
    bpy.ops.object.mode_set(mode='OBJECT')
    stg = bpy.context.scene.ctrl_def_settings
    stg.source_mode = "SELECTED"
    stg.prefix_ctrl = ""
    stg.mirror = False
    _seleziona_def(arm_obj, ("foo",))
    try:
        res = bpy.ops.ctrl_def.generate()
        assert res == {'FINISHED'}, f"generate fallito: {res}"
        # Il bone esterno resta al suo posto e fuori dal registro
        pb = arm_obj.pose.bones["CTRL_foo"]
        head = tuple(round(v, 3) for v in pb.bone.head_local)
        assert head == (9.0, 9.0, 9.0), f"bone esterno spostato: {head}"
        reg = mod._read_registry(arm_obj)
        assert "CTRL_foo" not in reg, f"bone esterno registrato: {sorted(reg)}"
        # Il controller del sorgente esiste con nome disambiguato
        creati = [k for k, v in reg.items() if v.get("def") == "foo"]
        assert len(creati) == 1 and creati[0] != "CTRL_foo", \
            f"controller del sorgente 'foo' mancante: {sorted(reg)}"
        assert arm_data.bones.get(creati[0]) is not None
        # Remove con il nome disambiguato: pulizia completa
        assert bpy.ops.ctrl_def.remove() == {'FINISHED'}, "remove fallito"
        assert mod._read_registry(arm_obj) == {}, "registro non svuotato"
        assert arm_data.bones.get(creati[0]) is None, "controller superstite"
        assert arm_data.bones.get("CTRL_foo") is not None, "bone esterno perso"
    finally:
        _reset()


def test_v110_custom_collection_prune_dopo_remove():
    # La Bone Collection custom creata dalla generazione e' gestita: dopo
    # ctrl_def.remove, se vuota, va rimossa come CTRLS/MCH/ORG.
    arm_obj, arm_data, stg = _v110_catena_due_def()
    try:
        stg.custom_collection_name = "My_Custom_Chain"
        assert bpy.ops.ctrl_def.generate() == {'FINISHED'}, "generate fallito"
        bcoll = arm_data.collections.get("My_Custom_Chain")
        assert bcoll is not None and len(bcoll.bones) == 2, \
            "custom collection non popolata: " + \
            str([b.name for b in bcoll.bones] if bcoll else None)
        assert bpy.ops.ctrl_def.remove() == {'FINISHED'}, "remove fallito"
        assert arm_data.collections.get("My_Custom_Chain") is None, \
            "custom collection vuota superstite dopo remove"
        # Nuova generazione dopo remove: la custom collection torna
        assert bpy.ops.ctrl_def.generate() == {'FINISHED'}, "rigenerazione fallita"
        bcoll = arm_data.collections.get("My_Custom_Chain")
        assert bcoll is not None and len(bcoll.bones) == 2, \
            "custom collection non ricreata alla rigenerazione"
    finally:
        _reset()


def test_remove_constraint_bind_senza_subtarget():
    # La pulizia di remove riconosce per nome tutta la famiglia CTRL_DEF_<tipo>
    # del binder: anche un constraint con subtarget vuoto (rig storico o
    # subtarget cancellato a mano) non deve sopravvivere a ctrl_def.remove.
    arm_obj, arm_data, stg = _v110_catena_due_def()
    mod = _addon_module()
    try:
        assert bpy.ops.ctrl_def.generate() == {'FINISHED'}, "generate fallito"
        # Constraint "storico" senza subtarget su un bone che remove non tocca
        pb_extra = arm_obj.pose.bones["DEF_b"]
        con = pb_extra.constraints.new('COPY_ROTATION')
        con.name = "CTRL_DEF_COPY_ROTATION"
        con.target = arm_obj
        con.subtarget = ""
        assert bpy.ops.ctrl_def.remove() == {'FINISHED'}, "remove fallito"
        residui = _v110_constraint_ctrl_def(arm_obj)
        assert residui == [], f"constraint CTRL_DEF_* superstite: {residui}"
        assert mod._read_registry(arm_obj) == {}, "registro non svuotato"
    finally:
        _reset()


def test_v110_impilazione_assi_track_e_child_of_inverse():
    # Impilazione multi-constraint (bind_stack_mode=True): COPY_ROTATION (solo X/Z)
    # + COPY_LOCATION (solo Y) + DAMPED_TRACK (-Y) convivono sullo stesso bone,
    # e CHILD_OF calcola inverse_matrix reale dal target senza salti.
    arm_obj, arm_data, stg = _v110_catena_due_def()
    try:
        assert bpy.ops.ctrl_def.generate() == {'FINISHED'}
        stg.bind_stack_mode = True
        stg.bind_constraint_type = "COPY_ROTATION"
        stg.bind_use_x, stg.bind_use_y, stg.bind_use_z = True, False, True
        assert bpy.ops.ctrl_def.bind_actd() == {'FINISHED'}

        stg.bind_constraint_type = "COPY_LOCATION"
        stg.bind_use_x, stg.bind_use_y, stg.bind_use_z = False, True, False
        assert bpy.ops.ctrl_def.bind_actd() == {'FINISHED'}

        stg.bind_constraint_type = "DAMPED_TRACK"
        stg.bind_track_axis = "TRACK_NEGATIVE_Y"
        assert bpy.ops.ctrl_def.bind_actd() == {'FINISHED'}

        pb = arm_obj.pose.bones["DEF_a"]
        nomi = sorted(c.name for c in pb.constraints if c.name.startswith("CTRL_DEF_"))
        assert nomi == [
            "CTRL_DEF_COPY_LOCATION",
            "CTRL_DEF_COPY_ROTATION",
            "CTRL_DEF_DAMPED_TRACK",
        ], f"Impilazione fallita: {nomi}"
        c_rot = pb.constraints["CTRL_DEF_COPY_ROTATION"]
        assert (c_rot.use_x, c_rot.use_y, c_rot.use_z) == (True, False, True)
        c_loc = pb.constraints["CTRL_DEF_COPY_LOCATION"]
        assert (c_loc.use_x, c_loc.use_y, c_loc.use_z) == (False, True, False)
        c_trk = pb.constraints["CTRL_DEF_DAMPED_TRACK"]
        assert c_trk.track_axis == "TRACK_NEGATIVE_Y"

        # CHILD_OF con inverse_matrix reale (ctrl_pb.matrix.inverted())
        stg.bind_stack_mode = False
        stg.bind_constraint_type = "CHILD_OF"
        assert bpy.ops.ctrl_def.bind_actd() == {'FINISHED'}
        c_ch = pb.constraints.get("CTRL_DEF_CHILD_OF")
        assert c_ch is not None
        expected_inv = arm_obj.pose.bones["CTRL_a"].matrix.inverted()
        for r in range(4):
            for col in range(4):
                assert abs(c_ch.inverse_matrix[r][col] - expected_inv[r][col]) < 1e-4

        # Remove pulisce tutto lo stack
        assert bpy.ops.ctrl_def.remove() == {'FINISHED'}
        assert _v110_constraint_ctrl_def(arm_obj) == []
    finally:
        _reset()


def test_v110_ui_due_pannelli_e_workflow_funzionale():
    # Verifica funzionale completa v1.1.0:
    # 1. Entrambi i pannelli (Auto Rig Layers + Constraint) registrati nella tab corretta.
    # 2. Catena arbitraria senza DEF_ -> Bone Collection custom -> stack constraint
    #    (COPY_ROTATION + COPY_LOCATION) -> posa reale in Pose Mode -> depsgraph eval
    #    dimostra che il bone sorgente segue davvero rotazione e traslazione.
    # 3. ctrl_def.remove() pulisce controller, stack constraint e collection custom vuota.
    _reset()
    mod = _addon_module()
    assert hasattr(bpy.types, "CTRLDEF_PT_panel")
    assert hasattr(bpy.types, "CTRLDEF_PT_constraints")
    assert bpy.types.CTRLDEF_PT_panel.bl_category == "Auto Rig Layers"
    assert bpy.types.CTRLDEF_PT_constraints.bl_category == "Auto Rig Layers"

    arm_obj, arm_data = _new_armature("FuncV110")
    bpy.ops.object.mode_set(mode='EDIT')
    b1 = _add_bone(arm_data, "Tail.001", (0, 0, 0), (0, 0, 0.5))
    b2 = _add_bone(arm_data, "Tail.002", (0, 0, 0.5), (0, 0, 1.0))
    b2.parent = b1
    for b in (b1, b2):
        b.select = True
        b.select_head = True
        b.select_tail = True
    bpy.ops.object.mode_set(mode='OBJECT')

    stg = bpy.context.scene.ctrl_def_settings
    stg.source_mode = "SELECTED"
    stg.prefix_ctrl = "FK_"
    stg.custom_collection_name = "Tail_FK"
    stg.bind_constraint_type = "COPY_ROTATION"
    stg.bind_use_x, stg.bind_use_y, stg.bind_use_z = True, False, True
    stg.bind_space = "WORLD"
    stg.bind_influence = 1.0
    stg.auto_bind_on_generate = True
    assert bpy.ops.ctrl_def.generate() == {'FINISHED'}

    # Impila anche COPY_LOCATION (solo Y locale -> asse lungo il bone, +Z mondo)
    stg.bind_stack_mode = True
    stg.bind_constraint_type = "COPY_LOCATION"
    stg.bind_space = "LOCAL"
    stg.bind_use_x, stg.bind_use_y, stg.bind_use_z = False, True, False
    assert bpy.ops.ctrl_def.bind_actd() == {'FINISHED'}

    # Posa reale su FK_Tail.001 e verifica deformazione valutata su Tail.001
    bpy.ops.object.mode_set(mode='POSE')
    fk1 = arm_obj.pose.bones["FK_Tail.001"]
    fk1.location = (0.0, 0.6, 0.0)
    fk1.rotation_mode = 'XYZ'
    fk1.rotation_euler = (0.5, 0.0, 0.0)
    bpy.context.view_layer.update()
    src1 = arm_obj.pose.bones["Tail.001"]
    assert abs(src1.matrix.translation.z - 0.6) < 1e-3, f"Traslazione lungo il bone (+Z) non seguita: {src1.matrix.translation}"
    assert (src1.matrix.to_quaternion().rotation_difference(fk1.matrix.to_quaternion()).angle) < 1e-3, \
        f"Rotazione non seguita: src={src1.matrix.to_euler('XYZ')} fk={fk1.matrix.to_euler('XYZ')}"
    bpy.ops.object.mode_set(mode='OBJECT')

    # Pulizia completa
    assert bpy.ops.ctrl_def.remove() == {'FINISHED'}
    assert mod._read_registry(arm_obj) == {}
    assert _v110_constraint_ctrl_def(arm_obj) == []
    assert arm_data.collections.get("Tail_FK") is None


def test_builtin_shapes_all_six():
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.widget_provider = "BUILTIN"
    stg.auto_widgets_on_generate = True
    arm_obj, arm_data = _new_armature("RigShapes6")
    bpy.ops.object.mode_set(mode='EDIT')
    _add_bone(arm_data, "DEF_root", (0.0, 0.0, 0.0), (0.0, 0.0, 0.5))
    bpy.ops.object.mode_set(mode='OBJECT')
    assert bpy.ops.ctrl_def.generate() == {'FINISHED'}
    for forma in ("CIRCLE", "CUBE", "SPHERE", "ARROW", "CROSS", "DIAMOND"):
        stg.builtin_shape = forma
        assert bpy.ops.ctrl_def.create_widget() == {'FINISHED'}
        pb = arm_obj.pose.bones["root"]
        assert pb.custom_shape is not None, f"Shape mancante per {forma}"
        assert pb.custom_shape.name == f"CTRL_DEF_SHAPE_{forma}"
        assert len(pb.custom_shape.data.vertices) >= 6
        assert len(pb.custom_shape.data.edges) >= 3
        assert pb.custom_shape.hide_viewport is True
        assert pb.custom_shape.hide_render is True
    # Verifica pulizia delle shape orfane dopo ctrl_def.remove
    assert bpy.ops.ctrl_def.remove() == {'FINISHED'}
    residue = [o.name for o in bpy.data.objects if o.name.startswith("CTRL_DEF_SHAPE_")]
    assert not residue, f"Shape orfane non pulite: {residue}"


def test_auto_color_sides_and_ik():
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.auto_color_sides = True
    stg.ik_create_pole = True
    stg.ik_chain_length = 2
    arm_obj, arm_data = _new_armature("RigColors")
    bpy.ops.object.mode_set(mode='EDIT')
    _add_bone(arm_data, "DEF_spine", (0.0, 0.0, 0.0), (0.0, 0.0, 0.5))
    _add_bone(arm_data, "DEF_arm.L", (0.2, 0.0, 0.5), (0.5, 0.0, 0.5), parent_name="DEF_spine")
    _add_bone(arm_data, "DEF_forearm.L", (0.5, 0.0, 0.5), (0.8, 0.1, 0.5), parent_name="DEF_arm.L")
    _add_bone(arm_data, "DEF_arm.R", (-0.2, 0.0, 0.5), (-0.5, 0.0, 0.5), parent_name="DEF_spine")
    bpy.ops.object.mode_set(mode='OBJECT')
    assert bpy.ops.ctrl_def.generate() == {'FINISHED'}
    if hasattr(arm_obj.pose.bones["spine"], "color"):
        assert arm_obj.pose.bones["spine"].color.palette == "THEME09"
        assert arm_obj.pose.bones["arm.L"].color.palette == "THEME04"
        assert arm_obj.pose.bones["arm.R"].color.palette == "THEME01"
        assert arm_obj.data.bones["arm.L"].color.palette == "THEME04"
    bpy.ops.object.mode_set(mode='POSE')
    _seleziona_posa(arm_obj, ("arm.L", "forearm.L"), True)
    assert bpy.ops.ctrl_def.add_ik() == {'FINISHED'}
    ik_pb = arm_obj.pose.bones.get("IK_forearm.L")
    pole_pb = arm_obj.pose.bones.get("IK_forearm.L_pole")
    assert ik_pb is not None and pole_pb is not None
    if hasattr(ik_pb, "color"):
        assert ik_pb.color.palette == "THEME03"
        assert pole_pb.color.palette == "THEME06"
    assert ik_pb.custom_shape is not None and ik_pb.custom_shape.name == "CTRL_DEF_SHAPE_DIAMOND"
    assert pole_pb.custom_shape is not None and pole_pb.custom_shape.name == "CTRL_DEF_SHAPE_SPHERE"


def test_rig_score_30_out_of_30_out_of_the_box():
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.auto_widgets_on_generate = True
    stg.auto_color_sides = True
    arm_obj, arm_data = _new_armature("RigScore30")
    bpy.ops.object.mode_set(mode='EDIT')
    _add_bone(arm_data, "DEF_spine", (0.0, 0.0, 0.0), (0.0, 0.0, 0.5))
    _add_bone(arm_data, "DEF_upper_arm.L", (0.2, 0.0, 0.5), (0.6, 0.0, 0.5), parent_name="DEF_spine")
    _add_bone(arm_data, "DEF_forearm.L", (0.6, 0.0, 0.5), (1.0, 0.05, 0.5), parent_name="DEF_upper_arm.L")
    bpy.ops.object.mode_set(mode='OBJECT')
    assert bpy.ops.ctrl_def.generate() == {'FINISHED'}
    assert bpy.ops.ctrl_def.bind_actd() == {'FINISHED'}
    assert bpy.ops.ctrl_def.rig_score() == {'FINISHED'}
    raw = arm_obj.get("_ctrl_def_last_rig_score", "")
    assert "2.1 OK" in raw, f"Check 2.1 non OK out-of-the-box: {raw}"
    assert "5.6 OK" in raw, f"Check 5.6 non OK out-of-the-box: {raw}"
    assert "RIG_SCORE 30/30" in raw, f"Atteso 30/30 out-of-the-box, trovato: {raw}"


def test_side_detection_and_mirror_multi_convention():
    mod = _addon_module()
    assert mod._side_of("DEF_hand.L") == "L"
    assert mod._side_of("upperarm_l") == "L"
    assert mod._side_of("upperarm_r") == "R"
    assert mod._side_of("mixamorig:LeftArm") == "L"
    assert mod._side_of("mixamorig:RightFoot") == "R"
    assert mod._side_of("LeftShoulder") == "L"
    assert mod._side_of("left_hand") == "L"
    assert mod._side_of("LEFT_ARM") == "L"
    assert mod._side_of("cleft") == "C"
    assert mod._side_of("bright") == "C"
    assert mod._side_of("alright") == "C"
    assert mod._side_of("wright") == "C"
    assert mod._side_of("spine") == "C"
    assert mod._mirror_name("upperarm_l") == "upperarm_r"
    assert mod._mirror_name("upperarm_r") == "upperarm_l"
    assert mod._mirror_name("mixamorig:LeftArm") == "mixamorig:RightArm"
    assert mod._mirror_name("mixamorig:RightArm") == "mixamorig:LeftArm"
    assert mod._mirror_name("LeftShoulder") == "RightShoulder"
    assert mod._mirror_name("left_hand") == "right_hand"
    assert mod._mirror_name("LEFT_ARM") == "RIGHT_ARM"
    assert mod._mirror_name("arm_Left") == "arm_Right"
    assert mod._mirror_name("bright") == "bright"


def test_auto_rig_template_mixamo():
    _reset()
    arm_obj, arm_data = _new_armature("RigMixamo")
    bpy.ops.object.mode_set(mode='EDIT')
    _add_bone(arm_data, "mixamorig:Hips", (0, 0, 1.0), (0, 0, 1.15))
    _add_bone(arm_data, "mixamorig:Spine", (0, 0, 1.15), (0, 0, 1.45), parent_name="mixamorig:Hips")
    _add_bone(arm_data, "mixamorig:LeftArm", (0.2, 0, 1.4), (0.5, 0, 1.4), parent_name="mixamorig:Spine")
    _add_bone(arm_data, "mixamorig:LeftForeArm", (0.5, 0, 1.4), (0.8, 0.05, 1.4), parent_name="mixamorig:LeftArm")
    _add_bone(arm_data, "mixamorig:LeftHand", (0.8, 0.05, 1.4), (0.95, 0.05, 1.4), parent_name="mixamorig:LeftForeArm")
    _add_bone(arm_data, "mixamorig:RightArm", (-0.2, 0, 1.4), (-0.5, 0, 1.4), parent_name="mixamorig:Spine")
    _add_bone(arm_data, "mixamorig:RightForeArm", (-0.5, 0, 1.4), (-0.8, 0.05, 1.4), parent_name="mixamorig:RightArm")
    _add_bone(arm_data, "mixamorig:RightHand", (-0.8, 0.05, 1.4), (-0.95, 0.05, 1.4), parent_name="mixamorig:RightForeArm")
    _add_bone(arm_data, "mixamorig:LeftUpLeg", (0.12, 0, 0.95), (0.12, 0, 0.5), parent_name="mixamorig:Hips")
    _add_bone(arm_data, "mixamorig:LeftLeg", (0.12, 0, 0.5), (0.12, -0.05, 0.08), parent_name="mixamorig:LeftUpLeg")
    _add_bone(arm_data, "mixamorig:LeftFoot", (0.12, -0.05, 0.08), (0.12, -0.25, 0.0), parent_name="mixamorig:LeftLeg")
    _add_bone(arm_data, "mixamorig:RightUpLeg", (-0.12, 0, 0.95), (-0.12, 0, 0.5), parent_name="mixamorig:Hips")
    _add_bone(arm_data, "mixamorig:RightLeg", (-0.12, 0, 0.5), (-0.12, -0.05, 0.08), parent_name="mixamorig:RightUpLeg")
    _add_bone(arm_data, "mixamorig:RightFoot", (-0.12, -0.05, 0.08), (-0.12, -0.25, 0.0), parent_name="mixamorig:RightLeg")
    bpy.ops.object.mode_set(mode='OBJECT')

    stg = bpy.context.scene.ctrl_def_settings
    stg.rig_template = "AUTO_DETECT"
    assert bpy.ops.ctrl_def.auto_rig_template() == {'FINISHED'}
    reg = _addon_module()._read_registry(arm_obj)
    assert len(reg) == 14, f"Attesi 14 controller Mixamo, trovati {len(reg)}"
    ik_targets = [b.name for b in arm_obj.data.bones
                  if b.name.startswith("IK_") and not b.name.endswith("_pole")]
    assert len(ik_targets) == 4, f"Attesi 4 target IK Mixamo, trovati {ik_targets}"
    if hasattr(arm_obj.pose.bones["CTRL_mixamorig:LeftArm"], "color"):
        assert arm_obj.pose.bones["CTRL_mixamorig:LeftArm"].color.palette == "THEME04"
        assert arm_obj.pose.bones["CTRL_mixamorig:RightArm"].color.palette == "THEME01"
    assert bpy.ops.ctrl_def.remove() == {'FINISHED'}
    assert len(_addon_module()._read_registry(arm_obj)) == 0


def test_auto_rig_template_unreal_mannequin():
    _reset()
    arm_obj, arm_data = _new_armature("RigUE5")
    bpy.ops.object.mode_set(mode='EDIT')
    _add_bone(arm_data, "pelvis", (0, 0, 1.0), (0, 0, 1.15))
    _add_bone(arm_data, "spine_01", (0, 0, 1.15), (0, 0, 1.45), parent_name="pelvis")
    _add_bone(arm_data, "upperarm_l", (0.2, 0, 1.4), (0.5, 0, 1.4), parent_name="spine_01")
    _add_bone(arm_data, "lowerarm_l", (0.5, 0, 1.4), (0.8, 0.05, 1.4), parent_name="upperarm_l")
    _add_bone(arm_data, "hand_l", (0.8, 0.05, 1.4), (0.95, 0.05, 1.4), parent_name="lowerarm_l")
    _add_bone(arm_data, "upperarm_r", (-0.2, 0, 1.4), (-0.5, 0, 1.4), parent_name="spine_01")
    _add_bone(arm_data, "lowerarm_r", (-0.5, 0, 1.4), (-0.8, 0.05, 1.4), parent_name="upperarm_r")
    _add_bone(arm_data, "hand_r", (-0.8, 0.05, 1.4), (-0.95, 0.05, 1.4), parent_name="lowerarm_r")
    _add_bone(arm_data, "thigh_l", (0.12, 0, 0.95), (0.12, 0, 0.5), parent_name="pelvis")
    _add_bone(arm_data, "calf_l", (0.12, 0, 0.5), (0.12, -0.05, 0.08), parent_name="thigh_l")
    _add_bone(arm_data, "foot_l", (0.12, -0.05, 0.08), (0.12, -0.25, 0.0), parent_name="calf_l")
    _add_bone(arm_data, "thigh_r", (-0.12, 0, 0.95), (-0.12, 0, 0.5), parent_name="pelvis")
    _add_bone(arm_data, "calf_r", (-0.12, 0, 0.5), (-0.12, -0.05, 0.08), parent_name="thigh_r")
    _add_bone(arm_data, "foot_r", (-0.12, -0.05, 0.08), (-0.12, -0.25, 0.0), parent_name="calf_r")
    bpy.ops.object.mode_set(mode='OBJECT')

    stg = bpy.context.scene.ctrl_def_settings
    stg.rig_template = "AUTO_DETECT"
    assert bpy.ops.ctrl_def.auto_rig_template() == {'FINISHED'}
    ik_targets = [b.name for b in arm_obj.data.bones
                  if b.name.startswith("IK_") and not b.name.endswith("_pole")]
    assert len(ik_targets) == 4, f"Attesi 4 target IK UE5, trovati {ik_targets}"
    assert any(c.type == 'COPY_TRANSFORMS' for c in arm_obj.pose.bones["upperarm_l"].constraints)


def test_auto_rig_template_rigify_def():
    _reset()
    arm_obj, arm_data = _new_armature("RigRigifyDEF")
    bpy.ops.object.mode_set(mode='EDIT')
    _add_bone(arm_data, "DEF-spine", (0, 0, 1.0), (0, 0, 1.4))
    _add_bone(arm_data, "DEF-upper_arm.L", (0.2, 0, 1.4), (0.5, 0, 1.4), parent_name="DEF-spine")
    _add_bone(arm_data, "DEF-forearm.L", (0.5, 0, 1.4), (0.8, 0.05, 1.4), parent_name="DEF-upper_arm.L")
    _add_bone(arm_data, "DEF-hand.L", (0.8, 0.05, 1.4), (0.95, 0.05, 1.4), parent_name="DEF-forearm.L")
    _add_bone(arm_data, "DEF-thigh.L", (0.12, 0, 0.95), (0.12, 0, 0.5), parent_name="DEF-spine")
    _add_bone(arm_data, "DEF-shin.L", (0.12, 0, 0.5), (0.12, -0.05, 0.08), parent_name="DEF-thigh.L")
    _add_bone(arm_data, "DEF-foot.L", (0.12, -0.05, 0.08), (0.12, -0.25, 0.0), parent_name="DEF-shin.L")
    bpy.ops.object.mode_set(mode='OBJECT')

    stg = bpy.context.scene.ctrl_def_settings
    stg.rig_template = "AUTO_DETECT"
    assert bpy.ops.ctrl_def.auto_rig_template() == {'FINISHED'}
    assert "upper_arm.L" in arm_obj.data.bones
    ik_targets = [b.name for b in arm_obj.data.bones
                  if b.name.startswith("IK_") and not b.name.endswith("_pole")]
    assert len(ik_targets) == 2, f"Attesi 2 target IK Rigify L, trovati {ik_targets}"


def test_v120_bug_hunt_fixes():
    _reset()
    mod = _addon_module()
    # 1. Edge cases _side_of / _mirror_name (.001, camelCase, falsi positivi, multipli)
    assert mod._side_of("DEF_hand.L.001") == "L"
    assert mod._mirror_name("DEF_hand.L.001") == "DEF_hand.R.001"
    assert mod._side_of("armLeft") == "L"
    assert mod._mirror_name("armLeft") == "armRight"
    assert mod._side_of("upperArmRight") == "R"
    assert mod._mirror_name("upperArmRight") == "upperArmLeft"
    assert mod._side_of("lefty_arm") == "C"
    assert mod._mirror_name("lefty_arm") == "lefty_arm"
    assert mod._side_of("leftover") == "C"
    assert mod._side_of("rightful") == "C"
    assert mod._mirror_name("left_left_hand") == "right_right_hand"
    # 2. _palette_di su IK_*_pole.001 e POLE_*
    shapes_mod = sys.modules[mod._side_of.__module__]
    assert shapes_mod._palette_di("IK_hand.L_pole.001") == "THEME06"
    assert shapes_mod._palette_di("POLE_hand.L") == "THEME06"
    # 3. Multi-armature: remove su Rig1 non deve distruggere CTRL_DEF_SHAPE_CIRCLE usato da Rig2
    arm1, data1 = _new_armature("RigMulti1")
    bpy.ops.object.mode_set(mode='EDIT')
    _add_bone(data1, "DEF_a", (0, 0, 0), (0, 0, 0.5))
    bpy.ops.object.mode_set(mode='OBJECT')
    assert bpy.ops.ctrl_def.generate() == {'FINISHED'}
    arm2, data2 = _new_armature("RigMulti2")
    bpy.ops.object.mode_set(mode='EDIT')
    _add_bone(data2, "DEF_b", (1, 0, 0), (1, 0, 0.5))
    bpy.ops.object.mode_set(mode='OBJECT')
    assert bpy.ops.ctrl_def.generate() == {'FINISHED'}
    bpy.context.view_layer.objects.active = arm1
    assert bpy.ops.ctrl_def.remove() == {'FINISHED'}
    assert arm2.pose.bones["b"].custom_shape is not None, \
        "remove su Rig1 ha cancellato la shape condivisa usata da Rig2"
    # 4. Collection CTRL_Shapes eliminata viene ricreata e rilinkata
    col = bpy.data.collections.get("CTRL_Shapes")
    if col is not None:
        bpy.data.collections.remove(col)
    obj_re = shapes_mod._builtin_shape_object("CIRCLE")
    assert bpy.data.collections.get("CTRL_Shapes") is not None
    assert obj_re.name in bpy.data.collections["CTRL_Shapes"].objects
    # 5. Scala <= 0 o NaN ricade a 1.0
    shapes_mod._builtin_create_widgets(arm2, ["b"], "CIRCLE", size=0.0)
    assert arm2.pose.bones["b"].custom_shape_scale_xyz[0] == 1.0
    shapes_mod._builtin_create_widgets(arm2, ["b"], "CIRCLE", size=float("nan"))
    assert arm2.pose.bones["b"].custom_shape_scale_xyz[0] == 1.0
    # 6. auto_rig_template non perde impostazioni e non fa IK su bone scollegati
    _reset()
    stg = bpy.context.scene.ctrl_def_settings
    stg.pipeline_mode = "MCH_ORG"
    stg.widget_provider = "BONEWIDGET"
    arm_disc, data_disc = _new_armature("RigDisconnected")
    bpy.ops.object.mode_set(mode='EDIT')
    _add_bone(data_disc, "mixamorig:LeftArm", (0.2, 0, 1.4), (0.5, 0, 1.4))
    _add_bone(data_disc, "mixamorig:LeftHand", (0.8, 0, 1.4), (0.95, 0, 1.4))  # scollegato!
    bpy.ops.object.mode_set(mode='OBJECT')
    assert bpy.ops.ctrl_def.auto_rig_template() == {'FINISHED'}
    assert stg.pipeline_mode == "MCH_ORG"
    assert stg.widget_provider == "BONEWIDGET"
    ik_disc = [b.name for b in arm_disc.data.bones if b.name.startswith("IK_")]
    assert not ik_disc, f"IK creato su bone scollegati: {ik_disc}"


def test_v120_template_rig_score_30_and_mesh_edit_mode():
    """Template Mixamo/UE/Rigify devono ottenere RIG_SCORE 30/30 out-of-the-box
    e _ensure_armature_mode deve uscire dalla modalita' non-OBJECT di una Mesh."""
    mod = _addon_module()
    ops_mod = sys.modules[mod.__name__ + ".ctrl_def_mods.ctrl_def_operators"]

    def _build_and_score(name, specs):
        _reset()
        arm_obj, arm_data = _new_armature(name)
        bpy.ops.object.mode_set(mode='EDIT')
        for bname, h, t, p in specs:
            eb = _add_bone(arm_data, bname, h, t, parent_name=p)
            eb.use_deform = True
        bpy.ops.object.mode_set(mode='OBJECT')
        stg = bpy.context.scene.ctrl_def_settings
        stg.rig_template = "AUTO_DETECT"
        assert bpy.ops.ctrl_def.auto_rig_template() == {'FINISHED'}
        assert bpy.ops.ctrl_def.rig_score() == {'FINISHED'}
        raw = arm_obj.get("_ctrl_def_last_rig_score", "")
        assert "RIG_SCORE 30/30" in raw, f"{name} atteso 30/30, ottenuto: {raw}"

    _build_and_score("TplScoreMixamo", [
        ("mixamorig:Hips", (0, 0, 1.0), (0, 0, 1.15), None),
        ("mixamorig:Spine", (0, 0, 1.15), (0, 0, 1.45), "mixamorig:Hips"),
        ("mixamorig:LeftArm", (0.2, 0, 1.4), (0.5, 0, 1.4), "mixamorig:Spine"),
        ("mixamorig:LeftForeArm", (0.5, 0, 1.4), (0.8, 0.05, 1.4), "mixamorig:LeftArm"),
        ("mixamorig:LeftHand", (0.8, 0.05, 1.4), (0.95, 0.05, 1.4), "mixamorig:LeftForeArm"),
        ("mixamorig:LeftUpLeg", (0.12, 0, 0.95), (0.12, 0, 0.5), "mixamorig:Hips"),
        ("mixamorig:LeftLeg", (0.12, 0, 0.5), (0.12, -0.05, 0.08), "mixamorig:LeftUpLeg"),
        ("mixamorig:LeftFoot", (0.12, -0.05, 0.08), (0.12, -0.25, 0.0), "mixamorig:LeftLeg"),
    ])
    _build_and_score("TplScoreUE5", [
        ("pelvis", (0, 0, 1.0), (0, 0, 1.15), None),
        ("spine_01", (0, 0, 1.15), (0, 0, 1.45), "pelvis"),
        ("upperarm_l", (0.2, 0, 1.4), (0.5, 0, 1.4), "spine_01"),
        ("lowerarm_l", (0.5, 0, 1.4), (0.8, 0.05, 1.4), "upperarm_l"),
        ("hand_l", (0.8, 0.05, 1.4), (0.95, 0.05, 1.4), "lowerarm_l"),
        ("thigh_l", (0.12, 0, 0.95), (0.12, 0, 0.5), "pelvis"),
        ("calf_l", (0.12, 0, 0.5), (0.12, -0.05, 0.08), "thigh_l"),
        ("foot_l", (0.12, -0.05, 0.08), (0.12, -0.25, 0.0), "calf_l"),
    ])
    _build_and_score("TplScoreRigify", [
        ("DEF-spine", (0, 0, 1.0), (0, 0, 1.4), None),
        ("DEF-upper_arm.L", (0.2, 0, 1.4), (0.5, 0, 1.4), "DEF-spine"),
        ("DEF-forearm.L", (0.5, 0, 1.4), (0.8, 0.05, 1.4), "DEF-upper_arm.L"),
        ("DEF-hand.L", (0.8, 0.05, 1.4), (0.95, 0.05, 1.4), "DEF-forearm.L"),
        ("DEF-thigh.L", (0.12, 0, 0.95), (0.12, 0, 0.5), "DEF-spine"),
        ("DEF-shin.L", (0.12, 0, 0.5), (0.12, -0.05, 0.08), "DEF-thigh.L"),
        ("DEF-foot.L", (0.12, -0.05, 0.08), (0.12, -0.25, 0.0), "DEF-shin.L"),
    ])

    # Mesh attiva in EDIT mode non deve far fallire _ensure_armature_mode
    _reset()
    arm_obj, arm_data = _new_armature("RigMeshEdit")
    bpy.ops.object.mode_set(mode='EDIT')
    _add_bone(arm_data, "DEF_spine", (0, 0, 0), (0, 0, 0.5))
    bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.mesh.primitive_cube_add(size=0.4)
    mesh_obj = bpy.context.active_object
    bpy.ops.object.mode_set(mode='EDIT')
    assert mesh_obj.mode == 'EDIT'
    ops_mod._ensure_armature_mode(bpy.context, arm_obj, 'EDIT')
    assert arm_obj.mode == 'EDIT'
    assert mesh_obj.mode == 'OBJECT'
    ops_mod._ensure_armature_mode(bpy.context, arm_obj, 'OBJECT')


def test_v120_rigify_collision_001_symmetric_ik():
    """Una collisione .001 su upper_arm.L deve comunque produrre IK_forearm.L
    simmetrico rispetto a IK_forearm.R, non IK_hand.L."""
    _reset()
    arm_obj, arm_data = _new_armature("RigRigifyColl001")
    bpy.ops.object.mode_set(mode='EDIT')
    sp = _add_bone(arm_data, "DEF-spine", (0, 0, 1.0), (0, 0, 1.4))
    sp.use_deform = True
    # Bone non-deform pre-esistente che occupa il nome target upper_arm.L
    ext = _add_bone(arm_data, "upper_arm.L", (0, 2, 1.4), (0, 2, 1.6))
    ext.use_deform = False
    for s, sg in (("L", 1.0), ("R", -1.0)):
        ua = _add_bone(arm_data, f"DEF-upper_arm.{s}", (sg * 0.2, 0, 1.4), (sg * 0.5, 0, 1.4), parent_name="DEF-spine")
        fa = _add_bone(arm_data, f"DEF-forearm.{s}", (sg * 0.5, 0, 1.4), (sg * 0.8, 0.05, 1.4), parent_name=f"DEF-upper_arm.{s}")
        ha = _add_bone(arm_data, f"DEF-hand.{s}", (sg * 0.8, 0.05, 1.4), (sg * 0.95, 0.05, 1.4), parent_name=f"DEF-forearm.{s}")
        for eb in (ua, fa, ha):
            eb.use_deform = True
    bpy.ops.object.mode_set(mode='OBJECT')

    stg = bpy.context.scene.ctrl_def_settings
    stg.rig_template = "AUTO_DETECT"
    assert bpy.ops.ctrl_def.auto_rig_template() == {'FINISHED'}
    assert "upper_arm.L.001" in arm_data.bones
    assert "IK_forearm.L" in arm_data.bones, f"IK_forearm.L mancante: {[b.name for b in arm_data.bones]}"
    assert "IK_forearm.R" in arm_data.bones, f"IK_forearm.R mancante: {[b.name for b in arm_data.bones]}"
    assert "IK_hand.L" not in arm_data.bones, "IK_hand.L asimmetrico creato per collisione .001"


if __name__ == "__main__":
    _TEST = (
        test_registration_elements,
        test_naming_pulito_e_prefisso,
        test_parent_chain_fk,
        test_bind_actd_rotazione,
        test_presets,
        test_rinomina_bone_mantiene_shape_e_constraint,
        test_snap_ik_to_fk,
        test_bake_ik_to_fk,
        test_snap_selezione_vuota,
        test_snap_catena_non_registrata,
        test_snap_armatura_senza_ik,
        test_snap_preserva_constraint_roll_ordine,
        test_bake_frame_range,
        test_bake_doppia_esecuzione,
        test_set_ik_target_space,
        test_ik_pole_mesh_source,
        test_rig_health_score,
        test_rig_score_no_false_fail,
        test_rig_checks_igiene_pesi_e_riferimenti,
        test_rig_score_box_una_categoria_per_riga,
        test_remap_animazione,
        test_manifest_diff,
        test_manifest_diff_edge_cases,
        test_auto_collection,
        test_auto_collection_mch_org_unassign,
        test_handoff_animatore,
        test_naming_doctor_safe_rename,
        test_character_picker_auto,
        test_character_picker_keywords_it,
        test_i18n_complete,
        test_registry_hardening_and_batch,
        test_operators_hardening_complex,
        test_ui_and_depsgraph_optimization,
        test_all_pipeline_and_parent_modes,
        test_export_json_csv_and_user_presets_roundtrip,
        test_diagnose_preflight_edge_cases,
        test_end_to_end_full_production_workflow,
        test_rig_score_ui_summary,
        test_rig_score_e_naming_doctor_su_mesh_attiva,
        test_add_ik_pose_mode_and_single_tip,
        test_ik_fk_switch_driver,
        test_snap_fk_to_ik_roundtrip,
        test_pose_library_roundtrip,
        test_bone_browser_filter,
        test_rig_check_legacy_constraint_on_root,
        test_rig_check_driver_switch_mancanti,
        test_rig_check_pole_orfano,
        test_rig_check_migrate_roundtrip,
        test_diagnose_includes_rig_check,
        test_preset_v052_fixture_ripristina_default,
        test_preset_chiavi_sconosciute_ignorate,
        test_preset_completo_moderno_senza_avvisi,
        test_v3_1_snap_undo,
        test_v3_2_preset_pole_roundtrip,
        test_v3_3_catena_lunga,
        test_v3_4_due_catene_snap_indipendenti,
        test_v3_5_bake_multicatena,
        test_i18n_items_dinamiche_ik_e_browser,
        test_bug_hunt_ui_and_driver_fixes,
        test_realistic_biped_deformed_mesh_all_29_ops,
        test_real_assets_rig_sintetici_and_audit_rig,
        test_v110_flexible_chain_custom_collection_and_constraints,
        test_v110_bind_sostituisce_constraint_cambio_tipo,
        test_v110_collisione_bone_esterno_non_dirottato,
        test_v110_custom_collection_prune_dopo_remove,
        test_remove_constraint_bind_senza_subtarget,
        test_v110_impilazione_assi_track_e_child_of_inverse,
        test_v110_ui_due_pannelli_e_workflow_funzionale,
        test_builtin_shapes_all_six,
        test_auto_color_sides_and_ik,
        test_rig_score_30_out_of_30_out_of_the_box,
        test_side_detection_and_mirror_multi_convention,
        test_auto_rig_template_mixamo,
        test_auto_rig_template_unreal_mannequin,
        test_auto_rig_template_rigify_def,
        test_v120_bug_hunt_fixes,
        test_v120_template_rig_score_30_and_mesh_edit_mode,
        test_v120_rigify_collision_001_symmetric_ik,
    )
    _passati = 0
    _falliti = 0
    for _test in _TEST:
        try:
            _test()
            _passati += 1
        except Exception as _exc:  # un test fallito non ferma la suite
            _falliti += 1
            print("FAIL", _test.__name__, repr(_exc))
    print("RISULTATO passati={} falliti={} totale={}".format(
        _passati, _falliti, len(_TEST)))
