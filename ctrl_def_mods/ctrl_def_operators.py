# Modulo operatori: preset, rimozione, binding ACTD, diagnostica pre-flight,
# export della mappa CTRL->DEF e preset utente JSON.
import csv
import json
import re
import sys

import bpy
from bpy.props import EnumProperty, FloatProperty, StringProperty
from bpy.types import Operator
from bpy_extras.io_utils import ExportHelper, ImportHelper
from mathutils import Matrix, Vector

from .ctrl_def_i18n import tr
from .ctrl_def_registry import (_forget_generated_batch, _prune_registry,
                                _read_registry, _write_registry)
from .ctrl_def_shapes import (_apply_bone_color, _bonewidget_available,
                              _bonewidget_create, _builtin_create_widgets,
                              _is_def_bone, _mirror_name, _side_of)

# Preset rapidi dei controller: solo valori ancora posseduti dalle impostazioni
# (il colore lo gestisce Bone Widget, la rotazione pure).
# Collection gestite dall'auto-organizzazione: sono le uniche su cui
# l'operatore puo' spostare un bone. Le collection dell'utente restano intatte.
_MANAGED_COLLECTIONS = ("CTRLS", "IK", "DEF", "MCH", "ORG")

# Famiglia dei constraint applicati dal binder nativo: il bind possiede
# l'intera famiglia CTRL_DEF_<tipo>, quindi un cambio di tipo deve
# sostituire il constraint vecchio e la pulizia di remove li riconosce tutti.
_TIPI_BIND = ("COPY_TRANSFORMS", "COPY_ROTATION", "COPY_LOCATION", "COPY_SCALE",
              "DAMPED_TRACK", "TRACK_TO", "CHILD_OF")
_NOMI_BIND = tuple("CTRL_DEF_" + t for t in _TIPI_BIND)


def _coll_ensure(arm_data, name):
    coll = arm_data.collections.get(name)
    if coll is None:
        coll = arm_data.collections.new(name)
    return coll


def _coll_target(name, prefix_def, registrati, registry_data=None):
    """Collection gestita di destinazione per un bone, None se non pertinente.

    L'ordine di precedenza e' MCH_ , ORG_ , ruolo registrato, prefisso DEF,
    IK_ , registry: i prefissi strutturali e il ruolo dei bone meccanici
    vincono sul registro dei controller anche con prefissi personalizzati.
    """
    if name.startswith("MCH_"):
        return "MCH"
    if name.startswith("ORG_"):
        return "ORG"
    role = (registry_data or {}).get(name, {}).get("role")
    if role in ("MCH", "ORG"):
        return role
    if prefix_def and name.startswith(prefix_def):
        return "DEF"
    if name.startswith("IK_"):
        return "IK"
    if name in registrati:
        return "CTRLS"
    return None


def _coll_unassign_managed(bone, keep_name):
    """Rimuove il bone da ogni collection gestita diversa da keep_name."""
    rimossi = 0
    for coll in list(bone.collections):
        if coll.name == keep_name or coll.name not in _MANAGED_COLLECTIONS:
            continue
        coll.unassign(bone)
        rimossi += 1
    return rimossi


def _coll_assign_target(collection, bone):
    """Assegna il bone a collection e lo toglie dalle altre collection gestite."""
    if collection.name not in (c.name for c in bone.collections):
        collection.assign(bone)
    return _coll_unassign_managed(bone, collection.name)


_PRESETS = {
    "DEFAULT": {"widget_name": "Circle", "scale": 1.0,
                "parent": "CHAIN", "mirror": False},
    "BIPED_LIMB": {"widget_name": "Cube", "scale": 0.8,
                   "parent": "CHAIN", "mirror": True},
    "ROOT_CTRL": {"widget_name": "Arrow", "scale": 2.0,
                  "parent": "ROOT", "mirror": False},
    "FACE": {"widget_name": "Sphere", "scale": 0.3,
             "parent": "BONE", "mirror": True},
}


def _apply_preset_values(stg, preset_id):
    """Applica i valori del preset a stg; preset sconosciuto non tocca nulla."""
    valori = _PRESETS.get(preset_id)
    if valori is None:
        return stg
    for nome, valore in valori.items():
        setattr(stg, nome, valore)
    return stg


class CTRLDEF_OT_apply_preset(Operator):
    bl_idname = "ctrl_def.apply_preset"
    bl_label = tr("op.apply_preset")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def description(cls, context, properties):
        # Tooltip dinamico: segue la lingua attiva a ogni passaggio del mouse.
        return tr("tip.op.apply_preset")

    def execute(self, context):
        stg = context.scene.ctrl_def_settings
        _apply_preset_values(stg, stg.preset)
        return {'FINISHED'}


def _remove_ctrl_constraints(arm, nomi_rimossi):
    """Toglie dai pose bone superstiti i constraint che puntano ai controller
    rimossi, compresi i target IK e i COPY_TRANSFORMS nativi di ACTD.

    Senza questa pulizia il depsgraph resta con constraint rotti verso bone
    inesistenti dopo ctrl_def.remove.
    """
    for pbone in arm.pose.bones:
        for con in list(pbone.constraints):
            nome = getattr(con, "name", "")
            bersaglio = getattr(con, "subtarget", "")
            if nome in _NOMI_BIND + ("CTRL_DEF_IK",):
                pbone.constraints.remove(con)
            elif bersaglio and bersaglio in nomi_rimossi:
                pbone.constraints.remove(con)


def _remove_registered_bones(arm, data):
    """Rimuove in Edit Mode i bone registrati, i target IK e i constraint orfani.

    I target IK_<ctrl> non stanno nel registry (sono derivati, non controller):
    si eliminano insieme al controller a cui appartengono, prima di ripulire
    i constraint dei pose bone sopravvissuti. Restituisce quanti edit_bones
    registrati sono stati effettivamente rimossi.
    """
    removed = 0
    if arm.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    nomi_ik = []
    for name in list(data.keys()):
        nomi_ik.append("IK_" + name)
        nomi_ik.append("IK_" + name + "_pole")
    try:
        bpy.ops.object.mode_set(mode='EDIT')
        ebones = arm.data.edit_bones
        for name in list(data.keys()):
            ebone = ebones.get(name)
            if ebone is not None:
                ebones.remove(ebone)
                removed += 1
        for name in nomi_ik:
            ebone = ebones.get(name)
            if ebone is not None:
                ebones.remove(ebone)
    finally:
        # Il ritorno in OBJECT e' garantito anche se un remove solleva:
        # senza di esso il depsgraph e i constraint restano incoerenti.
        if arm.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
    # Una sola lettura/scrittura del registro invece di una per bone.
    _forget_generated_batch(arm, list(data.keys()))
    # I nomi restano validi anche se il bone era gia' sparito (cancellazione
    # manuale in Edit Mode): i constraint che li puntano vanno tolti lo stesso.
    nomi_rimossi = set(data.keys()) | set(nomi_ik)
    _remove_ctrl_constraints(arm, nomi_rimossi)
    return removed


def _sanitize_registry_property(arm):
    """Riporta a "{}" una proprieta' registro corrotta (JSON non valido).

    _read_registry degrada a {} senza eccezioni, ma la proprieta' resta con il
    testo rotto: il .blend salva spazzatura e un lettore esterno la rilegge
    identica. Si riscrive solo quando il contenuto non e' un dict JSON valido.
    """
    grezzo = arm.get("_ctrl_def_generated", "{}")
    try:
        parsed = json.loads(grezzo)
    except Exception:
        parsed = None
    if not isinstance(parsed, dict):
        arm["_ctrl_def_generated"] = "{}"


def _purge_unused_shapes(arm):
    """Elimina le shape della collezione CTRL_Shapes rimaste inutilizzate.

    Vale per le shape per-controller CTRL_DEF_SHAPE_* e per le vecchie shape
    condivise/legacy <nome>_shape: se un pose bone dell'armatura le usa
    ancora (es. controller cancellato a mano in Edit Mode) restano.
    """
    # I pose bone si allineano ai bone solo uscendo da Edit Mode: leggere
    # custom_shape mentre i controller appena rimossi sono ancora in Edit
    # farebbe risultare "usate" le loro shape, quindi si esce prima
    if arm is not None and arm.mode != 'OBJECT' and bpy.context.active_object == arm:
        bpy.ops.object.mode_set(mode='OBJECT')
    # Controlla TUTTE le armature del file: le shape CTRL_DEF_SHAPE_* sono
    # condivise, quindi rimuovere un rig non deve azzerare i widget degli altri.
    in_uso = set()
    for ob in bpy.data.objects:
        if ob.type != 'ARMATURE' or ob.pose is None:
            continue
        for pb in ob.pose.bones:
            if pb.custom_shape is not None:
                in_uso.add(pb.custom_shape.name)
    col = bpy.data.collections.get("CTRL_Shapes")
    nomi_col = {o.name for o in col.objects} if col is not None else set()
    for obj in list(bpy.data.objects):
        if obj.type != 'MESH' or obj.name in in_uso:
            continue
        per_controller = obj.name.startswith("CTRL_DEF_SHAPE_")
        legacy = obj.name.endswith("_shape") and obj.name in nomi_col
        if per_controller or legacy:
            # La Mesh dell'oggetto widget non muore con lui: senza questo
            # remove resta orfana in bpy.data.meshes a ogni rigenerazione.
            mesh = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            if mesh is not None and getattr(mesh, "users", 0) == 0:
                bpy.data.meshes.remove(mesh)


class CTRLDEF_OT_remove(Operator):
    bl_idname = "ctrl_def.remove"
    bl_label = tr("op.remove")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def description(cls, context, properties):
        return tr("tip.op.remove")

    def execute(self, context):
        arm = context.active_object
        if arm is None or arm.type != "ARMATURE":
            self.report({'ERROR'}, tr("msg.no_armature"))
            return {'CANCELLED'}
        data = _read_registry(arm)
        if not data:
            # Nessun controller registrato: si ripuliscono solo le shape orfane
            _sanitize_registry_property(arm)
            self._purge_shapes(arm)
            self.report({'INFO'}, tr("msg.removed") + ": 0")
            return {'FINISHED'}
        # Pulizia dei constraint PRIMA di entrare in Edit Mode: i COPY_TRANSFORMS
        # e gli IK lasciati attivi mentre i controller vengono cancellati
        # generano i warning depsgraph OperationKey(BONE_DONE) a ogni
        # valutazione. I target IK sono derivati e ricostruiti qui dai nomi.
        ctrl_names = set(data.keys())
        ctrl_names |= {"IK_" + nome for nome in data}
        ctrl_names |= {"IK_" + nome + "_pole" for nome in data}
        _remove_ctrl_constraints(arm, ctrl_names)
        removed = _remove_registered_bones(arm, data)
        # Le collection gestite rimaste senza bone sporcherebbero la bacheca
        # dell'animatore: si eliminano solo quelle davvero vuote.
        self._prune_empty_collections(arm)
        # Le shape sono condivise: si eliminano solo se nessun pose bone le usa
        self._purge_shapes(arm)
        self.report({'INFO'}, tr("msg.removed") + ": " + str(removed))
        return {'FINISHED'}

    @staticmethod
    def _purge_shapes(arm):
        """Compatibilita': delega alla funzione di modulo _purge_unused_shapes."""
        return _purge_unused_shapes(arm)

    @staticmethod
    def _prune_empty_collections(arm):
        """Rimuove le collection gestite rimaste con zero bone."""
        nomi = ("CTRLS", "IK", "MCH", "ORG") + tuple(_CP_GRUPPI)
        # Le collection custom tracciate alla generazione sono gestite
        # anch'esse: se restano vuote dopo la rimozione dei controller vanno
        # potate, altrimenti sporcherebbero la bacheca come le standard.
        grezzo = arm.data.get("_ctrl_def_bcolls_custom")
        if grezzo:
            try:
                extra = json.loads(grezzo)
            except Exception:
                extra = None
            if isinstance(extra, list):
                nomi = nomi + tuple(str(n) for n in extra if n)
        for nome in nomi:
            coll = arm.data.collections.get(nome)
            if coll is not None and len(coll.bones) == 0:
                arm.data.collections.remove(coll)


def _ensure_armature_mode(context, arm, mode):
    """Rende attiva l'armatura e la porta nella modalita' richiesta."""
    if arm is None or arm.type != 'ARMATURE':
        return
    # Un altro oggetto attivo in una modalita' non-OBJECT (Mesh in EDIT,
    # WEIGHT_PAINT, SCULPT) tiene Blender fuori dalla modalita' oggetto:
    # mode_set sull'armatura fallirebbe con RuntimeError. Si riporta prima
    # quell'oggetto a OBJECT, poi si attiva l'armatura.
    prev = getattr(context, "active_object", None) or context.view_layer.objects.active
    if prev is not None and prev is not arm \
            and getattr(prev, "mode", "OBJECT") != "OBJECT":
        try:
            context.view_layer.objects.active = prev
            bpy.ops.object.mode_set(mode='OBJECT')
        except RuntimeError:
            pass
    context.view_layer.objects.active = arm
    if arm.mode != mode:
        bpy.ops.object.mode_set(mode=mode)


def _configure_actd_settings(actd, stg):
    """Imposta i token e il filtro collezione delle settings di ACTD."""
    if hasattr(actd, "source_token"):
        actd.source_token = stg.prefix_ctrl or ""
    if hasattr(actd, "source_token_type"):
        actd.source_token_type = 'PREFIX'
    if hasattr(actd, "dest_token"):
        actd.dest_token = stg.prefix_def
    if hasattr(actd, "dest_token_type"):
        actd.dest_token_type = 'PREFIX'
    # Con token sorgente vuoto il ramo nativo di ACTD usa la collezione
    if not stg.prefix_ctrl and hasattr(actd, "use_collection_filter"):
        actd.use_collection_filter = True
        if hasattr(actd, "collection_source"):
            actd.collection_source = "CTRLS"
        if hasattr(actd, "collection_dest"):
            actd.collection_dest = ""


def _count_actd_bindings_for_arm(arm, data):
    """Conta i DEF già vincolati da ACTD verso il loro controller."""
    bound = 0
    for ctrl_name, info in data.items():
        pb = arm.pose.bones.get(info.get("def", ""))
        if pb is None:
            continue
        if any(c.type == 'COPY_TRANSFORMS' and c.subtarget == ctrl_name
               for c in pb.constraints):
            bound += 1
    return bound


def _apply_native_bindings(arm, data, stg=None):
    """Constraint nativi flessibili dal registro proprietario (integrazione ACTD)."""
    ctype = (getattr(stg, "bind_constraint_type", "COPY_TRANSFORMS") if stg else "COPY_TRANSFORMS") or "COPY_TRANSFORMS"
    space = (getattr(stg, "bind_space", "WORLD") if stg else "WORLD") or "WORLD"
    influence = float(getattr(stg, "bind_influence", 1.0)) if stg else 1.0
    stack = bool(getattr(stg, "bind_stack_mode", False)) if stg else False
    use_x = bool(getattr(stg, "bind_use_x", True)) if stg else True
    use_y = bool(getattr(stg, "bind_use_y", True)) if stg else True
    use_z = bool(getattr(stg, "bind_use_z", True)) if stg else True
    track_axis = (getattr(stg, "bind_track_axis", "TRACK_Y") if stg else "TRACK_Y") or "TRACK_Y"
    con_name = "CTRL_DEF_" + ctype
    done = 0
    for ctrl_name, info in data.items():
        def_name = info.get("def")
        pb = arm.pose.bones.get(def_name) if def_name else None
        ctrl_pb = arm.pose.bones.get(ctrl_name)
        if pb is None or ctrl_pb is None:
            continue
        # Senza stack: sostituisce il vecchio constraint CTRL_DEF_* per evitare
        # doppio driving. Con bind_stack_mode=True: impila constraint diversi
        # (es. COPY_ROTATION + COPY_LOCATION) sullo stesso bone.
        if not stack:
            for vecchio in list(pb.constraints):
                if vecchio.name in _NOMI_BIND and vecchio.name != con_name:
                    pb.constraints.remove(vecchio)
        con = pb.constraints.get(con_name)
        if con is not None and con.type != ctype:
            pb.constraints.remove(con)
            con = None
        if con is None:
            con = pb.constraints.new(ctype)
            con.name = con_name
        con.target = arm
        con.subtarget = ctrl_name
        con.influence = influence
        if ctype in ("COPY_LOCATION", "COPY_ROTATION", "COPY_SCALE"):
            if hasattr(con, "use_x"):
                con.use_x = use_x
            if hasattr(con, "use_y"):
                con.use_y = use_y
            if hasattr(con, "use_z"):
                con.use_z = use_z
        if ctype in ("DAMPED_TRACK", "TRACK_TO") and hasattr(con, "track_axis"):
            con.track_axis = track_axis
        if ctype not in ("DAMPED_TRACK", "CHILD_OF"):
            if hasattr(con, "owner_space"):
                con.owner_space = space
            if hasattr(con, "target_space"):
                con.target_space = space
        elif ctype == "CHILD_OF" and hasattr(con, "inverse_matrix"):
            from mathutils import Matrix
            try:
                con.inverse_matrix = ctrl_pb.matrix.inverted()
            except ValueError:
                con.inverse_matrix = Matrix.Identity(4)
        done += 1
    return done


class CTRLDEF_OT_bind_actd(Operator):
    bl_idname = "ctrl_def.bind_actd"
    bl_label = tr("op.bind_actd")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def description(cls, context, properties):
        return tr("tip.op.bind_actd")

    def _apply_actd(self, context, stg):
        """Integrazione diretta con ACTD: token sorgente CTRL, destinazione DEF."""
        # Le pipeline multi-hop, i constraint personalizzati, la modalita'
        # SELECTED o le collection custom usano il binder nativo flessibile.
        if getattr(stg, "pipeline_mode", "DEF_CTRL") not in ("DEF_CTRL", "CUSTOM"):
            return None
        if getattr(stg, "source_mode", "PREFIX") != "PREFIX":
            return None
        if getattr(stg, "bind_constraint_type", "COPY_TRANSFORMS") != "COPY_TRANSFORMS":
            return None
        if getattr(stg, "bind_space", "WORLD") != "WORLD":
            return None
        if abs(float(getattr(stg, "bind_influence", 1.0)) - 1.0) > 1e-6:
            return None
        if (getattr(stg, "custom_collection_name", "") or "").strip():
            return None
        if not (hasattr(bpy.ops, "actd") and hasattr(bpy.ops.actd, "apply_transforms")):
            return None
        actd = getattr(context.scene, "actd_settings", None)
        if actd is None:
            return None
        arm = context.active_object
        try:
            # L'operatore di ACTD richiede l'armatura attiva e in modalita' POSE,
            # altrimenti il suo poll() fallisce e si ricade sul percorso nativo
            _ensure_armature_mode(context, arm, 'POSE')
            _configure_actd_settings(actd, stg)
            return bpy.ops.actd.apply_transforms()
        except Exception:
            # Qualsiasi incompatibilità ricade sul percorso nativo
            return None
        finally:
            # Si torna in OBJECT per lasciare l'armatura nello stato di partenza
            if arm is not None and arm.type == 'ARMATURE' and arm.mode != 'OBJECT':
                try:
                    context.view_layer.objects.active = arm
                    bpy.ops.object.mode_set(mode='OBJECT')
                except RuntimeError:
                    pass

    def _count_actd_bindings(self, arm, data):
        """Conta i DEF già vincolati da ACTD verso il loro controller."""
        return _count_actd_bindings_for_arm(arm, data)

    def _apply_native(self, arm, data, stg=None):
        """Constraint nativi flessibili dal registro proprietario."""
        return _apply_native_bindings(arm, data, stg)

    def execute(self, context):
        arm = context.active_object
        if arm is None or arm.type != "ARMATURE":
            self.report({'ERROR'}, tr("msg.no_armature"))
            return {'CANCELLED'}
        stg = context.scene.ctrl_def_settings
        _ensure_armature_mode(context, arm, 'OBJECT')
        data = _read_registry(arm)
        if not data:
            self.report({'ERROR'}, tr("msg.no_registered"))
            return {'CANCELLED'}
        res = self._apply_actd(context, stg)
        bound = 0
        if res is not None and 'FINISHED' in res:
            bound = self._count_actd_bindings(arm, data)
        # Percorso nativo: il pulsante funziona anche senza ACTD
        if bound == 0:
            bound = self._apply_native(arm, data, stg)
        if arm.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        self.report({'INFO'}, tr("msg.bound") + ": " + str(bound))
        return {'FINISHED'}


# ===========================================================================
# Diagnostica Pre-Flight (Fase B)
# ===========================================================================
def _diagnose_def_selection(arm, stg):
    """Ispeziona i bone DEF prima della generazione.

    Funziona in Edit Mode (edit_bones) e in Object/Pose Mode (bones).
    Restituisce un dizionario con:
    - zero_length: bone DEF con lunghezza <= 1e-6;
    - missing_mirror: controparti specchiate mancanti con stg.mirror attivo;
    - name_collisions: controller che collidono con bone non-DEF non registrati;
    - parent_def_cycle: True se stg.parent == "DEF" (rischio Dependency Cycle).
    """
    bones = arm.data.edit_bones if arm.mode == 'EDIT' else arm.data.bones
    nomi = {b.name for b in bones}
    registro = _read_registry(arm)
    zero_length = []
    missing_mirror = []
    name_collisions = []
    prefix_def = getattr(stg, "prefix_def", "DEF_") or ""
    prefix_ctrl = getattr(stg, "prefix_ctrl", "") or ""
    for b in bones:
        if prefix_def:
            if not _is_def_bone(b, prefix_def):
                continue
        else:
            if b.name in registro or b.name.startswith(("MCH_", "ORG_", "IK_")):
                continue
            if prefix_ctrl and b.name.startswith(prefix_ctrl):
                continue
        if b.length <= 1e-6:
            zero_length.append(b.name)
        if stg.mirror:
            mname = _mirror_name(b.name)
            if mname != b.name and mname not in nomi and mname not in missing_mirror:
                missing_mirror.append(mname)
        # Stesso calcolo del nome controller usato dalla generazione
        base_name = b.name[len(prefix_def):] if (prefix_def and b.name.startswith(prefix_def)) else b.name
        ctrl_name = prefix_ctrl + base_name
        if ctrl_name == b.name:
            ctrl_name = "CTRL_" + base_name
        if (ctrl_name in nomi and not _is_def_bone(bones[ctrl_name], prefix_def)
                and ctrl_name not in registro and ctrl_name not in name_collisions):
            name_collisions.append(ctrl_name)
    return {
        "zero_length": zero_length,
        "missing_mirror": missing_mirror,
        "name_collisions": name_collisions,
        "parent_def_cycle": stg.parent == "DEF",
    }


class CTRLDEF_OT_diagnose(Operator):
    bl_idname = "ctrl_def.diagnose"
    bl_label = tr("op.diagnose")
    bl_options = {'REGISTER'}

    @classmethod
    def description(cls, context, properties):
        return tr("tip.op.diagnose")

    def execute(self, context):
        arm = context.active_object
        if arm is None or arm.type != "ARMATURE":
            self.report({'ERROR'}, tr("msg.no_armature"))
            return {'CANCELLED'}
        stg = context.scene.ctrl_def_settings
        diagnosi = _diagnose_def_selection(arm, stg)
        # Sezione dedicata V1: lo stato delle catene IK generate entra nel
        # report della diagnostica (constraint sul root, driver/switch
        # mancanti, pole orfani), con le stesse chiavi di ctrl_def.rig_check.
        diagnosi["rig_check"] = _rig_check_findings(arm)
        arm["_ctrl_def_last_diagnosis"] = json.dumps(diagnosi)
        totale = (len(diagnosi["zero_length"]) + len(diagnosi["missing_mirror"])
                  + len(diagnosi["name_collisions"])
                  + (1 if diagnosi["parent_def_cycle"] else 0)
                  + sum(len(voci) for voci in diagnosi["rig_check"].values()))
        if totale == 0:
            self.report({'INFO'}, tr("msg.diag_ok"))
        else:
            self.report({'WARNING'}, tr("msg.diag_issues") + ": " + str(totale))
        return {'FINISHED'}


# ===========================================================================
# Rig Check: ispezione catene IK generate + migrazione one-click (V1, v1.0.0)
# ===========================================================================
def _rig_check_pole_names(arm):
    """Nomi dei bone candidati pole target generati dall'addon (suffix _pole)
    o con prefisso POLE_: sono i soli che il check considera orfani."""
    nomi = []
    for b in arm.data.bones:
        if b.name.startswith("POLE_") or b.name.endswith("_pole"):
            nomi.append(b.name)
    return nomi


