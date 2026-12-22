"""Lecture d'une sauvegarde PC de Vice City (GTAVCsf1.b ... GTAVCsf8.b).

Une suite de blocs, chacun précédé de sa taille. Blocs utiles :
0 variables simples + scripts, 8 pickups, 19 statistiques.
"""

import re
import struct
from datetime import datetime
from pathlib import Path

from .model import NUM_PROPERTIES, Pickup, Snapshot

B_SIMPLE, B_PICKUPS, B_STATS = 0, 8, 19
NUM_PICKUPS = 336
PICKUP_SIZE = 52              # CPickup : position en tête, modèle @34, type @46
STAT_PROGRESS = 30            # flottants : points faits, puis total (154)
PROPERTIES_OFFSET = 404       # 15 octets « propriété achetée » dans le bloc des stats


def _split_blocks(data: bytes) -> list[bytes]:
    blocks, o = [], 0
    while o + 4 <= len(data):
        size = struct.unpack_from("<I", data, o)[0]
        if size == 0 or o + 4 + size > len(data):
            break
        blocks.append(data[o + 4:o + 4 + size])
        o += 4 + size
    return blocks


def list_saves(folder: Path) -> list[Path]:
    saves = [p for p in folder.glob("GTAVCsf*.b") if p.is_file()]
    return sorted(saves, key=lambda p: p.stat().st_mtime, reverse=True)


def read_pickups(raw: bytes, offset: int, count: int) -> list[Pickup]:
    """Pickups actifs d'un tableau CPickup (52 octets chacun)."""
    out = []
    for i in range(count):
        o = offset + i * PICKUP_SIZE
        ptype, removed = raw[o + 46], raw[o + 47]
        if not ptype or removed:
            continue
        model = struct.unpack_from("<h", raw, o + 34)[0]
        x, y, z = struct.unpack_from("<3f", raw, o)
        out.append(Pickup(model, ptype, x, y, z))
    return out


def thread_names(raw: bytes) -> list[str]:
    """Noms des scripts en cours, enregistrés en minuscules après les variables."""
    return sorted({m.decode("latin-1") for m in re.findall(rb"([a-z][a-z0-9_]{1,7})\0", raw)})


def read_save(path: Path) -> Snapshot:
    data = path.read_bytes()
    blocks = _split_blocks(data)
    if len(blocks) < 20:
        raise ValueError(f"{path.name} n'est pas une sauvegarde Vice City complète "
                         f"({len(blocks)} blocs)")

    simple = blocks[B_SIMPLE]
    name = simple[0:48].decode("utf-16-le", "replace").split("\0")[0].strip().strip("'")
    snap = Snapshot(source="save", label="")

    # Caméra = position approximative du joueur au moment de la sauvegarde
    cx, cy, cz = struct.unpack_from("<3f", simple, 72)
    if abs(cx) < 3000 and abs(cy) < 3000:
        snap.player = (cx, cy, cz, 0.0)

    i = simple.find(b"SCR\0")
    if i < 0:
        raise ValueError(f"{path.name} : variables du script introuvables")
    size = struct.unpack_from("<I", simple, i + 8)[0]
    snap.globals_raw = bytes(simple[i + 12:i + 12 + size])
    snap.threads = thread_names(simple[i + 12 + size:])

    stats = blocks[B_STATS]
    if len(stats) >= PROPERTIES_OFFSET + NUM_PROPERTIES:
        made, total = struct.unpack_from("<2f", stats, 4 + 4 * STAT_PROGRESS)
        snap.progress = (made, total)
        snap.properties = [b != 0 for b in stats[PROPERTIES_OFFSET:
                                                 PROPERTIES_OFFSET + NUM_PROPERTIES]]

    pk = blocks[B_PICKUPS]
    if len(pk) >= 4 + NUM_PICKUPS * PICKUP_SIZE:
        snap.pickups = read_pickups(pk, 4, NUM_PICKUPS)
        snap.pickups_reliable = True

    when = datetime.fromtimestamp(path.stat().st_mtime).strftime("%d/%m %H:%M")
    slot = path.stem.replace("GTAVCsf", "")
    snap.label = f"Sauvegarde n°{slot} « {name} » ({when})"
    snap.diagnostics = {"Fichier": str(path), "Nom": name,
                        "Variables globales": len(snap.globals_raw) // 4}
    return snap
