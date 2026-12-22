"""Lecture en direct de la mémoire de gta-vc.exe (lecture seule).

Adresses connues essayées en premier ; sinon les structures sont retrouvées en
balayant l'image de l'exécutable, puis mémorisées par build dans
%APPDATA%/GTAVC_Checklist/addresses.json.
"""

import ctypes
import ctypes.wintypes as wt
import math
import struct
import time
from pathlib import Path

from . import gamefiles
from .model import MODEL_PACKAGE, MODEL_RAMPAGE, NUM_PROPERTIES, Pickup, Snapshot

PROCESS_NAMES = {"gta-vc.exe", "gta_vc.exe", "gta-vc"}

# CWorld::Players[0] (le 1er champ est le CPed*), selon les versions
PLAYERS_CANDIDATES = (0x949D30, 0x94AD28)   # Rockstar Launcher, puis 1.0 boîte
# Statistiques (variables CStats séparées) par build : progression (2 flottants)
# et les 15 octets « propriété achetée ».
BUILD_RGL = "73b400-48982736"
STATS_BY_BUILD: dict[str, dict[str, int]] = {
    # relevé dans le code qui calcule le pourcentage (ProgressMade / TotalProgressInGame)
    # propriétés : tableau mis à 1 par CStats::AddPropertyAsOwned (opcode add_property)
    BUILD_RGL: {"progress": 0x9B5CE4, "total": 0x973B14, "properties": 0xA0FB05},
}
VERSIONS = {BUILD_RGL: "Rockstar Launcher"}
ACTIVE_SCRIPTS_HEAD = {BUILD_RGL: 0x974340}   # CTheScripts::pActiveScripts
NUM_PICKUPS = 336
PICKUP_SIZE = 52
PICKUP_MODELS = {MODEL_PACKAGE, MODEL_RAMPAGE}
SCRIPT_NAME_OFFSET = 8        # CRunningScript : suivant, précédent, nom[8], ip...

k32 = ctypes.WinDLL("kernel32", use_last_error=True)

PROCESS_VM_READ = 0x0010
PROCESS_QUERY_INFORMATION = 0x0400
TH32CS_SNAPPROCESS = 0x2
TH32CS_SNAPMODULE = 0x8
TH32CS_SNAPMODULE32 = 0x10
MEM_COMMIT = 0x1000
PAGE_NOACCESS = 0x01
PAGE_GUARD = 0x100
STILL_ACTIVE = 259


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wt.DWORD),
                ("cntThreads", wt.DWORD), ("th32ParentProcessID", wt.DWORD),
                ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
                ("szExeFile", ctypes.c_wchar * 260)]


class MODULEENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("th32ModuleID", wt.DWORD), ("th32ProcessID", wt.DWORD),
                ("GlblcntUsage", wt.DWORD), ("ProccntUsage", wt.DWORD),
                ("modBaseAddr", ctypes.c_void_p), ("modBaseSize", wt.DWORD),
                ("hModule", wt.HMODULE), ("szModule", ctypes.c_wchar * 256),
                ("szExePath", ctypes.c_wchar * 260)]


class MEMORY_BASIC_INFORMATION(ctypes.Structure):
    _fields_ = [("BaseAddress", ctypes.c_void_p), ("AllocationBase", ctypes.c_void_p),
                ("AllocationProtect", wt.DWORD), ("PartitionId", wt.WORD),
                ("RegionSize", ctypes.c_size_t), ("State", wt.DWORD),
                ("Protect", wt.DWORD), ("Type", wt.DWORD)]


k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
k32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
k32.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
k32.Module32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(MODULEENTRY32W)]
k32.OpenProcess.restype = wt.HANDLE
k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
k32.CloseHandle.argtypes = [wt.HANDLE]
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                  ctypes.POINTER(ctypes.c_size_t)]
k32.VirtualQueryEx.restype = ctypes.c_size_t
k32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.POINTER(MEMORY_BASIC_INFORMATION),
                               ctypes.c_size_t]