def _rig_check_findings(arm, registro=None):
    """Ispezione di sola lettura delle catene IK generate da CTRL_DEF.

    Restituisce un dizionario JSON-serializzabile con quattro liste di nomi:
    - constraint_on_root: vincoli CTRL_DEF_IK sulla radice della catena
      invece che sulla punta (eredita <= 0.5.2: Blender vede una catena di
      un solo bone e l'IK non piega mai);
    - missing_driver: catene senza driver sull'influence del vincolo;
    - missing_switch: catene senza la custom property "ik_fk" sul target IK;
    - orphan_poles: pole target mai referenziati da un vincolo CTRL_DEF_IK
      oppure pole_subtarget che punta a un bone inesistente.
    """
    vuoto = {"constraint_on_root": [], "missing_driver": [],
             "missing_switch": [], "orphan_poles": []}
    if arm is None or getattr(arm, "type", None) != "ARMATURE":
        return vuoto
    if registro is None:
        registro = _read_registry(arm)
    if not isinstance(registro, dict):
        registro = {}
    findings = {chiave: [] for chiave in vuoto}
    referenziati = set()
    for pb in arm.pose.bones:
        con = pb.constraints.get("CTRL_DEF_IK")
        if con is None or getattr(con, "type", "") != 'IK':
            continue
        # 1) Constraint sulla radice invece che sulla punta. Segnale primario:
        # la convenzione dei nomi (subtarget "IK_<punta>"): i rig legacy
        # <= 0.5.2 usano lo stesso nome di target, quindi se il subtarget non
        # corrisponde al pose bone vincolato il constraint non sta sulla punta.
        # Fallback (subtarget senza convenzione): un pose bone registrato con
        # figli registrati non e' mai la punta della catena.
        figli_registrati = any(c.name in registro
                               for c in getattr(pb.bone, "children", []))
        sub = getattr(con, "subtarget", "") or ""
        tip_atteso = sub[len("IK_"):] if sub.startswith("IK_") else None
        if tip_atteso is not None:
            su_root = tip_atteso != pb.name
        else:
            su_root = figli_registrati
        if su_root:
            findings["constraint_on_root"].append(pb.name)
        # 2) Driver sull'influence del vincolo (per pose bone: due catene
        # hanno lo stesso nome di constraint, il solo nome non basta).
        percorso = 'pose.bones["%s"].constraints["%s"].influence' % (pb.name, con.name)
        anim = getattr(arm, "animation_data", None)
        driver_presente = False
        if anim is not None:
            driver_presente = any(fc.data_path == percorso
                                  for fc in anim.drivers)
        if not driver_presente:
            findings["missing_driver"].append(pb.name)
        # 3) Custom property "ik_fk" sul pose bone target IK
        tb = arm.pose.bones.get(sub) if sub else None
        if tb is None or "ik_fk" not in tb:
            findings["missing_switch"].append(pb.name)
        # Pole: referenziati (candidati all'orfinita' piu' avanti) o pendenti
        pole_sub = getattr(con, "pole_subtarget", "") or ""
        if pole_sub:
            if arm.pose.bones.get(pole_sub) is None:
                findings["orphan_poles"].append(pole_sub)
            else:
                referenziati.add(pole_sub)
    for nome in _rig_check_pole_names(arm):
        if nome not in referenziati and nome not in findings["orphan_poles"]:
            findings["orphan_poles"].append(nome)
    return findings


def _rig_check_remove_driver(arm, percorso):
    """Toglie il driver fcurve con quel data_path, se presente (bool).

    Serve alla migrazione: il driver del vincolo spostato punta al pose bone
    di origine e andrebbe lasciato come fcurve orfana sull'armatura.
    """
    anim = getattr(arm, "animation_data", None)
    if anim is None:
        return False
    for fc in list(anim.drivers):
        if fc.data_path == percorso:
            try:
                anim.drivers.remove(fc)
                return True
            except (RuntimeError, ValueError):
                # Fallback esplicito: la fcurve resta, la migrazione prosegue
                return False
    return False


def _rig_check_migrate(arm):
    """Migrazione idempotente dei pattern legacy delle catene IK generate.

    1) Sposta ogni CTRL_DEF_IK dal root alla punta della catena preservando
       target, subtarget, pole_target, pole_subtarget, pole_angle,
       chain_count, influence (il driver della vecchia posizione viene
       rimosso e ricreato dalla logica condivisa di apply_ik_fk);
    2) ricrea custom property "ik_fk" e driver su influence dove mancano.

    Restituisce un report JSON-serializzabile:
    - moved: bone da cui il vincolo e' stato spostato (o duplicato rimosso);
    - drivers_added: punte con driver appena creato;
    - switches_added: target IK con custom property appena creata;
    - constraints: vincoli CTRL_DEF_IK totali dopo la migrazione.
    Rieseguita su un rig gia' migrato non modifica nulla (liste vuote).
    """
    report = {"moved": [], "drivers_added": [], "switches_added": [],
              "constraints": 0}
    if arm is None or getattr(arm, "type", None) != "ARMATURE":
        return report
    registro = _read_registry(arm)
    if not isinstance(registro, dict):
        registro = {}

    # Punte delle catene legacy ricostruite come fa _collect_ik_chains:
    # usata solo quando il subtarget non segue la convenzione "IK_<punta>".
    tip_da_catena = {}
    for catena in _collect_ik_chains(arm, registro):
        if len(catena) >= 2 and catena[0] in registro:
            tip_da_catena.setdefault(catena[0], catena[-1])

    spostamenti = []
    for pb in arm.pose.bones:
        con = pb.constraints.get("CTRL_DEF_IK")
        if con is None or getattr(con, "type", "") != 'IK':
            continue
        figli_registrati = any(c.name in registro
                               for c in getattr(pb.bone, "children", []))
        sub = getattr(con, "subtarget", "") or ""
        tip_atteso = sub[len("IK_"):] if sub.startswith("IK_") else None
        if tip_atteso is not None:
            su_root = tip_atteso != pb.name
        else:
            su_root = figli_registrati
        if not su_root:
            continue
        tip = tip_atteso
        if tip is None or arm.pose.bones.get(tip) is None:
            tip = tip_da_catena.get(pb.name)
        if tip and tip != pb.name and arm.pose.bones.get(tip) is not None:
            spostamenti.append((pb, con, tip))

    for pb_root, con, tip in spostamenti:
        percorso = 'pose.bones["%s"].constraints["%s"].influence' % (
            pb_root.name, con.name)
        pbone = arm.pose.bones.get(tip)
        vecchio = pbone.constraints.get("CTRL_DEF_IK")
        if vecchio is not None or pbone is None:
            # La punta ha gia' il suo vincolo: il duplicato sul root va solo
            # rimosso, senza creare un secondo IK in conflitto.
            if pb_root.constraints.get("CTRL_DEF_IK") is not None:
                pb_root.constraints.remove(con)
                report["moved"].append(pb_root.name)
            continue
        nuovo = pbone.constraints.new('IK')
        nuovo.name = "CTRL_DEF_IK"
        nuovo.target = con.target
        nuovo.subtarget = con.subtarget
        nuovo.pole_target = con.pole_target
        nuovo.pole_subtarget = con.pole_subtarget
        try:
            nuovo.pole_angle = con.pole_angle
        except (AttributeError, RuntimeError):
            # Fallback esplicito: pole_angle al default del nuovo vincolo
            pass
        nuovo.chain_count = con.chain_count
        nuovo.use_tail = getattr(con, "use_tail", True)
        nuovo.influence = getattr(con, "influence", 1.0)
        # Il driver del vincolo spostato punta al pose bone di origine: si
        # toglie prima di rimuovere il constraint, altrimenti resta orfano.
        _rig_check_remove_driver(arm, percorso)
        pb_root.constraints.remove(con)
        report["moved"].append(pb_root.name)

    # 2) Driver e switch mancanti: si riusa la logica di apply_ik_fk
    # (_ensure_ik_fk_driver crea anche la custom property se assente).
    for pb in arm.pose.bones:
        con = pb.constraints.get("CTRL_DEF_IK")
        if con is None or getattr(con, "type", "") != 'IK':
            continue
        sub = getattr(con, "subtarget", "") or ""
        tb = arm.pose.bones.get(sub) if sub else None
        if _ensure_ik_fk_switch_property(tb):
            report["switches_added"].append(sub)
        percorso = 'pose.bones["%s"].constraints["%s"].influence' % (pb.name, con.name)
        anim = getattr(arm, "animation_data", None)
        presente = False
        if anim is not None:
            presente = any(fc.data_path == percorso for fc in anim.drivers)
        if not presente:
            _ensure_ik_fk_driver(arm, pb, con)
            report["drivers_added"].append(pb.name)
    report["constraints"] = sum(1 for pb in arm.pose.bones
                                if pb.constraints.get("CTRL_DEF_IK") is not None)
    return report


class CTRLDEF_OT_rig_check(Operator):
    """Ispezione di sola lettura delle catene IK generate da CTRL_DEF."""
    bl_idname = "ctrl_def.rig_check"
    bl_label = tr("op.rig_check")
    bl_options = {'REGISTER'}

    @classmethod
    def description(cls, context, properties):
        return tr("tip.op.rig_check")

    def execute(self, context):
        arm = context.active_object
        if arm is None or arm.type != "ARMATURE":
            self.report({'ERROR'}, tr("msg.no_armature"))
            return {'CANCELLED'}
        finding = _rig_check_findings(arm)
        arm["_ctrl_def_last_rig_check"] = json.dumps(finding)
        totale = sum(len(voci) for voci in finding.values())
        if totale == 0:
            self.report({'INFO'}, tr("msg.rig_check_ok"))
        else:
            self.report({'WARNING'}, tr("msg.rig_check_issues") + ": " + str(totale))
        return {'FINISHED'}


class CTRLDEF_OT_rig_migrate(Operator):
    """Migrazione one-click dei pattern legacy: vincolo sulla punta, driver
    e switch IK/FK ricreati. Idempotente."""
    bl_idname = "ctrl_def.rig_migrate"
    bl_label = tr("op.rig_migrate")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def description(cls, context, properties):
        return tr("tip.op.rig_migrate")

    def execute(self, context):
        arm = context.active_object
        if arm is None or arm.type != "ARMATURE":
            self.report({'ERROR'}, tr("msg.no_armature"))
            return {'CANCELLED'}
        # I pose bone si modificano in Object/Pose Mode: si esce da Edit Mode
        # dove le modifiche ai constraint non vengono applicate.
        _ensure_armature_mode(context, arm, 'OBJECT')
        report = _rig_check_migrate(arm)
        arm["_ctrl_def_last_rig_migrate"] = json.dumps(report)
        toccati = (len(report["moved"]) + len(report["drivers_added"])
                   + len(report["switches_added"]))
        if toccati == 0:
            self.report({'INFO'}, tr("msg.rig_migrate_nothing"))
        else:
            self.report({'INFO'}, tr("msg.rig_migrate_done")
                        % (len(report["moved"]), len(report["drivers_added"]),
                           len(report["switches_added"])))
        return {'FINISHED'}


# ===========================================================================
# Export mappa CTRL->DEF e preset utente JSON (Fase D)
# ===========================================================================
def _export_rows(arm, data):
    """Righe (ctrl, def, deform, registrato) del registro per export."""
    righe = []
    for ctrl_name, voce in data.items():
        def_name = voce.get("def", "") if isinstance(voce, dict) else ""
        # use_deform si legge dal bone DEF: i controller sono sempre non-deform
        bone = arm.data.bones.get(def_name)
        use_deform = bool(bone.use_deform) if bone is not None else False
        righe.append((ctrl_name, def_name, use_deform, True))
    return righe


def _addon_version():
    """Versione dell'addon come stringa "X.Y.Z" letta da bl_info del package."""
    pacchetto = __package__ or ""
    parti = pacchetto.split(".") if pacchetto else []
    # Dal package piu' profondo alla radice: il primo con bl_info vince
    candidati = [".".join(parti[:i]) for i in range(len(parti), -1, -1)]
    candidati.extend(("ctrl_def_addon", "ctrl_def_src", "ctrl_def"))
    for nome in candidati:
        modulo = sys.modules.get(nome) if nome else None
        info = getattr(modulo, "bl_info", None)
        if isinstance(info, dict) and info.get("version"):
            return ".".join(str(numero) for numero in info["version"])
    return "0.0.0"


# ===========================================================================
# Rig Health Score (voto 30esimi) - Modulo A
# ===========================================================================
def _rig_prefixes(arm, context):
    """Prefissi DEF/CTRL e settings, con fallback esplicito."""
    stg = None
    try:
        if context is not None:
            stg = context.scene.ctrl_def_settings
    except Exception:
        stg = None
    if stg is None:
        try:
            sc = getattr(bpy, "context", None)
            sc = getattr(sc, "scene", None) if sc is not None else None
            stg = getattr(sc, "ctrl_def_settings", None) if sc is not None else None
        except Exception:
            stg = None
    prefix_def = getattr(stg, "prefix_def", "DEF_") if stg is not None else "DEF_"
    prefix_ctrl = getattr(stg, "prefix_ctrl", "") if stg is not None else ""
    return prefix_def, prefix_ctrl, stg


_RIG_MECH_PREFIXES = ("ORG_", "ORG-", "MCH_", "MCH-", "MECH_", "MECH-")


def _rig_bones(arm):
    return list(arm.data.bones)


def _rig_is_mechanical(name):
    """ORG_/MCH_/MECH_ sono bone meccanici: non sono controller utente."""
    return name.startswith(_RIG_MECH_PREFIXES)


def _rig_is_deform_bone(name, prefix_def):
    """Bone deformante secondo il prefisso DEF corrente o i fallback noti."""
    for prefisso in (prefix_def, "DEF_", "DEF-"):
        if prefisso and name.startswith(prefisso):
            return True
    return False


def _rig_meshes(arm):
    try:
        return [o for o in bpy.data.objects
                if o.type == "MESH" and getattr(o, "find_armature", lambda: None)() == arm]
    except Exception:
        return []


def _rig_weighted_groups(arm):
    """Nomi dei vertex group con almeno un peso > 0 sulle mesh dell'armatura.

    Restituisce (nomi, errore). Un gruppo vuoto non conta come "pesato":
    la sola presenza del gruppo non prova che il bone deformi davvero.
    """
    pesati = set()
    try:
        for mesh in _rig_meshes(arm):
            nomi_per_indice = {vg.index: vg.name for vg in mesh.vertex_groups}
            for vertice in mesh.data.vertices:
                for assegnazione in vertice.groups:
                    if assegnazione.weight > 0.0:
                        nome_vg = nomi_per_indice.get(assegnazione.group)
                        if nome_vg:
                            pesati.add(nome_vg)
    except Exception as exc:
        return pesati, str(exc)
    return pesati, None


# Riferimento a un bone dentro un data_path: pose.bones["nome"] o bones["nome"].
_RIG_BONE_REF_RE = re.compile(r'(?:pose\.)?bones\["([^"]+)"\]')


def _rig_bone_names_in_path(percorso):
    """Nomi di bone citati in un data_path RNA (es. pose.bones["X"].location)."""
    if not isinstance(percorso, str) or not percorso:
        return []
    return _RIG_BONE_REF_RE.findall(percorso)


def _rig_score_constraints(arm):
    """Elenco (pose_bone, constraint) di tutti i constraint dell'armatura.

    Restituisce (lista, errore). Nessun except silenzioso.
    """
    risultato = []
    try:
        for pbone in arm.pose.bones:
            for con in pbone.constraints:
                risultato.append((pbone, con))
    except Exception as exc:
        return risultato, str(exc)
    return risultato, None


def _rig_score_ik_constraints(arm):
    all_constraints, err = _rig_score_constraints(arm)
    if err is not None:
        return [], err
    try:
        return [(pb, c) for (pb, c) in all_constraints
                if getattr(c, "type", "") == "IK"], None
    except Exception as exc:
        return [], str(exc)


def _rig_score_drivers(arm):
    """Driver presenti sull'armatura (anim_data.drivers e fcurves).

    Restituisce (lista, errore). Nessun except silenzioso.
    """
    drivers = []
    try:
        ad = getattr(arm, "animation_data", None)
        if ad is not None and getattr(ad, "drivers", None) is not None:
            drivers.extend(list(ad.drivers))
    except Exception as exc:
        return drivers, str(exc)
    try:
        for d in getattr(arm.data, "drivers", []) or []:
            drivers.append(d)
    except Exception as exc:
        return drivers, str(exc)
    return drivers, None


def _rig_check_1_1(arm, context):
    OK, FAIL, NT = "OK", "FAIL", "NON TROVATO"
    try:
        prefix_def, prefix_ctrl, stg = _rig_prefixes(arm, context)
        bones = _rig_bones(arm)
        registry = _read_registry(arm)
        reg_defs = {v.get("def") for v in registry.values()
                    if isinstance(v, dict) and v.get("def")} \
            if isinstance(registry, dict) else set()
        # Sui rig di template (Mixamo, UE, Rigify) il prefisso DEF_ non esiste:
        # i bone deform registrati come sorgente di un controller sono la prova
        # che l'armatura deforma, quindi valgono come bone DEF.
        def_bones = [b for b in bones
                     if _is_def_bone(b, prefix_def)
                     or (not prefix_def and b.use_deform)
                     or (b.use_deform and b.name in reg_defs)]
        has_org = any(b.name.startswith("ORG_") for b in bones)
        has_mch = any(b.name.startswith("MCH_") or b.name.startswith("INT_ORG_")
                      for b in bones)
        ik_constraints, err = _rig_score_ik_constraints(arm)
        if err is not None:
            return (FAIL, "errore lettura IK: %s" % err)
        # La pipeline DEF_CTRL non produce ORG_/MCH_: un controller registrato
        # e' prova sufficiente che l'armatura e' controllabile, altrimenti il
        # check darebbe un falso FAIL sui rig nativi composti da soli DEF.
        if not def_bones or not (has_org or has_mch or registry):
            return (FAIL, "DEF_/ORG_/controller mancanti")
        if ik_constraints and not (has_mch or registry):
            return (FAIL, "MCH_/INT_ORG_ mancanti con IK")
        return (OK, "")
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


def _rig_check_1_2(arm, context):
    OK, FAIL = "OK", "FAIL"
    try:
        prefix_def, prefix_ctrl, stg = _rig_prefixes(arm, context)
        bones = _rig_bones(arm)
        pesati, err = _rig_weighted_groups(arm)
        if err is not None:
            return (FAIL, "errore lettura pesi: %s" % err)
        registry = _read_registry(arm)
        reg_defs = {v.get("def") for v in registry.values()
                    if isinstance(v, dict) and v.get("def")} \
            if isinstance(registry, dict) else set()
        bad_deform = []
        for b in bones:
            ha_pesi = b.name in pesati
            # Pesato ma con deform spento: rompe la deformazione del mesh.
            if ha_pesi and not b.use_deform:
                bad_deform.append(b.name)
                continue
            # Deform acceso senza pesi: e' un difetto solo fuori dai bone
            # previsti per deformare (DEF, meccanici e i DEF registrati dai
            # template arrivano ai pesi dopo).
            if b.use_deform and not ha_pesi:
                if _rig_is_deform_bone(b.name, prefix_def) \
                        or _rig_is_mechanical(b.name) or b.name in reg_defs:
                    continue
                bad_deform.append(b.name)
        return (OK if not bad_deform else FAIL, "; ".join(bad_deform[:5]))
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


def _rig_check_1_3(arm, context):
    OK, FAIL = "OK", "FAIL"
    try:
        bones = _rig_bones(arm)
        bone_names = {b.name for b in bones}
        parent_map = {b.name: (b.parent.name if b.parent is not None else None)
                      for b in bones}
        parent_ok = True
        dettaglio = ""
        for nome, genitore in parent_map.items():
            if genitore is not None and genitore not in bone_names:
                parent_ok = False
                dettaglio = "parent inesistente: %s" % nome
                break
        if parent_ok:
            for nome in parent_map:
                visitati = set()
                corrente = nome
                while corrente is not None:
                    if corrente in visitati:
                        parent_ok = False
                        dettaglio = "ciclo: %s" % nome
                        break
                    visitati.add(corrente)
                    corrente = parent_map.get(corrente)
                if not parent_ok:
                    break
        return (OK if parent_ok else FAIL, dettaglio)
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


def _rig_check_1_4(arm, context):
    OK, FAIL = "OK", "FAIL"
    try:
        prefix_def, prefix_ctrl, stg = _rig_prefixes(arm, context)
        bones = _rig_bones(arm)
        # Igiene del naming: nessuno spazio (nemmeno ai bordi), nessun doppio
        # underscore e nome non vuoto.
        bad_names = []
        for b in bones:
            nome = b.name
            if not nome or " " in nome or "__" in nome or nome != nome.strip():
                bad_names.append(nome)
                continue
            # Il prefisso DEF e' confrontato senza distinzione di maiuscole:
            # DEF_Pelvis con prefisso DEF_ e' un nome sano. Un rig Rigify usa
            # DEF-<nome>: entrambe le forme sono valide a prescindere dal
            # prefisso scelto nelle impostazioni.
            valid_def = tuple(p.upper() for p in (prefix_def, "DEF_", "DEF-") if p)
            if nome.upper().startswith("DEF") and \
                    not nome.upper().startswith(valid_def):
                bad_names.append(nome)
        return (OK if not bad_names else FAIL, "; ".join(bad_names[:5]))
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


def _rig_check_1_5(arm, context):
    OK, FAIL, NT = "OK", "FAIL", "NON TROVATO"
    try:
        prefix_def, prefix_ctrl, stg = _rig_prefixes(arm, context)
        bones = _rig_bones(arm)
        meshes = _rig_meshes(arm)
        if not meshes:
            return (NT, "nessuna mesh collegata")
        all_constraints, err = _rig_score_constraints(arm)
        if err is not None:
            return (FAIL, "errore lettura constraint: %s" % err)
        referenziati = set()
        for (pb, c) in all_constraints:
            # Il pole IK e' referenziato solo da pole_subtarget, non da subtarget.
            for attributo in ("subtarget", "pole_subtarget"):
                tgt = getattr(c, attributo, "")
                if isinstance(tgt, str) and tgt:
                    referenziati.add(tgt)
            tgt = getattr(c, "target", None)
            if isinstance(tgt, str) and tgt:
                referenziati.add(tgt)
        try:
            registry = _read_registry(arm)
            if isinstance(registry, dict):
                referenziati.update(registry.keys())
        except Exception as exc:
            return (FAIL, "errore lettura registry: %s" % exc)
        # Driver: variabili che puntano a un bone (bone_target o data_path) e
        # il data_path del driver stesso. Un osso di switch animato non e' morto.
        drivers, derr = _rig_score_drivers(arm)
        if derr is not None:
            return (FAIL, "errore lettura driver: %s" % derr)
        for canale in drivers:
            # animation_data.drivers elenca FCurve, non Driver: il data_path
            # del canale pilotato sta sulla FCurve, le variabili (bone_target
            # compreso) stanno su fcurve.driver (Driver non espone data_path).
            referenziati.update(
                _rig_bone_names_in_path(getattr(canale, "data_path", "")))
            driver = getattr(canale, "driver", None)
            if driver is None:
                continue
            for variabile in getattr(driver, "variables", ()) or ():
                referenziati.update(_rig_bone_names_in_path(
                    getattr(variabile, "data_path", "")))
                for bersaglio in getattr(variabile, "targets", ()) or ():
                    nome_bone = getattr(bersaglio, "bone_target", "")
                    if isinstance(nome_bone, str) and nome_bone:
                        referenziati.add(nome_bone)
                    referenziati.update(_rig_bone_names_in_path(
                        getattr(bersaglio, "data_path", "")))
        # Custom property delle pose bone: il nome di un bone scritto in una
        # stringa (tipico degli switch) conta come riferimento.
        for pbone in arm.pose.bones:
            for chiave in pbone.keys():
                valore = pbone.get(chiave)
                if isinstance(valore, str) and valore:
                    referenziati.add(valore)
                elif isinstance(valore, (list, tuple)):
                    referenziati.update(
                        voce for voce in valore if isinstance(voce, str) and voce)
        dead = []
        for b in bones:
            # ORG_/MCH_/MECH_ sono meccanici: foglia per definizione, non morti.
            if _rig_is_mechanical(b.name):
                continue
            has_child = any(bb.parent is not None and bb.parent.name == b.name
                            for bb in bones)
            if (not has_child) and (b.name not in referenziati):
                morto = True
                for mesh in meshes:
                    for vg in mesh.vertex_groups:
                        if vg.name == b.name:
                            morto = False
                            break
                    if not morto:
                        break
                if morto:
                    dead.append(b.name)
        return (OK if not dead else FAIL, "; ".join(dead[:5]))
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


