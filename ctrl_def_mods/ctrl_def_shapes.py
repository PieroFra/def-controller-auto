# Modulo shape: naming, mirror L/R multi-convenzione, widget procedurali
# integrati (6 forme wireframe) e delega opzionale all'estensione Bone Widget
# (WayneDixon). Il colore dei bone usa le BoneColor native (4.2+).
import math
import re

import bpy

# ===========================================================================
# Utilità naming, L/R, shape
# ===========================================================================
def _is_def_bone(bone, prefix="DEF_"):
    if not prefix:
        return False
    return bone.name.startswith(prefix)


# Suffixi separati: il separatore originale e la maiuscola vanno preservati
# (.L/.R, .l/.r, _L/_R, _l/_r). La lettura avviene sui DUE caratteri finali
# del nome, cosi' "DEF_hand.L" e "upperarm_l" cadono nello stesso ramo.
_SUFFISSI_L = (".L", ".l", "_L", "_l")
_SUFFISSI_R = (".R", ".r", "_R", "_r")
_TOKEN_L = "left"
_TOKEN_R = "right"


_RE_DUP_SUF = re.compile(r"\.\d{3}$")


def _strip_dup_suffix(nome):
    """Rimuove un eventuale suffisso numerico Blender (.001) e restituisce (base, suf)."""
    m = _RE_DUP_SUF.search(nome)
    if m is not None:
        return nome[:m.start()], m.group(0)
    return nome, ""


def _parole_con_posizioni(nome):
    """Parole del nome come (testo, inizio): spezza sia sui separatori non
    alfabetici sia sui confini camelCase (armLeft -> arm, Left;
    upperArmRight -> upper, Arm, Right; LEFT_ARM -> LEFT, ARM)."""
    parole = []
    inizio = None
    n = len(nome)
    for i, ch in enumerate(nome):
        if ch.isalpha():
            if inizio is None:
                inizio = i
            elif (ch.isupper() and i > inizio
                  and (nome[i - 1].islower()
                       or (i + 1 < n and nome[i + 1].islower() and nome[i - 1].isupper()))):
                parole.append((nome[inizio:i], inizio))
                inizio = i
        else:
            if inizio is not None:
                parole.append((nome[inizio:i], inizio))
                inizio = None
    if inizio is not None:
        parole.append((nome[inizio:], inizio))
    return parole


def _tutti_token_bordo(nome):
    """Tutti i token laterali esatti Left/Right su bordo di parola (o camelCase).

    Richiede corrispondenza esatta della parola (left/right): evita falsi
    positivi come cleft, bright, alright, wright, lefty, leftover, rightful.
    Restituisce lista di (lato, inizio, fine) solo se tutti i token concordano
    sul lato, altrimenti lista vuota.
    """
    lati = []
    for parola, inizio in _parole_con_posizioni(nome):
        basso = parola.lower()
        if basso == _TOKEN_L:
            lati.append(("L", inizio, inizio + len(_TOKEN_L)))
        elif basso == _TOKEN_R:
            lati.append(("R", inizio, inizio + len(_TOKEN_R)))
    if len({lato for lato, _i, _f in lati}) == 1:
        return lati
    return []


def _token_bordo(nome):
    """Primo token laterale su bordo di parola, come (lato, inizio, fine) o None."""
    lati = _tutti_token_bordo(nome)
    return lati[0] if lati else None


def _side_of(name):
    """Lato del bone: "L", "R" o "C" (centro).

    Convenzioni supportate: suffissi .L/.R, .l/.r, _L/_R, _l/_r (anche prima di
    un suffisso Blender .001) e token esatti Left/Right su bordo di parola o
    camelCase con qualsiasi maiuscola (Left, left, LEFT).
    """
    nome, _dup = _strip_dup_suffix(str(name))
    if len(nome) >= 2:
        coda = nome[-2:]
        if coda in _SUFFISSI_L:
            return "L"
        if coda in _SUFFISSI_R:
            return "R"
    token = _token_bordo(nome)
    if token is not None:
        return token[0]
    return "C"


def _stessa_maiuscola(sorgente, sostituto):
    """Riscrive `sostituto` con la convenzione di maiuscole di `sorgente`:
    LEFT -> RIGHT, Left -> Right, left -> right."""
    if sorgente.isupper():
        return sostituto.upper()
    if sorgente.islower():
        return sostituto.lower()
    return sostituto.capitalize()