k32.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
INVALID_HANDLE = wt.HANDLE(-1).value


def find_game_process() -> int | None:
    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snap == INVALID_HANDLE:
        return None
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(entry)
        ok = k32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            if entry.szExeFile.lower() in PROCESS_NAMES:
                return entry.th32ProcessID
            ok = k32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)
    return None


def _main_module(pid: int) -> tuple[int, int, str] | None:
    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32, pid)
    if snap == INVALID_HANDLE:
        return None
    try:
        entry = MODULEENTRY32W()
        entry.dwSize = ctypes.sizeof(entry)
        if k32.Module32FirstW(snap, ctypes.byref(entry)):
            return entry.modBaseAddr, entry.modBaseSize, entry.szExePath
    finally:
        k32.CloseHandle(snap)
    return None


def _find_all(data: bytes, needle: bytes):
    i = data.find(needle)
    while i >= 0:
        yield i
        i = data.find(needle, i + 1)


class GameNotRunning(Exception):
    pass


class GameMemory:
    """Connexion à un processus gta-vc.exe et lecture des structures utiles."""

    def __init__(self, pid: int, main_scm_hint: str | None = None):
        self.pid = pid
        self.handle = k32.OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_INFORMATION, False, pid)
        if not self.handle:
            raise PermissionError("Impossible d'ouvrir le processus du jeu "
                                  "(lance l'appli avec les mêmes droits que le jeu).")
        mod = None
        for _ in range(20):
            mod = _main_module(pid)
            if mod:
                break
            time.sleep(0.1)
        if not mod:
            self.close()
            raise GameNotRunning("Module principal introuvable")
        self.base, self.size, self.exe_path = mod
        self.game_dir = str(Path(self.exe_path).parent)
        self.build_key = self._build_key()
        self.version = VERSIONS.get(self.build_key, "version inconnue")
        self.addr: dict[str, int] = {}
        self._image: bytes | None = None
        self._last_scan = 0.0
        self._scm = None
        for d in (self.game_dir, main_scm_hint):
            if d and not self._scm:
                self._scm = gamefiles.scm_signature(Path(d) / "data" / "main.scm")
        cache = gamefiles.load_json("addresses.json", {})
        self.addr.update(cache.get(self.build_key, {}))

    # -- Bas niveau ------------------------------------------------------
    def close(self):
        if self.handle:
            k32.CloseHandle(self.handle)
            self.handle = None

    def alive(self) -> bool:
        code = wt.DWORD()
        return bool(self.handle) and k32.GetExitCodeProcess(self.handle, ctypes.byref(code)) \
            and code.value == STILL_ACTIVE

    def read(self, addr: int, size: int) -> bytes | None:
        if addr <= 0 or size <= 0:
            return None
        buf = ctypes.create_string_buffer(size)
        got = ctypes.c_size_t()
        if not k32.ReadProcessMemory(self.handle, ctypes.c_void_p(addr), buf, size, ctypes.byref(got)):
            return None
        return buf.raw[:got.value] if got.value == size else None

    def u32(self, addr: int) -> int | None:
        b = self.read(addr, 4)
        return struct.unpack("<I", b)[0] if b else None

    def i32(self, addr: int) -> int | None:
        b = self.read(addr, 4)
        return struct.unpack("<i", b)[0] if b else None

    def _build_key(self) -> str:
        try:
            with open(self.exe_path, "rb") as f:
                head = f.read(4096)
            pe = struct.unpack_from("<I", head, 0x3C)[0]
            stamp = struct.unpack_from("<I", head, pe + 8)[0]
            return f"{self.size:x}-{stamp:x}"
        except (OSError, struct.error):
            return f"{self.size:x}"

    def _read_image(self) -> bytes:
        """Copie de toute l'image de l'exécutable (sections non lisibles = zéros)."""
        out = bytearray(self.size)
        addr, end = self.base, self.base + self.size
        mbi = MEMORY_BASIC_INFORMATION()
        while addr < end:
            if not k32.VirtualQueryEx(self.handle, ctypes.c_void_p(addr), ctypes.byref(mbi),
                                      ctypes.sizeof(mbi)):
                break
            region_end = min(end, (mbi.BaseAddress or 0) + mbi.RegionSize)
            if mbi.State == MEM_COMMIT and not (mbi.Protect & (PAGE_NOACCESS | PAGE_GUARD)):
                chunk = self.read(addr, region_end - addr)
                if chunk:
                    out[addr - self.base:region_end - self.base] = chunk
            addr = max(region_end, addr + 0x1000)
        return bytes(out)

    def _in_image(self, p: int) -> bool:
        return self.base <= p < self.base + self.size

    def image(self) -> bytes:
        if self._image is None:
            self._image = self._read_image()
        return self._image

    # -- Recherche des structures ----------------------------------------
    def _save_cache(self):
        cache = gamefiles.load_json("addresses.json", {})
        cache[self.build_key] = self.addr
        gamefiles.save_json("addresses.json", cache)

    def resolve(self, force: bool = False) -> None:
        wanted = ("script_space", "pickups_anchor", "players", "active_scripts_head")
        missing = [k for k in wanted if k not in self.addr]
        if not missing or (not force and time.time() - self._last_scan < 5):
            return
        self._last_scan = time.time()
        changed = False
        for key in missing:
            try:
                value = getattr(self, f"_find_{key}")()
            except (OSError, ValueError, struct.error):
                value = None
            if value:
                self.addr[key] = value
                changed = True
        self._image = None
        if changed:
            self._save_cache()

    def _find_script_space(self) -> int | None:
        if not self._scm:
            return None
        seg2, needle = self._scm
        img = self.image()
        i = img.find(needle)
        while i >= 0:
            ss = self.base + i - seg2
            if self.read(ss, 3) == b"\x02\x00\x01":
                return ss
            i = img.find(needle, i + 1)
        return None

    def _find_pickups_anchor(self) -> int | None:
        """Un paquet ou rampage encore présent, pour situer CPickups::aPickUps
        (la position est en tête de chaque CPickup)."""
        known = gamefiles.load_json("positions.json", {})
        spots = [(MODEL_PACKAGE, p) for p in known.get("packages", [])]
        spots += [(MODEL_RAMPAGE, p) for r in known.get("rampages", []) for p in r]
        img = self.image()
        for model, (x, y, z) in spots:
            needle = struct.pack("<3f", x, y, z)
            i = img.find(needle)
            while i >= 0:
                if i + PICKUP_SIZE <= len(img) \
                        and struct.unpack_from("<h", img, i + 34)[0] == model and img[i + 46]:
                    return self.base + i
                i = img.find(needle, i + 1)
        return None

    def _ped_pos(self, ped: int):
        raw = self.read(ped, 0x40) if ped else None
        if not raw or not self._in_image(struct.unpack_from("<I", raw, 0)[0]):
            return None                       # 1er champ = vtable dans l'exécutable
        fx, fy = struct.unpack_from("<2f", raw, 0x14)
        x, y, z = struct.unpack_from("<3f", raw, 0x34)
        if not all(math.isfinite(v) for v in (x, y, z, fx, fy)):
            return None
        if not (abs(x) < 2500 and abs(y) < 2500 and -150 < z < 1500):
            return None
        return x, y, z, math.atan2(-fx, fy)

    def _find_players(self) -> int | None:
        for cand in PLAYERS_CANDIDATES:
            ped = self.u32(cand)
            if ped and self._ped_pos(ped):
                return cand
        return None

    def _find_active_scripts_head(self) -> int | None:
        """CTheScripts::pActiveScripts : la variable (hors du tableau des scripts)
        qui pointe sur le premier script actif. On garde la plus longue chaîne
        contenant « main » dont le premier élément n'a pas de précédent."""
        import numpy as np
        cand = ACTIVE_SCRIPTS_HEAD.get(self.build_key)
        if cand and "main" in (self._script_names(cand) or []):
            return cand
        img = self.image()
        recs = [self.base + i - SCRIPT_NAME_OFFSET for i in _find_all(img, b"main\0\0\0\0")]
        if not recs:
            return None
        lo, hi = min(recs) - 0x20000, max(recs) + 0x20000
        words = np.frombuffer(img, dtype="<u4", count=len(img) // 4)
        best, best_len = None, 0
        for i in np.nonzero((words >= lo) & (words < hi))[0]:
            head = self.base + int(i) * 4
            if lo <= head < hi:
                continue
            names = self._script_names(head)
            if not names or "main" not in names or len(names) <= best_len:
                continue
            if self.u32((self.u32(head) or 0) + 4) == 0:
                best, best_len = head, len(names)
        return best

    def _script_names(self, head_ptr: int) -> list[str] | None:
        p = self.u32(head_ptr)
        names, seen = [], set()
        while p and p not in seen and len(names) < 200:
            seen.add(p)
            raw = self.read(p, 16)
            if not raw:
                return None
            name = raw[SCRIPT_NAME_OFFSET:16].split(b"\0")[0]
            if not name or not all(48 <= c < 123 for c in name):
                return None
            names.append(name.decode("latin-1").lower())
            p = struct.unpack_from("<I", raw, 0)[0]
        return names

    # -- Lecture -----------------------------------------------------------
    def global_var(self, var: int) -> int | None:
        ss = self.addr.get("script_space")
        return self.i32(ss + var * 4) if ss else None

    def snapshot(self) -> Snapshot:
        if not self.alive():
            raise GameNotRunning()
        self.resolve()
        snap = Snapshot(source="memory", label=f"Jeu en direct — version {self.version}")
        diag = {"Version": self.version, "Exécutable": self.exe_path, "Build": self.build_key}

        ss = self.addr.get("script_space")
        if ss and self._scm:
            raw = self.read(ss, self._scm[0])
            if raw:
                snap.globals_raw = raw

        anchor = self.addr.get("pickups_anchor")
        if anchor:
            snap.pickups = self._read_pickups(anchor)
            snap.pickups_reliable = snap.pickups is not None

        st = STATS_BY_BUILD.get(self.build_key)
        if st:
            made_raw, total_raw = self.read(st["progress"], 4), self.read(st["total"], 4)
            props = self.read(st["properties"], NUM_PROPERTIES) if "properties" in st else None
            if made_raw and total_raw:
                made, total = struct.unpack("<f", made_raw)[0], struct.unpack("<f", total_raw)[0]
                if total == 154.0 and 0 <= made <= 154:
                    snap.progress = (made, total)
                    if props:
                        snap.properties = [b != 0 for b in props]

        act = self.addr.get("active_scripts_head")
        if act:
            snap.threads = self._script_names(act)

        pl = self.addr.get("players")
        if pl:
            snap.player = self._ped_pos(self.u32(pl) or 0)

        for key, value in self.addr.items():
            diag[key] = f"{value:#x}"
        snap.diagnostics = diag
        return snap

    def _read_pickups(self, anchor: int) -> list[Pickup] | None:
        """Lit une fenêtre couvrant forcément tout le tableau autour de l'ancre."""
        start = max(self.base, anchor - (NUM_PICKUPS - 1) * PICKUP_SIZE)
        count = (anchor - start) // PICKUP_SIZE + NUM_PICKUPS
        raw = self.read(start, count * PICKUP_SIZE)
        if not raw:
            return None
        out = []
        for i in range(count):
            o = i * PICKUP_SIZE
            ptype, removed = raw[o + 46], raw[o + 47]
            model = struct.unpack_from("<h", raw, o + 34)[0]
            if model not in PICKUP_MODELS or ptype == 0 or ptype > 20 or removed:
                continue
            x, y, z = struct.unpack_from("<3f", raw, o)
            out.append(Pickup(model, ptype, x, y, z))
        return out
