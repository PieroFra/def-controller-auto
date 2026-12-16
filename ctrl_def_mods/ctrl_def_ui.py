# Modulo UI: pannello della sidebar e helper di disegno.
import re

import bpy
from bpy.types import Panel

from .ctrl_def_i18n import tr
from .ctrl_def_operators import _resolve_armature
from .ctrl_def_registry import _read_registry
from .ctrl_def_shapes import _bonewidget_available, _is_def_bone

# Pagina ufficiale dell'estensione Bone Widget (dipendenza opzionale).
_BONEWIDGET_URL = "https://extensions.blender.org/add-ons/bone-widget/"

# ===========================================================================
# Panel sidebar (N)
# ===========================================================================
def _section(layout, chiave, chiusa=False):
    """Apre una sezione collassabile con titolo; fallback su box semplice
    quando l'API dei pannelli annidati non e' disponibile."""
    if hasattr(layout, "panel"):
        try:
            coppia = layout.panel(chiave, default_closed=chiusa)
        except (AttributeError, TypeError, RuntimeError):
            coppia = None
        # Con la sezione chiusa `layout.panel` restituisce (intestazione, None):
        # in quel caso si restituisce None, senza disegnare un box sempre aperto.
        if coppia is not None and len(coppia) == 2:
            intestazione, corpo = coppia
            if intestazione is not None:
                intestazione.label(text=tr(chiave))
                return corpo
    box = layout.box()
    box.label(text=tr(chiave))
    return box


def _draw_stats_box(layout, arm, stg):
    """Conteggi DEF/CTRL compattati su una riga sola."""
    data = _read_registry(arm)
    def_count = sum(1 for b in arm.data.bones
                    if (_is_def_bone(b, stg.prefix_def) if stg.prefix_def else b.use_deform))
    ctrl_count = len(data)
    box = layout.box()
    # Split 52/48: "Stato Armatura" e "DEF: X | CTRL: Y" restano separati e
    # non si sovrappongono mai, anche nella sidebar piu' stretta (fallback su
    # row() per i mock UI nei test headless).
    cont = box.split(factor=0.52, align=False) if hasattr(box, "split") else box.row(align=False)
    cont.label(text=tr("panel.stats"), icon='INFO')
    cont.label(text=tr("stats.line") % (def_count, ctrl_count))


def _draw_preset_box(layout, stg):
    """Preset, template e auto-rig 1-click: mai tre widget sulla stessa riga."""
    col = layout.column(align=False)
    col.use_property_split = True
    col.use_property_decorate = False
    row = col.row(align=True)
    row.prop(stg, "preset", text=tr("panel.preset"))
    row.operator("ctrl_def.apply_preset", text="", icon='CHECKMARK')
    # Template e auto-rig su righe piene: nessuna compressione a 3 widget.
    col.prop(stg, "rig_template", text=tr("panel.rig_template"))
    col.operator("ctrl_def.auto_rig_template",
                 text=tr("op.auto_rig_template"), icon='ARMATURE_DATA')


# Modalita' di pipeline che prevedono bone MCH/ORG da bloccare.
_LOCK_MODES = ("DEF_MCH_CTRL", "DEF_ORG_MCH_CTRL", "MCH_ORG", "ORG_CTRL")


def _draw_settings(layout, stg):
    """Setup: sorgente, pipeline, prefissi, Bone Collection custom e mirror."""
    col = layout.column(align=False)
    col.use_property_split = True
    col.use_property_decorate = False
    col.prop(stg, "source_mode", text=tr("panel.source_mode"))
    col.prop(stg, "pipeline_mode", text=tr("panel.pipeline"))
    if getattr(stg, "source_mode", "PREFIX") == "PREFIX":
        col.prop(stg, "prefix_def", text=tr("panel.prefix_def"))
    col.prop(stg, "prefix_ctrl", text=tr("panel.prefix_ctrl"))
    col.prop(stg, "custom_collection_name", text=tr("panel.custom_collection"))
    # I toggle booleani restano a piena larghezza (come in _draw_constraints_panel):
    # con property split la casella si schiaccia a destra e l'etichetta si tronca.
    opt = layout.column(align=True)
    opt.use_property_split = False
    if getattr(stg, "pipeline_mode", "DEF_CTRL") in _LOCK_MODES:
        opt.prop(stg, "lock_mch_org", text=tr("panel.lock_mch_org"))
    opt.prop(stg, "mirror", text=tr("panel.mirror"))


