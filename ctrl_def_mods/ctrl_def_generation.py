# Modulo generazione: helper e operatore di creazione dei controller.
import json
import math

import bpy
from mathutils import Vector
from bpy.types import Operator

from .ctrl_def_i18n import tr
from .ctrl_def_registry import _mark_generated_batch, _read_registry
from .ctrl_def_shapes import (_apply_bone_color, _builtin_create_widgets,
                              _is_def_bone, _mirror_name)

# ===========================================================================
# Helper della generazione controller (usati da CTRLDEF_OT_generate)
# ===========================================================================
def _pipeline_steps(stg):
    """Restituisce gli step della pipeline come (src_prefix, dst_prefix, role, bcoll_name).

    "DEF_CTRL" e "CUSTOM" restano il caso storico a un solo step, con ruolo e
    bone collection dedotti dal prefisso controller scelto dall'utente.
    """
    mode = getattr(stg, "pipeline_mode", "DEF_CTRL")
    ctrl_prefix = stg.prefix_ctrl or ""
    if mode == "DEF_MCH_CTRL":
        steps = [("DEF_", "MCH_", "MCH", "MCH"),
                 ("MCH_", ctrl_prefix, "CTRL", "CTRLS")]
    elif mode == "DEF_ORG_MCH_CTRL":
        steps = [("DEF_", "ORG_", "ORG", "ORG"),
                 ("ORG_", "MCH_", "MCH", "MCH"),
                 ("MCH_", ctrl_prefix, "CTRL", "CTRLS")]
    elif mode == "MCH_ORG":
        steps = [("MCH_", "ORG_", "ORG", "ORG")]
    elif mode == "ORG_CTRL":
        steps = [("ORG_", ctrl_prefix, "CTRL", "CTRLS")]
    else:
        # Default ("DEF_CTRL" o "CUSTOM"): il ruolo segue il prefisso controller
        if ctrl_prefix.startswith("MCH"):
            role, bcoll_name = "MCH", "MCH"
        elif ctrl_prefix.startswith("ORG"):
            role, bcoll_name = "ORG", "ORG"
        else:
            role, bcoll_name = "CTRL", "CTRLS"
        steps = [(stg.prefix_def, ctrl_prefix, role, bcoll_name)]
    custom_bcoll = (getattr(stg, "custom_collection_name", "") or "").strip()
    if custom_bcoll and steps:
        src_p, dst_p, role, _ = steps[-1]
        steps[-1] = (src_p, dst_p, role, custom_bcoll)
    return steps


def _is_source_bone_for_gen(bone, prefix_def, prefix_ctrl, source_mode="PREFIX"):
    """True se il bone e' un candidato valido per la generazione controller."""
    if source_mode == "SELECTED":
        return True
    if prefix_def:
        return _is_def_bone(bone, prefix_def)
    if bone.name.startswith(("MCH_", "ORG_", "IK_")):
        return False
    if prefix_ctrl and bone.name.startswith(prefix_ctrl):
        return False
    return True


def _collect_def_bones(ebones, stg):
    """Raccoglie i bone sorgente selezionati in Edit Mode.

    Se stg.mirror e' attivo aggiunge la controparte specchiata L/R, ma solo se
    esiste davvero nell'armatura e se non e' gia' nella lista: nessun bone
    viene inventato e nessun nome viene ripetuto.
    Restituisce la lista degli EditBone da elaborare.
    """
    prefix_def = getattr(stg, "prefix_def", "DEF_") or ""
    prefix_ctrl = getattr(stg, "prefix_ctrl", "") or ""
    source_mode = getattr(stg, "source_mode", "PREFIX") or "PREFIX"
    sel = [b for b in ebones if b.select and _is_source_bone_for_gen(b, prefix_def, prefix_ctrl, source_mode)]
    da_fare = []
    visti = set()
    for b in sel:
        da_fare.append(b)
        visti.add(b.name)
        if stg.mirror:
            mname = _mirror_name(b.name)
            if mname != b.name and mname not in visti:
                mb = ebones.get(mname)
                if mb is not None and _is_source_bone_for_gen(mb, prefix_def, prefix_ctrl, source_mode):
                    da_fare.append(mb)
                    visti.add(mname)
    return da_fare


