"""Lecture des fichiers de GTA Vice City : main.scm (positions) et gta3.img (carte radar)."""

import json
import os
import struct
import winreg
from pathlib import Path

import numpy as np
from PIL import Image

MAP_TILES = 8             # la carte radar fait 8 x 8 tuiles
TILE_PX = 128
WORLD_HALF = 2000.0       # le monde va de -2000 à +2000 sur les deux axes
WATER = (38, 56, 86)      # couleur sous les éventuelles zones transparentes du radar

# Instructions du main.scm utilisées (nombre de paramètres entre parenthèses)
OP_HIDDEN_PACKAGE = 0x02EC     # put_hidden_package_at x y z (3)
OP_CREATE_PICKUP = 0x0213      # create_pickup modèle type x y z -> var (6)
OP_LOCATE_CAR_3D = 0x00F7      # player in car 3d : joueur x y z rx ry rz sphère (8)
OP_PUT_PLAYER = 0x0055         # put_player joueur x y z (4)
OP_SCRIPT_NAME = 0x03A4        # script_name "XXXXXXXX"
RAMPAGE_MODEL = -55            # icône de rampage (modèle « killfrenzy »)
RAMPAGE_FIRST_VAR = 1404       # pickups des 35 rampages : $1404 .. $1438
NUM_RAMPAGES = 35
USJ_NUMBER_VAR = 792           # saut unique en cours
NUM_JUMPS = 36


def app_dir() -> Path:
    base = Path(os.environ.get("APPDATA", Path.home())) / "GTAVC_Checklist"
    base.mkdir(parents=True, exist_ok=True)
    return base


def load_json(name: str, default):
    path = app_dir() / name
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def save_json(name: str, data) -> None:
    path = app_dir() / name
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def is_game_dir(path: str | Path | None) -> bool:
    return bool(path) and (Path(path) / "data" / "main.scm").is_file() \
        and (Path(path) / "models" / "gta3.img").is_file() \
        and not (Path(path) / "gta3.exe").is_file()


def find_game_dir() -> str | None:
    """Cherche le dossier d'installation (réglage, registre, emplacements courants)."""
    saved = load_json("settings.json", {}).get("game_dir")
    if is_game_dir(saved):
        return saved

    candidates = []
    reg_keys = [
        (r"SOFTWARE\WOW6432Node\Rockstar Games\Grand Theft Auto Vice City", "InstallFolder"),
        (r"SOFTWARE\WOW6432Node\Rockstar Games\GTA Vice City", "InstallFolder"),
        (r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Steam App 12110",
         "InstallLocation"),
    ]
    for key, value in reg_keys:
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as k:
                v = str(winreg.QueryValueEx(k, value)[0]).strip('"')
                candidates.append(Path(v).parent if v.lower().endswith(".exe") else Path(v))
        except OSError:
            pass
    for drive in "CDEFG":
        for sub in (r"Rockstar Games\Grand Theft Auto Vice City", r"Rockstar Games\GTA Vice City",
                    r"Program Files (x86)\Rockstar Games\Grand Theft Auto Vice City",
                    r"Program Files\Rockstar Games\Grand Theft Auto Vice City",
                    r"Program Files (x86)\Steam\steamapps\common\Grand Theft Auto Vice City",
                    r"SteamLibrary\steamapps\common\Grand Theft Auto Vice City",
                    r"Games\GTA Vice City"):
            candidates.append(Path(f"{drive}:\\") / sub)
    for c in candidates:
        if is_game_dir(c):
            return str(c)
    return None


def saves_dir() -> Path:
    docs = Path.home() / "Documents"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            docs = Path(os.path.expandvars(winreg.QueryValueEx(k, "Personal")[0]))
    except OSError:
        pass
    return docs / "GTA Vice City User Files"


# ---------------------------------------------------------------- main.scm