def _draw_widget_box(layout, stg):
    """Riquadro Widget: forme integrate 6x + delega opzionale a Bone Widget."""
    box = layout.box()
    box.label(text=tr("panel.widget"), icon='MOD_WIREFRAME')
    # Split etichetta/valore dentro il box: senza, "Sorgente Widget" si tronca
    # a "Widget ..." nella sidebar stretta.
    box.use_property_split = True
    box.use_property_decorate = False
    provider = getattr(stg, "widget_provider", "AUTO")
    bw_ok = _bonewidget_available()
    box.prop(stg, "widget_provider", text=tr("panel.widget_provider"))
    if provider == "BONEWIDGET":
        row_opt = box.row(align=True)
        row_opt.use_property_split = False
        row_opt.prop(stg, "auto_color_sides", text=tr("panel.auto_color"))
        if bw_ok:
            if hasattr(bpy.context.window_manager, "widget_list"):
                box.prop(bpy.context.window_manager, "widget_list", text="")
            box.operator("ctrl_def.create_widget",
                         text=tr("op.bw_create"), icon='MOD_WIREFRAME')
        else:
            box.label(text=tr("msg.bw_missing"), icon='ERROR')
            box.operator("wm.url_open", text=tr("op.bw_install"),
                         icon='URL').url = _BONEWIDGET_URL
    else:
        if provider == "AUTO" and bw_ok and hasattr(bpy.context.window_manager, "widget_list"):
            box.prop(bpy.context.window_manager, "widget_list", text="")
        if provider == "BUILTIN" or getattr(stg, "auto_widgets_on_generate", True) or not bw_ok:
            box.prop(stg, "builtin_shape", text=tr("panel.builtin_shape"))
        row_opt = box.row(align=True)
        row_opt.use_property_split = False
        row_opt.prop(stg, "auto_widgets_on_generate", text=tr("panel.auto_widgets"))
        row_opt.prop(stg, "auto_color_sides", text=tr("panel.auto_color"))
        box.operator("ctrl_def.create_widget",
                     text=tr("op.bw_create"), icon='MOD_WIREFRAME')


def _draw_controller_settings(layout, stg):
    """Aspetto e gerarchia dei controller generati."""
    layout.prop(stg, "scale", text=tr("panel.scale"))
    layout.prop(stg, "parent", text=tr("panel.parent"))


def _draw_ik_box(layout, stg=None):
    """Target IK rapido sui controller selezionati (Fase E)."""
    if stg is None:
        stg = getattr(bpy.context.scene, "ctrl_def_settings", None)
    layout.label(text=tr("panel.ik"), icon='CONSTRAINT')
    if stg is not None:
        layout.prop(stg, "ik_align_world_y", text=tr("panel.ik_align_y"))
        layout.prop(stg, "ik_create_pole", text=tr("panel.ik_pole"))
        if getattr(stg, "ik_create_pole", False):
            layout.prop(stg, "ik_pole_source", text=tr("panel.ik_pole_source"))
        layout.prop(stg, "ik_chain_length", text=tr("panel.ik_chain_length"),
                    slider=True)
    layout.operator("ctrl_def.add_ik", text=tr("op.add_ik"), icon='CONSTRAINT')
    # Snap e Bake mai nella stessa riga: tre pulsanti testuali si troncano.
    row = layout.row(align=True)
    row.operator("ctrl_def.snap_ik_to_fk", text=tr("op.snap_ik_to_fk"))
    row.operator("ctrl_def.snap_fk_to_ik", text=tr("op.snap_fk_to_ik"))
    layout.operator("ctrl_def.bake_ik_to_fk", text=tr("op.bake_ik_to_fk"))
    if stg is not None:
        layout.prop(stg, "ik_target_space", text=tr("panel.ik_target_space"))
        op_space = layout.operator("ctrl_def.set_ik_target_space",
                                   text=tr("op.set_ik_target_space"))
        op_space.space = stg.ik_target_space
        layout.prop(stg, "ik_fk_switch", text=tr("panel.ik_fk_switch"), slider=True)
        layout.operator("ctrl_def.apply_ik_fk", text=tr("op.apply_ik_fk"))


