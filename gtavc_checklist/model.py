"""État du jeu lu en mémoire ou dans une sauvegarde."""

import struct
import time
from dataclasses import dataclass, field

# Modèles des pickups utiles
MODEL_PACKAGE = 410           # paquet caché
MODEL_RAMPAGE = 383           # icône de rampage (« killfrenzy »)

PACKAGES_VAR = 1306           # paquets trouvés (recopié par le script PACKAGE)
TOTAL_PACKAGES = 100
NUM_PROPERTIES = 15


@dataclass
class Pickup:
    model: int
    type: int
    x: float
    y: float
    z: float


@dataclass
class Snapshot:
    source: str                                   # "memory" ou "save"
    label: str                                    # texte pour la barre d'état
    globals_raw: bytes = b""                      # espace des variables globales
    progress: tuple[float, float] | None = None   # points de progression faits / total
    properties: list[bool] | None = None          # 15 propriétés achetées
    threads: list[str] | None = None              # scripts en cours (minuscules)
    pickups: list[Pickup] | None = None           # pickups présents (paquets, rampages)
    pickups_reliable: bool = False                # True si le tableau complet a été lu
    player: tuple[float, float, float, float] | None = None  # x, y, z, cap (radians)
    timestamp: float = field(default_factory=time.time)
    diagnostics: dict = field(default_factory=dict)

    # -- Variables globales --------------------------------------------
    def g(self, var: int) -> int:
        off = var * 4
        if off + 4 > len(self.globals_raw):
            return 0
        return struct.unpack_from("<i", self.globals_raw, off)[0]

    @property
    def has_globals(self) -> bool:
        return len(self.globals_raw) > 4 * 8000

    @property
    def stats(self):
        """Pour l'interface : la progression du jeu, si elle est connue."""
        return self.progress

    @property
    def progress_percent(self) -> float | None:
        if not self.progress or self.progress[1] <= 0:
            return None
        made, total = self.progress
        return max(0.0, min(100.0, made * 100.0 / total))