def _rig_check_1_6(arm, context):
    OK, FAIL, NT = "OK", "FAIL", "NON TROVATO"
    try:
        prefix_def, prefix_ctrl, stg = _rig_prefixes(arm, context)
        bones = _rig_bones(arm)
        bone_names = {b.name for b in bones}
        try:
            registry = _read_registry(arm)
        except Exception as exc:
            return (FAIL, "errore lettura registry: %s" % exc)
        if not registry:
            return (NT, "registro vuoto")
        mancanti = []
        for ctrl_name, voce in registry.items():
            def_name = voce.get("def", "") if isinstance(voce, dict) else ""
            if ctrl_name not in bone_names:
                mancanti.append(ctrl_name)
            if def_name and def_name not in bone_names:
                mancanti.append(def_name)
        return (OK if not mancanti else FAIL, "; ".join(mancanti[:5]))
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


def _rig_check_2_1(arm, context):
    OK, FAIL, NT = "OK", "FAIL", "NON TROVATO"
    try:
        prefix_def, prefix_ctrl, stg = _rig_prefixes(arm, context)
        bones = _rig_bones(arm)
        ctrl_names = set()
        meccanici = set()
        try:
            registry = _read_registry(arm)
            if isinstance(registry, dict):
                ctrl_names.update(registry.keys())
                # I bone MCH/ORG registrati non sono controller utente: un rig
                # multi-layer (pipeline DEF -> MCH -> CTRL) resta a 30/30.
                for nome_voce, voce in registry.items():
                    if isinstance(voce, dict) and voce.get("role") in ("MCH", "ORG"):
                        meccanici.add(nome_voce)
        except Exception as exc:
            return (FAIL, "errore lettura registry: %s" % exc)
        for b in bones:
            if prefix_ctrl and b.name.startswith(prefix_ctrl):
                ctrl_names.add(b.name)
            if b.name.startswith("CTRL_") or b.name.startswith("CTRL."):
                ctrl_names.add(b.name)
        ctrl_bones = [b for b in bones
                      if b.name in ctrl_names and b.name not in meccanici]
        if not ctrl_bones:
            return (NT, "nessun controller")
        senza_shape = []
        for b in ctrl_bones:
            pb = arm.pose.bones.get(b.name)
            shape = getattr(pb, "custom_shape", None) if pb is not None else None
            if shape is None:
                senza_shape.append(b.name)
        return (OK if not senza_shape else FAIL, "; ".join(senza_shape[:5]))
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


def _rig_check_2_2(arm, context):
    OK, FAIL, NT = "OK", "FAIL", "NON TROVATO"
    try:
        drivers, err = _rig_score_drivers(arm)
        if err is not None:
            return (FAIL, "errore lettura driver: %s" % err)
        if not drivers:
            return (NT, "nessun driver")
        exprs = []
        for d in drivers:
            expr = getattr(d, "driver", None)
            expr_str = getattr(expr, "expression", "") if expr is not None else ""
            if expr_str:
                exprs.append(expr_str)
        if not exprs:
            return (NT, "espressioni driver non leggibili")
        complementari = False
        for e in exprs:
            low = e.replace(" ", "").lower()
            if "1-" in low or "1 -" in e:
                complementari = True
                break
        if complementari:
            return (OK, "")
        return (NT, "complementarieta' non verificabile")
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


def _rig_check_2_3(arm, context):
    OK, FAIL, NT = "OK", "FAIL", "NON TROVATO"
    try:
        ik_constraints, err = _rig_score_ik_constraints(arm)
        if err is not None:
            return (FAIL, "errore lettura IK: %s" % err)
        if not ik_constraints:
            return (NT, "nessuna catena IK")
        senza_pole = []
        for (pb, c) in ik_constraints:
            pole = getattr(c, "pole_target", None)
            if pole is None:
                senza_pole.append(pb.name)
        return (OK if not senza_pole else FAIL, "; ".join(senza_pole[:5]))
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


def _rig_check_2_4(arm, context):
    OK, FAIL, NT = "OK", "FAIL", "NON TROVATO"
    try:
        ik_constraints, err = _rig_score_ik_constraints(arm)
        if err is not None:
            return (FAIL, "errore lettura IK: %s" % err)
        if not ik_constraints:
            return (NT, "nessuna catena IK")
        poles = [(pb.name, getattr(c, "pole_angle", None))
                 for (pb, c) in ik_constraints]
        if any(v is None for (_, v) in poles):
            return (NT, "pole_angle assente")
        speculari = True
        nomi = [p[0] for p in poles]
        for i, (n, a) in enumerate(poles):
            m = _mirror_name(n)
            if m in nomi:
                j = nomi.index(m)
                a2 = poles[j][1]
                s = (a + a2)
                if not (abs(s) < 1e-3 or abs(s - (2 * 3.14159265)) < 1e-3
                        or abs(s - 3.14159265) < 1e-3):
                    speculari = False
        return (OK if speculari else FAIL, "")
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


def _rig_check_2_5(arm, context):
    OK, FAIL, NT = "OK", "FAIL", "NON TROVATO"
    try:
        bones = _rig_bones(arm)
        bone_names = {b.name for b in bones}
        ik_constraints, err = _rig_score_ik_constraints(arm)
        if err is not None:
            return (FAIL, "errore lettura IK: %s" % err)
        if not ik_constraints:
            return (NT, "nessuna catena IK")
        problemi = []
        for (pb, c) in ik_constraints:
            sub = getattr(c, "subtarget", "")
            if not sub or sub not in bone_names:
                problemi.append("subtarget %s" % sub)
            cc = getattr(c, "chain_count", None)
            if cc is not None and not (1 <= cc <= 10):
                problemi.append("chain_count %s" % cc)
        return (OK if not problemi else FAIL, "; ".join(problemi[:5]))
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


def _rig_check_2_6(arm, context):
    OK, FAIL, NT = "OK", "FAIL", "NON TROVATO"
    try:
        ik_constraints, err = _rig_score_ik_constraints(arm)
        if err is not None:
            return (FAIL, "errore lettura IK: %s" % err)
        if not ik_constraints:
            return (NT, "nessuna catena IK")
        drivers, derr = _rig_score_drivers(arm)
        if derr is not None:
            return (FAIL, "errore lettura driver: %s" % derr)
        if not drivers:
            return (NT, "nessun driver")
        pilotato = False
        for d in drivers:
            dp = getattr(d, "data_path", "") or ""
            if "influence" in dp.lower():
                pilotato = True
                break
        if pilotato:
            return (OK, "")
        return (NT, "influence non pilotata da switch")
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


def _rig_check_2_7(arm, context):
    OK, FAIL, NT = "OK", "FAIL", "NON TROVATO"
    try:
        prefix_def, prefix_ctrl, stg = _rig_prefixes(arm, context)
        bones = _rig_bones(arm)
        ctrl_names = set()
        try:
            registry = _read_registry(arm)
            if isinstance(registry, dict):
                ctrl_names.update(registry.keys())
        except Exception as exc:
            return (FAIL, "errore lettura registry: %s" % exc)
        for b in bones:
            if prefix_ctrl and b.name.startswith(prefix_ctrl):
                ctrl_names.add(b.name)
            if b.name.startswith("CTRL_") or b.name.startswith("CTRL."):
                ctrl_names.add(b.name)
        ctrl_bones = [b for b in bones if b.name in ctrl_names]
        if not ctrl_bones:
            return (NT, "nessun controller")
        bad = [b.name for b in ctrl_bones if b.use_deform]
        return (OK if not bad else FAIL, "; ".join(bad[:5]))
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


def _rig_check_3_1(arm, context):
    OK, FAIL, NT = "OK", "FAIL", "NON TROVATO"
    try:
        meshes = _rig_meshes(arm)
        if not meshes:
            return (NT, "nessuna mesh")
        problemi = []
        for mesh in meshes:
            for v in mesh.data.vertices:
                totale = 0.0
                for g in v.groups:
                    try:
                        totale += g.weight
                    except Exception as exc:
                        problemi.append("peso illeggibile v%d: %s" % (v.index, exc))
                        if len(problemi) > 5:
                            break
                if len(problemi) > 5:
                    break
                if len(v.groups) > 0 and abs(totale - 1.0) > 1e-4:
                    problemi.append("v%d=%.4f" % (v.index, totale))
                    if len(problemi) > 5:
                        break
            if len(problemi) > 5:
                break
        return (OK if not problemi else FAIL, "; ".join(problemi[:5]))
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


def _rig_check_3_2(arm, context):
    OK, FAIL, NT = "OK", "FAIL", "NON TROVATO"
    try:
        meshes = _rig_meshes(arm)
        if not meshes:
            return (NT, "nessuna mesh")
        zeri = 0
        for mesh in meshes:
            for v in mesh.data.vertices:
                if len(v.groups) == 0:
                    zeri += 1
        return (OK if zeri == 0 else FAIL, "%d vertici a peso 0" % zeri if zeri else "")
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


def _rig_check_3_3(arm, context):
    OK, FAIL, NT = "OK", "FAIL", "NON TROVATO"
    try:
        bones = _rig_bones(arm)
        bone_names = {b.name for b in bones}
        prefix_def, prefix_ctrl, stg = _rig_prefixes(arm, context)
        registry = _read_registry(arm)
        reg_defs = {v.get("def") for v in registry.values()
                    if isinstance(v, dict) and v.get("def")} \
            if isinstance(registry, dict) else set()
        # I DEF registrati dai template non portano il prefisso DEF_: restano
        # bone deformanti e devono possedere il loro vertex group.
        def_bones = [b for b in bones
                     if _is_def_bone(b, prefix_def)
                     or (not prefix_def and b.use_deform)
                     or b.name in reg_defs]
        meshes = _rig_meshes(arm)
        if not meshes:
            return (NT, "nessuna mesh")
        problemi = []
        for mesh in meshes:
            for vg in mesh.vertex_groups:
                if vg.name not in bone_names:
                    problemi.append("vgroup orfano %s" % vg.name)
        for b in def_bones:
            trovato = False
            for mesh in meshes:
                if b.name in [vg.name for vg in mesh.vertex_groups]:
                    trovato = True
                    break
            if not trovato:
                problemi.append("DEF senza gruppo %s" % b.name)
        return (OK if not problemi else FAIL, "; ".join(problemi[:5]))
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


def _rig_check_3_4(arm, context):
    OK, FAIL, NT = "OK", "FAIL", "NON TROVATO"
    try:
        all_constraints, err = _rig_score_constraints(arm)
        if err is not None:
            return (FAIL, "errore lettura constraint: %s" % err)
        ct = [(pb, c) for (pb, c) in all_constraints
              if getattr(c, "type", "") == "COPY_TRANSFORMS"]
        if not ct:
            return (NT, "nessun Copy Transforms")
        problemi = []
        for (pb, c) in ct:
            from_space = (getattr(c, "from_space", None)
                          or getattr(c, "owner_space", None))
            to_space = (getattr(c, "to_space", None)
                        or getattr(c, "target_space", None))
            if from_space is None and to_space is None:
                problemi.append("spazi non leggibili: %s" % pb.name)
        return (OK if not problemi else FAIL, "; ".join(problemi[:5]))
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


def _rig_check_3_5(arm, context):
    OK, FAIL, NT = "OK", "FAIL", "NON TROVATO"
    try:
        all_constraints, err = _rig_score_constraints(arm)
        if err is not None:
            return (FAIL, "errore lettura constraint: %s" % err)
        st = [(pb, c) for (pb, c) in all_constraints
              if getattr(c, "type", "") == "STRETCH_TO"]
        if not st:
            # Stretch To e' una feature opzionale, non un requisito di consegna.
            return (OK, "")
        problemi = []
        for (pb, c) in st:
            nome_low = pb.name.lower()
            if "finger" in nome_low or "phalan" in nome_low or "toe" in nome_low:
                problemi.append(pb.name)
        return (OK if not problemi else FAIL, "; ".join(problemi[:5]))
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


def _rig_check_3_6(arm, context):
    OK, FAIL, NT = "OK", "FAIL", "NON TROVATO"
    try:
        all_constraints, err = _rig_score_constraints(arm)
        if err is not None:
            return (FAIL, "errore lettura constraint: %s" % err)
        if not all_constraints:
            return (NT, "nessun constraint")
        contatori = {}
        for (pb, c) in all_constraints:
            chiave = (pb.name, getattr(c, "type", ""))
            contatori[chiave] = contatori.get(chiave, 0) + 1
        duplicati = [k for k, v in contatori.items() if v > 1]
        return (OK if not duplicati else FAIL,
                "; ".join("%s/%s" % (k[0], k[1]) for k in duplicati[:5]))
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


def _rig_check_3_7(arm, context):
    OK, FAIL, NT = "OK", "FAIL", "NON TROVATO"
    try:
        meshes = _rig_meshes(arm)
        if not meshes:
            return (NT, "nessuna mesh")
        problemi = 0
        for mesh in meshes:
            for v in mesh.data.vertices:
                for coord in v.co:
                    if coord != coord:
                        problemi += 1
                    elif abs(coord) > 1e4:
                        problemi += 1
        return (OK if problemi == 0 else FAIL,
                "%d vertici anomali" % problemi if problemi else "")
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


def _rig_check_4_1(arm, context):
    OK, FAIL, NT = "OK", "FAIL", "NON TROVATO"
    try:
        drivers, err = _rig_score_drivers(arm)
        if err is not None:
            return (FAIL, "errore lettura driver: %s" % err)
        if not drivers:
            return (NT, "nessun driver")
        driver_invalidi = []
        for d in drivers:
            try:
                if hasattr(d, "is_valid") and not d.is_valid:
                    driver_invalidi.append(str(getattr(d, "data_path", "?")))
            except Exception as exc:
                driver_invalidi.append("errore: %s" % exc)
        return (OK if not driver_invalidi else FAIL,
                "; ".join(driver_invalidi[:5]))
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


def _rig_check_4_2(arm, context):
    OK, FAIL = "OK", "FAIL"
    try:
        bones = _rig_bones(arm)
        bone_names = {b.name for b in bones}
        all_constraints, err = _rig_score_constraints(arm)
        if err is not None:
            return (FAIL, "errore lettura constraint: %s" % err)
        subtarget_vuoti = []
        for (pb, c) in all_constraints:
            sub = getattr(c, "subtarget", None)
            if sub is not None and hasattr(c, "subtarget"):
                if sub == "" or (sub and sub not in bone_names):
                    subtarget_vuoti.append("%s.%s" % (pb.name, sub))
        return (OK if not subtarget_vuoti else FAIL,
                "; ".join(subtarget_vuoti[:5]))
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


def _rig_check_4_3(arm, context):
    OK, FAIL = "OK", "FAIL"
    try:
        bones = _rig_bones(arm)
        bone_names = {b.name for b in bones}
        all_constraints, err = _rig_score_constraints(arm)
        if err is not None:
            return (FAIL, "errore lettura constraint: %s" % err)
        orfani = []
        for (pb, c) in all_constraints:
            sub = getattr(c, "subtarget", None)
            if sub and sub not in bone_names and not any(o.name == sub for o in bpy.data.objects):
                orfani.append("%s.%s" % (pb.name, sub))
        return (OK if not orfani else FAIL, "; ".join(orfani[:5]))
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


def _rig_check_4_4(arm, context):
    OK, FAIL = "OK", "FAIL"
    try:
        action_presente = False
        dettaglio = ""
        try:
            ad = getattr(arm, "animation_data", None)
            if ad is not None and getattr(ad, "action", None) is not None:
                action_presente = True
            if getattr(arm.data, "animation_data", None) is not None and \
                    getattr(arm.data.animation_data, "action", None) is not None:
                action_presente = True
        except Exception as exc:
            action_presente = True
            dettaglio = "errore lettura action: %s" % exc
        return (OK if not action_presente else FAIL, dettaglio)
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


# Gruppi pubblici del picker: l'ordine e' quello mostrato all'animatore.
_CP_GRUPPI = ("Root", "Spine", "Braccia", "Gambe", "Faccia", "IK", "Pole")


def _rig_check_5_1(arm, context):
    OK, FAIL, NT = "OK", "FAIL", "NON TROVATO"
    try:
        prefix_def, prefix_ctrl, stg = _rig_prefixes(arm, context)
        bones = _rig_bones(arm)
        collections = list(getattr(arm.data, "collections", []) or [])
        if not collections:
            return (NT, "nessuna bone collection")
        senza_coll = []
        for b in bones:
            # I DEF appena generati restano fuori dalle collection create
            # da generate/auto_collection: l'assenza non e' un difetto.
            if _rig_is_deform_bone(b.name, prefix_def):
                continue
            colls = getattr(b, "collections", None)
            if colls is not None and len(list(colls)) == 0:
                senza_coll.append(b.name)
        # Le collection del picker (_CP_GRUPPI) sono opzionali: su rig
        # parziali o creature il distretto anatomico puo' non esistere e
        # una collection vuota non e' un difetto. Le collection utente o
        # di layer restano invece segnalate quando vuote.
        picker = set(_CP_GRUPPI)
        coll_vuote = [c.name for c in collections
                      if c.name not in picker
                      and len(list(getattr(c, "bones", []))) == 0]
        problemi = senza_coll + ["coll vuota %s" % c for c in coll_vuote]
        return (OK if not problemi else FAIL, "; ".join(problemi[:5]))
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


def _rig_check_5_2(arm, context):
    OK, FAIL, NT = "OK", "FAIL", "NON TROVATO"
    try:
        prefix_def, prefix_ctrl, stg = _rig_prefixes(arm, context)
        bones = _rig_bones(arm)
        bone_names = {b.name for b in bones}
        all_constraints, err = _rig_score_constraints(arm)
        if err is not None:
            return (FAIL, "errore lettura constraint: %s" % err)
        limit_types = {"LIMIT_ROTATION", "LIMIT_LOCATION", "LIMIT_SCALE"}
        limit_bones = [pb.name for (pb, c) in all_constraints
                       if getattr(c, "type", "") in limit_types]
        # I LIMIT vanno sui controller: shin/thigh/finger/toe deformanti sono
        # anatomia valida e non devono pretendere un LIMIT.
        target_names = [b.name for b in bones
                        if not _rig_is_mechanical(b.name)
                        and not _rig_is_deform_bone(b.name, prefix_def)
                        and any(k in b.name.lower() for k in
                                ("knee", "gomit", "elbow", "finger", "phalan", "toe"))]
        if not target_names:
            return (NT, "nessun ginocchio/gomito/dito")
        mancanti = [n for n in target_names if n not in limit_bones]
        return (OK if not mancanti else FAIL, "; ".join(mancanti[:5]))
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


def _rig_check_5_3(arm, context):
    OK, FAIL, NT = "OK", "FAIL", "NON TROVATO"
    try:
        bones = _rig_bones(arm)
        root_bones = [b for b in bones
                      if b.name.lower() in ("root", "root_ctrl", "rootctrl")
                      or b.name.lower().startswith("root")]
        if not root_bones:
            return (NT, "nessun root")
        problemi = []
        for b in root_bones:
            v = b.tail_local - b.head_local
            if abs(v.x) > abs(v.y) and abs(v.x) > abs(v.z) and v.length > 1e-6:
                problemi.append(b.name)
        return (OK if not problemi else FAIL, "; ".join(problemi[:5]))
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


def _rig_check_5_4(arm, context):
    OK, FAIL = "OK", "FAIL"
    try:
        posa_zero = True
        problemi = []
        try:
            for pb in arm.pose.bones:
                loc = getattr(pb, "location", None)
                rot = getattr(pb, "rotation_euler", None)
                sca = getattr(pb, "scale", None)
                if loc is not None and any(abs(x) > 1e-6 for x in loc):
                    posa_zero = False
                    problemi.append(pb.name)
                if rot is not None and any(abs(x) > 1e-6 for x in rot):
                    posa_zero = False
                    if pb.name not in problemi:
                        problemi.append(pb.name)
                if sca is not None and any(abs(x - 1.0) > 1e-6 for x in sca):
                    posa_zero = False
                    if pb.name not in problemi:
                        problemi.append(pb.name)
        except Exception as exc:
            posa_zero = False
            problemi.append("errore: %s" % exc)
        return (OK if posa_zero else FAIL, "; ".join(problemi[:5]))
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


def _rig_check_5_5(arm, context):
    OK, FAIL = "OK", "FAIL"
    try:
        dirty = False
        errore_dirty = None
        try:
            if hasattr(arm.data, "is_dirty") and arm.data.is_dirty:
                dirty = True
        except Exception as exc:
            dirty = True
            errore_dirty = str(exc)
        probe_names = [o.name for o in bpy.data.objects
                       if any(k in o.name.lower() for k in ("test", "probe", "tmp", "debug"))]
        problemi = (["dirty"] if dirty else []) + probe_names
        if errore_dirty:
            problemi = ["errore is_dirty: %s" % errore_dirty] + problemi
        return (OK if not problemi else FAIL, "; ".join(problemi[:5]))
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


def _rig_check_5_6(arm, context):
    OK, FAIL, NT = "OK", "FAIL", "NON TROVATO"
    try:
        try:
            registry = _read_registry(arm)
        except Exception as exc:
            return (FAIL, "errore lettura registry: %s" % exc)
        if not isinstance(registry, dict):
            return (FAIL, "registro non valido")
        if not registry:
            return (NT, "registro vuoto")
        senza_shape = []
        for ctrl_name, voce in registry.items():
            # I bone meccanici (MCH/ORG) non sono controller animabili: non
            # devono avere custom_shape e non vanno penalizzati (multi-layer).
            if isinstance(voce, dict) and voce.get("role") in ("MCH", "ORG"):
                continue
            pb = arm.pose.bones.get(ctrl_name)
            shape = getattr(pb, "custom_shape", None) if pb is not None else None
            if shape is None:
                senza_shape.append(ctrl_name)
        return (OK if not senza_shape else FAIL, "; ".join(senza_shape[:5]))
    except Exception as exc:
        return (FAIL, "errore: %s" % exc)