def _mirror_name(name):
    """Nome specchiato L <-> R, preservando separatore, maiuscole e .001.

    Esempi: DEF_hand.L <-> DEF_hand.R, DEF_hand.L.001 <-> DEF_hand.R.001,
    upperarm_l <-> upperarm_r, armLeft <-> armRight,
    mixamorig:LeftArm <-> mixamorig:RightArm, LEFT_ARM <-> RIGHT_ARM.
    Nomi senza lato restano invariati.
    """
    base, dup = _strip_dup_suffix(str(name))
    side = _side_of(base)
    if side == "C":
        return str(name)
    # 1. Suffisso con separatore: si riscrive solo l'ultima lettera di base,
    #    preservando separatore, maiuscola ed eventuale suffisso .001.
    if len(base) >= 2:
        coda = base[-2:]
        sep, lettera = coda[0], coda[1]
        if lettera in ("L", "l", "R", "r") and sep in (".", "_"):
            opposta = "R" if lettera in ("L", "l") else "L"
            opposta = opposta.lower() if lettera.islower() else opposta
            return base[:-1] + opposta + dup
    # 2. Token Left/Right: sostituisce tutti i token concordi da destra a
    #    sinistra mantenendo gli indici validi e lo stile di maiuscole.
    tokens = _tutti_token_bordo(base)
    if tokens:
        risultato = base
        for lato, inizio, fine in reversed(tokens):
            sorgente = risultato[inizio:fine]
            sostituto = _TOKEN_R if lato == "L" else _TOKEN_L
            risultato = (risultato[:inizio]
                         + _stessa_maiuscola(sorgente, sostituto)
                         + risultato[fine:])
        return risultato + dup
    return str(name)


# ===========================================================================
# Widget procedurali integrati (6 forme wireframe, pure bpy)
# ===========================================================================
# Ogni forma e' una funzione che restituisce (verts, edges) per
# mesh.from_pydata: niente bmesh, niente dipendenze esterne.
def _geom_cerchio():
    # Cerchio a 16 lati sul piano XY
    passi = 16
    verts = [(math.cos(2.0 * math.pi * i / passi),
              math.sin(2.0 * math.pi * i / passi), 0.0)
             for i in range(passi)]
    edges = [(i, (i + 1) % passi) for i in range(passi)]
    return verts, edges


def _geom_cubo():
    verts = [(x, y, z) for z in (-1.0, 1.0) for y in (-1.0, 1.0)
             for x in (-1.0, 1.0)]
    edges = [(0, 1), (1, 3), (3, 2), (2, 0),
             (4, 5), (5, 7), (7, 6), (6, 4),
             (0, 4), (1, 5), (2, 6), (3, 7)]
    return verts, edges


def _geom_sfera():
    # Tre circoli massimi ortogonali: wireframe leggibile e leggero
    passi = 12
    verts = []
    edges = []
    for piano in ("xy", "yz", "xz"):
        base = len(verts)
        for i in range(passi):
            ang = 2.0 * math.pi * i / passi
            cos_a, sin_a = math.cos(ang), math.sin(ang)
            if piano == "xy":
                verts.append((cos_a, sin_a, 0.0))
            elif piano == "yz":
                verts.append((0.0, cos_a, sin_a))
            else:
                verts.append((cos_a, 0.0, sin_a))
            edges.append((base + i, base + (i + 1) % passi))
    return verts, edges


def _geom_freccia():
    # Freccia lungo +Y (asse lungo il bone): asta e punta a croce
    verts = [
        (0.0, -1.0, 0.0),   # coda
        (0.0, 1.0, 0.0),    # punta
        (0.4, 0.2, 0.0),    # spread X+
        (-0.4, 0.2, 0.0),   # spread X-
        (0.0, 0.2, 0.4),    # spread Z+
        (0.0, 0.2, -0.4),   # spread Z-
    ]
    edges = [(0, 1), (1, 2), (1, 3), (1, 4), (1, 5)]
    return verts, edges


def _geom_croce():
    # Tre assi cartesiani
    verts = [(1.0, 0.0, 0.0), (-1.0, 0.0, 0.0),
             (0.0, 1.0, 0.0), (0.0, -1.0, 0.0),
             (0.0, 0.0, 1.0), (0.0, 0.0, -1.0)]
    edges = [(0, 1), (2, 3), (4, 5)]
    return verts, edges


