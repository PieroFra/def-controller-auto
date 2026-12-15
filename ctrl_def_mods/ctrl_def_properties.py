# Modulo proprieta': callback EnumProperty e PropertyGroup delle impostazioni.
from bpy.props import (BoolProperty, EnumProperty, FloatProperty,
                       IntProperty, StringProperty)
from bpy.types import PropertyGroup

from .ctrl_def_i18n import tr

# ===========================================================================
# Voci delle EnumProperty (callback: etichette tradotte a ogni disegno)
# ===========================================================================
# Con items come funzione callback il valore di default non e' piu' una
# stringa ma l'indice intero: il primo elemento (indice 0) e' il default,
# quindi non si passa default= e la prima voce resta quella attesa.
# La callback va passata "nuda" (items=_items_x): Blender la riconosce come
# funzione e la richiama a ogni disegno. Una lista statica congelerebbe le
# etichette alla registrazione e le tendine non seguirebbero la lingua.
# Cache degli elenchi restituiti dalle callback: le stringhe dinamiche devono
# restare referenziate, altrimenti la garbage collection di Blender puo'
# liberarle mentre l'EnumProperty le usa (tendina vuota o crash).
_ITEMS_CACHE = []


def _cache_items(slot, voci):
    """Trattiene l'elenco di una callback nella sua cella della cache.

    La cache e' una lista con una cella per callback: aggiornare una cella non
    svuota le altre, cosi' gli elenchi restituiti da _items_parent,
    _items_preset e _items_pipeline restano tutti referenziati.
    """
    while len(_ITEMS_CACHE) <= slot:
        _ITEMS_CACHE.append([])
    _ITEMS_CACHE[slot] = voci
    return voci


def _items_parent(self, context):
    """Modalita' di parenting dei controller generati."""
    voci = [
        ("CHAIN", tr("parent.chain"), tr("parent.chain_tip")),
        ("BONE", tr("parent.bone"), tr("parent.bone_tip")),
        ("ROOT", tr("parent.root"), tr("parent.root_tip")),
        ("NONE", tr("parent.none"), tr("parent.none_tip")),
        ("DEF", tr("parent.def"), tr("parent.def_tip")),
    ]
    # La cache si aggiorna nella cella di questa callback: le etichette restano
    # tradotte nella lingua corrente e gli elenchi delle altre callback restano.
    return _cache_items(0, voci)


def _items_preset(self, context):
    """Preset rapidi: widget, scala, parent e mirror."""
    voci = [
        ("DEFAULT", tr("preset.default"), ""),
        ("BIPED_LIMB", tr("preset.biped"), ""),
        ("ROOT_CTRL", tr("preset.root"), ""),
        ("FACE", tr("preset.face"), ""),
    ]
    return _cache_items(1, voci)


def _items_pipeline(self, context):
    """Pipeline di trasformazione tra layer: DEF, ORG, MCH, CTRL."""
    voci = [
        ("DEF_CTRL", tr("pipeline.def_ctrl"), ""),
        ("DEF_MCH_CTRL", tr("pipeline.def_mch_ctrl"), ""),
        ("DEF_ORG_MCH_CTRL", tr("pipeline.def_org_mch_ctrl"), ""),
        ("MCH_ORG", tr("pipeline.mch_org"), ""),
        ("ORG_CTRL", tr("pipeline.org_ctrl"), ""),
        ("CUSTOM", tr("pipeline.custom"), ""),
    ]
    return _cache_items(2, voci)


def _items_ik_pole_source(self, context):
    """Sorgente del pole target IK (bone o mesh)."""
    voci = [
        ("BONE", tr("pole.bone"), ""),
        ("MESH", tr("pole.mesh"), ""),
    ]
    return _cache_items(3, voci)


def _items_ik_target_space(self, context):
    """Space del target IK: World, Local o Oggetto."""
    voci = [
        ("WORLD", tr("space.world"), ""),
        ("LOCAL", tr("space.local"), ""),
        ("OBJECT", tr("space.object"), ""),
    ]
    return _cache_items(4, voci)


def _items_bone_layer_filter(self, context):
    """Filtro layer del Bone Browser."""
    voci = [
        ("ALL", tr("layer.all"), ""),
        ("DEF", tr("layer.def"), ""),
        ("MCH", tr("layer.mch"), ""),
        ("ORG", tr("layer.org"), ""),
        ("CTRL", tr("layer.ctrl"), ""),
        ("IK", tr("layer.ik"), ""),
        ("OTHER", tr("layer.other"), ""),
    ]
    return _cache_items(5, voci)