def _rig_health_score(arm, context):
    """Esegue i controlli misurati e restituisce (report, punteggio)."""
    FAIL, NT = "FAIL", "NON TROVATO"
    cat = {"STRUTTURA": [], "CONTROLLI": [], "DEFORMAZIONE": [],
           "MANUTENIBILITA": [], "CONSEGNA": []}

    def add(categoria, codice, stato, dettaglio=""):
        cat[categoria].append((codice, stato, dettaglio))

    # STRUTTURA
    add("STRUTTURA", "1.1", *_rig_check_1_1(arm, context))
    add("STRUTTURA", "1.2", *_rig_check_1_2(arm, context))
    add("STRUTTURA", "1.3", *_rig_check_1_3(arm, context))
    add("STRUTTURA", "1.4", *_rig_check_1_4(arm, context))
    add("STRUTTURA", "1.5", *_rig_check_1_5(arm, context))
    add("STRUTTURA", "1.6", *_rig_check_1_6(arm, context))

    # CONTROLLI
    add("CONTROLLI", "2.1", *_rig_check_2_1(arm, context))
    add("CONTROLLI", "2.2", *_rig_check_2_2(arm, context))
    add("CONTROLLI", "2.3", *_rig_check_2_3(arm, context))
    add("CONTROLLI", "2.4", *_rig_check_2_4(arm, context))
    add("CONTROLLI", "2.5", *_rig_check_2_5(arm, context))
    add("CONTROLLI", "2.6", *_rig_check_2_6(arm, context))
    add("CONTROLLI", "2.7", *_rig_check_2_7(arm, context))

    # DEFORMAZIONE
    add("DEFORMAZIONE", "3.1", *_rig_check_3_1(arm, context))
    add("DEFORMAZIONE", "3.2", *_rig_check_3_2(arm, context))
    add("DEFORMAZIONE", "3.3", *_rig_check_3_3(arm, context))
    add("DEFORMAZIONE", "3.4", *_rig_check_3_4(arm, context))
    add("DEFORMAZIONE", "3.5", *_rig_check_3_5(arm, context))
    add("DEFORMAZIONE", "3.6", *_rig_check_3_6(arm, context))
    add("DEFORMAZIONE", "3.7", *_rig_check_3_7(arm, context))

    # MANUTENIBILITA
    add("MANUTENIBILITA", "4.1", *_rig_check_4_1(arm, context))
    add("MANUTENIBILITA", "4.2", *_rig_check_4_2(arm, context))
    add("MANUTENIBILITA", "4.3", *_rig_check_4_3(arm, context))
    add("MANUTENIBILITA", "4.4", *_rig_check_4_4(arm, context))

    # CONSEGNA
    add("CONSEGNA", "5.1", *_rig_check_5_1(arm, context))
    add("CONSEGNA", "5.2", *_rig_check_5_2(arm, context))
    add("CONSEGNA", "5.3", *_rig_check_5_3(arm, context))
    add("CONSEGNA", "5.4", *_rig_check_5_4(arm, context))
    add("CONSEGNA", "5.5", *_rig_check_5_5(arm, context))
    add("CONSEGNA", "5.6", *_rig_check_5_6(arm, context))

    # ---------- Report ----------
    # Un check NON TROVATO non e' un difetto del rig: non toglie punti e nel
    # report compare come "n/d". Solo i FAIL abbassano il voto; il totale resta
    # sempre di 30 voci, cosi' il formato RIG_SCORE X/30 non cambia.
    punteggio = 0
    righe_cat = []
    for nome_cat in ("STRUTTURA", "CONTROLLI", "DEFORMAZIONE",
                     "MANUTENIBILITA", "CONSEGNA"):
        voci = cat[nome_cat]
        pt = sum(1 for (_, s, _) in voci if s != FAIL)
        punteggio += pt
        maxpt = len(voci)
        dettagli = []
        for (codice, stato, det) in voci:
            # Ogni voce compare nel report, anche quando e' OK: cosi' il
            # verdetto per codice resta leggibile e verificabile.
            etichetta = "%s %s" % (codice, "n/d" if stato == NT else stato)
            if det:
                etichetta += " <%s>" % det
            dettagli.append(etichetta)
        riga = "%s %d/%d" % (nome_cat, pt, maxpt)
        if dettagli:
            riga += " | " + "; ".join(dettagli)
        righe_cat.append(riga)

    totale_voci = sum(len(v) for v in cat.values())
    report = "RIG_SCORE %d/%d" % (punteggio, totale_voci)
    if totale_voci != 30:
        report = "RIG_SCORE %d/30" % punteggio
    report += " | " + " ; ".join(righe_cat)
    if "/30" not in report:
        report = report.replace("%d/%d" % (punteggio, totale_voci),
                                "%d/30" % punteggio)
    return report, punteggio


def _resolve_armature(context):
    """Trova l'armatura di riferimento anche quando l'attivo e' la mesh armaturata.

    Implementazione unica condivisa con la UI (ctrl_def_ui la importa da qui,
    niente duplicati). Ordine: armatura attiva, modificatore ARMATURE dell'attivo,
    parent diretto, infine qualsiasi armatura selezionata. Le letture RNA sono
    protette: con un oggetto non piu' valido (cancellato, file in caricamento) si
    passa al criterio successivo invece di propagare l'eccezione al chiamante.
    """
    try:
        attivo = getattr(context, "active_object", None)
    except (AttributeError, ReferenceError, RuntimeError):
        # Contesto RNA non leggibile: si ripiega solo sugli oggetti selezionati.
        attivo = None
    if attivo is not None:
        try:
            if getattr(attivo, "type", None) == 'ARMATURE':
                return attivo
            # 1 · Modificatore ARMATURE sull'oggetto attivo (caso piu' comune).
            for modificatore in getattr(attivo, "modifiers", ()) or ():
                if getattr(modificatore, "type", None) == 'ARMATURE':
                    armatura = getattr(modificatore, "object", None)
                    if armatura is not None and getattr(armatura, "type", None) == 'ARMATURE':
                        return armatura
            # 2 · Parent diretto di tipo ARMATURE.
            genitore = getattr(attivo, "parent", None)
            if genitore is not None and getattr(genitore, "type", None) == 'ARMATURE':
                return genitore
        except (AttributeError, ReferenceError, RuntimeError):
            # Oggetto attivo non piu' leggibile: si prova con i selezionati.
            pass
    # 3 · Qualsiasi armatura tra gli oggetti selezionati.
    try:
        selezionati = getattr(context, "selected_objects", ()) or ()
    except (AttributeError, ReferenceError, RuntimeError):
        return None
    for oggetto in selezionati:
        try:
            if getattr(oggetto, "type", None) == 'ARMATURE':
                return oggetto
        except (AttributeError, ReferenceError, RuntimeError):
            # Singolo oggetto non valido nell'insieme dei selezionati: si salta.
            continue
    return None


class CTRLDEF_OT_rig_score(Operator):
    bl_idname = "ctrl_def.rig_score"
    bl_label = tr("op.rig_score")
    bl_options = {'REGISTER'}

    @classmethod
    def description(cls, context, properties):
        return tr("tip.op.rig_score")

    def execute(self, context):
        # Con una mesh armaturata attiva si risolve l'armatura come nel pannello.
        arm = _resolve_armature(context)
        if arm is None:
            self.report({'ERROR'}, tr("msg.no_armature"))
            return {'CANCELLED'}
        report, punteggio = _rig_health_score(arm, context)
        print(report)
        errori_storage = []
        for chiave in ("_ctrl_def_last_rig_score", "_ctrl_def_rig_score",
                       "ctrl_def_rig_score", "_ctrl_def_last_score"):
            try:
                arm[chiave] = report
            except Exception as exc:
                errori_storage.append("%s: %s" % (chiave, exc))
        if errori_storage:
            self.report({'WARNING'},
                        "memorizzazione score fallita: " + "; ".join(errori_storage))
        self.report({'INFO'}, "%d/30" % punteggio)
        return {'FINISHED'}



# Proprieta' di CTRLDEF_PG_settings serializzate nel preset utente.
# La vecchia chiave "shape_rot" dei preset salvati con versioni precedenti non
# e' piu' letta: viene ignorata come qualsiasi chiave sconosciuta (fallback legacy).
_SETTINGS_KEYS = ("pipeline_mode", "prefix_def", "prefix_ctrl", "widget_name",
                  "scale", "parent", "mirror", "lock_mch_org",
                  "ik_align_world_y", "ik_create_pole", "ik_chain_length",
                  "ik_pole_source", "ik_target_space")

# Default dichiarati su CTRLDEF_PG_settings (ctrl_def_properties.py), usati dal
# caricamento preset per riportare al default le chiavi assenti dal JSON.
# Per le EnumProperty con callback items il default e' la prima voce: i valori
# qui sotto devono rispecchiare quelle dichiarazioni (lo verifica la suite con
# una scena factory fresca, cosi' un eventuale drift non passa in silenzio).
_SETTINGS_DEFAULTS = {
    "pipeline_mode": "DEF_CTRL",
    "prefix_def": "DEF_",
    "prefix_ctrl": "",
    "widget_name": "Circle",
    "scale": 1.0,
    "parent": "CHAIN",
    "mirror": False,
    "lock_mch_org": True,
    "ik_align_world_y": True,
    "ik_create_pole": False,
    "ik_chain_length": 2,
    "ik_pole_source": "BONE",
    "ik_target_space": "WORLD",
}

# Metadati standard di un file CTRL_DEF (mapping, pose, export): non sono
# impostazioni e non vanno nominati come chiavi sconosciute.
_PRESET_META_KEYS = ("version", "_meta")


def _settings_values(stg):
    """Dizionario dei valori correnti delle impostazioni (JSON-serializzabile)."""
    valori = {}
    for chiave in _SETTINGS_KEYS:
        valori[chiave] = getattr(stg, chiave)
    return valori


def _apply_settings_values(stg, valori):
    """Applica al PropertyGroup i valori del preset e riporta cosa ha toccato.

    Restituisce un report con quattro liste di nomi chiave:
    - applied: chiavi presenti nel JSON e applicate con successo;
    - reset_default: chiavi di _SETTINGS_KEYS assenti dal JSON, riportate al
      default dichiarato su CTRLDEF_PG_settings (nessun valore stantio
      lasciato dalla sessione corrente: un preset vecchio deve produrre uno
      stato interamente definito);
    - unknown: chiavi presenti nel JSON ma non note (nei metadati standard
      _PRESET_META_KEYS comprese): ignorate, mai applicate;
    - invalid: chiavi presenti ma con valore non valido (enum obsoleto, tipo
      sbagliato): saltate, il resto del preset si applica senza fallire.

    Un payload che non e' un dizionario lascia le impostazioni invariate e
    restituisce liste vuote.
    """
    report = {"applied": [], "reset_default": [], "unknown": [], "invalid": []}
    if not isinstance(valori, dict):
        return report
    for chiave in _SETTINGS_KEYS:
        if chiave not in valori:
            # Chiave assente dal preset: torna al default dichiarato.
            if chiave not in _SETTINGS_DEFAULTS:
                # Fallback esplicito: senza default dichiarato la chiave resta
                # intatta e non viene contata come ripristinata.
                continue
            try:
                setattr(stg, chiave, _SETTINGS_DEFAULTS[chiave])
            except (TypeError, ValueError, AttributeError):
                continue
            report["reset_default"].append(chiave)
            continue
        try:
            setattr(stg, chiave, valori[chiave])
            report["applied"].append(chiave)
        except (TypeError, ValueError, AttributeError):
            report["invalid"].append(chiave)
    report["unknown"] = sorted(
        chiave for chiave in valori
        if chiave not in _SETTINGS_KEYS and chiave not in _PRESET_META_KEYS)
    return report


def _prepare_export(op, context):
    """Controlli comuni: armatura attiva e registro non vuoto.

    Il registry viene potato prima della lettura: un controller cancellato a
    mano in Edit Mode non deve finire nel JSON/CSV esportato.
    Restituisce (arm, data) oppure (None, None) dopo aver riportato l'errore.
    """
    arm = context.active_object
    if arm is None or arm.type != "ARMATURE":
        op.report({'ERROR'}, tr("msg.no_armature"))
        return None, None
    _prune_registry(arm)
    data = _read_registry(arm)
    if not data:
        op.report({'WARNING'}, tr("msg.no_registered"))
        return None, None
    return arm, data


class CTRLDEF_OT_export_json(Operator, ExportHelper):
    bl_idname = "ctrl_def.export_json"
    bl_label = tr("op.export_json")
    bl_options = {'REGISTER'}

    @classmethod
    def description(cls, context, properties):
        return tr("tip.op.export_json")

    filename_ext = ".json"
    filter_glob: StringProperty(default="*.json", options={'HIDDEN'})

    def invoke(self, context, event):
        # Proposta accanto al .blend, senza salvare nulla a mano
        self.filepath = "//ctrl_def_mapping.json"
        return super().invoke(context, event)

    def execute(self, context):
        arm, data = _prepare_export(self, context)
        if arm is None:
            return {'CANCELLED'}
        contenuto = {"version": _addon_version(), "armature": arm.name,
                     "mapping": data}
        try:
            with open(self.filepath, "w", encoding="utf-8") as file_out:
                json.dump(contenuto, file_out, indent=2, ensure_ascii=False)
        except (OSError, TypeError) as exc:
            self.report({'ERROR'}, tr("msg.export_failed") + ": " + str(exc))
            return {'CANCELLED'}
        self.report({'INFO'}, tr("msg.exported") + ": " + self.filepath)
        return {'FINISHED'}


class CTRLDEF_OT_export_csv(Operator, ExportHelper):
    bl_idname = "ctrl_def.export_csv"
    bl_label = tr("op.export_csv")
    bl_options = {'REGISTER'}

    @classmethod
    def description(cls, context, properties):
        return tr("tip.op.export_csv")

    filename_ext = ".csv"
    filter_glob: StringProperty(default="*.csv", options={'HIDDEN'})

    def invoke(self, context, event):
        self.filepath = "//ctrl_def_mapping.csv"
        return super().invoke(context, event)

    def execute(self, context):
        arm, data = _prepare_export(self, context)
        if arm is None:
            return {'CANCELLED'}
        try:
            with open(self.filepath, "w", encoding="utf-8", newline="") as file_out:
                writer = csv.writer(file_out)
                writer.writerow(("ctrl", "def", "use_deform"))
                for ctrl_name, def_name, use_deform, _reg in _export_rows(arm, data):
                    writer.writerow((ctrl_name, def_name, int(use_deform)))
        except OSError as exc:
            self.report({'ERROR'}, tr("msg.export_failed") + ": " + str(exc))
            return {'CANCELLED'}
        self.report({'INFO'}, tr("msg.exported") + ": " + self.filepath)
        return {'FINISHED'}


class CTRLDEF_OT_save_preset(Operator, ExportHelper):
    bl_idname = "ctrl_def.save_preset"
    bl_label = tr("op.save_preset")
    bl_options = {'REGISTER'}

    @classmethod
    def description(cls, context, properties):
        return tr("tip.op.save_preset")

    filename_ext = ".json"
    filter_glob: StringProperty(default="*.json", options={'HIDDEN'})

    def invoke(self, context, event):
        self.filepath = "//ctrl_def_preset.json"
        return super().invoke(context, event)

    def execute(self, context):
        # Il preset riguarda solo le impostazioni della scena: non serve
        # un'armatura e si puo' salvare prima di generare i controller.
        stg = context.scene.ctrl_def_settings
        try:
            with open(self.filepath, "w", encoding="utf-8") as file_out:
                json.dump(_settings_values(stg), file_out, indent=2,
                          ensure_ascii=False)
        except (OSError, TypeError) as exc:
            self.report({'ERROR'}, tr("msg.export_failed") + ": " + str(exc))
            return {'CANCELLED'}
        self.report({'INFO'}, tr("msg.exported") + ": " + self.filepath)
        return {'FINISHED'}


class CTRLDEF_OT_load_preset(Operator, ImportHelper):
    bl_idname = "ctrl_def.load_preset"
    bl_label = tr("op.load_preset")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def description(cls, context, properties):
        return tr("tip.op.load_preset")

    filename_ext = ".json"
    filter_glob: StringProperty(default="*.json", options={'HIDDEN'})

    def invoke(self, context, event):
        self.filepath = "//ctrl_def_preset.json"
        return super().invoke(context, event)

    def execute(self, context):
        # Il preset riguarda solo le impostazioni della scena: si carica anche
        # senza armatura e senza che sia stato generato alcun controller.
        try:
            with open(self.filepath, "r", encoding="utf-8") as file_in:
                valori = json.load(file_in)
        # File assente o JSON non valido: WARNING, cosi' bpy.ops restituisce
        # CANCELLED senza trasformare il report in RuntimeError.
        except (OSError, ValueError) as exc:
            self.report({'WARNING'}, tr("msg.export_failed") + ": " + str(exc))
            return {'CANCELLED'}
        # Un JSON che non e' nemmeno un oggetto non e' un preset: si rifiuta
        # con WARNING, cosi' il chiamante riceve CANCELLED senza eccezioni.
        if not isinstance(valori, dict):
            self.report({'WARNING'}, tr("msg.export_failed") + ": " + self.filepath)
            return {'CANCELLED'}
        # Un file che non e' un preset (es. ctrl_def_mapping.json) non deve
        # passare come caricamento riuscito: serve almeno una chiave nota.
        if not any(k in valori for k in _SETTINGS_KEYS):
            self.report({'ERROR'}, tr("msg.export_failed") + ": " + self.filepath)
            return {'CANCELLED'}
        report = _apply_settings_values(context.scene.ctrl_def_settings, valori)
        # Compatibilita preset (V2): chiavi assenti riportate al default e
        # chiavi sconosciute ignorate vanno nominate all'utente, non taciute.
        avvisi = []
        if report["reset_default"]:
            avvisi.append(tr("msg.preset_missing_keys") + ": "
                          + ", ".join(report["reset_default"]))
        if report["unknown"]:
            avvisi.append(tr("msg.preset_unknown_keys") + ": "
                          + ", ".join(report["unknown"]))
        if report["invalid"]:
            avvisi.append(tr("msg.preset_invalid_values") + ": "
                          + ", ".join(report["invalid"]))
        if avvisi:
            self.report({'WARNING'}, tr("msg.loaded") + ": " + self.filepath
                        + " | " + "; ".join(avvisi))
        else:
            self.report({'INFO'}, tr("msg.loaded") + ": " + self.filepath)
        return {'FINISHED'}


# ===========================================================================
# Pose Library CTRL (M3 ciclo v0.6.0)
# ===========================================================================
def _pose_library_bones(arm, data):
    """Bone da salvare: i controller selezionati in Pose Mode, altrimenti
    tutti quelli registrati. Solo nomi presenti nel registro: la pose library
    non tocca mai bone non generati da CTRL_DEF."""
    if not isinstance(data, dict) or not data:
        return []
    nomi = []
    if arm.mode == 'POSE':
        for pb in arm.pose.bones:
            if pb.name in data:
                try:
                    if _pose_bone_selected(pb):
                        nomi.append(pb.name)
                except Exception:
                    pass
    if not nomi:
        nomi = [nome for nome in data if arm.pose.bones.get(nome) is not None]
    return sorted(set(nomi))


class CTRLDEF_OT_save_pose(Operator, ExportHelper):
    """Salva in JSON la posa dei controller CTRL (rot/loc/scale, frame-agnostic)."""
    bl_idname = "ctrl_def.save_pose"
    bl_label = tr("op.save_pose")
    bl_options = {'REGISTER'}

    @classmethod
    def description(cls, context, properties):
        return tr("tip.op.save_pose")

    filename_ext = ".json"
    filter_glob: StringProperty(default="*.json", options={'HIDDEN'})

    def invoke(self, context, event):
        self.filepath = "//ctrl_def_pose.json"
        return super().invoke(context, event)

    def execute(self, context):
        arm = _resolve_armature(context)
        if arm is None:
            self.report({'ERROR'}, tr("msg.no_armature"))
            return {'CANCELLED'}
        try:
            _prune_registry(arm)
        except Exception:
            pass
        data = _read_registry(arm)
        nomi = _pose_library_bones(arm, data)
        if not nomi:
            self.report({'ERROR'}, tr("msg.no_registered"))
            return {'CANCELLED'}
        ossa = {}
        # Si legge la POSA VALUTATA (depsgraph), non la basis: con l'IK attivo
        # la basis dei controller resta quella FK mentre la posa visiva e'
        # guidata dal vincolo, e salvare la basis archivierebbe una posa
        # vecchia. Dalla matrice valutata si ricostruisce la BASIS EQUIVALENTE
        # (cioe' i valori che, caricati come rotation_euler/location,
        # riproducono la posa visiva):
        #   radice:  bone.matrix_local^-1 @ mat_eval
        #   figlio:  rest_rel^-1 @ (parent_eval^-1 @ mat_eval)
        # con rest_rel = parent.matrix_local^-1 @ bone.matrix_local
        try:
            dg = context.evaluated_depsgraph_get()
            dg.update()
            arm_eval = arm.evaluated_get(dg)
        except Exception:
            arm_eval = arm
        for nome in nomi:
            pb = arm.pose.bones.get(nome)
            if pb is None:
                continue
            pb_eval = arm_eval.pose.bones.get(nome) if arm_eval != arm else None
            if pb_eval is not None:
                mat_eval = pb_eval.matrix
                parent_bone = pb.bone.parent
                if parent_bone is None:
                    mat_basis = pb.bone.matrix_local.inverted() @ mat_eval
                else:
                    parent_eval = arm_eval.pose.bones.get(parent_bone.name)
                    if parent_eval is not None:
                        rest_rel = (parent_bone.matrix_local.inverted()
                                    @ pb.bone.matrix_local)
                        mat_basis = rest_rel.inverted() @ (
                            parent_eval.matrix.inverted() @ mat_eval)
                    else:
                        mat_basis = pb.matrix_basis.copy()
                eul = mat_basis.to_euler("XYZ")
                loc_vis = mat_basis.translation.copy()
            else:
                # Fallback esplicito 4.2/5.2: nessuna valutazione disponibile,
                # si salva la basis (comportamento storico).
                if getattr(pb, "rotation_mode", "XYZ") == "QUATERNION":
                    eul = pb.rotation_quaternion.to_euler("XYZ")
                else:
                    eul = pb.rotation_euler.copy()
                loc_vis = pb.location.copy()
            ossa[nome] = {
                "rot": [round(eul[i], 6) for i in range(3)],
                "loc": [round(loc_vis[i], 6) for i in range(3)],
                "scl": [round(pb.scale[i], 6) for i in range(3)],
            }
        contenuto = {"version": _addon_version(), "armature": arm.name,
                     "bones": ossa}
        try:
            with open(self.filepath, "w", encoding="utf-8") as file_out:
                json.dump(contenuto, file_out, indent=2, ensure_ascii=False)
        except (OSError, TypeError) as exc:
            self.report({'ERROR'}, tr("msg.export_failed") + ": " + str(exc))
            return {'CANCELLED'}
        self.report({'INFO'}, tr("msg.exported") + ": " + self.filepath)
        return {'FINISHED'}


class CTRLDEF_OT_load_pose(Operator, ImportHelper):
    """Carica una posa salvata sui controller CTRL, con blend opzionale."""
    bl_idname = "ctrl_def.load_pose"
    bl_label = tr("op.load_pose")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def description(cls, context, properties):
        return tr("tip.op.load_pose")

    filename_ext = ".json"
    filter_glob: StringProperty(default="*.json", options={'HIDDEN'})

    # 1.0 = posa piena; 0.5 = meta' tra la posa corrente e quella salvata
    factor: FloatProperty(
        name=tr("panel.pose_blend"), default=1.0, min=0.0, max=1.0,
        subtype='FACTOR',
        description=tr("tip.prop.pose_blend"))

    def invoke(self, context, event):
        self.filepath = "//ctrl_def_pose.json"
        return super().invoke(context, event)

    def execute(self, context):
        arm = _resolve_armature(context)
        if arm is None:
            self.report({'ERROR'}, tr("msg.no_armature"))
            return {'CANCELLED'}
        try:
            with open(self.filepath, "r", encoding="utf-8") as file_in:
                valori = json.load(file_in)
        except (OSError, ValueError) as exc:
            self.report({'WARNING'}, tr("msg.export_failed") + ": " + str(exc))
            return {'CANCELLED'}
        ossa = valori.get("bones") if isinstance(valori, dict) else None
        if not isinstance(ossa, dict) or not ossa:
            self.report({'ERROR'}, tr("msg.export_failed") + ": " + self.filepath)
            return {'CANCELLED'}
        f = max(0.0, min(1.0, float(self.factor)))
        applicati = 0
        for nome, voce in ossa.items():
            pb = arm.pose.bones.get(nome)
            if pb is None or not isinstance(voce, dict):
                continue
            rot_mode = getattr(pb, "rotation_mode", "XYZ")
            if rot_mode == "QUATERNION":
                try:
                    eul_cur = pb.rotation_quaternion.to_euler("XYZ")
                except Exception:
                    eul_cur = pb.rotation_euler.copy()
            elif rot_mode == "AXIS_ANGLE":
                try:
                    aa = pb.rotation_axis_angle
                    eul_cur = Matrix.Rotation(aa[0], 3, Vector(aa[1:])).to_euler("XYZ")
                except Exception:
                    eul_cur = pb.rotation_euler.copy()
            else:
                eul_cur = pb.rotation_euler.copy()
            rot = voce.get("rot")
            loc = voce.get("loc")
            scl = voce.get("scl")
            if isinstance(rot, list) and len(rot) == 3:
                if rot_mode in ("QUATERNION", "AXIS_ANGLE"):
                    # Fallback esplicito 4.2/5.2: si riporta il bone in XYZ
                    pb.rotation_mode = "XYZ"
                pb.rotation_euler = tuple(
                    eul_cur[i] + (float(rot[i]) - eul_cur[i]) * f for i in range(3))
                applicati += 1
            if isinstance(loc, list) and len(loc) == 3:
                pb.location = tuple(
                    pb.location[i] + (float(loc[i]) - pb.location[i]) * f
                    for i in range(3))
            if isinstance(scl, list) and len(scl) == 3:
                pb.scale = tuple(
                    pb.scale[i] + (float(scl[i]) - pb.scale[i]) * f
                    for i in range(3))
        context.view_layer.update()
        self.report({'INFO'}, tr("msg.loaded") + ": " + self.filepath
                    + " (" + str(applicati) + ")")
        return {'FINISHED'}