def _geom_diamante():
    # Ottaedro: vertici sugli assi, spigoli verso i poli e ciclo equatoriale
    verts = [(1.0, 0.0, 0.0), (-1.0, 0.0, 0.0),
             (0.0, 1.0, 0.0), (0.0, -1.0, 0.0),
             (0.0, 0.0, 1.0), (0.0, 0.0, -1.0)]
    edges = [(4, 0), (4, 1), (4, 2), (4, 3),
             (5, 0), (5, 1), (5, 2), (5, 3),
             (0, 2), (2, 1), (1, 3), (3, 0)]
    return verts, edges


# Forma di default e mappa id -> geometria (chiavi tutte maiuscole)
_SHAPE_DEFAULT = "CIRCLE"
_SHAPE_GEOM = {
    "CIRCLE": _geom_cerchio,
    "CUBE": _geom_cubo,
    "SPHERE": _geom_sfera,
    "ARROW": _geom_freccia,
    "CROSS": _geom_croce,
    "DIAMOND": _geom_diamante,
}

# Nome del prefisso condiviso degli oggetti widget e della collection nascosta
_SHAPE_PREFISSO = "CTRL_DEF_SHAPE_"
_COLL_WIDGET = "CTRL_Shapes"


def _builtin_shape_id(shape_id):
    """Id forma normalizzato: maiuscole, sconosciuto -> CIRCLE."""
    chiave = str(shape_id or _SHAPE_DEFAULT).upper()
    return chiave if chiave in _SHAPE_GEOM else _SHAPE_DEFAULT


def _builtin_shape_object(shape_id):
    """Oggetto mesh condiviso CTRL_DEF_SHAPE_<SHAPE>, riutilizzato se esiste.

    L'oggetto vive nella collection nascosta CTRL_Shapes (linked alla scene
    collection per persistere nel file), con hide_viewport e hide_render:
    non deve mai comparire nel viewport ne' nei render. Anche se l'oggetto
    esiste gia', la collection e il link vengono sempre riassicurati.
    """
    chiave = _builtin_shape_id(shape_id)
    nome = _SHAPE_PREFISSO + chiave
    obj = bpy.data.objects.get(nome)
    if obj is None or obj.type != 'MESH':
        verts, edges = _SHAPE_GEOM[chiave]()
        mesh = bpy.data.meshes.new(nome)
        mesh.from_pydata(verts, edges, [])
        mesh.update()
        obj = bpy.data.objects.new(nome, mesh)
    col = bpy.data.collections.get(_COLL_WIDGET)
    if col is None:
        col = bpy.data.collections.new(_COLL_WIDGET)
    # Linked alla scene collection: senza, la collection resterebbe orfana e
    # l'oggetto sparirebbe al reload. La guardia evita il doppio link.
    scena = bpy.context.scene
    if scena is not None and col.name not in scena.collection.children:
        try:
            scena.collection.children.link(col)
        except RuntimeError:
            pass
    if obj.name not in col.objects:
        col.objects.link(obj)
    obj.hide_viewport = True
    obj.hide_render = True
    if hasattr(col, "hide_viewport"):
        col.hide_viewport = True
    if hasattr(col, "hide_render"):
        col.hide_render = True
    return obj


def _builtin_create_widgets(arm, names, shape_id=_SHAPE_DEFAULT, size=1.0):
    """Assegna la forma integrata ai pose bone indicati.

    Imposta custom_shape, custom_shape_scale_xyz = (size, size, size) e
    use_custom_shape_bone_size. Restituisce True se almeno un bone e'
    stato aggiornato, False con argomenti vuoti o shape indisponibile.
    """
    if arm is None or arm.type != 'ARMATURE' or not names:
        return False
    try:
        scala = float(size)
    except (TypeError, ValueError):
        scala = 1.0
    if not math.isfinite(scala) or scala <= 0.0:
        scala = 1.0
    obj = _builtin_shape_object(shape_id)
    if obj is None:
        return False
    aggiornato = False
    for nome in names:
        pbone = arm.pose.bones.get(nome)
        if pbone is None:
            continue
        pbone.custom_shape = obj
        if hasattr(pbone, "custom_shape_scale_xyz"):
            pbone.custom_shape_scale_xyz = (scala, scala, scala)
        if hasattr(pbone, "use_custom_shape_bone_size"):
            pbone.use_custom_shape_bone_size = True
        aggiornato = True
    return aggiornato