def _draw_export_box(layout):
    """Export della mappa CTRL->DEF e preset utente su file."""
    layout.label(text=tr("panel.export"), icon='FILEBROWSER')
    layout.operator("ctrl_def.export_json", text=tr("op.export_json"), icon='EXPORT')
    layout.operator("ctrl_def.export_csv", text=tr("op.export_csv"), icon='EXPORT')
    layout.operator("ctrl_def.save_preset", text=tr("op.save_preset"), icon='FILE_TICK')
    layout.operator("ctrl_def.load_preset", text=tr("op.load_preset"), icon='FILEBROWSER')
    row = layout.row(align=True)
    row.operator("ctrl_def.save_pose", text=tr("op.save_pose"), icon='POSE_HLT')
    row.operator("ctrl_def.load_pose", text=tr("op.load_pose"), icon='POSE_HLT')


def _draw_actions(layout, stg=None):
    """Azione principale in evidenza e azioni rapide organizzate su 2 righe."""
    col = layout.column(align=True)
    sub = col.row(align=True)
    sub.scale_y = 1.4
    sub.operator("ctrl_def.generate", text=tr("op.generate"), icon='BONE_DATA')
    if hasattr(layout, "separator"):
        layout.separator(factor=0.4)
    row1 = layout.row(align=True)
    row1.operator("ctrl_def.auto_collection", text=tr("op.auto_collection"),
                  icon='GROUP_BONE')
    row1.operator("ctrl_def.character_picker", text=tr("op.character_picker"),
                  icon='GROUP')
    row2 = layout.row(align=True)
    row2.operator("ctrl_def.handoff_animator", text=tr("op.handoff_animator"),
                  icon='HIDE_OFF')
    row2.operator("ctrl_def.restore_rigger", text=tr("op.restore_rigger"),
                  icon='LOOP_BACK')


def _draw_constraints_panel(layout, stg):
    """Contenuto del pannello dedicato ai constraint (integrazione ACTD)."""
    layout.use_property_split = True
    layout.use_property_decorate = False
    ctype = getattr(stg, "bind_constraint_type", "COPY_TRANSFORMS")
    col = layout.column(align=False)
    col.prop(stg, "bind_constraint_type", text=tr("panel.bind_constraint"))
    if ctype in ("COPY_LOCATION", "COPY_ROTATION", "COPY_SCALE"):
        row_ax = col.row(align=True)
        row_ax.prop(stg, "bind_use_x", toggle=True)
        row_ax.prop(stg, "bind_use_y", toggle=True)
        row_ax.prop(stg, "bind_use_z", toggle=True)
    elif ctype in ("DAMPED_TRACK", "TRACK_TO"):
        col.prop(stg, "bind_track_axis", text=tr("panel.bind_track_axis"))
    if ctype not in ("DAMPED_TRACK", "CHILD_OF"):
        col.prop(stg, "bind_space", text=tr("panel.bind_space"))
    col.prop(stg, "bind_influence", text=tr("panel.bind_influence"), slider=True)
    if hasattr(col, "separator"):
        col.separator(factor=0.3)
    opt = layout.column(align=True)
    opt.use_property_split = False
    opt.prop(stg, "bind_stack_mode", text=tr("panel.bind_stack"))
    opt.prop(stg, "auto_bind_on_generate", text=tr("panel.auto_bind"))
    if hasattr(layout, "separator"):
        layout.separator(factor=0.4)
    sub = layout.row(align=True)
    sub.scale_y = 1.3
    sub.operator("ctrl_def.bind_actd", text=tr("op.bind_actd"),
                 icon='CONSTRAINT_BONE')