# ===========================================================================
# Target IK rapido sui controller selezionati (Fase E)
# ===========================================================================
def _pose_bone_selected(pbone):
    """Stato di selezione del controller, con fallback tra versioni Blender.

    Da Blender 5.0 la selezione vive sul pose bone; nelle versioni precedenti
    (4.2 - 4.5) resta sulla copia Bone dell'armatura. In headless i due stati
    possono divergere: si accetta la selezione se e' attiva su almeno uno dei
    due, cosi' la catena resta leggibile in Pose Mode su Blender 5.x.
    """
    if hasattr(pbone, "select") and pbone.select:
        return True
    # Da Blender 5.0 il Bone non espone piu' "select": il fallback vale
    # solo sulle versioni in cui la proprieta' esiste ancora.
    return bool(getattr(pbone.bone, "select", False))


def _set_pose_bone_selected(pbone, stato):
    """Imposta la selezione del controller con fallback tra versioni Blender.

    Da Blender 5.0 la selezione vive sul pose bone; nelle versioni precedenti
    (4.2 - 4.5) resta sulla copia Bone dell'armatura. Si scrivono entrambe le
    proprieta' quando esistono, cosi' il bake NLA legge lo stato giusto in
    entrambe le versioni.
    """
    if hasattr(pbone, "select"):
        pbone.select = bool(stato)
    bone = getattr(pbone, "bone", None)
    if bone is not None and hasattr(bone, "select"):
        bone.select = bool(stato)


def _selected_ctrl_chains(arm, max_chain_length=None):
    """Catene di 1..N controller registrati selezionati in Pose Mode.

    Un anello vale solo se e' registrato, se ha un genitore registrato e se
    entrambi sono selezionati: la catena si legge risalendo dal bone
    selezionato, cosi' la selezione completa di una catena produce una sola
    voce. `max_chain_length` (default letto da ctrl_def_settings.ik_chain_length,
    fallback 2) limita la lunghezza massima accettata: catene piu' lunghe
    vengono ignorate. Restituisce una lista di catene ordinate genitore -> figlio.
    """
    if max_chain_length is None:
        try:
            stg = getattr(getattr(bpy, "context", None), "scene", None)
            stg = getattr(stg, "ctrl_def_settings", None) if stg is not None else None
            max_chain_length = getattr(stg, "ik_chain_length", 2) if stg is not None else 2
        except Exception:
            max_chain_length = 2
    if not isinstance(max_chain_length, int) or max_chain_length < 1:
        max_chain_length = 2
    if max_chain_length > 8:
        max_chain_length = 8

    registro = _read_registry(arm)
    if not registro:
        return []

    def selezionato(nome):
        """Selezione letta sul pose bone del nome indicato."""
        pb = arm.pose.bones.get(nome)
        return pb is not None and _pose_bone_selected(pb)

    selezione = [pb for pb in arm.pose.bones
                 if pb.name in registro and not pb.name.startswith("IK_")
                 and _pose_bone_selected(pb)]
    catene = []
    for pb in selezione:
        catena = [pb.name]
        genitore = pb.bone.parent
        while (genitore is not None and genitore.name in registro
               and selezionato(genitore.name)):
            catena.insert(0, genitore.name)
            genitore = genitore.parent
        if catena not in catene:
            catene.append(catena)
    # Solo catene massimali: un prefisso piu' corto della stessa catena
    # riscriverebbe il constraint IK gia' creato sul primo controller.
    # La massimalita' si calcola PRIMA del filtro di lunghezza: cosi' una
    # catena piu' lunga del limite scarta anche i suoi prefissi, invece di
    # lasciarne sopravvivere uno troncato.
    catene = [c for c in catene
              if not any(len(o) > len(c) and o[:len(c)] == c for o in catene)]
    # Controllo di lunghezza DOPO la costruzione della catena massimale:
    # catene troppo lunghe vengono ignorate (l'avviso e' emesso dal chiamante).
    return [c for c in catene if 1 <= len(c) <= max_chain_length]


def _mesh_pole_direction(arm, mid_pos):
    """Direzione del pole calcolata dai vertici della mesh deformata associata.

    Cerca gli oggetti mesh collegati all'armatura (modificatore Armature o
    parent) e ne ricava la normale media delle facce in spazio armatura.
    Restituisce None in caso di fallimento, cosi' il chiamante applica il
    fallback bend_dir.
    """
    try:
        dg = bpy.context.evaluated_depsgraph_get()
        dg.update()
    except Exception:
        dg = None
    risultato = Vector((0.0, 0.0, 0.0))
    trovato = False
    try:
        arm_inv = arm.matrix_world.inverted()
    except Exception:
        return None
    try:
        oggetti = list(bpy.data.objects)
    except Exception:
        return None
    for obj in oggetti:
        try:
            if getattr(obj, "type", "") != "MESH":
                continue
            associato = False
            for mod in getattr(obj, "modifiers", []):
                try:
                    if (getattr(mod, "type", "") == "ARMATURE"
                            and getattr(mod, "object", None) == arm):
                        associato = True
                        break
                except Exception:
                    pass
            if not associato:
                try:
                    if getattr(obj, "parent", None) == arm:
                        associato = True
                except Exception:
                    pass
            if not associato:
                continue
            eval_obj = obj.evaluated_get(dg) if dg is not None else obj
            mesh = getattr(eval_obj, "data", None)
            if mesh is None:
                continue
            # Normale media delle facce in spazio armatura.
            for poly in getattr(mesh, "polygons", []):
                try:
                    verts = [mesh.vertices[i].co for i in poly.vertices]
                    if len(verts) < 3:
                        continue
                    # Trasforma i vertici in spazio armatura.
                    local_verts = []
                    for v in verts:
                        try:
                            world = obj.matrix_world @ v
                            local = arm_inv @ world
                            local_verts.append(local)
                        except Exception:
                            local_verts = []
                            break
                    if len(local_verts) < 3:
                        continue
                    a = local_verts[1] - local_verts[0]
                    b = local_verts[2] - local_verts[0]
                    n = a.cross(b)
                    if n.length > 1e-9:
                        risultato += n.normalized()
                        trovato = True
                except Exception:
                    continue
            # Fallback su centroide dei vertici se nessuna faccia valida.
            if not trovato:
                coords = []
                for v in getattr(mesh, "vertices", []):
                    try:
                        world = obj.matrix_world @ v.co
                        local = arm_inv @ world
                        coords.append(local)
                    except Exception:
                        coords = []
                        break
                if coords:
                    centro = Vector((0.0, 0.0, 0.0))
                    for c in coords:
                        centro += c
                    centro /= len(coords)
                    diff = centro - mid_pos
                    if diff.length > 1e-6:
                        risultato = diff
                        trovato = True
        except Exception:
            continue
    if not trovato:
        return None
    try:
        if risultato.length <= 1e-6:
            return None
        return risultato.normalized()
    except Exception:
        return None


def _add_ik_target_chain(arm, bcoll_name, chain, pole=False, align_world_y=True,
                         pole_source="BONE"):
    """Crea il target IK della catena e il vincolo IK sul primo controller.

    Il target e' un bone non-deform libero assegnato alla bone collection
    indicata. Con align_world_y vive sulla punta finale della catena (la head
    del subtarget e' il punto mirato dal constraint IK) ed e' orientato lungo
    +Y globale, roll compreso; altrimenti conserva il comportamento legacy
    (head, tail e roll dell'ultimo controller). Il constraint vive sul primo
    controller e chiude il loop su chain_count anelli. Restituisce il numero
    di target creati.
    """
    if arm is None or arm.type != 'ARMATURE' or not chain:
        return 0
    if arm.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.object.mode_set(mode='EDIT')
    ebones = arm.data.edit_bones
    # Catena valida solo se ogni nome esiste ancora in Edit Mode: si esce
    # prima di creare le collection, cosi' non restano CTRLS/IK vuote.
    validi = all(ebones.get(nome) is not None for nome in chain)
    if not validi:
        bpy.ops.object.mode_set(mode='OBJECT')
        return 0
    ultimo = ebones.get(chain[-1])
    if ultimo is None:
        bpy.ops.object.mode_set(mode='OBJECT')
        return 0
    bcoll = arm.data.collections.get(bcoll_name)
    if bcoll is None:
        bcoll = arm.data.collections.new(bcoll_name)
    # I target IK vivono anche nella collection IK dedicata: compare subito
    # dopo add_ik, senza attendere auto_collection.
    bcoll_ik = arm.data.collections.get("IK")
    if bcoll_ik is None:
        bcoll_ik = arm.data.collections.new("IK")
    # Stessa guardia zero-length dei controller generati
    lung = (ultimo.tail - ultimo.head).length
    if lung <= 1e-6:
        lung = 0.15
    # Snodo della catena: base del pole target e punto di piega
    primo = ebones.get(chain[0])
    medio = ebones.get(chain[1]) if len(chain) >= 2 else None
    mid_pos = medio.head.copy() if medio is not None else ultimo.head.copy()
    bend_dir = Vector((0.0, -1.0, 0.0))
    # Sorgente del pole: mesh associata oppure bend_dir del bone (default).
    if str(pole_source).upper() == "MESH":
        try:
            dir_mesh = _mesh_pole_direction(arm, mid_pos)
            if dir_mesh is not None and dir_mesh.length > 1e-6:
                bend_dir = dir_mesh
            else:
                # Fallback esplicito a BONE
                if primo is not None:
                    asse = ultimo.tail - primo.head
                    if asse.length > 1e-6:
                        proiezione = primo.head + asse * (
                            (mid_pos - primo.head).dot(asse) / asse.length_squared)
                        piega = mid_pos - proiezione
                        if piega.length >= 1e-4:
                            bend_dir = piega.normalized()
        except Exception:
            # Fallback esplicito a BONE (4.2/5.2)
            if primo is not None:
                try:
                    asse = ultimo.tail - primo.head
                    if asse.length > 1e-6:
                        proiezione = primo.head + asse * (
                            (mid_pos - primo.head).dot(asse) / asse.length_squared)
                        piega = mid_pos - proiezione
                        if piega.length >= 1e-4:
                            bend_dir = piega.normalized()
                except Exception:
                    pass
    else:
        if primo is not None:
            try:
                asse = ultimo.tail - primo.head
                if asse.length > 1e-6:
                    proiezione = primo.head + asse * (
                        (mid_pos - primo.head).dot(asse) / asse.length_squared)
                    piega = mid_pos - proiezione
                    if piega.length >= 1e-4:
                        bend_dir = piega.normalized()
            except Exception:
                pass
    if align_world_y:
        # Il constraint IK mira la head del subtarget: il target nasce sulla
        # punta finale della catena e si estende lungo +Y globale
        if (ultimo.tail - ultimo.head).length > 1e-6:
            base_head = ultimo.tail.copy()
        else:
            base_head = ultimo.head.copy()
    else:
        base_head = ultimo.head.copy()
    nomi = ["IK_" + chain[-1]]
    if pole:
        nomi.append("IK_" + chain[-1] + "_pole")
    creati = 0
    for nome in nomi:
        ebone = ebones.get(nome)
        if ebone is None:
            ebone = ebones.new(nome)
        if nome.endswith("_pole"):
            ebone.head = mid_pos + bend_dir * max(lung * 1.5, 0.25)
            ebone.tail = ebone.head + Vector((0.0, max(lung * 0.5, 0.1), 0.0))
            ebone.roll = 0.0
        elif align_world_y:
            ebone.head = base_head
            ebone.tail = ebone.head + Vector((0.0, max(lung, 0.1), 0.0))
            ebone.roll = 0.0
        else:
            ebone.head = ultimo.head.copy()
            if (ultimo.tail - ultimo.head).length > 1e-6:
                ebone.tail = ultimo.tail.copy()
            else:
                ebone.tail = ultimo.head + Vector((0.0, 0.1, 0.0))
            ebone.roll = ultimo.roll
        ebone.use_deform = False
        ebone.parent = None
        bcoll.assign(ebone)
        bcoll_ik.assign(ebone)
        creati += 1
    bpy.ops.object.mode_set(mode='OBJECT')
    # Il constraint IK va sul bone di PUNTA (effector): la catena di Blender
    # e' effector + antenati, quindi chain_count = len(chain) copre esattamente
    # i controller. Sulla radice il solver vedrebbe solo se stesso (nessun
    # antenato sopra la radice) e l'IK degenererebbe in una rotazione sola
    # della radice, senza piegare mai la catena.
    pbone = arm.pose.bones.get(chain[-1])
    if pbone is None:
        return creati
    # Rig generati fino alla 0.5.2 hanno il constraint sulla radice: si
    # rimuove, cosi' rieseguire add_ik su un rig esistente lo aggiorna
    # senza lasciare due IK in conflitto.
    pb_root = arm.pose.bones.get(chain[0])
    if pb_root is not None and pb_root is not pbone:
        old_con = pb_root.constraints.get("CTRL_DEF_IK")
        if old_con is not None:
            pb_root.constraints.remove(old_con)
    con = pbone.constraints.get("CTRL_DEF_IK")
    if con is not None and con.type != 'IK':
        pbone.constraints.remove(con)
        con = None
    if con is None:
        con = pbone.constraints.new('IK')
    con.name = "CTRL_DEF_IK"
    con.target = arm
    con.subtarget = "IK_" + chain[-1]
    con.chain_count = len(chain)
    con.use_tail = True
    if pole:
        con.pole_target = arm
        con.pole_subtarget = "IK_" + chain[-1] + "_pole"
    # v1.2.0: colore BoneColor e forme integrate su target IK (DIAMOND) e pole (SPHERE).
    try:
        scena = bpy.context.scene
        stg = getattr(scena, "ctrl_def_settings", None) if scena is not None else None
        ik_nome = "IK_" + chain[-1]
        pole_nome = ik_nome + "_pole"
        creati_nomi = [ik_nome] + ([pole_nome] if pole else [])
        if stg is None or getattr(stg, "auto_color_sides", True):
            _apply_bone_color(arm, creati_nomi)
        if (stg is None or (getattr(stg, "auto_widgets_on_generate", True)
                            and getattr(stg, "widget_provider", "AUTO") != "BONEWIDGET")):
            scala = getattr(stg, "scale", 1.0) if stg is not None else 1.0
            _builtin_create_widgets(arm, [ik_nome], "DIAMOND", scala)
            if pole and pole_source == "BONE":
                _builtin_create_widgets(arm, [pole_nome], "SPHERE", scala * 0.6)
    except Exception:
        pass
    # NIENTE driver automatico qui: lo switch IK/FK resta opt-in con
    # ctrl_def.apply_ik_fk (niente driver a sorpresa sui rig esistenti).
    return creati


def _ik_fk_switch_default():
    """Valore iniziale dello switch IK/FK: segue il settaggio del pannello."""
    default = 1.0
    try:
        scena = bpy.context.scene
        if scena is not None and hasattr(scena, "ctrl_def_settings"):
            default = float(getattr(scena.ctrl_def_settings, "ik_fk_switch", 1.0))
    except Exception:
        # Fallback esplicito: switch pieno IK (4.2/5.2)
        default = 1.0
    return default


def _ensure_ik_fk_switch_property(tb):
    """Custom property "ik_fk" sul pose bone target IK, se assente.

    Restituisce True solo quando la property e' stata creata ora: cosi' la
    migrazione puo' contare esattamente gli switch aggiunti. Idempotente.
    """
    if tb is None or "ik_fk" in tb:
        return False
    tb["ik_fk"] = _ik_fk_switch_default()
    return True


def _ensure_ik_fk_driver(arm, pb, con):
    """Driver su influence del vincolo IK: legge la custom property "ik_fk"
    del pose bone target IK (dominio pose, niente dependency cycle).

    Il data_path della FCurve contiene "influence", quindi il check 2.6 del
    Rig Score ("influence pilotata da switch") passa a verde. Idempotente.
    """
    try:
        owner = con.id_data
        if owner is None:
            return
        # Il percorso e' completo di pose bone: due catene diverse hanno
        # entrambe un constraint "CTRL_DEF_IK" e il solo nome non basta a
        # distinguere i driver (la seconda catena resterebbe senza).
        percorso = 'pose.bones["%s"].constraints["%s"].influence' % (pb.name, con.name)
        sub = getattr(con, "subtarget", "")
        tb = arm.pose.bones.get(sub) if sub else None
        if tb is None:
            return
        # La property si ricrea anche quando il driver esiste gia': senza
        # "ik_fk" il driver leggerebbe un path assente e l'IK resterebbe a 0.
        _ensure_ik_fk_switch_property(tb)
        if owner.animation_data is not None:
            for fc in owner.animation_data.drivers:
                if fc.data_path == percorso:
                    return
        fc = con.driver_add("influence")
        drv = fc.driver
        drv.type = 'SCRIPTED'
        var = drv.variables.new()
        var.name = "ikfk"
        var.type = 'SINGLE_PROP'
        var.targets[0].id_type = 'OBJECT'
        var.targets[0].id = owner
        var.targets[0].data_path = 'pose.bones["%s"]["ik_fk"]' % sub
        drv.expression = "ikfk"
    except Exception:
        # Fallback esplicito: niente driver, influence resta manuale (4.2/5.2)
        pass


class CTRLDEF_OT_add_ik(Operator):
    bl_idname = "ctrl_def.add_ik"
    bl_label = tr("op.add_ik")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def description(cls, context, properties):
        return tr("tip.op.add_ik")

    def execute(self, context):
        arm = context.active_object
        if arm is None or arm.type != "ARMATURE":
            self.report({'ERROR'}, tr("msg.no_armature"))
            return {'CANCELLED'}
        # Modalita' di partenza: chi lancia l'operatore da Pose Mode deve
        # ritrovarsi in Pose Mode, con i target appena creati selezionati.
        modo_iniziale = arm.mode
        # La selezione dei bone si legge solo in Pose Mode
        _ensure_armature_mode(context, arm, 'POSE')
        # La selezione scritta dai test/pannelli va consolidata prima della lettura
        context.view_layer.update()
        stg = getattr(context.scene, "ctrl_def_settings", None)
        limite = getattr(stg, "ik_chain_length", 2) if stg is not None else 2
        catene = _selected_ctrl_chains(arm)
        if catene and limite >= 2 and all(len(c) == 1 for c in catene):
            # Con il solo controller di punta selezionato la catena si
            # ricostruisce risalendo i genitori registrati finche' il limite
            # lo consente: ["hand.L"] -> ["upperarm.L", "forearm.L", "hand.L"].
            registro = _read_registry(arm)
            estese = []
            for catena in catene:
                nuova = list(catena)
                pb = arm.pose.bones.get(nuova[0])
                while pb is not None and len(nuova) < limite:
                    genitore = pb.parent
                    if genitore is None or genitore.name not in registro:
                        break
                    nuova.insert(0, genitore.name)
                    pb = genitore
                # Deduplica: stessa catena o catena gia' contenuta come coda
                # di una piu' lunga (caso di punte selezionate in parallelo).
                if any(nuova[-len(k):] == k for k in estese):
                    continue
                estese = [k for k in estese if nuova[-len(k):] != k]
                estese.append(nuova)
            catene = estese
        if not catene:
            # Avviso chiaro quando i bone selezionati formano una catena
            # piu' lunga del limite impostato: non si scarta in silenzio.
            catene_lunghe = _selected_ctrl_chains(arm, max_chain_length=8)
            if catene_lunghe:
                _ensure_armature_mode(context, arm, 'OBJECT')
                self.report({'WARNING'},
                            "Catena IK troppo lunga: massimo %d controller consecutivi"
                            % limite)
                return {'CANCELLED'}
            _ensure_armature_mode(context, arm, 'OBJECT')
            self.report({'ERROR'}, tr("msg.no_ik_chain"))
            return {'CANCELLED'}
        stg = getattr(context.scene, "ctrl_def_settings", None)
        pole = bool(getattr(stg, "ik_create_pole", False))
        align_world_y = bool(getattr(stg, "ik_align_world_y", True))
        pole_source = getattr(stg, "ik_pole_source", "BONE")
        creati = 0
        for catena in catene:
            creati += _add_ik_target_chain(arm, "CTRLS", catena, pole=pole,
                                           align_world_y=align_world_y,
                                           pole_source=pole_source)
        if modo_iniziale == 'POSE':
            # Si resta in Pose Mode e si selezionano i target creati, cosi'
            # l'utente puo' subito posare la catena senza cambiare modalita'.
            _ensure_armature_mode(context, arm, 'POSE')
            for catena in catene:
                pb_ik = arm.pose.bones.get("IK_" + catena[-1])
                if pb_ik is not None:
                    _set_pose_bone_selected(pb_ik, True)
            context.view_layer.update()
        else:
            _ensure_armature_mode(context, arm, 'OBJECT')
        self.report({'INFO'}, tr("msg.ik_created") + ": " + str(creati))
        return {'FINISHED'}



class CTRLDEF_OT_set_ik_target_space(Operator):
    bl_idname = "ctrl_def.set_ik_target_space"
    bl_label = tr("op.set_ik_target_space")
    bl_options = {'REGISTER', 'UNDO'}

    space: EnumProperty(
        name=tr("panel.ik_target_space"),
        description=tr("tip.prop.ik_target_space"),
        items=[
            ("WORLD", tr("space.world"), ""),
            ("LOCAL", tr("space.local"), ""),
            ("OBJECT", tr("space.object"), ""),
        ],
        default="WORLD",
    )

    @classmethod
    def description(cls, context, properties):
        return tr("tip.op.set_ik_target_space")

    def execute(self, context):
        arm = context.active_object
        if arm is None or arm.type != "ARMATURE":
            self.report({'ERROR'}, tr("msg.no_armature"))
            return {'CANCELLED'}
        stg = getattr(context.scene, "ctrl_def_settings", None)
        _ensure_armature_mode(context, arm, 'POSE')
        try:
            context.view_layer.update()
        except Exception:
            pass
        try:
            _prune_registry(arm)
        except Exception:
            pass
        targets = []
        try:
            for pb in arm.pose.bones:
                con = pb.constraints.get("CTRL_DEF_IK")
                if con is None or getattr(con, "type", "") != 'IK':
                    continue
                sub = getattr(con, "subtarget", "")
                if not sub:
                    continue
                targets.append((pb, con, sub))
        except Exception:
            _ensure_armature_mode(context, arm, 'OBJECT')
            self.report({'ERROR'}, tr("msg.no_ik_chain"))
            return {'CANCELLED'}
        if not targets:
            _ensure_armature_mode(context, arm, 'OBJECT')
            self.report({'ERROR'}, tr("msg.no_ik_chain"))
            return {'CANCELLED'}

        new_space_raw = getattr(self, "space", "WORLD")
        mapping = {"WORLD": "WORLD", "LOCAL": "LOCAL", "OBJECT": "CUSTOM",
                   "OGGETTO": "CUSTOM", "CUSTOM": "CUSTOM"}
        new_constraint_space = mapping.get(str(new_space_raw).upper(), "WORLD")
        new_ui_space = "OBJECT" if new_constraint_space == "CUSTOM" else new_constraint_space

        captured = []
        try:
            dg = context.evaluated_depsgraph_get()
            dg.update()
            arm_eval = arm.evaluated_get(dg)
        except Exception:
            arm_eval = arm
        for pb, con, sub in targets:
            tb = arm.pose.bones.get(sub)
            if tb is None:
                continue
            try:
                rest = arm.data.bones[sub].matrix_local.copy()
            except Exception:
                rest = Matrix.Identity(4)
            cur_cs = getattr(con, "target_space", "WORLD")
            if cur_cs == 'LOCAL':
                try:
                    eff = tb.matrix_basis.copy()
                except Exception:
                    eff = Matrix.Identity(4)
            else:
                try:
                    eff = arm_eval.pose.bones[sub].matrix.copy()
                except Exception:
                    try:
                        eff = tb.matrix.copy()
                    except Exception:
                        eff = Matrix.Identity(4)
            captured.append((pb, con, sub, rest, cur_cs, eff))

        try:
            for pb, con, sub, rest, cur_cs, eff in captured:
                tb = arm.pose.bones.get(sub)
                if tb is None:
                    continue
                try:
                    con.target_space = new_constraint_space
                except Exception:
                    _ensure_armature_mode(context, arm, 'OBJECT')
                    self.report({'ERROR'}, tr("msg.no_ik_chain"))
                    return {'CANCELLED'}
                if new_constraint_space == 'CUSTOM':
                    try:
                        con.space_object = arm
                    except Exception:
                        _ensure_armature_mode(context, arm, 'OBJECT')
                        self.report({'ERROR'}, tr("msg.no_ik_chain"))
                        return {'CANCELLED'}
                try:
                    if new_constraint_space == 'LOCAL':
                        tb.matrix_basis = eff.copy()
                    else:
                        try:
                            tb.matrix_basis = rest.inverted() @ eff
                        except Exception:
                            tb.matrix_basis = eff.copy()
                except Exception:
                    _ensure_armature_mode(context, arm, 'OBJECT')
                    self.report({'ERROR'}, tr("msg.no_ik_chain"))
                    return {'CANCELLED'}
            context.view_layer.update()
            try:
                dg2 = context.evaluated_depsgraph_get()
                dg2.update()
            except Exception:
                pass
        except Exception:
            _ensure_armature_mode(context, arm, 'OBJECT')
            self.report({'ERROR'}, tr("msg.no_ik_chain"))
            return {'CANCELLED'}

        if stg is not None:
            try:
                stg.ik_target_space = new_ui_space
            except Exception:
                try:
                    stg.ik_target_space = str(new_space_raw).upper()
                except Exception:
                    pass

        _ensure_armature_mode(context, arm, 'OBJECT')
        self.report({'INFO'}, tr("msg.ik_created"))
        return {'FINISHED'}