# ===========================================================================
# Colore bone nativo (Blender 4.2+: BoneColor.palette sui THEME01..THEME09)
# ===========================================================================
# Palette per convenzione: pole viola, IK verde, sinistra blu, destra rossa,
# centro giallo. L'assegnazione usa una guardia hasattr: su versioni senza
# BoneColor.palette non si tocca nulla e non si solleva alcun errore.
_PALETTE_POLE = "THEME06"
_PALETTE_IK = "THEME03"
_PALETTE_L = "THEME04"
_PALETTE_R = "THEME01"
_PALETTE_C = "THEME09"


def _palette_di(nome):
    """Palette THEME per il bone indicato, dal nome (ignora suffissi .001)."""
    base, _dup = _strip_dup_suffix(str(nome))
    if base.startswith("POLE_") or (base.startswith("IK_") and base.endswith("_pole")):
        return _PALETTE_POLE
    if base.startswith("IK_"):
        return _PALETTE_IK
    lato = _side_of(base)
    if lato == "L":
        return _PALETTE_L
    if lato == "R":
        return _PALETTE_R
    return _PALETTE_C


def _apply_bone_color(arm, names):
    """Colore nativo BoneColor sui bone indicati (data + pose bone).

    Restituisce True se almeno un colore e' stato applicato; con versioni
    Blender prive di palette resta un no-op silenzioso.
    """
    if arm is None or arm.type != 'ARMATURE' or not names:
        return False
    aggiornato = False
    for nome in names:
        palette = _palette_di(nome)
        for target in (arm.data.bones.get(nome), arm.pose.bones.get(nome)):
            if target is None:
                continue
            colore = getattr(target, "color", None)
            if colore is None or not hasattr(colore, "palette"):
                continue
            try:
                colore.palette = palette
                aggiornato = True
            except (TypeError, AttributeError):
                # Palette non riconosciuta da questa versione: si prosegue
                pass
    return aggiornato


# ===========================================================================
# Widget: delega all'estensione opzionale Bone Widget
# ===========================================================================
# Nomi con cui il pacchetto puo' comparire: estensione Blender.org caricata
# come bl_ext.<repo>.bone_widget oppure addon storico copiato in addons/ con
# il nome storico "bonewidget".
_BONEWIDGET_SUFFISSI = ("bone_widget", "bonewidget")


def _bonewidget_available():
    """True se Bone Widget e' installato e attivo nelle preferenze o caricato."""
    chiavi = ()
    try:
        chiavi = tuple(bpy.context.preferences.addons.keys())
    except (AttributeError, RuntimeError):
        chiavi = ()
    for chiave in chiavi:
        for suffisso in _BONEWIDGET_SUFFISSI:
            if chiave == suffisso or chiave.endswith("." + suffisso):
                return True
    # Fallback: non si puo' usare hasattr(bpy.ops.bonewidget, "create_widget"),
    # perche' il sotto-modulo degli operatori e' pigro e risponde True anche
    # senza l'estensione. La classe registrata su bpy.types esiste invece solo
    # se il modulo dell'estensione e' davvero caricato.
    return hasattr(bpy.types, "BONEWIDGET_OT_create_widget")


def _bonewidget_create(arm, names, shape_name, size):
    """Crea i widget dei controller indicati tramite Bone Widget.

    I pose bone vengono selezionati e `widget_list` del window manager riceve
    il nome del widget scelto: a quel punto l'operatore dell'estensione assegna
    la custom shape a ogni osso selezionato. Restituisce False (senza
    sollevare eccezioni) quando Bone Widget non e' disponibile o non e'
    possibile applicare i widget.
    """
    if not _bonewidget_available():
        return False
    if arm is None or arm.type != "ARMATURE" or not names:
        return False
    try:
        if arm.mode != 'POSE':
            bpy.ops.object.mode_set(mode='POSE')
        # Solo i controller generati devono ricevere il widget
        for pbone in arm.pose.bones:
            _sel = pbone.name in set(names)
            if hasattr(pbone, "select"):
                pbone.select = _sel
            else:
                pbone.bone.select = _sel
        bpy.context.window_manager.widget_list = shape_name
        bpy.ops.bonewidget.create_widget(
            relative_size=True, global_size_simple=size)
        # Redo Panel e strumenti di Bone Widget restano attivi: l'armatura
        # deve restare in Pose Mode con il primo controller come bone attivo.
        primo = arm.data.bones.get(names[0])
        if primo is not None:
            arm.data.bones.active = primo
        if arm.mode != 'POSE':
            bpy.ops.object.mode_set(mode='POSE')
    except (AttributeError, RuntimeError, TypeError):
        # Estensione presente ma operatore non invocabile in questo contesto
        return False
    return True