def _create_ctrl_edit_bones(ebones, da_fare, stg, src_prefix=None, dst_prefix=None,
                            role="CTRL", riusa_ok=None):
    """Crea o aggiorna gli EditBone dei controller ricalcando i bone sorgente.

    Il controller e' un bone dell'armatura, non un oggetto: ne copia head,
    tail e roll, con guardia sul bone di lunghezza zero, e ha sempre
    use_deform = False. src_prefix / dst_prefix servono agli step della
    pipeline multi-livello; se assenti valgono i prefissi di stg.
    riusa_ok e' l'insieme dei nomi che un bone esistente puo' avere per essere
    riutilizzato (registry dei controller + bone creati negli step precedenti
    dello stesso run): un bone esterno con lo stesso nome NON viene dirottato,
    si crea un nome unico e Blender disambigua con il suffisso .001.
    Restituisce (created, def_to_ctrl_name): la lista delle coppie
    (nome controller, nome sorgente) e la mappa sorgente -> controller.
    """
    created = []
    # Mappa DEF -> nome controller, serve per ricostruire la catena FK
    def_to_ctrl_name = {}
    src_p = stg.prefix_def if src_prefix is None else src_prefix
    dst_p = (stg.prefix_ctrl or "") if dst_prefix is None else dst_prefix
    for b in da_fare:
        base_name = b.name[len(src_p):] if (src_p and b.name.startswith(src_p)) else b.name
        name = dst_p + base_name
        # Caso limite: senza prefisso il nome coinciderebbe con quello sorgente
        if name == b.name:
            if role in ("MCH", "ORG"):
                name = (role + "_") + base_name
            else:
                name = "CTRL_" + base_name
        ebone = ebones.get(name)
        if ebone is not None and riusa_ok is not None and name not in riusa_ok:
            # Collisione con un bone esistente non generato da CTRL_DEF:
            # non va spostato ne' registrato, si crea un nome nuovo.
            ebone = None
        if ebone is None:
            ebone = ebones.new(name)
        # ebones.new disambigua le collisioni con il suffisso .001: il nome
        # valido e' quello del bone creato, non quello richiesto.
        name = ebone.name
        ebone.head = b.head.copy()
        if (b.tail - b.head).length > 1e-6:
            ebone.tail = b.tail.copy()
        else:
            # Un bone di lunghezza nulla e' invalido: si allunga di un minimo
            ebone.tail = b.head + Vector((0.0, 0.1, 0.0))
        ebone.roll = b.roll
        # I controller non devono mai deformare la mesh
        ebone.use_deform = False
        def_to_ctrl_name[b.name] = name
        created.append((name, b.name))
    return created, def_to_ctrl_name


def _assign_ctrl_parents(ebones, da_fare, def_to_ctrl_name, stg):
    """Imposta il genitore di ciascun controller secondo stg.parent.

    Va chiamata dopo _create_ctrl_edit_bones: "CHAIN" richiede che tutti i
    controller esistano gia', altrimenti la catena non si chiude.
    Al termine ripristina select / select_head / select_tail sui bone DEF
    elaborati, perche' ebones.new() puo' azzerarli e una generate successiva
    deve ritrovarli senza rientrare a mano in Edit Mode.
    """
    # Radice per l'opzione parent="ROOT": primo bone senza genitore che non
    # sia un controller appena creato
    ctrl_names = set(def_to_ctrl_name.values())
    root_ebone = next((eb for eb in ebones if eb.parent is None and eb.name not in ctrl_names), None)
    # Radice dello step corrente: sulle pipeline a piu' passaggi (DEF_MCH_CTRL,
    # DEF_ORG_MCH_CTRL) il genitore "ROOT" deve essere il controller radice
    # creato in questo step, non il DEF_root. Altrimenti il passo successivo
    # aggancia CTRL_root a DEF_root e bind_actd chiude un Dependency Cycle
    # (CTRL_root -> DEF_root -> MCH_root -> CTRL_root).
    root_src = next((x for x in da_fare if x.parent is None), None)
    step_root_ebone = (ebones.get(def_to_ctrl_name[root_src.name])
                       if root_src is not None else root_ebone)
    # Secondo passaggio per il parent
    for b in da_fare:
        ebone = ebones.get(def_to_ctrl_name[b.name])
        if ebone is None:
            continue
        if stg.parent == "DEF":
            ebone.parent = b
        elif stg.parent == "BONE":
            ebone.parent = b.parent
        elif stg.parent == "ROOT":
            # I wrapper EditBone cambiano istanza: il confronto e' per nome.
            # Ogni layer resta sulla propria radice: nessun aggancio a DEF_root.
            if (b.parent is None
                    or (step_root_ebone is not None and step_root_ebone.name == ebone.name)
                    or (root_ebone is not None and root_ebone.name == b.name)):
                ebone.parent = None
            else:
                ebone.parent = step_root_ebone if step_root_ebone is not None else root_ebone
        elif stg.parent == "CHAIN":
            # FK tra controller: il CTRL del figlio segue il CTRL del genitore
            if b.parent is not None and b.parent.name in def_to_ctrl_name:
                ebone.parent = ebones.get(def_to_ctrl_name[b.parent.name])
            else:
                ebone.parent = b.parent
        elif stg.parent == "NONE":
            ebone.parent = None
    for b in da_fare:
        eb = ebones.get(b.name)
        if eb is None:
            continue
        eb.select = True
        eb.select_head = True
        eb.select_tail = True