class CTRLDEF_OT_apply_ik_fk(Operator):
    """Aggiunge il driver dello switch IK/FK a tutti i vincoli IK esistenti."""
    bl_idname = "ctrl_def.apply_ik_fk"
    bl_label = tr("op.apply_ik_fk")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def description(cls, context, properties):
        return tr("tip.op.apply_ik_fk")

    def execute(self, context):
        arm = context.active_object
        if arm is None or arm.type != "ARMATURE":
            self.report({'ERROR'}, tr("msg.no_armature"))
            return {'CANCELLED'}
        _ensure_armature_mode(context, arm, 'POSE')
        context.view_layer.update()
        n = 0
        for pb in arm.pose.bones:
            con = pb.constraints.get("CTRL_DEF_IK")
            if con is None or getattr(con, "type", "") != 'IK':
                continue
            prima = False
            if arm.animation_data is not None:
                percorso = 'pose.bones["%s"].constraints["%s"].influence' % (pb.name, con.name)
                prima = any(fc.data_path == percorso
                            for fc in arm.animation_data.drivers)
            _ensure_ik_fk_driver(arm, pb, con)
            if not prima:
                n += 1
        context.view_layer.update()
        _ensure_armature_mode(context, arm, 'OBJECT')
        self.report({'INFO'}, tr("msg.ik_fk_applied") + ": " + str(n))
        return {'FINISHED'}


class CTRLDEF_OT_create_widget(Operator):
    bl_idname = "ctrl_def.create_widget"
    bl_label = tr("op.bw_create")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def description(cls, context, properties):
        return tr("tip.op.create_widget")

    def execute(self, context):
        stg = context.scene.ctrl_def_settings
        provider = getattr(stg, "widget_provider", "AUTO")
        if provider == "BONEWIDGET" and not _bonewidget_available():
            self.report({'WARNING'}, tr("msg.bw_missing"))
            return {'CANCELLED'}
        arm = context.active_object
        if arm is None or arm.type != "ARMATURE":
            self.report({'ERROR'}, tr("msg.no_armature"))
            return {'CANCELLED'}
        # La selezione dei bone si legge solo in Pose Mode
        _ensure_armature_mode(context, arm, 'POSE')
        # La selezione scritta dai test/pannelli va consolidata prima della lettura
        context.view_layer.update()
        registro = _read_registry(arm)
        scelti = [pb.name for pb in arm.pose.bones
                  if pb.name in registro and _pose_bone_selected(pb)]
        if not scelti:
            # Nessun controller selezionato: il widget va ai soli controller
            # animabili (esclusi MCH/ORG intermedi).
            scelti = [
                n for n, v in registro.items()
                if not (isinstance(v, dict) and v.get("role") in ("MCH", "ORG"))
            ]
        if not scelti:
            _ensure_armature_mode(context, arm, 'OBJECT')
            self.report({'ERROR'}, tr("msg.no_registered"))
            return {'CANCELLED'}
        usato_bw = False
        if provider == "BONEWIDGET":
            if not _bonewidget_create(arm, scelti, stg.widget_name, stg.scale):
                _ensure_armature_mode(context, arm, 'OBJECT')
                self.report({'WARNING'}, tr("msg.bw_missing"))
                return {'CANCELLED'}
            usato_bw = True
        elif provider == "AUTO" and _bonewidget_available():
            usato_bw = _bonewidget_create(arm, scelti, stg.widget_name, stg.scale)
        if not usato_bw:
            forma = getattr(stg, "builtin_shape", "CIRCLE")
            if not _builtin_create_widgets(arm, scelti, forma, stg.scale):
                _ensure_armature_mode(context, arm, 'OBJECT')
                self.report({'WARNING'}, tr("msg.no_registered"))
                return {'CANCELLED'}
            if getattr(stg, "auto_color_sides", True):
                _apply_bone_color(arm, scelti)
        self.report({'INFO'}, tr("op.bw_create") + ": " + str(len(scelti)))
        return {'FINISHED'}


# ===========================================================================
# Template 1-click Auto-Rig (v1.2.0): Mixamo, Unreal Mannequin, Rigify DEF
# ===========================================================================
_TEMPLATE_LIMBS = {
    "MIXAMO": (
        ("leftarm", "leftforearm", "lefthand"),
        ("rightarm", "rightforearm", "righthand"),
        ("leftupleg", "leftleg", "leftfoot"),
        ("rightupleg", "rightleg", "rightfoot"),
    ),
    "UNREAL_MANNEQUIN": (
        ("upperarm_l", "lowerarm_l", "hand_l"),
        ("upperarm_r", "lowerarm_r", "hand_r"),
        ("thigh_l", "calf_l", "foot_l"),
        ("thigh_r", "calf_r", "foot_r"),
    ),
    "RIGIFY_DEF": (
        ("upper_arm.l", "forearm.l", "hand.l"),
        ("upper_arm.r", "forearm.r", "hand.r"),
        ("thigh.l", "shin.l", "foot.l"),
        ("thigh.r", "shin.r", "foot.r"),
    ),
}


def _norm_template_bone(nome):
    """Normalizza il nome di un bone per il matching dei template."""
    s = str(nome or "").strip()
    if ":" in s:
        s = s.split(":", 1)[1]
    # Il suffisso di collisione Blender (.001) non fa parte della convenzione
    # del rig: va tolto prima del matching, altrimenti upper_arm.L.001 non
    # riconosce la catena "upper_arm.l" di _TEMPLATE_LIMBS["RIGIFY_DEF"].
    s = re.sub(r"\.\d{3}$", "", s)
    low = s.lower()
    for pref in ("ctrl_", "ctrl.", "def_", "def-", "def.", "mch_", "mch-", "org_", "org-"):
        if low.startswith(pref):
            low = low[len(pref):]
            break
    return low


def _detect_rig_template(arm):
    """Riconosce automaticamente la convenzione dello scheletro."""
    if arm is None or arm.type != 'ARMATURE':
        return "GENERIC"
    nomi = [b.name for b in arm.data.bones]
    if not nomi:
        return "GENERIC"
    norm = {_norm_template_bone(n) for n in nomi}
    if any(n.lower().startswith("mixamorig:") for n in nomi):
        return "MIXAMO"
    if {"leftarm", "leftupleg"}.issubset(norm) or {"rightarm", "rightupleg"}.issubset(norm):
        return "MIXAMO"
    if {"upperarm_l", "thigh_l"}.issubset(norm) or {"pelvis", "spine_01"}.issubset(norm):
        return "UNREAL_MANNEQUIN"
    if any(n.startswith(("DEF-", "DEF_")) for n in nomi):
        return "RIGIFY_DEF"
    if {"upper_arm.l", "thigh.l"}.issubset(norm):
        return "RIGIFY_DEF"
    return "GENERIC"


def _find_template_limb_chains(arm, ctrl_names, template_id):
    """Trova fino a 4 catene di arti (2 o 3 bone, root -> tip) nei controller."""
    if arm is None or not ctrl_names:
        return []
    mappa = {}
    for nome in ctrl_names:
        chiave = _norm_template_bone(nome)
        if chiave not in mappa:
            mappa[chiave] = nome
    patterns = _TEMPLATE_LIMBS.get(template_id)
    if patterns is None:
        patterns = (
            _TEMPLATE_LIMBS["MIXAMO"]
            + _TEMPLATE_LIMBS["UNREAL_MANNEQUIN"]
            + _TEMPLATE_LIMBS["RIGIFY_DEF"]
        )
    catene = []
    usati = set()
    for tupla in patterns:
        trovati = [mappa[k] for k in tupla if k in mappa]
        if len(trovati) < 2 or any(n in usati for n in trovati):
            continue
        # Verifica la gerarchia reale parent-child nella sub-catena IK (primi 2
        # bone): evita IK rotti su bone scollegati o catene non consecutive.
        sub = trovati[:2]
        b_child = arm.data.bones.get(sub[1])
        if b_child is None or b_child.parent is None or b_child.parent.name != sub[0]:
            continue
        catene.append(trovati)
        usati.update(trovati)
    return catene


class CTRLDEF_OT_auto_rig_template(Operator):
    bl_idname = "ctrl_def.auto_rig_template"
    bl_label = tr("op.auto_rig_template")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def description(cls, context, properties):
        return tr("tip.op.auto_rig_template")

    def execute(self, context):
        arm = _resolve_armature(context)
        if arm is None or arm.type != "ARMATURE":
            self.report({'ERROR'}, tr("msg.no_armature"))
            return {'CANCELLED'}
        stg = context.scene.ctrl_def_settings
        tpl = getattr(stg, "rig_template", "AUTO_DETECT")
        if tpl == "AUTO_DETECT":
            tpl = _detect_rig_template(arm)
        # Salva stato UI, oggetto attivo e modalita' per ripristino garantito.
        orig_active = context.view_layer.objects.active
        orig_mode = arm.mode
        orig_state = {
            "source_mode": stg.source_mode,
            "pipeline_mode": stg.pipeline_mode,
            "prefix_def": stg.prefix_def,
            "prefix_ctrl": stg.prefix_ctrl,
            "custom_collection_name": stg.custom_collection_name,
            "parent": stg.parent,
            "mirror": stg.mirror,
            "widget_provider": stg.widget_provider,
            "auto_widgets_on_generate": stg.auto_widgets_on_generate,
            "auto_color_sides": stg.auto_color_sides,
            "bind_constraint_type": stg.bind_constraint_type,
            "bind_space": stg.bind_space,
            "bind_influence": stg.bind_influence,
            "bind_stack_mode": stg.bind_stack_mode,
        }
        ctrl_names = []
        ik_creati = 0
        try:
            _ensure_armature_mode(context, arm, 'EDIT')
            ebones = arm.data.edit_bones
            deform = [eb for eb in ebones if eb.use_deform
                      and not eb.name.startswith(("CTRL_", "MCH_", "ORG_", "IK_"))]
            if not deform:
                deform = [eb for eb in ebones
                          if not eb.name.startswith(("CTRL_", "MCH_", "ORG_", "IK_"))]
            if not deform:
                self.report({'ERROR'}, tr("msg.no_def_bones"))
                return {'CANCELLED'}
            deform_names = [eb.name for eb in deform]
            for eb in ebones:
                eb.select = False
                eb.select_head = False
                eb.select_tail = False
            for eb in deform:
                eb.select = True
                eb.select_head = True
                eb.select_tail = True
            _ensure_armature_mode(context, arm, 'OBJECT')

            # Imposta una configurazione deterministica per il template 1-click.
            stg.pipeline_mode = "DEF_CTRL"
            stg.source_mode = "SELECTED"
            stg.custom_collection_name = ""
            stg.parent = "CHAIN"
            stg.mirror = False
            stg.widget_provider = "BUILTIN"
            stg.auto_widgets_on_generate = True
            stg.auto_color_sides = True
            stg.bind_constraint_type = "COPY_TRANSFORMS"
            stg.bind_space = "WORLD"
            stg.bind_influence = 1.0
            stg.bind_stack_mode = False
            if tpl == "RIGIFY_DEF" and any(b.name.startswith("DEF-") for b in arm.data.bones):
                stg.prefix_def = "DEF-"
                stg.prefix_ctrl = ""
            elif tpl == "RIGIFY_DEF" and any(b.name.startswith("DEF_") for b in arm.data.bones):
                stg.prefix_def = "DEF_"
                stg.prefix_ctrl = ""
            else:
                stg.prefix_ctrl = "CTRL_"

            try:
                res_gen = bpy.ops.ctrl_def.generate()
            except RuntimeError as exc:
                self.report({'ERROR'}, str(exc))
                return {'CANCELLED'}
            if res_gen != {'FINISHED'}:
                return res_gen

            # Assegna i bone deform sorgente alla collection DEF (pulizia rig_score 5.1).
            coll_def = _coll_ensure(arm.data, "DEF")
            for nome_def in deform_names:
                b_def = arm.data.bones.get(nome_def)
                if b_def is not None and coll_def.name not in (c.name for c in b_def.collections):
                    coll_def.assign(b_def)

            reg = _read_registry(arm)
            _apply_native_bindings(arm, reg, stg)

            ctrl_names = [n for n, v in reg.items()
                          if not (isinstance(v, dict) and v.get("role") in ("MCH", "ORG"))]
            catene = _find_template_limb_chains(arm, ctrl_names, tpl)
            for catena in catene:
                sub_chain = catena[:2] if len(catena) >= 3 else catena
                if _add_ik_target_chain(
                        arm, "IK", sub_chain, pole=True,
                        align_world_y=stg.ik_align_world_y,
                        pole_source="BONE"):
                    ik_creati += 1
            if ik_creati > 0:
                bpy.ops.ctrl_def.apply_ik_fk()
            _ensure_armature_mode(context, arm, 'OBJECT')
        finally:
            for k, val in orig_state.items():
                try:
                    setattr(stg, k, val)
                except Exception:
                    pass
            try:
                if orig_mode in ('OBJECT', 'POSE', 'EDIT') and arm.mode != orig_mode:
                    _ensure_armature_mode(context, arm, orig_mode)
                if orig_active is not None and orig_active.name in bpy.data.objects:
                    context.view_layer.objects.active = orig_active
            except Exception:
                pass
        self.report(
            {'INFO'},
            "%s (%s): CTRL=%d, IK=%d" % (
                tr("msg.template_applied"), tpl, len(ctrl_names), ik_creati),
        )
        return {'FINISHED'}


 
 
def _collect_ik_chains(arm, data):
    """Catene di controller registrati vincolate da un constraint IK."""
    chains = []
    seen = set()
    if arm is None or not data:
        return chains
    for pb in arm.pose.bones:
        con = pb.constraints.get("CTRL_DEF_IK")
        if con is None or getattr(con, "type", "") != 'IK':
            continue
        chain_count = getattr(con, "chain_count", 1)
        if not isinstance(chain_count, int) or chain_count < 1:
            chain_count = 1
        if chain_count > 8:
            chain_count = 8
        if pb.name not in data:
            continue
        # Semantica effector (0.6.0+): il constraint sta sulla punta e la
        # catena Blender sale verso i padri. Si ricostruisce radice-prima.
        antenati = []
        cur = pb
        for _ in range(chain_count - 1):
            par = cur.parent
            if par is None:
                break
            if par.name not in data or par.name.startswith("IK_"):
                break
            antenati.append(par.name)
            cur = par
        if antenati:
            chain = list(reversed(antenati)) + [pb.name]
            if tuple(chain) not in seen:
                seen.add(tuple(chain))
                chains.append(chain)
            continue
        # Legacy (<= 0.5.2): constraint sulla radice, la catena scende nei
        # figli come prima.
        chain = [pb.name]
        current = pb
        for _ in range(chain_count - 1):
            next_name = None
            for child_bone in getattr(current.bone, "children", []):
                if (child_bone.name in data and child_bone.name not in chain
                        and not child_bone.name.startswith("IK_")):
                    next_name = child_bone.name
                    break
            if next_name is None:
                for cand in arm.pose.bones:
                    if (cand.bone.parent is current.bone
                            and cand.name in data and cand.name not in chain
                            and not cand.name.startswith("IK_")):
                        next_name = cand.name
                        break
            if next_name is None:
                break
            chain.append(next_name)
            current = arm.pose.bones.get(next_name)
            if current is None:
                break
        if tuple(chain) not in seen:
            seen.add(tuple(chain))
            chains.append(chain)
    if not chains:
        try:
            for catena in _selected_ctrl_chains(arm):
                if not catena:
                    continue
                primi = [arm.pose.bones.get(catena[0])]
                if len(catena) > 1 and catena[-1] != catena[0]:
                    primi.append(arm.pose.bones.get(catena[-1]))
                if not any(pb_c is not None
                           and pb_c.constraints.get("CTRL_DEF_IK") is not None
                           for pb_c in primi):
                    continue
                if tuple(catena) not in seen:
                    seen.add(tuple(catena))
                    chains.append(list(catena))
        except Exception:
            pass
    return chains


def _catene_da_selezione(arm, chains):
    """Catene IK su cui operare, filtrate per selezione (V3, ciclo v1.0.0).

    Snap e bake multi-catena devono agire solo sulle catene scelte
    dall'utente: con due catene IK lo snap o il bake di una non deve toccare
    l'altra. Una catena entra se almeno uno dei suoi bone e' selezionato in
    Pose Mode. Se nessun bone delle catene e' selezionato si restituisce
    l'elenco completo: gli script e i flussi che non gestiscono la selezione
    mantengono il comportamento precedente. Restituisce (catene, filtrato).
    """
    if not chains:
        return chains, False
    selezionate = []
    for catena in chains:
        for nome in catena:
            pb = arm.pose.bones.get(nome)
            if pb is not None and _pose_bone_selected(pb):
                selezionate.append(catena)
                break
    if not selezionate:
        return chains, False
    return selezionate, True


class CTRLDEF_OT_snap_ik_to_fk(Operator):
    bl_idname = "ctrl_def.snap_ik_to_fk"
    bl_label = tr("op.snap_ik_to_fk")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def description(cls, context, properties):
        return tr("tip.op.snap_ik_to_fk")

    def execute(self, context):
        arm = context.active_object
        if arm is None or arm.type != "ARMATURE":
            self.report({'ERROR'}, tr("msg.no_armature"))
            return {'CANCELLED'}
        _ensure_armature_mode(context, arm, 'POSE')
        try:
            _prune_registry(arm)
        except Exception:
            pass
        data = _read_registry(arm)
        if not data:
            self.report({'ERROR'}, tr("msg.no_registered"))
            return {'CANCELLED'}
        context.view_layer.update()
        dg = context.evaluated_depsgraph_get()
        dg.update()
        arm_eval = arm.evaluated_get(dg)
        chains = _collect_ik_chains(arm, data)
        if not chains:
            self.report({'ERROR'}, tr("msg.no_ik_chain"))
            return {'CANCELLED'}
        # V3: si allineano solo le catene selezionate; senza selezione valgono
        # tutte (comportamento precedente per script e flussi vecchi).
        chains, _ = _catene_da_selezione(arm, chains)
        visual_matrix = {}
        parent_visual_matrix = {}
        for chain in chains:
            for name in chain:
                if name not in visual_matrix:
                    pb_eval = arm_eval.pose.bones.get(name)
                    if pb_eval is not None:
                        visual_matrix[name] = pb_eval.matrix.copy()
                pb = arm.pose.bones.get(name)
                if pb is None:
                    continue
                parent = pb.parent
                if parent is not None and parent.name not in parent_visual_matrix:
                    if parent.name in arm_eval.pose.bones:
                        parent_visual_matrix[parent.name] = (
                            arm_eval.pose.bones[parent.name].matrix.copy())
                    else:
                        parent_visual_matrix[parent.name] = parent.matrix.copy()
        total = 0
        for chain in chains:
            for name in chain:
                pb = arm.pose.bones.get(name)
                if pb is None or name not in visual_matrix:
                    continue
                target = visual_matrix[name]
                parent = pb.parent
                if parent is None:
                    rest_local = pb.bone.matrix_local.copy()
                    pm = None
                else:
                    rest_local = (parent.bone.matrix_local.inverted()
                                  @ pb.bone.matrix_local)
                    pm = parent_visual_matrix.get(parent.name)
                if pm is None:
                    basis = rest_local.inverted() @ target
                else:
                    basis = rest_local.inverted() @ pm.inverted() @ target
                pb.matrix_basis = basis
                total += 1
        context.view_layer.update()
        try:
            dg2 = context.evaluated_depsgraph_get()
            dg2.update()
        except Exception:
            pass
        self.report({'INFO'}, tr("msg.ik_created") + ": " + str(total))
        return {'FINISHED'}


class CTRLDEF_OT_snap_fk_to_ik(Operator):
    """Sposta il target IK (e il pole) sulla punta della catena posata in FK."""
    bl_idname = "ctrl_def.snap_fk_to_ik"
    bl_label = tr("op.snap_fk_to_ik")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def description(cls, context, properties):
        return tr("tip.op.snap_fk_to_ik")

    def execute(self, context):
        arm = context.active_object
        if arm is None or arm.type != "ARMATURE":
            self.report({'ERROR'}, tr("msg.no_armature"))
            return {'CANCELLED'}
        _ensure_armature_mode(context, arm, 'POSE')
        try:
            _prune_registry(arm)
        except Exception:
            pass
        data = _read_registry(arm)
        if not data:
            self.report({'ERROR'}, tr("msg.no_registered"))
            return {'CANCELLED'}
        chains = _collect_ik_chains(arm, data)
        if not chains:
            self.report({'ERROR'}, tr("msg.no_ik_chain"))
            return {'CANCELLED'}
        # V3: si spostano i target solo delle catene selezionate; senza
        # selezione valgono tutte (comportamento precedente).
        chains, _ = _catene_da_selezione(arm, chains)
        mutati = []
        for chain in chains:
            # Il constraint IK sta sulla punta (0.6.0+); sui rig legacy
            # (<= 0.5.2) sta sulla radice: si cerca lungo tutta la catena.
            con = None
            for nome_con in chain:
                pb_con = arm.pose.bones.get(nome_con)
                if pb_con is None:
                    continue
                cand = pb_con.constraints.get("CTRL_DEF_IK")
                if cand is not None and getattr(cand, "type", "") == 'IK':
                    con = cand
                    break
            if con is None:
                continue
            mutati.append((chain, con))
        if not mutati:
            self.report({'ERROR'}, tr("msg.no_ik_chain"))
            return {'CANCELLED'}
        # Fase 1: muta i vincoli IK, valuta la posa FK corrente della punta.
        for _, con in mutati:
            try:
                con.mute = True
            except Exception:
                pass
        context.view_layer.update()
        try:
            dg = context.evaluated_depsgraph_get()
            dg.update()
            arm_eval = arm.evaluated_get(dg)
        except Exception:
            arm_eval = arm

        def _sposta_target(nome_sub, punto_pose):
            """Sposta la head del bone target nel punto (spazio posa/armatura).

            I target IK creati da add_ik sono senza parent, quindi il pattern
            gia' usato da set_ik_target_space (basis = rest^-1 @ pose_desiderata)
            e' esatto: l'orientamento del target resta quello attuale, cambia
            solo la posizione della head.
            """
            tb = arm.pose.bones.get(nome_sub)
            bone = arm.data.bones.get(nome_sub)
            if tb is None or bone is None:
                return False
            cur = None
            try:
                cur = arm_eval.pose.bones[nome_sub].matrix.copy()
            except Exception:
                cur = tb.matrix.copy()
            spostata = Matrix.Translation(punto_pose - cur.translation) @ cur
            if bone.parent is not None:
                rest_rel = bone.parent.matrix_local.inverted() @ bone.matrix_local
                try:
                    pm = arm_eval.pose.bones[bone.parent.name].matrix.copy()
                except Exception:
                    pm = arm.pose.bones[bone.parent.name].matrix.copy()
                tb.matrix_basis = rest_rel.inverted() @ pm.inverted() @ spostata
            else:
                tb.matrix_basis = bone.matrix_local.inverted() @ spostata
            return True

        total = 0
        for chain, con in mutati:
            tip_name = chain[-1]
            pb_tip_eval = arm_eval.pose.bones.get(tip_name)
            pb_tip = arm.pose.bones.get(tip_name)
            if pb_tip_eval is None or pb_tip is None:
                continue
            # Il constraint mira la head del subtarget: il punto di mira e' la
            # tail della punta della catena (come in _add_ik_target_chain).
            lunghezza = pb_tip.bone.length
            punta = (pb_tip_eval.matrix @ Vector((0.0, max(lunghezza, 1e-6), 0.0)))
            if _sposta_target(getattr(con, "subtarget", ""), punta):
                total += 1
            # Pole: riproiettato lungo il piano di piega della posa FK, stessa
            # distanza dallo snodo. Se la catena e' dritta si lascia dov'e'.
            pole_sub = getattr(con, "pole_subtarget", "")
            if pole_sub and len(chain) >= 2:
                pb_mid_eval = arm_eval.pose.bones.get(chain[1])
                pb_base_eval = arm_eval.pose.bones.get(chain[0])
                if pb_mid_eval is not None and pb_base_eval is not None:
                    base_h = pb_base_eval.matrix.translation
                    mid_h = pb_mid_eval.matrix.translation
                    asse = punta - base_h
                    if asse.length_squared > 1e-10:
                        t = (mid_h - base_h).dot(asse) / asse.length_squared
                        proj = base_h + asse * t
                        piega = mid_h - proj
                        if piega.length > 1e-6:
                            pb_pole_eval = arm_eval.pose.bones.get(pole_sub)
                            pb_pole = arm.pose.bones.get(pole_sub)
                            if pb_pole_eval is not None and pb_pole is not None:
                                dist = (pb_pole_eval.matrix.translation - mid_h).length
                                if dist < 1e-4:
                                    dist = max(0.25, 1.5 * max(pb_mid_eval.bone.length, 0.1))
                                _sposta_target(pole_sub, mid_h + piega.normalized() * dist)
        # Fase 2: riattiva i vincoli e rivaluta.
        for _, con in mutati:
            try:
                con.mute = False
            except Exception:
                pass
        context.view_layer.update()
        try:
            dg2 = context.evaluated_depsgraph_get()
            dg2.update()
        except Exception:
            pass
        self.report({'INFO'}, tr("msg.ik_created") + ": " + str(total))
        return {'FINISHED'}