def _items_source_mode(self, context):
    """Sorgente dei bone per la generazione: per prefisso o qualsiasi selezionato."""
    voci = [
        ("PREFIX", tr("source.prefix"), tr("source.prefix_tip")),
        ("SELECTED", tr("source.selected"), tr("source.selected_tip")),
    ]
    return _cache_items(6, voci)


def _items_bind_constraint(self, context):
    """Tipo di constraint applicato dal binder nativo."""
    voci = [
        ("COPY_TRANSFORMS", tr("con.copy_transforms"), ""),
        ("COPY_ROTATION", tr("con.copy_rotation"), ""),
        ("COPY_LOCATION", tr("con.copy_location"), ""),
        ("COPY_SCALE", tr("con.copy_scale"), ""),
        ("DAMPED_TRACK", tr("con.damped_track"), ""),
        ("TRACK_TO", tr("con.track_to"), ""),
        ("CHILD_OF", tr("con.child_of"), ""),
    ]
    return _cache_items(7, voci)


def _items_bind_space(self, context):
    """Spazio di valutazione owner/target del constraint nativo."""
    voci = [
        ("WORLD", tr("space.world"), ""),
        ("POSE", tr("space.pose"), ""),
        ("LOCAL", tr("space.local"), ""),
    ]
    return _cache_items(8, voci)


def _items_bind_track_axis(self, context):
    """Asse di puntamento per DAMPED_TRACK e TRACK_TO."""
    voci = [
        ("TRACK_Y", "+Y", ""),
        ("TRACK_NEGATIVE_Y", "-Y", ""),
        ("TRACK_X", "+X", ""),
        ("TRACK_NEGATIVE_X", "-X", ""),
        ("TRACK_Z", "+Z", ""),
        ("TRACK_NEGATIVE_Z", "-Z", ""),
    ]
    return _cache_items(9, voci)


def _items_widget_provider(self, context):
    """Sorgente dei widget: auto, forme integrate o estensione Bone Widget."""
    voci = [
        ("AUTO", tr("provider.auto"), tr("tip.provider.auto")),
        ("BUILTIN", tr("provider.builtin"), tr("tip.provider.builtin")),
        ("BONEWIDGET", tr("provider.bonewidget"), tr("tip.provider.bonewidget")),
    ]
    return _cache_items(10, voci)


def _items_builtin_shape(self, context):
    """Forme wireframe integrate create da CTRL_DEF (6 forme)."""
    voci = [
        ("CIRCLE", tr("shape.circle"), ""),
        ("CUBE", tr("shape.cube"), ""),
        ("SPHERE", tr("shape.sphere"), ""),
        ("ARROW", tr("shape.arrow"), ""),
        ("CROSS", tr("shape.cross"), ""),
        ("DIAMOND", tr("shape.diamond"), ""),
    ]
    return _cache_items(11, voci)


def _items_rig_template(self, context):
    """Template di rig riconosciuti dall'auto-rig in un click."""
    voci = [
        ("AUTO_DETECT", tr("template.auto"), tr("tip.template.auto")),
        ("MIXAMO", tr("template.mixamo"), ""),
        ("UNREAL_MANNEQUIN", tr("template.unreal"), ""),
        ("RIGIFY_DEF", tr("template.rigify"), ""),
    ]
    return _cache_items(12, voci)


def _on_pipeline_update(self, context):
    """Allinea i prefissi DEF/CTRL alla pipeline scelta.

    CUSTOM non tocca i prefissi: l'utente li imposta a mano.
    """
    modo = self.pipeline_mode
    if modo == "DEF_CTRL":
        self.prefix_def = "DEF_"
        self.prefix_ctrl = ""
    elif modo == "MCH_ORG":
        self.prefix_def = "MCH_"
        self.prefix_ctrl = "ORG_"
    elif modo == "ORG_CTRL":
        self.prefix_def = "ORG_"
        self.prefix_ctrl = ""
    elif modo in ("DEF_MCH_CTRL", "DEF_ORG_MCH_CTRL"):
        self.prefix_def = "DEF_"
        self.prefix_ctrl = ""


def _on_preset_update(self, context):
    """Applica subito i valori del preset scelto nella tendina.

    L'import e' pigro: _PRESETS vive in ctrl_def_operators, che non importa
    questo modulo, cosi' non si crea un ciclo a import-time.
    """
    try:
        from .ctrl_def_operators import _apply_preset_values
    except ImportError:
        return
    _apply_preset_values(self, self.preset)