def _scm_params(data: bytes, p: int, count: int) -> list | None:
    """Lit `count` paramètres typés (format Vice City : flottants sur 32 bits).
    Une variable globale est rendue sous la forme ("g", numéro), une locale par None."""
    values = []
    for _ in range(count):
        t = data[p]
        if t == 0x01:
            values.append(struct.unpack_from("<i", data, p + 1)[0]); p += 5
        elif t == 0x02:
            values.append(("g", struct.unpack_from("<H", data, p + 1)[0] // 4)); p += 3
        elif t == 0x03:
            values.append(None); p += 3
        elif t == 0x04:
            values.append(struct.unpack_from("<b", data, p + 1)[0]); p += 2
        elif t == 0x05:
            values.append(struct.unpack_from("<h", data, p + 1)[0]); p += 3
        elif t == 0x06:
            values.append(struct.unpack_from("<f", data, p + 1)[0]); p += 5
        else:
            return None
    return values


def _scan(data: bytes, opcode: int, count: int, start: int = 0, end: int | None = None):
    needle = struct.pack("<H", opcode)
    end = len(data) if end is None else end
    i = data.find(needle, start, end)
    while i >= 0:
        try:
            v = _scm_params(data, i + 2, count)
        except (IndexError, struct.error):
            v = None
        if v:
            yield i, v
        i = data.find(needle, i + 1, end)


def _is_xyz(v) -> bool:
    return all(isinstance(c, float) and abs(c) < 3000 for c in v)


def _script_range(data: bytes, name: str) -> tuple[int, int] | None:
    """Début et fin d'un script du main.scm, d'après ses instructions script_name."""
    tag = struct.pack("<H", OP_SCRIPT_NAME)
    # le nom occupe 8 octets, mais seul le premier zéro qui le termine est fiable
    start = data.find(tag + name.encode() + b"\0")
    if start < 0:
        return None
    end = data.find(tag, start + 2)
    return start, (end if end > 0 else len(data))


def extract_positions(main_scm: Path) -> dict:
    """Positions tirées du script :
    packages : les 100 paquets cachés, dans l'ordre du script ;
    rampages : pour chacun des 35 rampages, son emplacement ;
    jumps    : pour chacun des 36 sauts uniques, sa ou ses zones d'élan ;
    props    : pour chaque mission d'achat de propriété (n° de mission), le point
               où le joueur est replacé après l'achat."""
    data = main_scm.read_bytes()
    out: dict = {"packages": [], "rampages": [[] for _ in range(NUM_RAMPAGES)],
                 "jumps": [], "props": {}}

    for _i, v in _scan(data, OP_HIDDEN_PACKAGE, 3):
        if _is_xyz(v) and tuple(v) not in out["packages"]:
            out["packages"].append(tuple(v))

    rng = _script_range(data, "RAMPAGE")
    if rng:
        for _i, v in _scan(data, OP_CREATE_PICKUP, 6, *rng):
            var = v[5]
            if v[0] == RAMPAGE_MODEL and _is_xyz(v[2:5]) and isinstance(var, tuple):
                n = var[1] - RAMPAGE_FIRST_VAR
                if 0 <= n < NUM_RAMPAGES and tuple(v[2:5]) not in out["rampages"][n]:
                    out["rampages"][n].append(tuple(v[2:5]))

    rng = _script_range(data, "USJ")
    if rng:
        # zone d'élan : test de position suivi de « $792 = N »
        set_number = b"\x04\x00\x02" + struct.pack("<H", USJ_NUMBER_VAR * 4) + b"\x04"
        jumps: list[list] = [[] for _ in range(NUM_JUMPS)]
        for i, v in _scan(data, OP_LOCATE_CAR_3D, 8, *rng):
            pt = (v[1], v[2], v[3])
            k = data.find(set_number, i, i + 72)
            if k < 0 or not isinstance(v[0], tuple) or not _is_xyz(pt):
                continue
            n = data[k + len(set_number)]
            if 1 <= n <= NUM_JUMPS and pt not in jumps[n - 1]:
                jumps[n - 1].append(pt)
        out["jumps"] = jumps

    # Achats de propriétés : missions n° 36 à 50, chacune replace le joueur devant
    seg2 = struct.unpack_from("<i", data, 3)[0]
    seg3 = struct.unpack_from("<i", data, seg2 + 3)[0]
    count = struct.unpack_from("<H", data, seg3 + 16)[0]
    starts = list(struct.unpack_from(f"<{count}i", data, seg3 + 20)) + [len(data)]
    for mission in range(36, min(51, count)):
        for _i, v in _scan(data, OP_PUT_PLAYER, 4, starts[mission], starts[mission + 1]):
            if isinstance(v[0], tuple) and _is_xyz(v[1:4]):
                out["props"][str(mission)] = tuple(v[1:4])
                break
    return out


def scm_signature(main_scm: Path) -> tuple[int, bytes] | None:
    """Décalage et octets du segment des modèles : invariant, sert à retrouver
    l'espace script dans la mémoire du jeu (les variables globales le précèdent)."""
    try:
        with open(main_scm, "rb") as f:
            head = f.read(16)
            if head[:3] != b"\x02\x00\x01":
                return None
            seg2 = struct.unpack_from("<i", head, 3)[0]
            f.seek(seg2)
            needle = f.read(64)
        return (seg2, needle) if len(needle) == 64 else None
    except OSError:
        return None


# ------------------------------------------------------------- carte radar

def _img_entries(directory: Path) -> dict[str, tuple[int, int]]:
    """Archive IMG version 1 : la liste des fichiers est dans le .dir à côté."""
    raw = directory.read_bytes()
    entries = {}
    for i in range(len(raw) // 32):
        offset, size = struct.unpack_from("<II", raw, 32 * i)
        name = raw[32 * i + 8:32 * i + 32].split(b"\0")[0].decode("latin-1").lower()
        entries[name] = (offset * 2048, size * 2048)
    return entries


def _decode_dxt1(raw: bytes, width: int, height: int) -> Image.Image:
    """Décompression DXT1 (blocs de 4 x 4 pixels, 2 couleurs 565 + 16 index 2 bits)."""
    blocks = np.frombuffer(raw, dtype=np.uint8, count=width * height // 2).reshape(-1, 8)
    c0 = blocks[:, 0].astype(np.uint16) | (blocks[:, 1].astype(np.uint16) << 8)
    c1 = blocks[:, 2].astype(np.uint16) | (blocks[:, 3].astype(np.uint16) << 8)

    def rgb(c):
        return np.stack([((c >> 11) & 31) * 255 // 31, ((c >> 5) & 63) * 255 // 63,
                         (c & 31) * 255 // 31], axis=1).astype(np.int32)

    p0, p1 = rgb(c0), rgb(c1)
    four = (c0 > c1)[:, None]
    p2 = np.where(four, (2 * p0 + p1) // 3, (p0 + p1) // 2)
    p3 = np.where(four, (p0 + 2 * p1) // 3, 0)
    palette = np.stack([p0, p1, p2, p3], axis=1)              # (n, 4, 3)
    alpha = np.where(four, 255, np.array([255, 255, 255, 0])[None, :].repeat(len(c0), 0))
    alpha = np.where(four, 255, alpha)
    bits = blocks[:, 4:8].astype(np.uint32)
    bits = bits[:, 0] | (bits[:, 1] << 8) | (bits[:, 2] << 16) | (bits[:, 3] << 24)
    idx = (bits[:, None] >> (2 * np.arange(16, dtype=np.uint32))[None, :]) & 3   # (n, 16)
    n = len(c0)
    pix = palette[np.arange(n)[:, None], idx]                  # (n, 16, 3)
    a = np.take_along_axis(np.broadcast_to(alpha, (n, 4)), idx.astype(np.int64), axis=1)
    rgba = np.concatenate([pix, a[..., None]], axis=2).astype(np.uint8)
    bw, bh = width // 4, height // 4
    rgba = rgba.reshape(bh, bw, 4, 4, 4).transpose(0, 2, 1, 3, 4).reshape(height, width, 4)
    return Image.fromarray(rgba, "RGBA")


def _decode_texture(txd: bytes) -> Image.Image:
    """Première texture d'un TXD PC (D3D8) : DXT1 ou 32 bits non compressée."""
    if struct.unpack_from("<I", txd, 0)[0] != 0x16:
        raise ValueError("TXD invalide")
    o = 12
    o += 12 + struct.unpack_from("<I", txd, o + 4)[0]       # struct du dictionnaire
    if struct.unpack_from("<I", txd, o)[0] != 0x15:
        raise ValueError("Texture native absente")
    o += 24                                                  # en-têtes texture + struct
    width, height, depth, _levels, _type, compression = struct.unpack_from("<HHBBBB", txd, o + 80)
    size = struct.unpack_from("<I", txd, o + 88)[0]
    pixels = txd[o + 92:o + 92 + size]
    if compression == 1 and size >= width * height // 2:
        return _decode_dxt1(pixels, width, height)
    if depth == 32 and size >= width * height * 4:
        return Image.frombuffer("RGBA", (width, height), pixels, "raw", "BGRA", 0, 1)
    raise ValueError(f"Format de texture non géré (profondeur {depth}, compression {compression})")


def build_radar_map(game_dir: str, out: Path) -> Path:
    """Assemble les 64 tuiles radar sur un fond bleu (au cas où certaines zones
    seraient transparentes)."""
    models = Path(game_dir) / "models"
    entries = _img_entries(models / "gta3.dir")
    size = MAP_TILES * TILE_PX
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    with open(models / "gta3.img", "rb") as f:
        for k in range(MAP_TILES * MAP_TILES):
            entry = entries.get(f"radar{k:02d}.txd")
            if not entry:
                continue
            f.seek(entry[0])
            try:
                tile = _decode_texture(f.read(entry[1]))
            except (ValueError, OSError, struct.error):
                continue
            if tile.size != (TILE_PX, TILE_PX):
                tile = tile.resize((TILE_PX, TILE_PX))
            canvas.paste(tile, ((k % MAP_TILES) * TILE_PX, (k // MAP_TILES) * TILE_PX))
    background = Image.new("RGB", (size, size), WATER)
    background.paste(canvas, (0, 0), canvas)
    # Agrandissement x2 lissé pour un zoom plus agréable
    background = background.resize((size * 2, size * 2), Image.LANCZOS)
    background.save(out)
    return out


def world_to_map(x: float, y: float, map_size: float) -> tuple[float, float]:
    s = map_size / (2 * WORLD_HALF)
    return (x + WORLD_HALF) * s, (WORLD_HALF - y) * s


def map_to_world(px: float, py: float, map_size: float) -> tuple[float, float]:
    s = map_size / (2 * WORLD_HALF)
    return px / s - WORLD_HALF, WORLD_HALF - py / s