def _remap_armature_by_name(name):
    if not name:
        return None
    try:
        obj = bpy.data.objects.get(name)
    except Exception:
        return None
    if obj is None or getattr(obj, "type", None) != "ARMATURE":
        return None
    return obj


def _remap_registry_def_to_ctrl(data):
    out = {}
    if not isinstance(data, dict):
        return out
    for ctrl_name, voce in data.items():
        def_name = voce.get("def", "") if isinstance(voce, dict) else ""
        if def_name and def_name not in out:
            out[def_name] = ctrl_name
    return out


def _remap_shared_defs(src_data, dst_data):
    src_defs = set(_remap_registry_def_to_ctrl(src_data).keys())
    dst_defs = set(_remap_registry_def_to_ctrl(dst_data).keys())
    return sorted(src_defs & dst_defs)


def _remap_pose_depth(pbone):
    depth = 0
    cur = getattr(pbone, "parent", None)
    while cur is not None:
        depth += 1
        cur = getattr(cur, "parent", None)
    return depth


def _remap_resolve_context(context, source_name, target_name):
    """Risolve sorgente/destinazione dai selezionati quando i nomi non sono dati."""
    dst_obj = _remap_armature_by_name(target_name)
    src_obj = _remap_armature_by_name(source_name)
    if dst_obj is None and context is not None:
        dst_obj = _resolve_armature(context)
    if src_obj is None and context is not None:
        selezionati = [o for o in (getattr(context, "selected_objects", ()) or ())
                       if getattr(o, "type", None) == "ARMATURE" and o != dst_obj]
        if len(selezionati) == 1:
            src_obj = selezionati[0]
        elif selezionati:
            con_reg = [o for o in selezionati if _read_registry(o)]
            src_obj = con_reg[0] if con_reg else selezionati[0]
    return src_obj, dst_obj


class CTRLDEF_OT_remap(Operator):
    bl_idname = "ctrl_def.remap"
    bl_label = tr("op.remap")
    bl_options = {'REGISTER', 'UNDO'}

    source_armature: StringProperty(name="Source Armature", default="")
    target_armature: StringProperty(name="Target Armature", default="")

    @classmethod
    def description(cls, context, properties):
        return tr("tip.op.remap")

    def invoke(self, context, event):
        src_obj, dst_obj = _remap_resolve_context(
            context, self.source_armature, self.target_armature)
        if dst_obj is not None and not self.target_armature:
            self.target_armature = dst_obj.name
        if src_obj is not None and not self.source_armature:
            self.source_armature = src_obj.name
        if src_obj is not None and dst_obj is not None and src_obj != dst_obj:
            return self.execute(context)
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        src_obj, dst_obj = _remap_resolve_context(
            context, self.source_armature, self.target_armature)
        if src_obj is None or dst_obj is None:
            self.report({'ERROR'}, tr("msg.no_armature"))
            return {'CANCELLED'}
        if src_obj == dst_obj:
            self.report({'ERROR'}, tr("msg.no_armature"))
            return {'CANCELLED'}
        try:
            _prune_registry(src_obj)
        except Exception:
            pass
        try:
            _prune_registry(dst_obj)
        except Exception:
            pass
        src_data = _read_registry(src_obj)
        dst_data = _read_registry(dst_obj)
        if not src_data or not dst_data:
            self.report({'ERROR'}, tr("msg.no_registered"))
            return {'CANCELLED'}
        src_def_to_ctrl = _remap_registry_def_to_ctrl(src_data)
        dst_def_to_ctrl = _remap_registry_def_to_ctrl(dst_data)
        shared_defs = _remap_shared_defs(src_data, dst_data)
        if not shared_defs:
            self.report({'ERROR'}, tr("msg.no_registered"))
            return {'CANCELLED'}
        _ensure_armature_mode(context, src_obj, 'POSE')
        try:
            context.view_layer.update()
        except Exception:
            pass
        src_world_by_dst = {}
        try:
            dg = context.evaluated_depsgraph_get()
            dg.update()
            src_eval = src_obj.evaluated_get(dg)
            for def_name in shared_defs:
                sc = src_def_to_ctrl.get(def_name)
                dc = dst_def_to_ctrl.get(def_name)
                if sc is None or dc is None:
                    continue
                pb_src = src_eval.pose.bones.get(sc)
                if pb_src is not None:
                    src_world_by_dst[dc] = pb_src.matrix.copy()
        except Exception:
            self.report({'ERROR'}, tr("msg.no_registered"))
            return {'CANCELLED'}
        if not src_world_by_dst:
            self.report({'ERROR'}, tr("msg.no_registered"))
            return {'CANCELLED'}
        _ensure_armature_mode(context, dst_obj, 'POSE')
        try:
            context.view_layer.update()
        except Exception:
            pass
        dst_ctrls = sorted(src_world_by_dst.keys(),
                           key=lambda n: _remap_pose_depth(dst_obj.pose.bones[n])
                           if dst_obj.pose.bones.get(n) is not None else 0)
        total = 0
        for name in dst_ctrls:
            pb = dst_obj.pose.bones.get(name)
            if pb is None:
                continue
            desired = src_world_by_dst.get(name)
            if desired is None:
                continue
            parent = pb.parent
            if parent is None:
                rest_local = pb.bone.matrix_local.copy()
                pm = None
            else:
                try:
                    rest_local = (parent.bone.matrix_local.inverted()
                                  @ pb.bone.matrix_local)
                except Exception:
                    rest_local = pb.bone.matrix_local.copy()
                pm = parent.matrix.copy()
            try:
                if pm is None:
                    basis = rest_local.inverted() @ desired
                else:
                    basis = rest_local.inverted() @ pm.inverted() @ desired
                pb.matrix_basis = basis
                total += 1
            except Exception:
                continue
            try:
                context.view_layer.update()
            except Exception:
                pass
        try:
            dg2 = context.evaluated_depsgraph_get()
            dg2.update()
        except Exception:
            pass
        if total == 0:
            self.report({'WARNING'}, tr("msg.remap_done") + ": " + str(total))
            return {'CANCELLED'}
        self.report({'INFO'}, tr("msg.remap_done") + ": " + str(total))
        return {'FINISHED'}


class CTRLDEF_OT_bake_ik_to_fk(Operator):
    bl_idname = "ctrl_def.bake_ik_to_fk"
    bl_label = tr("op.bake_ik_to_fk")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def description(cls, context, properties):
        return tr("tip.op.bake_ik_to_fk")

    def execute(self, context):
        arm = context.active_object
        if arm is None or arm.type != "ARMATURE":
            self.report({'ERROR'}, tr("msg.no_armature"))
            return {'CANCELLED'}
        _ensure_armature_mode(context, arm, 'POSE')
        try:
            _prune_registry(arm)
        except Exception:
            pass
        data = _read_registry(arm)
        if not data:
            self.report({'ERROR'}, tr("msg.no_registered"))
            return {'CANCELLED'}
        context.view_layer.update()
        chains = _collect_ik_chains(arm, data)
        if not chains:
            self.report({'ERROR'}, tr("msg.no_ik_chain"))
            return {'CANCELLED'}
        # V3 (bake totale): si cuociono tutte le catene selezionate in un
        # colpo; senza selezione valgono tutte (comportamento precedente).
        chains, _ = _catene_da_selezione(arm, chains)
        # Selezione originale da ripristinare a fine operazione (anche in
        # caso di bake fallito): l'operatore deseleziona tutto per il bake
        # NLA e non deve lasciare la selezione dell'utente distrutta.
        selezione_pre = {}
        try:
            for pb in arm.pose.bones:
                selezione_pre[pb.name] = _pose_bone_selected(pb)
        except Exception as exc:
            # Fallback esplicito: senza snapshot la selezione non viene
            # ripristinata, il bake prosegue comunque.
            selezione_pre = {}
            self.report({'WARNING'},
                        'Snapshot selezione non disponibile prima del bake: %s' % exc)

        # Seleziona i controller delle catene IK per il bake NLA.
        try:
            for pb in arm.pose.bones:
                _set_pose_bone_selected(pb, False)
        except Exception as exc:
            self.report({'WARNING'}, 'Impossibile deselezionare i pose bone prima del bake: %s' % exc)
            return {'CANCELLED'}
        try:
            for chain in chains:
                for name in chain:
                    pb = arm.pose.bones.get(name)
                    if pb is not None:
                        _set_pose_bone_selected(pb, True)
        except Exception as exc:
            self.report({'WARNING'}, 'Impossibile selezionare il pose bone per il bake: %s' % exc)
            return {'CANCELLED'}

        scene = context.scene
        frame_start = getattr(scene, "frame_start", 1)
        frame_end = getattr(scene, "frame_end", frame_start)
        if not isinstance(frame_start, int):
            try:
                frame_start = int(frame_start)
            except (TypeError, ValueError):
                frame_start = 1
        if not isinstance(frame_end, int):
            try:
                frame_end = int(frame_end)
            except (TypeError, ValueError):
                frame_end = frame_start
        if frame_end < frame_start:
            frame_end = frame_start

        window = getattr(context, "window", None)
        if window is None and getattr(bpy.context, "window", None) is not None:
            window = bpy.context.window
        area = None
        if window is not None:
            aree = getattr(window.screen, "areas", [])
            for tipo in ("NLA_EDITOR", "DOPESHEET_EDITOR", "TIMELINE", "VIEW_3D"):
                for cand in aree:
                    if getattr(cand, "type", None) == tipo:
                        area = cand
                        break
                if area is not None:
                    break
            if area is None and aree:
                area = aree[0]
        region = None
        if area is not None:
            for reg in getattr(area, "regions", []):
                if getattr(reg, "type", None) == 'WINDOW':
                    region = reg
                    break
            if region is None and area.regions:
                region = area.regions[0]

        bake_ok = False
        try:
            override = {}
            if window is not None:
                override["window"] = window
            if area is not None:
                override["area"] = area
            if region is not None:
                override["region"] = region
            override["object"] = arm
            override["active_object"] = arm
            with context.temp_override(**override):
                res = bpy.ops.nla.bake(
                    frame_start=frame_start,
                    frame_end=frame_end,
                    step=1,
                    only_selected=True,
                    visual_keying=True,
                    clear_constraints=False,
                    clear_parents=False,
                    use_current_action=False,
                    clean_curves=False,
                    bake_types={'POSE'},
                )
            if isinstance(res, set) and 'FINISHED' in res:
                bake_ok = True
        except Exception:
            bake_ok = False

        if not bake_ok:
            # Bake fallito: i constraint IK restano (non si perde la posa IK)
            # e si ripristina la selezione prima di annullare l'operazione.
            try:
                for pb in arm.pose.bones:
                    _set_pose_bone_selected(pb, False)
                for nome, stato in selezione_pre.items():
                    pb = arm.pose.bones.get(nome)
                    if pb is not None:
                        _set_pose_bone_selected(pb, stato)
            except Exception as exc:
                self.report({'WARNING'},
                            'Ripristino selezione non riuscito: %s' % exc)
            self.report({'WARNING'}, "Bake IK->FK non riuscito: constraint IK mantenuti")
            return {'CANCELLED'}

        # Rimozione del constraint IK preservando la posa baked sui controller FK
        try:
            for chain in chains:
                if not chain:
                    continue
                # Il constraint sta sulla punta (0.6.0+), sulla radice nei rig
                # legacy (<= 0.5.2): si cerca lungo tutta la catena.
                for nome_con in chain:
                    pb = arm.pose.bones.get(nome_con)
                    if pb is None:
                        continue
                    con = pb.constraints.get("CTRL_DEF_IK")
                    if con is None:
                        continue
                    percorso = 'pose.bones["%s"].constraints["%s"].influence' % (
                        pb.name, con.name)
                    try:
                        pb.constraints.remove(con)
                    except Exception:
                        try:
                            # Fallback esplicito: rimozione per indice
                            for idx, c in enumerate(list(pb.constraints)):
                                if getattr(c, "name", "") == "CTRL_DEF_IK":
                                    pb.constraints.remove(c)
                        except Exception:
                            pass
                    # V3: il driver dello switch IK/FK puntava al constraint
                    # rimosso: senza questa pulizia resta un fcurve orfano
                    # sull'armatura e i rig_check segnalano driver fantasma.
                    _rig_check_remove_driver(arm, percorso)
        except Exception:
            pass

        # Deselezione e ripristino della selezione precedente al bake
        try:
            for pb in arm.pose.bones:
                _set_pose_bone_selected(pb, False)
            for nome, stato in selezione_pre.items():
                pb = arm.pose.bones.get(nome)
                if pb is not None:
                    _set_pose_bone_selected(pb, stato)
        except Exception:
            pass

        context.view_layer.update()
        try:
            dg = context.evaluated_depsgraph_get()
            dg.update()
        except Exception:
            pass

        self.report({'INFO'}, tr("msg.bake_chains") + ": " + str(len(chains)))
        return {'FINISHED'}


# Registrazione autonoma: garantisce la disponibilita' dell'operatore anche
# quando i moduli di registrazione (main/__init__) non lo elencano esplicitamente.
try:
    import bpy as _bpy_reg
    if not getattr(CTRLDEF_OT_bake_ik_to_fk, "is_registered", False):
        _bpy_reg.utils.register_class(CTRLDEF_OT_bake_ik_to_fk)
except Exception:
    pass
# ===========================================================================
# Manifest strutturale + Diff (M3)
# ===========================================================================

def _manifest_collect_registry(arm):
    try:
        from .ctrl_def_registry import _read_registry
        return _read_registry(arm)
    except Exception:
        return {}


def _manifest_collect_hierarchy(arm):
    out = {}
    try:
        for b in arm.data.bones:
            out[b.name] = (b.parent.name if b.parent else None)
    except Exception:
        pass
    return out


def _manifest_collect_constraints(arm):
    out = {}
    try:
        for pb in arm.pose.bones:
            cons = []
            for c in pb.constraints:
                cons.append({
                    "type": getattr(c, "type", ""),
                    "name": getattr(c, "name", ""),
                    "subtarget": getattr(c, "subtarget", ""),
                    "target": getattr(getattr(c, "target", None), "name", None),
                    "influence": getattr(c, "influence", None),
                })
            out[pb.name] = sorted(cons, key=lambda x: (x.get("name", ""), x.get("type", "")))
    except Exception:
        pass
    try:
        for b in arm.data.bones:
            out.setdefault(b.name, [])
    except Exception:
        pass
    return out


def _manifest_collect_ik(arm):
    out = []
    try:
        for pb in arm.pose.bones:
            for c in pb.constraints:
                if getattr(c, "type", "") == "IK":
                    out.append({
                        "bone": pb.name,
                        "target": getattr(getattr(c, "target", None), "name", None),
                        "subtarget": getattr(c, "subtarget", ""),
                        "chain_count": getattr(c, "chain_count", None),
                        "pole_target": getattr(getattr(c, "pole_target", None), "name", None),
                        "pole_subtarget": getattr(c, "pole_subtarget", ""),
                    })
    except Exception:
        pass
    out.sort(key=lambda x: (x.get("bone", ""), x.get("subtarget", "")))
    return out


def _manifest_collect_deform(arm):
    out = {}
    try:
        for b in arm.data.bones:
            out[b.name] = bool(getattr(b, "use_deform", False))
    except Exception:
        pass
    return out


def _manifest_collect(arm):
    return {
        "registry": _manifest_collect_registry(arm),
        "hierarchy": _manifest_collect_hierarchy(arm),
        "constraints": _manifest_collect_constraints(arm),
        "ik": _manifest_collect_ik(arm),
        "deform": _manifest_collect_deform(arm),
    }


def _manifest_compare(old, new):
    diff = {"added": [], "removed": [], "changed": []}
    old_reg = (old or {}).get("registry", {}) or {}
    new_reg = (new or {}).get("registry", {}) or {}
    for k in new_reg:
        if k not in old_reg:
            diff["added"].append(k)
        elif old_reg.get(k) != new_reg.get(k):
            diff["changed"].append(k)
    for k in old_reg:
        if k not in new_reg:
            diff["removed"].append(k)
    for cat in ("hierarchy", "constraints", "ik", "deform"):
        if (old or {}).get(cat) != (new or {}).get(cat):
            diff["changed"].append(cat)
    for key in ("added", "removed", "changed"):
        diff[key] = sorted(set(diff[key]))
    if not diff["added"] and not diff["removed"] and not diff["changed"]:
        return {}
    return {k: v for k, v in diff.items() if v}


_MANIFEST_DIFF_KEYS = ("_ctrl_def_last_manifest_diff", "_ctrl_def_manifest_diff",
                       "ctrl_def_manifest_diff", "_ctrl_def_last_diff")


def _manifest_store(arm, diff):
    """Memorizza il diff del manifest sull'armatura.

    Restituisce True solo se almeno una chiave e' stata scritta con successo:
    in caso di fallimento della serializzazione JSON o della scrittura delle
    proprieta' custom non maschera l'errore con un True fittizio.
    """
    if arm is None:
        return False
    try:
        payload = diff if isinstance(diff, str) else json.dumps(
            diff, sort_keys=True, ensure_ascii=False)
    except (TypeError, ValueError):
        return False
    stored = False
    for key in _MANIFEST_DIFF_KEYS:
        try:
            arm[key] = payload
            stored = True
        except Exception:
            # Tentativo sulla chiave successiva; l'esito finale riflette il reale.
            continue
    return stored


class CTRLDEF_OT_manifest(Operator):
    bl_idname = "ctrl_def.manifest"
    bl_label = tr("op.manifest")
    bl_options = {'REGISTER'}

    filepath: StringProperty(default="", subtype='FILE_PATH')
    filter_glob: StringProperty(default="*.json", options={'HIDDEN'})

    def invoke(self, context, event):
        if not self.filepath:
            self.filepath = "//ctrl_def_manifest.json"
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        arm = context.active_object
        if arm is None or getattr(arm, "type", None) != "ARMATURE":
            for o in getattr(context, "selected_objects", []) or []:
                if getattr(o, "type", None) == "ARMATURE":
                    arm = o
                    break
        if arm is None or getattr(arm, "type", None) != "ARMATURE":
            self.report({'ERROR'}, "No armature")
            return {'CANCELLED'}
        snap = _manifest_collect(arm)
        try:
            with open(self.filepath, "w", encoding="utf-8") as f:
                json.dump(snap, f, indent=2, sort_keys=True, ensure_ascii=False)
        except (OSError, TypeError) as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


class CTRLDEF_OT_manifest_diff(Operator):
    bl_idname = "ctrl_def.manifest_diff"
    bl_label = tr("op.manifest_diff")
    bl_options = {'REGISTER'}

    filepath: StringProperty(default="", subtype='FILE_PATH')
    baseline: StringProperty(default="", subtype='FILE_PATH')
    filter_glob: StringProperty(default="*.json", options={'HIDDEN'})

    def invoke(self, context, event):
        if not self.filepath:
            self.filepath = "//ctrl_def_manifest_new.json"
        if not self.baseline:
            self.baseline = "//ctrl_def_manifest.json"
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def draw(self, context):
        self.layout.prop(self, "baseline")

    def execute(self, context):
        arm = context.active_object
        if arm is None or getattr(arm, "type", None) != "ARMATURE":
            for o in getattr(context, "selected_objects", []) or []:
                if getattr(o, "type", None) == "ARMATURE":
                    arm = o
                    break
        if arm is None or getattr(arm, "type", None) != "ARMATURE":
            self.report({'ERROR'}, "No armature")
            return {'CANCELLED'}
        snap = _manifest_collect(arm)
        # Legge la baseline prima di toccare il percorso di output: quando
        # filepath e baseline puntano allo stesso file, scrivere prima
        # sovrascriverebbe il riferimento e il diff risulterebbe sempre vuoto.
        try:
            with open(self.baseline, "r", encoding="utf-8") as f:
                base = json.load(f)
        except (OSError, ValueError) as exc:
            # WARNING e non ERROR: con ERROR Blender trasforma il CANCELLED
            # restituito in un RuntimeError per il chiamante.
            self.report({'WARNING'}, "Baseline unreadable, nothing written: {}".format(exc))
            return {'CANCELLED'}
        diff = _manifest_compare(base, snap)
        try:
            with open(self.filepath, "w", encoding="utf-8") as f:
                json.dump(snap, f, indent=2, sort_keys=True, ensure_ascii=False)
        except (OSError, TypeError) as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        if not _manifest_store(arm, diff):
            self.report({'WARNING'}, "manifest store failed")
            return {'CANCELLED'}
        return {'FINISHED'}


class CTRLDEF_OT_auto_collection(Operator):
    bl_idname = "ctrl_def.auto_collection"
    bl_label = tr("op.auto_collection")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def description(cls, context, properties):
        return tr("tip.op.auto_collection")

    def execute(self, context):
        arm = context.active_object
        if arm is None:
            for o in getattr(context, "selected_objects", []) or []:
                if getattr(o, "type", None) == "ARMATURE":
                    arm = o
                    break
        if arm is None or getattr(arm, "type", None) != "ARMATURE":
            self.report({'ERROR'}, tr("msg.no_armature"))
            return {'CANCELLED'}
        if arm.mode != 'OBJECT':
            try:
                bpy.ops.object.mode_set(mode='OBJECT')
            except Exception as exc:
                self.report({'WARNING'}, 'Failed to switch to OBJECT mode: %s' % exc)
                return {'CANCELLED'}
        stg = getattr(context.scene, "ctrl_def_settings", None)
        prefix_def = getattr(stg, "prefix_def", "DEF_") or "DEF_"
        data = _read_registry(arm)
        colls = {nome: _coll_ensure(arm.data, nome)
                 for nome in _MANAGED_COLLECTIONS}
        registrati = set(data.keys()) if data else set()
        for bone in arm.data.bones:
            target = _coll_target(bone.name, prefix_def, registrati, data)
            if target is None:
                continue
            _coll_assign_target(colls[target], bone)
        # Le collection gestite rimaste vuote farebbero fallire rig_score 5.1:
        # si eliminano MCH/ORG/IK solo se non hanno ricevuto nessun bone.
        # CTRLS e DEF restano perche' sono le destinazioni principali.
        for nome in ("MCH", "ORG", "IK"):
            coll = arm.data.collections.get(nome)
            if coll is not None and len(list(coll.bones)) == 0:
                arm.data.collections.remove(coll)
        self.report({'INFO'}, tr("msg.auto_collection"))
        return {'FINISHED'}