def _on_ik_fk_update(self, context):
    """Propaga lo switch IK/FK sui target IK come custom property "ik_fk"
    del pose bone (dominio pose: il driver la legge senza dependency cycle).
    Aggiorna il tag dell'armatura quando almeno un target e' stato aggiornato
    cosi' i driver sull'influence si rivalutano subito anche da slider UI.
    """
    if context is None or context.scene is None:
        return
    val = float(self.ik_fk_switch)
    for obj in context.scene.objects:
        if obj.type != 'ARMATURE':
            continue
        try:
            toccato = False
            for pb in obj.pose.bones:
                if pb.name.startswith("IK_") and not pb.name.endswith("_pole"):
                    pb["ik_fk"] = val
                    toccato = True
            if toccato:
                obj.update_tag()
        except Exception:
            pass


# ===========================================================================
# PropertyGroup impostazioni utente
# ===========================================================================
class CTRLDEF_PG_settings(PropertyGroup):
    prefix_def: StringProperty(
        name=tr("panel.prefix_def"), default="DEF_",
        description=tr("tip.prop.prefix_def"))
    # Default vuoto = nome pulito senza prefisso (standard Blender/Rigify):
    # DEF_hand.L -> hand.L. Con "CTRL_" si ottiene CTRL_hand.L.
    prefix_ctrl: StringProperty(
        name=tr("panel.prefix_ctrl"), default="",
        description=tr("tip.prop.prefix_ctrl"))
    # Nome del widget creato da Bone Widget (estensione opzionale): il default
    # e' il widget "Circle" fornito dall'estensione stessa. Resta una stringa
    # editabile: il nome non e' vincolato a un elenco chiuso di widget.
    widget_name: StringProperty(
        name=tr("panel.shape"), default="Circle")
    # v1.2.0: sorgente dei widget e opzioni automatiche. NON entrano in
    # _SETTINGS_KEYS, quindi i preset salvati restano compatibili.
    # AUTO usa Bone Widget quando presente, altrimenti le forme integrate.
    widget_provider: EnumProperty(
        name=tr("panel.widget_provider"),
        description=tr("tip.prop.widget_provider"),
        items=_items_widget_provider)
    # Forma wireframe integrata usata quando il widget non viene delegato a
    # Bone Widget (provider BUILTIN, oppure AUTO senza estensione).
    builtin_shape: EnumProperty(
        name=tr("panel.builtin_shape"),
        description=tr("tip.prop.builtin_shape"),
        items=_items_builtin_shape)
    # Colore nativo BoneColor per lato (L blu, R rossa, centro giallo) e per
    # ruolo IK (verde) / pole (viola), applicato alla generazione.
    auto_color_sides: BoolProperty(
        name=tr("panel.auto_color"), default=True,
        description=tr("tip.prop.auto_color"))
    # Widget integrato assegnato ai controller appena generati (e ai target
    # IK: DIAMOND al target, SPHERE al pole).
    auto_widgets_on_generate: BoolProperty(
        name=tr("panel.auto_widgets"), default=True,
        description=tr("tip.prop.auto_widgets"))
    # Template del rig per l'auto-rig in un click: AUTO_DETECT riconosce
    # Mixamo, Unreal Mannequin e Rigify dal nome dei bone.
    rig_template: EnumProperty(
        name=tr("panel.rig_template"),
        description=tr("tip.prop.rig_template"),
        items=_items_rig_template)
    # Mappa JSON del Naming Doctor, editabile dalla sidebar (Avanzate). Non
    # entra in _SETTINGS_KEYS, quindi i preset salvati non la contengono e
    # restano compatibili. Default "{}" = nessuna rinomina da applicare.
    naming_rename_map: StringProperty(
        name=tr("panel.rename_map_json"), default="{}",
        description=tr("tip.prop.rename_map_json"))
    scale: FloatProperty(
        name=tr("panel.scale"), default=1.0, min=0.01,
        description=tr("tip.prop.scale"))
    # La rotazione della custom shape non e' piu' gestita da CTRL_DEF: la fa
    # Bone Widget sul widget condiviso, quindi qui non esiste alcuna proprieta'.
    # Il colore dei controller lo gestisce Bone Widget: nessuna proprieta' qui.
    # Default = prima voce della callback: CHAIN
    parent: EnumProperty(
        name=tr("panel.parent"),
        description=tr("tip.prop.parent"),
        items=_items_parent)
    mirror: BoolProperty(
        name=tr("panel.mirror"), default=False,
        description=tr("tip.prop.mirror"))
    # Default = prima voce della callback: DEFAULT. update= applica i valori
    # del preset appena la tendina cambia, senza un secondo click.
    preset: EnumProperty(
        name=tr("panel.preset"),
        description=tr("tip.prop.preset"),
        items=_items_preset,
        update=_on_preset_update)
    # Default = prima voce della callback: DEF_CTRL (prefissi DEF_ / CTRL vuoto)
    pipeline_mode: EnumProperty(
        name=tr("panel.pipeline"),
        description=tr("tip.prop.pipeline"),
        items=_items_pipeline,
        update=_on_pipeline_update)
    lock_mch_org: BoolProperty(
        name=tr("panel.lock_mch_org"), default=True,
        description=tr("tip.prop.lock_mch_org"))
    ik_align_world_y: BoolProperty(
        name=tr("panel.ik_align_y"), default=True,
        description=tr("tip.prop.ik_align_y"))
    ik_create_pole: BoolProperty(
        name=tr("panel.ik_pole"), default=False,
        description=tr("tip.prop.ik_pole"))
    ik_pole_source: EnumProperty(
        name=tr("panel.ik_pole_source"),
        description=tr("tip.prop.ik_pole_source"),
        items=_items_ik_pole_source)
    # Lunghezza massima (in controller) di una catena IK generata con add_ik:
    # limita quanti bone consecutivi entrano nella catena. Valore 1 = singolo
    # controller (chain_count=1), fino a 8 per catene lunghe.
    ik_chain_length: IntProperty(
        name=tr("panel.ik_chain_length"), default=2, min=1, max=8,
        description=tr("tip.prop.ik_chain_length"))
    ik_target_space: EnumProperty(
        name=tr("panel.ik_target_space"),
        description=tr("tip.prop.ik_target_space"),
        items=_items_ik_target_space)
    # Switch IK/FK globale (0 = FK, 1 = IK): il driver su influence di ogni
    # vincolo CTRL_DEF_IK la legge da qui (SINGLE_PROP su SCENE, niente
    # update_tag nelle callback: creerebbe dependency cycle). Non entra in
    # _SETTINGS_KEYS, quindi i preset utente salvati restano compatibili.
    # Default 1.0 = IK attivo.
    # Bone Browser (M4 v0.6.0): ricerca e filtro layer, solo lettura.
    # Non entrano in _SETTINGS_KEYS, quindi i preset restano compatibili.
    bone_filter: StringProperty(
        name=tr("panel.bone_filter"), default="",
        description=tr("tip.prop.bone_filter"))
    bone_layer_filter: EnumProperty(
        name=tr("panel.bone_layer"),
        description=tr("tip.prop.bone_layer"),
        items=_items_bone_layer_filter)
    ik_fk_switch: FloatProperty(
        name=tr("panel.ik_fk_switch"), default=1.0, min=0.0, max=1.0,
        subtype='FACTOR', update=_on_ik_fk_update,
        description=tr("tip.prop.ik_fk_switch"))
    # Catene flessibili, Bone Collection custom e constraint nativi (v1.1.0).
    # Non entrano in _SETTINGS_KEYS, cosi' i preset salvati restano compatibili.
    source_mode: EnumProperty(
        name=tr("panel.source_mode"),
        description=tr("tip.prop.source_mode"),
        items=_items_source_mode)
    custom_collection_name: StringProperty(
        name=tr("panel.custom_collection"), default="",
        description=tr("tip.prop.custom_collection"))
    bind_constraint_type: EnumProperty(
        name=tr("panel.bind_constraint"),
        description=tr("tip.prop.bind_constraint"),
        items=_items_bind_constraint)
    bind_space: EnumProperty(
        name=tr("panel.bind_space"),
        description=tr("tip.prop.bind_space"),
        items=_items_bind_space)
    bind_influence: FloatProperty(
        name=tr("panel.bind_influence"), default=1.0, min=0.0, max=1.0,
        subtype='FACTOR',
        description=tr("tip.prop.bind_influence"))
    auto_bind_on_generate: BoolProperty(
        name=tr("panel.auto_bind"), default=False,
        description=tr("tip.prop.auto_bind"))
    bind_stack_mode: BoolProperty(
        name=tr("panel.bind_stack"), default=False,
        description=tr("tip.prop.bind_stack"))
    bind_use_x: BoolProperty(name="X", default=True)
    bind_use_y: BoolProperty(name="Y", default=True)
    bind_use_z: BoolProperty(name="Z", default=True)
    bind_track_axis: EnumProperty(
        name=tr("panel.bind_track_axis"),
        description=tr("tip.prop.bind_track_axis"),
        items=_items_bind_track_axis)

