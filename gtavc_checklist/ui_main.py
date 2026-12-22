"""Fenêtre principale : checklist à gauche, carte à droite."""

from collections import defaultdict
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QBrush, QColor, QFont, QKeySequence
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QDialogButtonBox,
                               QFileDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QProgressBar,
                               QPushButton, QSplitter, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from . import APP_NAME, __version__, gamefiles
from .catalog import Item, all_items, build_catalog, item_spot_specs
from .model import TOTAL_PACKAGES, Snapshot
from .rules import CollectState, compute_packages, evaluate
from .source import SourceController
from .ui_map import LAYERS, MapView

STATUS_COLORS = {"ok": "#2ecc71", "warn": "#f39c12", "off": "#7f8c8d"}
ROLE_ITEM = Qt.UserRole + 1
CATEGORY_LAYERS = {"rampages": "rampages", "jumps": "jumps"}


class MainWindow(QMainWindow):
    def __init__(self, game_dir: str | None, map_path: str | None, known: dict):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.resize(1500, 900)
        self.settings = gamefiles.load_json("settings.json", {})
        self.manual: dict[str, bool] = gamefiles.load_json("progress.json", {})
        self.game_dir = game_dir
        self.known = known
        self.cats = build_catalog()
        self.items = all_items(self.cats)
        # positions de chaque élément : (x, y, exacte) — main.scm, sinon catalogue
        specs = item_spot_specs()
        self.spots: dict[str, list[tuple[float, float, bool]]] = {}
        for it in self.items:
            if it.id in specs:
                kind, n = specs[it.id]
                pts = known.get(kind, [])
                if isinstance(pts, dict):               # positions uniques par clé
                    if pts.get(n):
                        self.spots[it.id] = [(pts[n][0], pts[n][1], True)]
                elif n < len(pts) and pts[n]:
                    self.spots[it.id] = [(p[0], p[1], True) for p in pts[n]]
            elif it.pos:
                self.spots[it.id] = [(it.pos[0], it.pos[1], not it.approx)]
        self.snap: Snapshot | None = None
        self.coll = CollectState()
        self.auto: dict[str, bool | None] = {}

        self._build_ui(map_path)
        self._build_menu()
        self.refresh()

        self.source = SourceController(self)
        self.source.worker.game_dir = game_dir
        self.source.worker.snapshot.connect(self.on_snapshot)
        self.source.worker.status.connect(self.on_status)
        if self.settings.get("source_mode") == "save" and self.settings.get("save_path") \
                and Path(self.settings["save_path"]).exists():
            self.source.worker.mode = "save"
            self.source.worker.save_path = Path(self.settings["save_path"])
        self.source.start()

    # ================================================================ UI
    def _build_ui(self, map_path):
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(8, 8, 8, 4)

        # -- En-tête : progression globale et source ----------------------
        head = QHBoxLayout()
        self.lbl_total = QLabel()
        self.lbl_total.setFont(QFont(self.font().family(), 13, QFont.Bold))
        self.bar_total = QProgressBar()
        self.bar_total.setMaximumWidth(320)
        self.bar_total.setTextVisible(True)
        self.lbl_ingame = QLabel()
        self.lbl_ingame.setToolTip("Pourcentage calculé par le jeu (statistique « progression »)")
        head.addWidget(self.lbl_total)
        head.addWidget(self.bar_total)
        head.addSpacing(16)
        head.addWidget(self.lbl_ingame)
        head.addStretch(1)
        self.lbl_source = QLabel()
        self.lbl_source.setTextFormat(Qt.RichText)
        head.addWidget(self.lbl_source)
        root.addLayout(head)

        split = QSplitter(Qt.Horizontal)
        root.addWidget(split, 1)

        # -- Checklist ------------------------------------------------------
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        tools = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Rechercher…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.apply_filter)
        self.chk_hide_done = QCheckBox("Masquer les terminés")
        self.chk_hide_done.setChecked(self.settings.get("hide_done", False))
        self.chk_hide_done.toggled.connect(self.apply_filter)
        self.chk_hide_done.toggled.connect(self._save_settings)
        tools.addWidget(self.search, 1)
        tools.addWidget(self.chk_hide_done)
        lv.addLayout(tools)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Élément", "État", "Détecté par"])
        self.tree.setUniformRowHeights(True)
        self.tree.setAlternatingRowColors(True)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.tree.header().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.tree.itemChanged.connect(self.on_item_changed)
        self.tree.itemClicked.connect(self.on_item_clicked)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.on_context_menu)
        lv.addWidget(self.tree, 1)
        split.addWidget(left)

        # -- Carte ----------------------------------------------------------
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        layer_bar = QHBoxLayout()
        self.layer_checks: dict[str, QCheckBox] = {}
        hidden = set(self.settings.get("hidden_layers", []))
        for key, (label, color, _r) in LAYERS.items():
            cb = QCheckBox(label.replace("&", "&&"))
            cb.setChecked(key not in hidden)
            cb.setStyleSheet(f"QCheckBox::indicator:checked {{ background: {color}; "
                             f"border: 1px solid #222; border-radius: 3px; }}")
            cb.toggled.connect(lambda on, k=key: self.on_layer_toggled(k, on))
            self.layer_checks[key] = cb
            layer_bar.addWidget(cb)
        layer_bar.addStretch(1)
        rv.addLayout(layer_bar)

        map_bar = QHBoxLayout()
        self.chk_map_done = QCheckBox("Montrer les terminés (gris)")
        self.chk_map_done.setChecked(self.settings.get("map_show_done", True))
        self.chk_follow = QCheckBox("Suivre Tommy")
        btn_cj = QPushButton("Centrer sur Tommy")
        btn_fit = QPushButton("Carte entière")
        self.lbl_coords = QLabel()
        self.lbl_coords.setMinimumWidth(150)
        map_bar.addWidget(self.chk_map_done)
        map_bar.addWidget(self.chk_follow)
        map_bar.addWidget(btn_cj)
        map_bar.addWidget(btn_fit)
        map_bar.addStretch(1)
        map_bar.addWidget(self.lbl_coords)
        rv.addLayout(map_bar)

        self.map = MapView()
        self.map.set_background(map_path)
        for key in LAYERS:
            self.map.set_layer_visible(key, self.layer_checks[key].isChecked())
        self.map.set_show_done(self.chk_map_done.isChecked())
        self.chk_map_done.toggled.connect(self.on_map_done_toggled)
        self.chk_follow.toggled.connect(lambda on: setattr(self.map, "follow_player", on))
        btn_cj.clicked.connect(self.map.center_on_player)
        btn_fit.clicked.connect(self.map.fit)
        self.map.coordsHovered.connect(
            lambda x, y: self.lbl_coords.setText(f"X {x:7.0f}   Y {y:7.0f}"))
        rv.addWidget(self.map, 1)
        split.addWidget(right)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([520, 980])

        self.setCentralWidget(central)
        self._populate_tree()

    def _build_menu(self):
        m = self.menuBar().addMenu("&Fichier")
        act = QAction("Source automatique (jeu, sinon dernière sauvegarde)", self)
        act.triggered.connect(self.use_auto_source)
        m.addAction(act)
        act = QAction("Ouvrir une sauvegarde…", self)
        act.setShortcut(QKeySequence.Open)
        act.triggered.connect(self.choose_save)
        m.addAction(act)
        act = QAction("Dossier du jeu…", self)
        act.triggered.connect(self.choose_game_dir)
        m.addAction(act)
        m.addSeparator()
        act = QAction("Quitter", self)
        act.setShortcut(QKeySequence.Quit)
        act.triggered.connect(self.close)
        m.addAction(act)

        m = self.menuBar().addMenu("&Outils")
        act = QAction("Diagnostic de lecture…", self)
        act.triggered.connect(self.show_diagnostics)
        m.addAction(act)
        act = QAction("Relancer la recherche en mémoire", self)
        act.triggered.connect(lambda: self.source.rescan.emit())
        m.addAction(act)
        act = QAction("Effacer toutes les coches manuelles…", self)
        act.triggered.connect(self.clear_manual)
        m.addAction(act)

        m = self.menuBar().addMenu("&Aide")
        act = QAction("À propos", self)
        act.triggered.connect(self.show_about)
        m.addAction(act)

    def _populate_tree(self):
        self.tree.blockSignals(True)
        self.tree.clear()
        self.cat_nodes: dict[str, QTreeWidgetItem] = {}
        self.item_nodes: dict[str, QTreeWidgetItem] = {}
        bold = QFont(self.tree.font())
        bold.setBold(True)
        for cat in self.cats:
            cnode = QTreeWidgetItem([cat.name, "", ""])
            cnode.setFont(0, bold)
            cnode.setFirstColumnSpanned(False)
            self.tree.addTopLevelItem(cnode)
            self.cat_nodes[cat.id] = cnode
            for it in cat.items:
                parent = cnode
                if it.group:
                    # nouveau sous-groupe à chaque changement de donneur (ordre du jeu)
                    key = it.group
                    last = cnode.child(cnode.childCount() - 1) if cnode.childCount() else None
                    if last is None or last.data(0, ROLE_ITEM) != f"group:{key}":
                        g = QTreeWidgetItem([key, "", ""])
                        g.setData(0, ROLE_ITEM, f"group:{key}")
                        g.setForeground(0, QBrush(QColor("#8e9aaf")))
                        cnode.addChild(g)
                        g.setExpanded(True)
                    parent = cnode.child(cnode.childCount() - 1)
                node = QTreeWidgetItem([it.name, "", ""])
                node.setData(0, ROLE_ITEM, it.id)
                node.setFlags(node.flags() | Qt.ItemIsUserCheckable)
                node.setCheckState(0, Qt.Unchecked)
                tip = []
                if it.note:
                    tip.append(it.note)
                if it.rule is None:
                    tip.append("Pas de détection automatique : coche à la main.")
                spots = self.spots.get(it.id)
                if spots:
                    tip.append("Clic : voir sur la carte"
                               + ("" if spots[0][2] else " (position approximative)"))
                node.setToolTip(0, "\n".join(tip))
                parent.addChild(node)
                self.item_nodes[it.id] = node
            cnode.setExpanded(cat is self.cats[0])
        self.tree.blockSignals(False)

    # ======================================================= Données
    def on_snapshot(self, snap: Snapshot):
        self.snap = snap
        self.refresh()

    def on_status(self, level: str, text: str):
        color = STATUS_COLORS.get(level, "#7f8c8d")
        self.lbl_source.setText(f'<span style="color:{color}; font-size:16px">●</span> {text}')

    def effective(self, it: Item) -> bool:
        if it.id in self.manual:
            return self.manual[it.id]
        return self.auto.get(it.id) is True

    def refresh(self):
        self.coll = compute_packages(self.snap, self.known)
        self.auto = {it.id: evaluate(it.rule, self.snap, self.coll) for it in self.items}
        self._refresh_tree()
        self._refresh_header()
        self._refresh_map()

    def _refresh_tree(self):
        self.tree.blockSignals(True)
        green, grey, orange = QColor("#27ae60"), QColor("#95a5a6"), QColor("#e67e22")
        for cat in self.cats:
            done = total = 0
            for it in cat.items:
                node = self.item_nodes[it.id]
                eff = self.effective(it)
                auto = self.auto.get(it.id)
                node.setCheckState(0, Qt.Checked if eff else Qt.Unchecked)
                node.setText(1, "Fait" if eff else "À faire")
                node.setForeground(1, QBrush(green if eff else orange))
                if it.id in self.manual:
                    node.setText(2, "manuel")
                    node.setForeground(2, QBrush(QColor("#9b59b6")))
                elif auto is None:
                    node.setText(2, "—" if it.rule is None else "inconnu")
                    node.setForeground(2, QBrush(grey))
                else:
                    node.setText(2, "jeu")
                    node.setForeground(2, QBrush(green))
                extra = self._collect_suffix(it)
                node.setText(0, it.name + extra)
                total += 1
                done += eff
            cnode = self.cat_nodes[cat.id]
            cnode.setText(1, f"{done}/{total}")
            cnode.setForeground(1, QBrush(green if total and done == total else grey))
        self.tree.blockSignals(False)
        self.apply_filter()

    def _collect_suffix(self, it: Item) -> str:
        if not it.rule or it.rule[0] != "packages" or self.coll.count is None:
            return ""
        return f"  ({self.coll.count}/{TOTAL_PACKAGES})"

    def _refresh_header(self):
        total = len(self.items)
        done = sum(self.effective(it) for it in self.items)
        pct = 100.0 * done / total if total else 0
        self.lbl_total.setText(f"Checklist 100 % : {done}/{total}")
        self.bar_total.setRange(0, total)
        self.bar_total.setValue(done)
        self.bar_total.setFormat(f"{pct:.1f} %")
        game_pct = self.snap.progress_percent if self.snap else None
        self.lbl_ingame.setText(f"Progression en jeu : <b>{game_pct:.1f} %</b>"
                                if game_pct is not None else "")

    def _refresh_map(self):
        # Paquets cachés
        entries = []
        for i, p in enumerate(self.coll.points):
            d = self.coll.done[i] if i < len(self.coll.done) else None
            state = {True: "ramassé", False: "à ramasser", None: "état inconnu"}[d]
            entries.append((p[0], p[1], f"Paquet caché n°{i + 1} — {state}\n"
                                        f"X {p[0]:.0f}  Y {p[1]:.0f}  Z {p[2]:.0f}", d))
        self.map.set_markers("packages", entries)

        # Rampages et sauts uniques : un calque chacun
        for layer in ("rampages", "jumps"):
            entries = []
            for it in self.items:
                if it.category != layer:
                    continue
                done = self.effective(it)
                spots = self.spots.get(it.id, [])
                for n, (x, y, _exact) in enumerate(spots):
                    where = f"Emplacement {n + 1}/{len(spots)}\n" if len(spots) > 1 else ""
                    entries.append((x, y, f"{it.name} — {'fait' if done else 'à faire'}\n"
                                          f"{where}X {x:.0f}  Y {y:.0f}", done))
            self.map.set_markers(layer, entries)

        # Missions et activités : un point par lieu, regroupant les éléments au même endroit
        cat_names = {c.id: c.name for c in self.cats}
        by_pos: dict[tuple, list[Item]] = defaultdict(list)
        exact_at: dict[tuple, bool] = {}
        for it in self.items:
            if it.category in CATEGORY_LAYERS:
                continue
            for x, y, exact in self.spots.get(it.id, []):
                key = (round(x), round(y))
                by_pos[key].append(it)
                exact_at[key] = exact_at.get(key, False) or exact
        entries = []
        for pos, its in by_pos.items():
            todo = [it for it in its if not self.effective(it)]
            givers = list(dict.fromkeys(it.group or cat_names[it.category] for it in its))
            lines = [f"{len(todo)} à faire sur {len(its)}"]
            for it in its[:30]:
                lines.append(("✔ " if self.effective(it) else "○ ") + it.name
                             + (f"  ({it.group})" if len(givers) > 1 and it.group else ""))
            if len(its) > 30:
                lines.append(f"… et {len(its) - 30} autres")
            if not exact_at[pos]:
                lines.append("(position approximative)")
            entries.append((pos[0], pos[1], " / ".join(givers) + "\n" + "\n".join(lines), not todo))
        self.map.set_markers("places", entries)
        self.map.set_player(self.snap.player if self.snap else None)

    # ======================================================= Actions
    def apply_filter(self):
        text = self.search.text().strip().lower()
        hide_done = self.chk_hide_done.isChecked()
        by_id = {it.id: it for it in self.items}
        for cat in self.cats:
            cnode = self.cat_nodes[cat.id]
            any_visible = False
            for gi in range(cnode.childCount()):
                child = cnode.child(gi)
                nodes = [child.child(k) for k in range(child.childCount())] if child.childCount() else [child]
                group_visible = False
                for node in nodes:
                    it = by_id.get(node.data(0, ROLE_ITEM))
                    if not it:
                        continue
                    visible = (not (hide_done and self.effective(it))
                               and (not text or text in it.name.lower()
                                    or text in it.group.lower() or text in cat.name.lower()))
                    node.setHidden(not visible)
                    group_visible |= visible
                child.setHidden(not group_visible)
                any_visible |= group_visible
            cnode.setHidden(not any_visible)
            if text and any_visible:
                cnode.setExpanded(True)

    def on_item_changed(self, node: QTreeWidgetItem, column: int):
        item_id = node.data(0, ROLE_ITEM)
        it = next((i for i in self.items if i.id == item_id), None)
        if not it or column != 0:
            return
        checked = node.checkState(0) == Qt.Checked
        auto = self.auto.get(it.id)
        if checked == bool(auto):
            self.manual.pop(it.id, None)           # retour à la détection auto
        else:
            self.manual[it.id] = checked
        gamefiles.save_json("progress.json", self.manual)
        QTimer.singleShot(0, self.refresh)

    def on_item_clicked(self, node: QTreeWidgetItem, _col: int):
        item_id = node.data(0, ROLE_ITEM)
        it = next((i for i in self.items if i.id == item_id), None)
        if it and self.spots.get(it.id):
            x, y, _exact = self.spots[it.id][0]
            self.map.focus_world(x, y)
            self.layer_checks[CATEGORY_LAYERS.get(it.category, "places")].setChecked(True)

    def on_context_menu(self, point):
        node = self.tree.itemAt(point)
        item_id = node.data(0, ROLE_ITEM) if node else None
        if not item_id or item_id not in self.manual:
            return
        menu = QMenu(self)
        act = menu.addAction("Revenir à la détection automatique")
        if menu.exec(self.tree.viewport().mapToGlobal(point)) == act:
            self.manual.pop(item_id, None)
            gamefiles.save_json("progress.json", self.manual)
            self.refresh()

    def on_layer_toggled(self, key: str, on: bool):
        self.map.set_layer_visible(key, on)
        self._save_settings()

    def on_map_done_toggled(self, on: bool):
        self.map.set_show_done(on)
        self._save_settings()

    def use_auto_source(self):
        self.settings["source_mode"] = "auto"
        self._save_settings()
        self.source.configure.emit("auto", "")

    def choose_save(self):
        start = str(gamefiles.saves_dir())
        path, _ = QFileDialog.getOpenFileName(self, "Ouvrir une sauvegarde Vice City", start,
                                              "Sauvegardes Vice City (GTAVCsf*.b);;Tous (*)")
        if path:
            self.settings["source_mode"] = "save"
            self.settings["save_path"] = path
            self._save_settings()
            self.source.configure.emit("save", path)

    def choose_game_dir(self):
        path = QFileDialog.getExistingDirectory(self, "Dossier d'installation de GTA Vice City",
                                                self.game_dir or "")
        if not path:
            return
        if not gamefiles.is_game_dir(path):
            QMessageBox.warning(self, APP_NAME, "Ce dossier ne contient pas data/main.scm et models/gta3.img.")
            return
        self.settings["game_dir"] = path
        self._save_settings()
        QMessageBox.information(self, APP_NAME, "Dossier enregistré. Relance l'application pour "
                                                "regénérer la carte et les collectibles.")

    def clear_manual(self):
        if QMessageBox.question(self, APP_NAME, "Effacer toutes les coches manuelles ?") \
                == QMessageBox.Yes:
            self.manual.clear()
            gamefiles.save_json("progress.json", self.manual)
            self.refresh()

    def show_diagnostics(self):
        lines = []
        if not self.snap:
            lines.append("Aucune donnée reçue pour l'instant.")
        else:
            s = self.snap
            lines.append(f"Source : {s.label}")
            for k, v in s.diagnostics.items():
                lines.append(f"  {k} : {v}")
            lines.append("")
            lines.append(f"Variables globales : {len(s.globals_raw) // 4}")
            lines.append(f"Progression : {s.progress}   ({s.progress_percent})")
            lines.append(f"Pickups : {len(s.pickups) if s.pickups is not None else 'non lus'}")
            lines.append(f"Propriétés : {s.properties}")
            lines.append(f"Scripts « import » : "
                         f"{[t for t in s.threads if t.startswith('import')] if s.threads is not None else 'non lus'}")
            lines.append(f"Joueur : {s.player}")
            lines.append("")
            lines.append("Compteurs :")
            counters = {1306: "Paquets", 1403: "Rampages réussis", 791: "Sauts réussis",
                        1531: "Braquages (-1 = finis)", 1105: "Liste d'import : voitures",
                        373: "Taxi fini", 1096: "Pole Position fini"}
            if s.has_globals:
                for var, name in counters.items():
                    lines.append(f"  ${var:<5} {name:<22} = {s.g(var)}")
        lines.append("")
        lines.append("Positions (main.scm) : " +
                     ", ".join(f"{k} {len(v)}" for k, v in self.known.items()))
        lines.append(f"Dossier des données : {gamefiles.app_dir()}")

        dlg = QDialog(self)
        dlg.setWindowTitle("Diagnostic")
        dlg.resize(640, 640)
        lay = QVBoxLayout(dlg)
        txt = QPlainTextEdit("\n".join(lines))
        txt.setReadOnly(True)
        txt.setFont(QFont("Consolas", 9))
        lay.addWidget(txt)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(dlg.reject)
        btn_copy = buttons.addButton("Copier", QDialogButtonBox.ActionRole)
        btn_copy.clicked.connect(lambda: QApplication.clipboard().setText(txt.toPlainText()))
        lay.addWidget(buttons)
        dlg.exec()

    def show_about(self):
        QMessageBox.about(self, APP_NAME, (
            f"<b>{APP_NAME} {__version__}</b><br><br>"
            "Checklist du 100 % de GTA Vice City.<br>"
            "Lit la mémoire du jeu en direct (lecture seule) ou, si le jeu n'est pas lancé, "
            "la dernière sauvegarde.<br><br>"
            "La carte et toutes les positions sont extraites de tes fichiers de jeu."))

    def _save_settings(self):
        self.settings["hide_done"] = self.chk_hide_done.isChecked()
        self.settings["map_show_done"] = self.chk_map_done.isChecked()
        self.settings["hidden_layers"] = [k for k, cb in self.layer_checks.items() if not cb.isChecked()]
        stored = gamefiles.load_json("settings.json", {})
        stored.update(self.settings)
        gamefiles.save_json("settings.json", stored)

    def closeEvent(self, event):
        self._save_settings()
        self.source.stop()
        super().closeEvent(event)