def _configure_ctrl_pose_bones(arm, created, stg, role="CTRL", bcoll_name="CTRLS"):
    """In Object Mode assegna la bone collection e iscrive i pose bone.

    Assicura la Bone Collection richiesta ("CTRLS", "MCH", "ORG") e iscrive
    ogni coppia nel registro JSON in un colpo solo con _mark_generated_batch,
    indicando il ruolo per i bone meccanici/originali. Con lock_mch_org attivo
    i bone MCH/ORG non vengono ne' mostrati ne' mossi, cosi' non sporcano i
    keyframe. Per i soli controller (ruolo CTRL) con le opzioni automatiche
    attive vengono applicati il colore nativo BoneColor e il widget integrato;
    con widget_provider=BONEWIDGET i widget restano all'estensione.
    Restituisce il numero di controller configurati.
    """
    # Nessun bone da configurare: la collection non va nemmeno creata, cosi'
    # non restano Bone Collection vuote dopo uno step senza risultati.
    if not created:
        return 0
    bcoll = arm.data.collections.get(bcoll_name)
    if bcoll is None:
        bcoll = arm.data.collections.new(bcoll_name)
    meccanico = role in ("MCH", "ORG")
    bloccato = meccanico and getattr(stg, "lock_mch_org", True)
    nuove_voci = {}
    for name, def_name in created:
        bone = arm.data.bones.get(name)
        pbone = arm.pose.bones.get(name)
        if pbone is None:
            continue
        # Iscrizione alla bone collection dello step corrente
        if bone is not None and bcoll.name not in (c.name for c in bone.collections):
            bcoll.assign(bone)
        if bloccato:
            pbone.lock_location = (True, True, True)
            pbone.lock_rotation = (True, True, True)
            pbone.lock_rotation_w = True
            pbone.lock_scale = (True, True, True)
        voce = {"def": def_name}
        if meccanico:
            voce["role"] = role
        nuove_voci[name] = voce
    if nuove_voci:
        _mark_generated_batch(arm, nuove_voci)
    # La collection meccanica resta nascosta: si animano solo i CTRL
    if bloccato and hasattr(bcoll, "is_visible"):
        bcoll.is_visible = False
    # v1.2.0: colore e widget integrati solo sui controller (ruolo CTRL); i
    # bone MCH/ORG restano nudi e senza colore, non si animano mai. Le due
    # applicazioni sono best-effort: un fallimento non blocca la generazione.
    if role == "CTRL":
        nomi = [nome for nome, _ in created]
        if getattr(stg, "auto_color_sides", True):
            try:
                _apply_bone_color(arm, nomi)
            except Exception:
                pass
        if (getattr(stg, "auto_widgets_on_generate", True)
                and getattr(stg, "widget_provider", "AUTO") != "BONEWIDGET"):
            try:
                _builtin_create_widgets(
                    arm, nomi, getattr(stg, "builtin_shape", "CIRCLE"),
                    stg.scale)
            except Exception:
                pass
    return len(created)