# Ordine canonico delle categorie nel report di ctrl_def.rig_score.
_RIG_SCORE_CATEGORIE = ("STRUTTURA", "CONTROLLI", "DEFORMAZIONE",
                        "MANUTENIBILITA", "CONSEGNA")


def _parse_rig_score_summary(raw):
    """Riepilogo del report `_ctrl_def_last_rig_score`, None se non valido.

    Formato atteso (output di ctrl_def.rig_score):
        "RIG_SCORE X/30 | STRUTTURA a/6 | 1.1 OK; ... ; CONTROLLI b/7 | ..."
    Tollerante: None, valori non-stringa, testo senza voto o senza categorie
    restituiscono None, cosi' la UI non disegna un box vuoto o incoerente.
    """
    if not isinstance(raw, str):
        return None
    testo = raw.strip()
    if not testo:
        return None
    testo_upper = testo.upper()
    if "RIG_SCORE" not in testo_upper:
        return None
    # Voto globale X/30: prima quello dichiarato subito dopo RIG_SCORE.
    voto = re.search(r"RIG_SCORE\s+(\d+)\s*/\s*(\d+)", testo_upper)
    if voto is None:
        voto = re.search(r"(\d+)\s*/\s*(\d+)", testo_upper)
    if voto is None:
        return None
    # Conversione difensiva: un voto non numerico non deve rompere il draw.
    try:
        punti, totale = int(voto.group(1)), int(voto.group(2))
    except (TypeError, ValueError):
        return None
    if totale <= 0 or punti < 0 or punti > totale:
        return None
    # Coppie (categoria, punteggio) nell'ordine canonico del report.
    categorie = []
    for nome in _RIG_SCORE_CATEGORIE:
        trovata = re.search(r"\b%s\s+(\d+)\s*/\s*(\d+)" % nome, testo_upper)
        if trovata is not None:
            categorie.append((nome, "%s/%s" % (trovata.group(1),
                                               trovata.group(2))))
    if not categorie:
        return None
    # Voci FAIL con l'eventuale dettaglio tra parentesi angolari.
    fail = []
    for match in re.finditer(r"(\d+\.\d+)\s+FAIL\s*(?:<([^>]*)>)?",
                             testo, re.IGNORECASE):
        codice = match.group(1)
        dettaglio = (match.group(2) or "").strip()
        fail.append("%s <%s>" % (codice, dettaglio) if dettaglio else codice)
    return {
        "score": punti,
        "total": totale,
        "score_text": "%d/%d" % (punti, totale),
        "categories": categorie,
        "fails": fail,
    }


def _draw_rig_score_box(layout, riepilogo):
    """Box compatto con voto, categorie e fail dell'ultimo rig_score."""
    box = layout.box()
    riga = box.row(align=True)
    icona = 'CHECKMARK' if riepilogo["score"] == riepilogo["total"] else 'INFO'
    riga.label(text="Rig Score: %s" % riepilogo["score_text"], icon=icona)
    categorie = riepilogo["categories"]
    # Una categoria per riga: i nomi lunghi (DEFORMAZIONE, MANUTENIBILITA)
    # non vanno mai troncati nella sidebar stretta.
    for nome, punteggio in categorie:
        box.row(align=True).label(text="%s %s" % (nome, punteggio))
    # Fino a 3 FAIL, con dettaglio accorciato per restare nella sidebar.
    for voce in riepilogo["fails"][:3]:
        dettaglio = voce if len(voce) <= 34 else voce[:31] + "..."
        box.row(align=True).label(text="FAIL %s" % dettaglio, icon='ERROR')


def _draw_rig_score_from_arm(layout, arm):
    """Box dell'ultimo Rig Score letto dall'armatura attiva.

    Il box vive nella sezione Setup (sempre aperta), non in Avanzate: dopo
    aver premuto Rig Score il voto e le categorie devono essere visibili
    senza espandere nulla. Un report mancante o rotto viene ignorato.
    """
    if arm is None or getattr(arm, "type", None) != 'ARMATURE':
        return
    try:
        grezzo = arm.get("_ctrl_def_last_rig_score")
    except (AttributeError, TypeError):
        grezzo = None
    riepilogo = _parse_rig_score_summary(grezzo)
    if riepilogo is not None:
        _draw_rig_score_box(layout, riepilogo)