# ===========================================================================
# Character Picker automatico (M7)
# ===========================================================================
# Keyword per radice: il primo gruppo che combacia vince, quindi i distretti
# specifici (faccia, arti) precedono la colonna. Il lato .L/.R non conta:
# la controparte specchiata finisce nello stesso gruppo per costruzione.
_CP_KEYWORDS = (
    ("Faccia", ("jaw", "eye", "brow", "lip", "tongue", "teeth", "ear",
                "nose", "cheek", "head", "testa", "bocca", "occhio",
                "mascella", "lingua", "orecchio", "naso", "guancia",
                "sopracciglio", "palpebra")),
    ("Braccia", ("arm", "forearm", "hand", "upperarm", "lowerarm", "shoulder",
                 "clavicle", "wrist", "elbow", "finger", "thumb", "palm",
                 "braccio", "mano", "ala", "wing", "spalla", "dito")),
    ("Gambe", ("thigh", "shin", "calf", "foot", "toe", "leg", "knee",
               "ankle", "hip", "gamba", "coscia", "polpaccio", "piede",
               "anca", "ginocchio", "caviglia")),
    ("Spine", ("spine", "chest", "neck", "pelvis", "torso", "hips",
               "collo", "bacino", "schiena", "coda", "tail")),
)


def _cp_ensure_collection(arm_data, nome):
    """Restituisce la Bone Collection col nome richiesto, creandola se assente."""
    return _coll_ensure(arm_data, nome)


def _cp_root(nome):
    """Radice del bone, senza lato .L/.R ne' suffisso _pole."""
    base = str(nome).lower()
    if base.endswith("_pole"):
        base = base[:-len("_pole")]
    if base.endswith((".l", ".r")):
        base = base[:-2]
    return base


def _cp_tokens(nome):
    """Token della radice del bone, senza lato .L/.R ne' suffisso _pole."""
    return [tok for tok in _cp_root(nome).replace("-", "_").replace(".", "_").split("_") if tok]


def _cp_classify(nome):
    """Classifica un controller nel gruppo del picker tramite radice e keyword.

    Restituisce il nome del gruppo oppure None se nessuna keyword combacia;
    il chiamante applica il fallback gerarchico. Target e pole IK vengono
    riconosciuti dal suffisso _pole, dal suffisso _ik/.ik e dal prefisso IK_
    prima delle keyword anatomiche.
    """
    low = str(nome).lower()
    if low.endswith("_pole"):
        return "Pole"
    radice = _cp_root(nome)
    if radice.endswith(("_ik", ".ik")) or radice.startswith("ik_"):
        return "IK"
    tokens = _cp_tokens(nome)
    if "root" in tokens or "radice" in tokens:
        return "Root"
    for gruppo, chiavi in _CP_KEYWORDS:
        for tok in tokens:
            if tok in chiavi:
                return gruppo
    return None


def _cp_assign(bone, collection):
    """Assegna il bone alla collection se non ne fa gia' parte. Idempotente."""
    if collection.name in (c.name for c in bone.collections):
        return 0
    collection.assign(bone)
    return 1


def character_picker(arm_obj):
    """Pubblica il mapping gruppo -> controller nelle Bone Collection.

    Crea (o riusa, senza duplicare) le collection Root, Spine, Braccia,
    Gambe, Faccia, IK e Pole e vi assegna i bone non-DEF secondo radice e
    keyword del nome, con i lati .L/.R nello stesso gruppo. Rientra
    {'FINISHED'} oppure {'CANCELLED'} se l'armatura non e' valida. E'
    idempotente: un secondo richiamo non crea collection ne' assegnazioni
    doppie e rimuove solo i bone finiti in un gruppo sbagliato.
    """
    if arm_obj is None or getattr(arm_obj, "type", None) != "ARMATURE":
        return {'CANCELLED'}
    arm_data = getattr(arm_obj, "data", None)
    if arm_data is None:
        return {'CANCELLED'}
    stg = getattr(bpy.context.scene, "ctrl_def_settings", None)
    prefix_def = getattr(stg, "prefix_def", "DEF_") or "DEF_"
    collections = {nome: _cp_ensure_collection(arm_data, nome)
                   for nome in _CP_GRUPPI}

    # Prima passata: classificazione per nome. I bone DEF e i livelli
    # meccanici (MCH/ORG) restano fuori dal picker: sono invisibili ai
    # controlli dell'animatore.
    assegnazioni = {}
    for bone in arm_data.bones:
        if _is_def_bone(bone, prefix_def):
            continue
        if bone.name.startswith(("MCH_", "ORG_")):
            continue
        gruppo = _cp_classify(bone.name)
        if gruppo is None:
            # Fallback deterministico: eredita il gruppo del primo genitore
            # classificato, altrimenti Root per le radici e Spine per il resto.
            gruppo = "Spine"
            genitore = bone.parent
            while genitore is not None:
                trovato = assegnazioni.get(genitore.name)
                if trovato is not None:
                    gruppo = trovato
                    break
                genitore = genitore.parent
            else:
                if bone.parent is None:
                    gruppo = "Root"
        assegnazioni[bone.name] = gruppo

    # Seconda passata: applica il mapping e toglie il bone dai gruppi del
    # picker sbagliati, lasciando intatte le collection esterne (CTRLS, DEF).
    for nome, gruppo in assegnazioni.items():
        bone = arm_data.bones.get(nome)
        if bone is None:
            continue
        for altro, collection in collections.items():
            if altro == gruppo:
                _cp_assign(bone, collection)
            elif collection.name in (c.name for c in bone.collections):
                collection.unassign(bone)
    return {'FINISHED'}


class CTRLDEF_OT_character_picker(Operator):
    bl_idname = "ctrl_def.character_picker"
    bl_label = tr("op.character_picker")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def description(cls, context, properties):
        return tr("tip.op.character_picker")

    def execute(self, context):
        arm = context.active_object
        if arm is None or getattr(arm, "type", None) != "ARMATURE":
            for o in getattr(context, "selected_objects", []) or []:
                if getattr(o, "type", None) == "ARMATURE":
                    arm = o
                    break
        if arm is None or getattr(arm, "type", None) != "ARMATURE":
            self.report({'ERROR'}, tr("msg.no_armature"))
            return {'CANCELLED'}
        if character_picker(arm) == {'CANCELLED'}:
            self.report({'ERROR'}, tr("msg.no_armature"))
            return {'CANCELLED'}
        self.report({'INFO'}, tr("msg.character_picker"))
        return {'FINISHED'}


# ===========================================================================
# Handoff Animatore (M5)
# ===========================================================================
_HANDOFF_SNAPSHOT_KEY = "_ctrl_def_handoff_snapshot"
_HANDOFF_COLL_NOMI = ("CTRLS", "IK", "DEF", "MCH", "ORG")


def _handoff_snapshot_stato(arm):
    if arm is None:
        return None
    esistente = None
    try:
        esistente = arm.get(_HANDOFF_SNAPSHOT_KEY)
    except Exception:
        esistente = None
    if esistente is not None:
        try:
            return json.loads(esistente if isinstance(esistente, str) else str(esistente))
        except Exception:
            esistente = None
    vis = {}
    for cn in _HANDOFF_COLL_NOMI:
        coll = arm.data.collections.get(cn)
        if coll is not None:
            vis[cn] = bool(getattr(coll, "is_visible", True))
    lock = {}
    for cn in ("MCH", "ORG"):
        coll = arm.data.collections.get(cn)
        if coll is None:
            continue
        for b in coll.bones:
            pb = arm.pose.bones.get(b.name)
            if pb is None:
                continue
            lock[b.name] = {
                "lock_location": list(getattr(pb, "lock_location", (False, False, False))),
                "lock_rotation": list(getattr(pb, "lock_rotation", (False, False, False))),
                "lock_rotation_w": bool(getattr(pb, "lock_rotation_w", False)),
                "lock_scale": list(getattr(pb, "lock_scale", (False, False, False))),
            }
    snapshot = {"visibility": vis, "locks": lock}
    arm[_HANDOFF_SNAPSHOT_KEY] = json.dumps(snapshot, ensure_ascii=False)
    return snapshot


def _handoff_applica(arm):
    if arm is None:
        return
    coll_ctrls = arm.data.collections.get("CTRLS")
    if coll_ctrls is not None:
        coll_ctrls.is_visible = True
    coll_ik = arm.data.collections.get("IK")
    if coll_ik is not None:
        coll_ik.is_visible = True
    for cn in ("DEF", "MCH", "ORG"):
        coll = arm.data.collections.get(cn)
        if coll is not None:
            coll.is_visible = False
    for cn in ("MCH", "ORG"):
        coll = arm.data.collections.get(cn)
        if coll is None:
            continue
        for b in coll.bones:
            pb = arm.pose.bones.get(b.name)
            if pb is None:
                continue
            pb.lock_location = (True, True, True)
            pb.lock_rotation = (True, True, True)
            pb.lock_rotation_w = True
            pb.lock_scale = (True, True, True)


def _handoff_ripristina(arm):
    if arm is None:
        return {'CANCELLED'}
    raw = None
    try:
        raw = arm.get(_HANDOFF_SNAPSHOT_KEY)
    except Exception:
        raw = None
    snapshot = None
    corrupt = False
    if raw is not None:
        try:
            snapshot = json.loads(raw if isinstance(raw, str) else str(raw))
        except Exception:
            snapshot = None
            corrupt = True
    if raw is None or corrupt or not isinstance(snapshot, dict):
        return {'CANCELLED'}
    vis = snapshot.get("visibility") or {}
    for cn, val in vis.items():
        coll = arm.data.collections.get(cn)
        if coll is None:
            continue
        coll.is_visible = bool(val)
    lock = snapshot.get("locks") or {}
    for nome, stato in lock.items():
        pb = arm.pose.bones.get(nome)
        if pb is None:
            continue
        pb.lock_location = tuple(stato.get("lock_location", (False, False, False)))
        pb.lock_rotation = tuple(stato.get("lock_rotation", (False, False, False)))
        pb.lock_rotation_w = bool(stato.get("lock_rotation_w", False))
        pb.lock_scale = tuple(stato.get("lock_scale", (False, False, False)))
    try:
        del arm[_HANDOFF_SNAPSHOT_KEY]
    except Exception:
        arm[_HANDOFF_SNAPSHOT_KEY] = None
    return {'FINISHED'}


class CTRLDEF_OT_handoff_animator(Operator):
    bl_idname = "ctrl_def.handoff_animator"
    bl_label = tr("op.handoff_animator")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def description(cls, context, properties):
        return tr("tip.op.handoff_animator")

    def execute(self, context):
        arm = context.active_object
        if arm is None or arm.type != "ARMATURE":
            self.report({'ERROR'}, tr("msg.no_armature"))
            return {'CANCELLED'}
        _ensure_armature_mode(context, arm, 'OBJECT')
        _handoff_snapshot_stato(arm)
        _handoff_applica(arm)
        self.report({'INFO'}, tr("msg.handoff_done"))
        return {'FINISHED'}


class CTRLDEF_OT_restore_rigger(Operator):
    bl_idname = "ctrl_def.restore_rigger"
    bl_label = tr("op.restore_rigger")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def description(cls, context, properties):
        return tr("tip.op.restore_rigger")

    def execute(self, context):
        arm = context.active_object
        if arm is None or arm.type != "ARMATURE":
            self.report({'ERROR'}, tr("msg.no_armature"))
            return {'CANCELLED'}
        _ensure_armature_mode(context, arm, 'OBJECT')
        res = _handoff_ripristina(arm)
        if res == {'CANCELLED'}:
            self.report({'WARNING'}, "handoff snapshot missing or corrupt")
            return {'CANCELLED'}
        self.report({'INFO'}, tr("msg.restore_done"))
        return {'FINISHED'}


# ===========================================================================
# Naming Doctor: rinomina sicura dei bone con aggiornamento registro/vincoli
# ===========================================================================

def _nd_validate_map(arm_obj, rename_map):
    """Mappa di rinomina valida: chiavi e valori stringa, bone esistenti.

    Accetta solo un dict non vuoto con chiavi e valori stringa non vuote che
    indicano bone esistenti, senza destinazioni duplicate ne' gia' occupate da
    bone o controller estranei alla mappa. I cicli (es. swap A->B, B->A) restano
    leciti: i valori sono unici e _nd_rename_bones passa da nomi temporanei,
    quindi nessun bone viene sovrascritto. In sola lettura: non tocca il registro.
    """
    if not isinstance(rename_map, dict) or not rename_map:
        return False
    # Controllo stretto dei tipi PRIMA di qualunque accesso all'armatura.
    for old, new in rename_map.items():
        if not isinstance(old, str) or not isinstance(new, str):
            return False
        if not old or not new:
            return False
    try:
        existing = set(b.name for b in arm_obj.data.bones)
        reg = _read_registry(arm_obj)
    except (AttributeError, ReferenceError, RuntimeError, TypeError, ValueError):
        # Armatura o registro non leggibili: mappa da rifiutare senza modifiche.
        return False
    reg_keys = set(reg.keys()) if isinstance(reg, dict) else set()
    olds = set(rename_map.keys())
    news = list(rename_map.values())
    for old in olds:
        if old not in existing:
            return False
    if len(set(news)) != len(news):
        return False
    for new in news:
        if new in existing and new not in olds:
            return False
        if new in reg_keys and new not in olds:
            return False
    return True


def _nd_rename_bones(arm_obj, rename_map):
    arm_data = arm_obj.data
    temp_to_new = {}
    idx = 0
    for old, new in rename_map.items():
        if old == new:
            continue
        if old not in arm_data.bones:
            continue
        temp = "__nd_tmp_%d__" % idx
        while temp in arm_data.bones:
            temp += "_"
        arm_data.bones[old].name = temp
        temp_to_new[temp] = new
        idx += 1
    for temp, new in temp_to_new.items():
        if temp in arm_data.bones:
            arm_data.bones[temp].name = new


def _nd_update_registry(arm_obj, rename_map):
    reg = _read_registry(arm_obj)
    if not isinstance(reg, dict):
        return
    new_reg = {}
    for ctrl, entry in reg.items():
        new_ctrl = rename_map.get(ctrl, ctrl)
        if isinstance(entry, dict):
            new_entry = dict(entry)
            def_name = new_entry.get("def")
            if def_name in rename_map:
                new_entry["def"] = rename_map[def_name]
        else:
            new_entry = entry
        new_reg[new_ctrl] = new_entry
    _write_registry(arm_obj, new_reg)


def _nd_update_constraints(arm_obj, rename_map):
    for pb in arm_obj.pose.bones:
        for con in pb.constraints:
            if hasattr(con, "subtarget") and con.subtarget in rename_map:
                con.subtarget = rename_map[con.subtarget]
            if hasattr(con, "pole_subtarget") and con.pole_subtarget in rename_map:
                con.pole_subtarget = rename_map[con.pole_subtarget]


class _nd_temp_active_armature:
    """Rende l'armatura attiva e selezionata, ripristinando stato originale.

    Serve quando l'oggetto attivo del context e' la mesh armaturata (caso
    naming_doctor): senza questo `bpy.ops.object.mode_set` lavora sull'oggetto
    precedente e fallisce. All'uscita l'attivo e la selezione tornano com'erano.
    """

    def __init__(self, arm_obj):
        self.arm_obj = arm_obj
        self.prev_active = None
        self.prev_selected = []

    def __enter__(self):
        view_layer = bpy.context.view_layer
        self.prev_active = view_layer.objects.active
        self.prev_selected = [o for o in view_layer.objects if o.select_get()]
        for obj in self.prev_selected:
            try:
                obj.select_set(False)
            except RuntimeError:
                pass
        view_layer.objects.active = self.arm_obj
        try:
            self.arm_obj.select_set(True)
        except RuntimeError:
            pass
        return self.arm_obj

    def __exit__(self, exc_type, exc, tb):
        try:
            self.arm_obj.select_set(False)
        except RuntimeError:
            pass
        view_layer = bpy.context.view_layer
        for obj in self.prev_selected:
            try:
                obj.select_set(True)
            except RuntimeError:
                pass
        try:
            view_layer.objects.active = self.prev_active
        except (RuntimeError, TypeError):
            pass
        return False


def _nd_update_parents(arm_obj, rename_map, captured_parents=None):
    """Verifica i parent dopo la rinomina e ripristina quelli persi.

    I parent dei bone sono puntatori Blender: rinominare un bone non spezza
    il puntatore (il figlio continua a puntare allo stesso bone, il cui .name
    segue la rinomina), quindi nel percorso normale non c'e' nulla da fare.
    Questa funzione resta come rete di sicurezza: ripara parent stale (nome
    vecchio) e parent persi (puntatore diventato None) usando la mappa
    old->new e, se disponibile, la mappa dei parent catturata prima della
    rinomina.
    """
    bones = getattr(getattr(arm_obj, "data", None), "bones", None)
    if bones is None:
        return None

    # Calcola se serve un intervento riparatore.
    needs_repair = False
    if isinstance(captured_parents, dict):
        for old_child, old_parent in captured_parents.items():
            new_child_name = rename_map.get(old_child, old_child)
            child_bone = bones.get(new_child_name)
            if child_bone is not None and child_bone.parent is None:
                needs_repair = True
                break
    if not needs_repair:
        for bone in bones:
            parent = bone.parent
            if parent is not None and parent.name in rename_map:
                needs_repair = True
                break

    if not needs_repair:
        return None

    # Riparazione in edit mode: Bone.parent e' read-only in object/pose mode.
    # La modalita' di partenza viene ripristinata comunque nel finally.
    modo_iniziale = getattr(arm_obj, "mode", None) or 'POSE'
    # L'armatura deve essere attiva e selezionata per entrare in EDIT mode.
    with _nd_temp_active_armature(arm_obj):
        try:
            try:
                _ensure_armature_mode(bpy.context, arm_obj, 'EDIT')
            except (AttributeError, RuntimeError, TypeError):
                # Nessun cambio di modalita' possibile: nessuna riparazione.
                return None
            try:
                ebones = arm_obj.data.edit_bones
                # Ripristina parent persi a partire dalla mappa catturata.
                if isinstance(captured_parents, dict):
                    for old_child, old_parent in captured_parents.items():
                        new_child_name = rename_map.get(old_child, old_child)
                        if new_child_name not in ebones:
                            continue
                        echild = ebones[new_child_name]
                        if echild.parent is not None:
                            continue
                        if old_parent is None:
                            echild.parent = None
                            continue
                        new_parent_name = rename_map.get(old_parent, old_parent)
                        if new_parent_name in ebones:
                            echild.parent = ebones[new_parent_name]
                # Ripara parent stale (nome vecchio) residui.
                for ename in list(ebones.keys()):
                    ebone = ebones[ename]
                    if ebone.parent is not None and ebone.parent.name in rename_map:
                        new_parent_name = rename_map[ebone.parent.name]
                        if new_parent_name in ebones:
                            ebone.parent = ebones[new_parent_name]
            except (AttributeError, RuntimeError, TypeError, KeyError):
                # Edit bones non coerenti (rinomina parziale): si prosegue, il
                # chiamante ripristina comunque lo stato finale.
                pass
        finally:
            # Ripristino garantito della modalita' trovata all'ingresso.
            try:
                _ensure_armature_mode(bpy.context, arm_obj, modo_iniziale)
            except (AttributeError, RuntimeError, TypeError):
                pass
    return None


def _nd_preserve_shapes(arm_obj, rename_map, captured=None):
    if captured is None:
        captured = {}
        for old in rename_map:
            pb = arm_obj.pose.bones.get(old)
            if pb is not None and getattr(pb, "custom_shape", None) is not None:
                captured[old] = pb.custom_shape
        return captured
    for old, new in rename_map.items():
        shape = captured.get(old)
        if shape is None:
            continue
        pb = arm_obj.pose.bones.get(new)
        if pb is not None:
            try:
                pb.custom_shape = shape
            except Exception as exc:
                # Non nascondere la perdita dello shape: propaga l'errore
                # al chiamante, che annulla l'operazione con report.
                raise RuntimeError("custom_shape non preservabile: %r" % exc)
    return captured


def naming_doctor(arm_obj, rename_map):
    """Rinomina sicura dei bone con registro, vincoli e shape allineati.

    Con una mappa vuota non fa nulla; con una mappa non valida (tipi errati,
    bone inesistenti, destinazioni duplicate o occupate) esce in CANCELLED
    SENZA toccare registro, vincoli o bone. La modalita' dell'armatura trovata
    all'ingresso viene ripristinata comunque, anche in caso di errore.
    """
    if arm_obj is None or getattr(arm_obj, "type", None) != "ARMATURE":
        return {'CANCELLED'}
    # Una mappa vuota non e' un errore: non c'e' nulla da rinominare.
    if isinstance(rename_map, dict) and not rename_map:
        return {'FINISHED'}
    # Validazione stretta PRIMA di qualunque scrittura su registry o bone.
    if not _nd_validate_map(arm_obj, rename_map):
        return {'CANCELLED'}
    # Modalita' di partenza da ripristinare comunque a fine operazione.
    modo_iniziale = getattr(arm_obj, "mode", None) or 'OBJECT'
    esito = {'CANCELLED'}
    # L'armatura puo' non essere l'attivo (mesh armaturata): la rendiamo
    # attiva e selezionata per i cambi di modo, ripristinando tutto all'uscita.
    with _nd_temp_active_armature(arm_obj):
        try:
            try:
                _ensure_armature_mode(bpy.context, arm_obj, 'POSE')
            except (AttributeError, RuntimeError, TypeError):
                return {'CANCELLED'}
            shapes = _nd_preserve_shapes(arm_obj, rename_map)
            # Cattura i parent prima della rinomina per poterli ripristinare.
            parents_before = {}
            try:
                for b in arm_obj.data.bones:
                    parents_before[b.name] = (b.parent.name if b.parent is not None else None)
            except (AttributeError, ReferenceError, RuntimeError):
                parents_before = {}
            try:
                _ensure_armature_mode(bpy.context, arm_obj, 'OBJECT')
                _nd_rename_bones(arm_obj, rename_map)
            except (AttributeError, RuntimeError, TypeError, ValueError):
                return {'CANCELLED'}
            try:
                _nd_update_registry(arm_obj, rename_map)
            except (AttributeError, RuntimeError, TypeError, ValueError):
                return {'CANCELLED'}
            try:
                _ensure_armature_mode(bpy.context, arm_obj, 'POSE')
                _nd_update_constraints(arm_obj, rename_map)
            except (AttributeError, RuntimeError, TypeError):
                return {'CANCELLED'}
            # I constraint puntano ai bone per nome: l'update del depsgraph deve
            # avvenire solo DOPO aver riallineato i subtarget, altrimenti la
            # valutazione usa i nomi vecchi e fallisce sulla relazione.
            bpy.context.view_layer.update()
            try:
                _nd_update_parents(arm_obj, rename_map, parents_before)
            except (AttributeError, RuntimeError, TypeError, KeyError):
                return {'CANCELLED'}
            try:
                _nd_preserve_shapes(arm_obj, rename_map, shapes)
            except (AttributeError, RuntimeError, TypeError):
                return {'CANCELLED'}
            esito = {'FINISHED'}
            return esito
        finally:
            # Ripristino garantito: la modalita' non resta appesa a POSE/OBJECT.
            try:
                _ensure_armature_mode(bpy.context, arm_obj, modo_iniziale)
            except (AttributeError, RuntimeError, TypeError):
                pass


class CTRLDEF_OT_naming_doctor(Operator):
    bl_idname = "ctrl_def.naming_doctor"
    bl_label = tr("op.naming_doctor")
    bl_options = {'REGISTER', 'UNDO'}

    rename_map_json: StringProperty(
        name=tr("prop.rename_map_json"), default="{}",
        description=tr("tip.prop.rename_map_json"))

    @classmethod
    def description(cls, context, properties):
        return tr("tip.op.naming_doctor")

    def execute(self, context):
        # Con una mesh armaturata attiva si risolve l'armatura come nel pannello.
        arm = _resolve_armature(context)
        if arm is None:
            self.report({'ERROR'}, tr("msg.no_armature"))
            return {'CANCELLED'}
        try:
            rename_map = json.loads(self.rename_map_json or "{}")
        except (ValueError, TypeError):
            self.report({'ERROR'}, tr("msg.invalid_rename_map"))
            return {'CANCELLED'}
        if not isinstance(rename_map, dict):
            self.report({'ERROR'}, tr("msg.invalid_rename_map"))
            return {'CANCELLED'}
        if not rename_map:
            self.report({'INFO'}, "nessun rename da applicare")
            return {'FINISHED'}
        res = naming_doctor(arm, rename_map)
        if res == {'FINISHED'}:
            self.report({'INFO'}, tr("op.naming_doctor"))
            return {'FINISHED'}
        self.report({'ERROR'}, tr("op.naming_doctor"))
        return {'CANCELLED'}
