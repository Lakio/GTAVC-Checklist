"""Catalogue de tout ce qu'il faut faire pour le 100 %, avec la règle de détection.

Les numéros de variables globales ($N) viennent du main.scm d'origine : chaque
mission met son drapeau à 1 juste avant d'ajouter son point de progression. Le
jeu compte 154 points ; ce catalogue les couvre tous (vérifié sur des
sauvegardes : le total calculé est égal à la progression du jeu).

Règles (évaluées dans rules.py) :
    ("g>=", var, n)        variable globale >= n
    ("g==", var, n)        variable globale == n
    ("g!=0", var)          variable globale non nulle
    ("any!=0", v1, v2...)  l'une des variables globales est non nulle
    ("prop", n)            propriété n achetée (statistiques)
    ("import", n)          au moins n listes de Sunshine Autos terminées
    ("packages",)          100 paquets cachés ramassés
    None                   pas de détection : à cocher à la main
"""

from dataclasses import dataclass, field


@dataclass
class Item:
    id: str
    name: str
    category: str
    rule: tuple | None
    pos: tuple[float, float] | None = None  # coordonnées monde (x, y)
    approx: bool = False                     # position approximative
    note: str = ""
    group: str = ""                          # sous-groupe (donneur de mission...)


@dataclass
class Category:
    id: str
    name: str
    items: list[Item] = field(default_factory=list)


# Lieux de départ, relevés dans le main.scm (zones qui lancent les missions)
LOC = {
    "old_friend": (204, -1288), "lawyer": (119, -827), "cortez": (-247, -1360),
    "diaz": (-378, -551), "kent_paul": (491, -78), "avery": (257, -232),
    "malibu": (464, -58), "phil": (-1101, 343), "film": (-69, 933),
    "vercetti": (-378, -580), "bar_brawl": (-397, -561), "cop_land": (-348, -542),
    "printworks": (-1063, -279), "mitch": (-597, 653), "umberto": (-1170, -607),
    "poulet": (-962, 143), "love_fist": (-876, 1159), "phone": (-666, 1232),
    "kaufman": (-1003, 207), "stadium": (-1110, 1331), "sunshine": (-968, -827),
    "ice_cream": (-866, -572), "rc_raider": (-1235, -1236), "rc_bandit": (718, 701),
    "rc_baron": (308, 1255), "boatyard": (-586, -1507),
}

# Propriétés : (n° utilisé par add_property, nom, n° de la mission d'achat)
PROPERTIES = [
    (0, "Malibu Club", 41), (1, "Imprimerie (Print Works)", 36),
    (2, "Studios InterGlobal Films", 38), (3, "Usine de glaces Cherry Popper", 39),
    (4, "Sunshine Autos", 37), (5, "Kaufman Cabs", 40), (6, "Chantier naval", 42),
    (7, "Pole Position Club", 43), (8, "Vice Point", 49), (9, "Links View Apartment", 45),
    (10, "El Swanko Casa", 44), (11, "1102 Washington Street", 48),
    (12, "Ocean Heights Apartment", 47), (13, "Skumole Shack", 50),
    (14, "Hyman Condo", 46),
]

NUM_RAMPAGES = 35
RAMPAGE_FIRST_FLAG = 1439     # 1 quand le rampage n est réussi
RAMPAGES_PASSED_VAR = 1403
NUM_JUMPS = 36
JUMP_FIRST_FLAG = 795
ROBBERIES_VAR = 1531          # magasins braqués ; -1 une fois les 15 faits


def item_spot_specs() -> dict[str, tuple]:
    """Éléments placés d'après les positions extraites du main.scm (gamefiles)."""
    specs = {}
    for n in range(NUM_RAMPAGES):
        specs[f"rmp_{n + 1}"] = ("rampages", n)
    for n in range(NUM_JUMPS):
        specs[f"usj_{n + 1}"] = ("jumps", n)
    for idx, _name, mission in PROPERTIES:
        specs[f"prop_{idx}"] = ("props", str(mission))
    specs["asset_pole"] = ("props", "43")
    return specs


def _strand(cat, group, missions, loc):
    """Missions d'un même donneur : [(drapeau, nom), ...]."""
    return [Item(f"m_{flag}", name, cat, ("g!=0", flag), LOC.get(loc), group=group)
            for flag, name in missions]