def _draw_advanced_actions(layout, arm=None, stg=None):
    """Diagnostica, manifest, rimappatura e pulizia su righe compatte."""
    row = layout.row(align=True)
    row.operator("ctrl_def.diagnose", text=tr("op.diagnose"), icon='VIEWZOOM')
    row.operator("ctrl_def.rig_score", text=tr("op.rig_score"), icon='SOLO_ON')
    # Rig Check V1: ispezione catene IK e migrazione one-click, affiancati
    # alla diagnostica per restare nel blocco "controlli" della sezione.
    row = layout.row(align=True)
    row.operator("ctrl_def.rig_check", text=tr("op.rig_check"), icon='MODIFIER')
    row.operator("ctrl_def.rig_migrate", text=tr("op.rig_migrate"),
                 icon='FILE_REFRESH')
    row = layout.row(align=True)
    row.operator("ctrl_def.manifest", text=tr("op.manifest"), icon='FILE_TEXT')
    row.operator("ctrl_def.manifest_diff", text=tr("op.manifest_diff"),
                 icon='FILE_REFRESH')
    # Mappa JSON del Naming Doctor: senza il campo il pulsante inviava sempre
    # "{}" e rispondeva "nessun rename da applicare". Il campo resta vuoto o
    # "{}" di default e il pulsante gli passa il valore corrente.
    if stg is not None:
        # Etichetta su riga piena e campo senza testo: il nome lungo
        # "Mappa Rinomina Naming Doctor (JSON)" non viene mai troncato.
        layout.label(text=tr("panel.rename_map_json"))
        layout.prop(stg, "naming_rename_map", text="")
    row = layout.row(align=True)
    row.operator("ctrl_def.remap", text=tr("op.remap"), icon='ARMATURE_DATA')
    pulsante = row.operator("ctrl_def.naming_doctor", text=tr("op.naming_doctor"),
                            icon='SORTALPHA')
    if stg is not None:
        pulsante.rename_map_json = stg.naming_rename_map
    layout.operator("ctrl_def.remove", text=tr("op.remove"), icon='TRASH')


def _draw_guide(layout):
    """Guida rapida in 7 passi, chiusa di default."""
    corpo = _section(layout, "sec.guide", chiusa=True)
    if corpo is not None:
        for passo in range(1, 8):
            corpo.label(text=tr("guide.%d" % passo))


# _resolve_armature e' importato da ctrl_def_operators: unica implementazione
# condivisa, nessun duplicato tra UI e operatori (vedi import in testa al file).


# ===========================================================================
# Bone Browser (M4 ciclo v0.6.0): filtro di ricerca sui bone del rig
# ===========================================================================
# Layer derivato dal prefisso del nome: nessuna lettura di stg qui, cosi' la
# funzione e' pura e testabile headless senza contesto UI.
_LAYER_PREFIXES = (
    ("DEF", "DEF_"),
    ("MCH", "MCH_"),
    ("ORG", "ORG_"),
    ("CTRL", "CTRL_"),
    ("IK", "IK_"),
)


def _bone_layer(name):
    """Layer del bone dal prefisso del nome: DEF/MCH/ORG/CTRL/IK o OTHER."""
    for layer, prefix in _LAYER_PREFIXES:
        if str(name).startswith(prefix):
            return layer
    return "OTHER"


def _bone_layer_effettivo(name, registry):
    """Layer effettivo: un nome nel registro e' un controller CTRL generato,
    anche quando e' senza prefisso (pipeline DEF -> CTRL con nome pulito)."""
    if registry and name in registry:
        return "CTRL"
    return _bone_layer(name)