# ===========================================================================
# Operatori
# ===========================================================================
class CTRLDEF_OT_generate(Operator):
    bl_idname = "ctrl_def.generate"
    bl_label = tr("op.generate")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def description(cls, context, properties):
        # Tooltip dinamico: segue la lingua attiva a ogni passaggio del mouse.
        return tr("tip.op.generate")

    def execute(self, context):
        stg = context.scene.ctrl_def_settings
        arm = context.active_object
        if arm is None or arm.type != "ARMATURE":
            self.report({'ERROR'}, tr("msg.no_armature"))
            return {'CANCELLED'}
        if arm.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        bpy.ops.object.mode_set(mode='EDIT')
        # Il ritorno a OBJECT e' garantito dal finally: un'eccezione nella
        # pipeline non deve lasciare l'armatura bloccata in Edit Mode.
        try:
            ebones = arm.data.edit_bones
            da_fare = _collect_def_bones(ebones, stg)
            if not da_fare:
                self.report({'ERROR'}, tr("msg.no_def_bones"))
                return {'CANCELLED'}
            def_names = [b.name for b in da_fare]
            # Pipeline a uno o piu' step: ogni step consuma i bone dello step precedente
            steps = _pipeline_steps(stg)
            correnti = da_fare
            configurati = []
            # Nomi che un bone esistente puo' avere per essere riutilizzato:
            # i controller gia' registrati e quelli creati negli step precedenti
            # dello stesso run. Un bone esterno omonimo non va dirottato.
            riusa_ok = set(_read_registry(arm))
            for src_p, dst_p, role, bcoll_name in steps:
                created_step, mappa_step = _create_ctrl_edit_bones(
                    ebones, correnti, stg,
                    src_prefix=src_p, dst_prefix=dst_p, role=role,
                    riusa_ok=riusa_ok)
                riusa_ok.update(nm for nm, _ in created_step)
                _assign_ctrl_parents(ebones, correnti, mappa_step, stg)
                configurati.append((created_step, role, bcoll_name))
                correnti = [ebones[nm] for nm, _ in created_step if nm in ebones]
            # La selezione torna sui bone DEF di partenza, non sugli ultimi creati
            for b in da_fare:
                eb = ebones.get(b.name)
                if eb is None:
                    continue
                eb.select = True
                eb.select_head = True
                eb.select_tail = True
        finally:
            if arm.mode != 'OBJECT':
                bpy.ops.object.mode_set(mode='OBJECT')
        # La collection dei bone sorgente che portano davvero il prefisso
        # segue il prefisso stesso (MCH, ORG o DEF): senza candidati non nasce,
        # cosi' le pipeline MCH_ORG, ORG_CTRL e la modalita' SELECTED non
        # lasciano mai una collection "DEF" vuota o indesiderata.
        source_mode = getattr(stg, "source_mode", "PREFIX") or "PREFIX"
        prefix_def = getattr(stg, "prefix_def", "DEF_") or "DEF_"
        bone_da_def = []
        if source_mode == "PREFIX":
            for nome_def in def_names:
                bone_def = arm.data.bones.get(nome_def)
                if bone_def is None or not bone_def.name.startswith(prefix_def):
                    continue
                if not _is_def_bone(bone_def, prefix_def):
                    continue
                bone_da_def.append(bone_def)
        if bone_da_def:
            # I bone nativi MCH_/ORG_ non vanno etichettati come DEF.
            if prefix_def.startswith("MCH"):
                coll_nome = "MCH"
            elif prefix_def.startswith("ORG"):
                coll_nome = "ORG"
            else:
                coll_nome = "DEF"
            coll_def = arm.data.collections.get(coll_nome)
            if coll_def is None:
                coll_def = arm.data.collections.new(coll_nome)
            for bone_def in bone_da_def:
                if coll_def.name not in (c.name for c in bone_def.collections):
                    coll_def.assign(bone_def)
        # n_ctrl resta il conteggio dell'ultimo step, cioe' i veri controller
        n_ctrl = 0
        for created_step, role, bcoll_name in configurati:
            n_ctrl = _configure_ctrl_pose_bones(
                arm, created_step, stg, role=role, bcoll_name=bcoll_name)
        # La collection custom usata dalla generazione viene tracciata
        # sull'armatura: ctrl_def.remove la potra' potare quando resta vuota.
        custom_bcoll = (getattr(stg, "custom_collection_name", "") or "").strip()
        if custom_bcoll and arm.data.collections.get(custom_bcoll) is not None:
            try:
                tracciate = json.loads(arm.data.get("_ctrl_def_bcolls_custom") or "[]")
            except Exception:
                tracciate = []
            if not isinstance(tracciate, list):
                tracciate = []
            if custom_bcoll not in tracciate:
                tracciate.append(custom_bcoll)
                arm.data["_ctrl_def_bcolls_custom"] = json.dumps(tracciate)
        # Vincolo automatico opzionale subito dopo la generazione della catena.
        if getattr(stg, "auto_bind_on_generate", False):
            from .ctrl_def_operators import _apply_native_bindings
            _apply_native_bindings(arm, _read_registry(arm), stg)
        # I widget non nascono con i controller: li crea l'utente a parte con
        # ctrl_def.create_widget, quando Bone Widget e' disponibile.
        # Il widget si assegna in Pose Mode: si torna in Object Mode
        if arm.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        self.report({'INFO'}, tr("msg.created") + ": " + str(n_ctrl))
        return {'FINISHED'}