def build_catalog() -> list[Category]:
    cats: list[Category] = []

    # ------------------------------------------------------------- Histoire
    c = Category("story", "Histoire")
    c.items += _strand(c.id, "Ken Rosenberg", [
        (222, "An Old Friend"), (224, "The Party"), (225, "Back Alley Brawl"),
        (226, "Jury Fury"), (227, "Riot")], "lawyer")
    c.items[0].pos = LOC["old_friend"]
    c.items += _strand(c.id, "Colonel Cortez", [
        (229, "Treacherous Swine"), (230, "Mall Shootout"), (231, "Guardian Angels"),
        (232, "Sir, Yes Sir!"), (233, "All Hands On Deck!")], "cortez")
    c.items += _strand(c.id, "Ricardo Diaz", [
        (235, "The Chase"), (236, "Phnom Penh '86"), (237, "The Fastest Boat"),
        (238, "Supply & Demand"), (239, "Rub Out")], "diaz")
    c.items += _strand(c.id, "Kent Paul", [(242, "Death Row")], "kent_paul")
    c.items += _strand(c.id, "Avery Carrington", [
        (244, "Four Iron"), (245, "Demolition Man"), (246, "Two Bit Hit")], "avery")
    c.items += _strand(c.id, "Ken Rosenberg (Malibu)", [(248, "No Escape?")], "malibu")
    c.items += _strand(c.id, "Malibu Club", [
        (249, "The Shootist"), (250, "The Driver"), (251, "The Job")], "malibu")
    c.items += _strand(c.id, "Phil Cassidy", [
        (254, "Gun Runner"), (255, "Boomshine Saigon")], "phil")
    c.items += _strand(c.id, "Tommy Vercetti", [(266, "Shakedown")], "vercetti")
    c.items += _strand(c.id, "Tommy Vercetti", [(267, "Bar Brawl")], "bar_brawl")
    c.items += _strand(c.id, "Tommy Vercetti", [(268, "Cop Land")], "cop_land")
    c.items += _strand(c.id, "Fin de l'histoire", [
        (269, "Cap the Collector"), (270, "Keep Your Friends Close...")], "vercetti")
    c.items[-2].pos = None
    cats.append(c)

    # -------------------------------------------------- Missions de contacts
    c = Category("contacts", "Autres contacts")
    c.items += _strand(c.id, "Umberto Robina", [
        (279, "Stunt Boat Challenge"), (280, "Cannon Fodder"), (281, "Naval Engagement"),
        (282, "Trojan Voodoo")], "umberto")
    c.items += _strand(c.id, "Auntie Poulet", [
        (284, "Juju Scramble"), (285, "Bombs Away!"), (286, "Dirty Lickin's")], "poulet")
    c.items += _strand(c.id, "Love Fist", [
        (288, "Love Juice"), (289, "Psycho Killer"), (290, "Publicity Tour")], "love_fist")
    c.items += _strand(c.id, "Mitch Baker", [
        (275, "Alloy Wheels of Steel"), (276, "Messing with the Man"), (277, "Hog Tied")],
        "mitch")
    c.items += _strand(c.id, "Cabines téléphoniques (assassinats)", [
        (298, "Road Kill"), (299, "Waste the Wife"), (300, "Autocide (2 points)"),
        (301, "Check Out at the Check In"), (302, "Loose Ends")], "phone")
    cats.append(c)

    # ----------------------------------------------------------- Propriétés
    c = Category("assets", "Propriétés et entreprises")
    for idx, name, _mission in PROPERTIES:
        c.items.append(Item(f"prop_{idx}", f"Acheter : {name}", c.id, ("prop", idx),
                            group="Achats"))
    c.items += _strand(c.id, "Imprimerie", [
        (272, "Spilling the Beans"), (273, "Hit the Courier")], "printworks")
    c.items += _strand(c.id, "Studios InterGlobal Films", [
        (257, "Recruitment Drive"), (258, "Dildo Dodo"), (259, "Martha's Mug Shot"),
        (260, "G-spotlight")], "film")
    c.items += _strand(c.id, "Kaufman Cabs", [
        (308, "V.I.P."), (309, "Friendly Rivalry"), (310, "Cabmaggedon")], "kaufman")
    c.items += _strand(c.id, "Usine de glaces", [(612, "Distribution")], "ice_cream")
    c.items += _strand(c.id, "Chantier naval", [(607, "Checkpoint Charlie")], "boatyard")
    c.items.append(Item("asset_pole", "Pole Position Club : dépenser assez au club", c.id,
                        ("g!=0", 1096), group="Pole Position Club"))
    c.items += _strand(c.id, "Sunshine Autos : courses", [
        (1588, "Terminal Velocity"), (1589, "Ocean Drive"), (1590, "Border Run"),
        (1591, "Capital Cruise"), (1592, "Tour!"), (1593, "V.C. Endurance")], "sunshine")
    for n in range(4):
        c.items.append(Item(f"import_{n + 1}", f"Sunshine Autos : liste d'import n°{n + 1}",
                            c.id, ("import", n + 1), LOC["sunshine"],
                            group="Sunshine Autos : listes de voitures",
                            note="6 voitures à livrer par liste."))
    cats.append(c)

    # ------------------------------------------------------ Missions annexes
    c = Category("side", "Missions annexes")
    for flag, name, note in [
            (373, "Taxi — 100 clients", "N'importe quel taxi."),
            (1581, "Ambulancier — niveau 12", "N'importe quelle ambulance."),
            (1583, "Pompier — niveau 12", "N'importe quel camion de pompiers."),
            (1582, "Justicier — niveau 12", "N'importe quel véhicule de police."),
            (389, "Livreur de pizzas — niveau 10", "Scooter devant une Pizza.")]:
        c.items.append(Item(f"m_{flag}", name, c.id, ("g!=0", flag), group="Véhicules",
                            note=note))
    c.items += _strand(c.id, "Stade Hyman Memorial", [
        (1597, "Hotring"), (1598, "Bloodring"), (55, "Dirtring")], "stadium")
    for flag, name in [(1584, "Downtown"), (1585, "Ocean Beach"), (1586, "Vice Point"),
                       (1587, "Little Haiti")]:
        c.items.append(Item(f"m_{flag}", f"Checkpoint en hélico — {name}", c.id,
                            ("g!=0", flag), group="Checkpoints en hélico"))
    for flag, name in [(363, "Trial by Dirt"), (364, "Test Track"), (339, "PCJ Playground"),
                       (351, "Cone Crazy")]:
        c.items.append(Item(f"m_{flag}", name, c.id, ("g!=0", flag), group="Épreuves"))
    c.items += _strand(c.id, "Voitures télécommandées", [(8156, "RC Raider Pickup")],
                       "rc_raider")
    c.items += _strand(c.id, "Voitures télécommandées", [(8241, "RC Bandit Race")],
                       "rc_bandit")
    c.items += _strand(c.id, "Voitures télécommandées", [(8485, "RC Baron Race")],
                       "rc_baron")
    c.items += _strand(c.id, "Ammu-Nation", [(108, "Stand de tir (Weapon Range)")], "phone")
    c.items[-1].approx = True
    c.items.append(Item("robberies", "Braquer les 15 magasins", c.id,
                        ("g==", ROBBERIES_VAR, -1), group="Braquages",
                        note="Viser le caissier jusqu'à ce qu'il donne l'argent."))
    cats.append(c)

    # --------------------------------------------------------------- Rampages
    c = Category("rampages", "Rampages")
    for n in range(NUM_RAMPAGES):
        c.items.append(Item(f"rmp_{n + 1}", f"Rampage n°{n + 1}", c.id,
                            ("g!=0", RAMPAGE_FIRST_FLAG + n)))
    cats.append(c)

    # ---------------------------------------------------------- Sauts uniques
    c = Category("jumps", "Sauts uniques")
    for n in range(NUM_JUMPS):
        c.items.append(Item(f"usj_{n + 1}", f"Saut unique n°{n + 1}", c.id,
                            ("g!=0", JUMP_FIRST_FLAG + n), note="Point = zone d'élan."))
    cats.append(c)

    # ---------------------------------------------------------- Collectibles
    c = Category("collectibles", "Collectibles")
    c.items.append(Item("col_packages", "100 paquets cachés", c.id, ("packages",)))
    cats.append(c)

    return cats


def all_items(cats: list[Category]) -> list[Item]:
    return [it for c in cats for it in c.items]