def _bone_browser_matches(names, registry, testo, layer):
    """Filtro puro del Bone Browser: nomi che contengono `testo` (case
    insensitive) e appartengono al `layer` richiesto ("ALL" = tutti).
    `registry` e' il registro CTRL_DEF: i bone nel registro contano come
    layer CTRL anche con nome pulito. Il rig non viene mai modificato."""
    testo = str(testo or "").strip().lower()
    layer = str(layer or "ALL").upper()
    out = []
    for nome in names:
        if testo and testo not in str(nome).lower():
            continue
        if layer != "ALL" and _bone_layer_effettivo(nome, registry) != layer:
            continue
        out.append(nome)
    # Prima i controller generati (ordinati), poi il resto: chi cerca un
    # controller lo trova in cima senza scroll.
    generati = {n for n in out if n in registry}
    out.sort(key=lambda n: (n not in generati, n))
    return out


def _draw_bone_browser(layout, arm, stg):
    """Box Bone Browser: campo di ricerca, filtro layer e lista filtrata.

    Solo lettura: il box mostra i bone che corrispondono al filtro senza
    toccare selezione o struttura del rig.
    """
    if arm is None:
        return
    layout.label(text=tr("panel.bone_browser"), icon='VIEWZOOM')
    row = layout.row(align=True)
    row.prop(stg, "bone_filter", text=tr("panel.bone_filter"))
    row.prop(stg, "bone_layer_filter", text=tr("panel.bone_layer"))
    try:
        registry = _read_registry(arm)
    except Exception:
        registry = {}
    nomi = [b.name for b in arm.data.bones]
    risultati = _bone_browser_matches(
        nomi, registry, getattr(stg, "bone_filter", ""),
        getattr(stg, "bone_layer_filter", "ALL"))
    if not risultati:
        layout.label(text=tr("msg.no_bone_match"), icon='INFO')
        return
    # limite righe: il browser resta compatto anche sui rig grossi
    for nome in risultati[:14]:
        icona = 'CHECKMARK' if nome in registry else 'X'
        riga = layout.row(align=True)
        riga.label(text=nome, icon=icona)
        riga.label(text=_bone_layer_effettivo(nome, registry))


class CTRLDEF_PT_panel(Panel):
    bl_label = tr("panel.label")
    bl_idname = "CTRLDEF_PT_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Auto Rig Layers"

    def draw(self, context):
        layout = self.layout
        stg = context.scene.ctrl_def_settings
        arm = _resolve_armature(context)
        # 1 · Setup: stato, preset, prefissi e mirror (aperta)
        corpo = _section(layout, "sec.setup")
        if corpo is not None:
            if arm is not None:
                _draw_stats_box(corpo, arm, stg)
            # Box Rig Score accanto allo stato: visibile subito dopo il click
            # sul pulsante, senza aprire la sezione Avanzate.
            _draw_rig_score_from_arm(corpo, arm)
            _draw_preset_box(corpo, stg)
            _draw_settings(corpo, stg)
        # 2 · Controller: aspetto, poi le due azioni principali (aperta)
        corpo = _section(layout, "sec.controller")
        if corpo is not None:
            _draw_controller_settings(corpo, stg)
            _draw_widget_box(corpo, stg)
            _draw_actions(corpo)
        # 3 · Avanzate: IK, export/preset, diagnostica e pulizia (chiusa)
        corpo = _section(layout, "sec.advanced", chiusa=True)
        if corpo is not None:
            _draw_ik_box(corpo, stg)
            _draw_export_box(corpo)
            _draw_advanced_actions(corpo, arm, stg)
        # 4 · Bone Browser: ricerca rapida sui bone (chiusa)
        corpo = _section(layout, "sec.bones", chiusa=True)
        if corpo is not None:
            _draw_bone_browser(corpo, arm, stg)
        # Guida rapida in fondo (chiusa)
        _draw_guide(layout)


class CTRLDEF_PT_constraints(Panel):
    bl_label = tr("panel.bind_section")
    bl_idname = "CTRLDEF_PT_constraints"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Auto Rig Layers"
    bl_order = 1

    def draw(self, context):
        stg = context.scene.ctrl_def_settings
        _draw_constraints_panel(self.layout, stg)


