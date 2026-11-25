#!/usr/bin/env python3
import os, sqlite3, subprocess, glob, json, tomllib, time
from datetime import datetime
from PyQt6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout,
                             QFormLayout,
                             QLineEdit, QPushButton, QScrollArea, QGridLayout,
                             QLabel, QComboBox, QFrame, QSizePolicy, QToolButton,
                             QMenu, QButtonGroup, QRadioButton, QDialog,
                             QTextEdit, QDialogButtonBox)
from PyQt6.QtGui import QPixmap, QFont, QIcon
from PyQt6.QtWidgets import QGraphicsOpacityEffect
from PyQt6.QtCore import Qt, QSize, QPropertyAnimation, QEasingCurve, QRect, QTimer

DB = os.path.expanduser("~/.local/share/lutris/pga.db")
CONFIG = os.path.expanduser("~/.local/share/lutris-wrapper/conf.json")
WRAPPER_DB = os.path.expanduser("~/.local/share/lutris-wrapper/lutris-wrapper.db")
HISTORY_FILE = os.path.expanduser("~/.cache/lutris-wrapper/history.json")
BANNER_DIRS = [
    os.path.expanduser("~/.local/share/lutris-wrapper/coverart"),
    os.path.expanduser("~/.cache/lutris/steam/covers"),
    os.path.expanduser("~/.cache/lutris/steam/banners"),
    os.path.expanduser("~/.local/share/lutris/coverart"),
    os.path.expanduser("~/.local/share/lutris/banners"),
    os.path.expanduser("~/.cache/lutris/coverart"),
    os.path.expanduser("~/.cache/lutris/banners"),
]
ACCENT = "#c4366c"
BG = "#2b2b2b"
SIDEBAR_BG = "#232323"


def game_executable(game):
    exe = game.get("executable")
    if exe:
        return exe
    cfg = game.get("configpath")
    if cfg:
        # try lutris config file
        for base in (os.path.expanduser("~/.local/share/lutris/games"),):
            for ext in (".yml", ".yaml", ".json"):
                pth = os.path.join(base, str(cfg) + ext)
                if os.path.exists(pth):
                    try:
                        if ext == ".json":
                            import json as _j
                            d = _j.load(open(pth))
                            return d.get("game", {}).get("exe", "")
                        else:
                            # simple parse for exe:
                            for line in open(pth):
                                line=line.strip()
                                if line.startswith("exe:"):
                                    return line.split(":",1)[1].strip().strip('"').strip(chr(39))
                    except Exception:
                        pass
    return ""

def find_banner(game):
    cfg = load_coverart_config()
    name = game.get("name")
    if name and name in cfg and cfg[name]:
        p = os.path.expanduser(cfg[name])
        if os.path.exists(p):
            return p
    for d in BANNER_DIRS:
        for ext in (".jpg", ".png", ".jpeg", ".webp"):
            for key in (str(game["id"]), game.get("slug") or "", game.get("name") or ""):
                if not key:
                    continue
                p = os.path.join(d, key + ext)
                if os.path.exists(p):
                    return p
    for d in BANNER_DIRS:
        for key in (game.get("slug") or "", game.get("name") or ""):
            if not key:
                continue
            for p in glob.glob(os.path.join(d, key + "*")):
                if os.path.isfile(p):
                    return p
    return None

def find_platform_icon(platform):
    if not platform:
        return None
    name = platform.lower().replace(" ", "").replace("/", "_")
    base = os.path.expanduser("~/.local/share/lutris/runtime/icons")
    for sub in ("hicolor/64x64/apps", "hicolor/48x48/apps", "hicolor/32x32/apps",
                "hicolor/scalable/apps", "hicolor/symbolic/apps", "icons"):
        for ext in (".png", ".svg"):
            for n in (name, name + "-symbolic", name.replace("_", "")):
                p = os.path.join(base, sub, n + ext)
                if os.path.exists(p):
                    return p
    for root, _, files in os.walk(base):
        for fn in files:
            if fn.lower().startswith(name) and fn.lower().endswith((".png", ".svg")):
                return os.path.join(root, fn)
    return None

def fmt_time(ts):
    if not ts:
        return "Never"
    try:
        return datetime.fromtimestamp(int(ts)).strftime("%b %-d, %Y")
    except Exception:
        return str(ts)

def fmt_playtime(hours):
    if not hours:
        return "0 min"
    mins = int(round(hours * 60))
    h, m = divmod(mins, 60)
    if h:
        return f"{h}h {m}m"
    return f"{m}m"

def fmt_playtime_input(hours):
    if not hours:
        return "0:00"
    mins = int(round(hours * 60))
    h, m = divmod(mins, 60)
    return f"{h}:{m:02d}"

def parse_playtime(text):
    text = (text or "").strip()
    if not text:
        return 0.0
    if ":" in text:
        parts = text.split(":")
        try:
            h = int(parts[0])
            m = int(parts[1]) if len(parts) > 1 else 0
            return h + m / 60.0
        except ValueError:
            return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0

def load_games():
    if not os.path.exists(DB):
        return []
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    # ensure favorite column
    try:
        con.execute("ALTER TABLE games ADD COLUMN favorite INTEGER DEFAULT 0")
        con.commit()
    except Exception:
        pass
    rows = con.execute(
        "SELECT id,name,sortname,year,slug,platform,runner,service,service_id,configpath,installed,installed_at,lastplayed,playtime,favorite FROM games"
    ).fetchall()
    games = [dict(r) for r in rows]
    # mark installed
    for g in games:
        g["installed"] = 1 if g.get("installed") else 0
    # add uninstalled service games (e.g. Steam library) not already in games
    existing = set((g.get("service"), g.get("service_id")) for g in games if g.get("service_id"))
    try:
        srows = con.execute("SELECT service, appid, name, slug FROM service_games").fetchall()
        for r in srows:
            key = (r["service"], r["appid"])
            if key in existing:
                continue
            games.append({
                "id": None,
                "name": r["name"],
                "slug": r["slug"] or r["appid"],
                "platform": "Steam" if r["service"] == "steam" else r["service"],
                "runner": r["service"] or "",
                "service": r["service"],
                "service_id": r["appid"],
                "installed": 0,
                "installed_at": 0,
                "lastplayed": 0,
                "playtime": 0,
            })
    except Exception:
        pass
    con.close()
    # only show installed + uninstalled steam service games? Show all
    return games


def load_coverart_config():
    out = {}
    try:
        import sqlite3 as _sq
        con = _sq.connect(WRAPPER_DB)
        for name, path in con.execute("SELECT game_name, path FROM coverart").fetchall():
            if path:
                if os.path.isabs(path):
                    out[name] = path
                else:
                    out[name] = os.path.join(os.path.dirname(WRAPPER_DB), path)
            else:
                out[name] = ""
        con.close()
    except Exception:
        pass
    return out

def load_library_sections():
    return ["Installed", "Recent", "Favorites"]


def load_sources():
    srcs = set()
    try:
        con = sqlite3.connect(DB)
        rows = con.execute("SELECT DISTINCT service FROM service_games").fetchall()
        con.close()
        for r in rows:
            if r[0]:
                srcs.add(r[0])
    except Exception:
        pass
    if not srcs:
        srcs.add("Lutris")
    return sorted(srcs)


def load_sidebar_icons():
    icons = {
        "Installed": "/usr/share/icons/Tela-dark/symbolic/actions/app-installed-symbolic.svg",
        "Recent": "/usr/share/icons/Tela-dark/symbolic/actions/document-open-recent-symbolic.svg",
        "Favorites": "/usr/share/icons/Tela-dark/symbolic/actions/flag-symbolic.svg",
    }
    out = {}
    for name, pth in icons.items():
        if os.path.exists(pth):
            out[name] = pth
    return out


def load_launchers():
    out = []
    try:
        import sqlite3 as _sq
        con = _sq.connect(WRAPPER_DB)
        con.execute("CREATE TABLE IF NOT EXISTS launchers (name TEXT PRIMARY KEY, type TEXT, displayname TEXT, icon TEXT, match TEXT, source TEXT, runner TEXT, platform TEXT, working_dir TEXT, launcher_cmd TEXT, sort_order INTEGER DEFAULT 0)")
        # ensure columns
        for col in ("working_dir", "launcher_cmd", "sort_order"):
            try:
                con.execute(f"ALTER TABLE launchers ADD COLUMN {col} TEXT")
                con.commit()
            except Exception:
                pass
        # ensure sort_order column
        try:
            con.execute("ALTER TABLE launchers ADD COLUMN sort_order INTEGER DEFAULT 0")
            con.commit()
        except Exception:
            pass
        for row in con.execute("SELECT name,type,displayname,icon,match,source,runner,platform,working_dir,launcher_cmd,sort_order FROM launchers ORDER BY displayname, name").fetchall():
            out.append({"name": row[0] or "", "type": row[1] or "", "displayname": row[2] or "", "icon": row[3] or "", "match": row[4] or "", "source": row[5] or "", "runner": row[6] or "", "platform": row[7] or "", "working_dir": row[8] if len(row)>8 else "", "launcher_cmd": row[9] if len(row)>9 else "", "sort_order": row[10] if len(row)>10 else 0})
        con.close()
    except Exception:
        pass
    return out

def save_launcher(item):
    try:
        import sqlite3 as _sq
        con = _sq.connect(WRAPPER_DB)
        con.execute("CREATE TABLE IF NOT EXISTS launchers (name TEXT PRIMARY KEY, type TEXT, displayname TEXT, icon TEXT, match TEXT, source TEXT, runner TEXT, platform TEXT, working_dir TEXT, launcher_cmd TEXT, sort_order INTEGER DEFAULT 0)")
        for col in ("working_dir", "launcher_cmd", "sort_order"):
            try:
                con.execute(f"ALTER TABLE launchers ADD COLUMN {col} TEXT")
                con.commit()
            except Exception:
                pass
        # assign sort_order if new
        cur = con.execute("SELECT sort_order FROM launchers WHERE name=?", (item.get("name",""),)).fetchone()
        if cur is None:
            mx = con.execute("SELECT COALESCE(MAX(sort_order),0) FROM launchers").fetchone()[0]
            so = mx + 1
        else:
            so = cur[0]
        con.execute("INSERT OR REPLACE INTO launchers (name,type,displayname,icon,match,source,runner,platform,working_dir,launcher_cmd,sort_order) VALUES (?,?,?,?,?,?,?,?,?,?,?)", (item.get("name",""), item.get("type",""), item.get("displayname",""), item.get("icon",""), item.get("match",""), item.get("source",""), item.get("runner",""), item.get("platform",""), item.get("working_dir",""), item.get("launcher_cmd",""), so))
        con.commit()
        con.close()
    except Exception:
        pass

def delete_launcher(name):
    try:
        import sqlite3 as _sq
        con = _sq.connect(WRAPPER_DB)
        con.execute("DELETE FROM launchers WHERE name=?", (name,))
        con.commit()
        con.close()
    except Exception:
        pass



def load_history():
    if not os.path.exists(HISTORY_FILE):
        return {}
    try:
        with open(HISTORY_FILE) as f:
            return json.load(f)
    except Exception:
        return {}

def save_history(name):
    hist = load_history()
    hist[name] = int(time.time())
    os.makedirs(os.path.dirname(HISTORY_FILE), exist_ok=True)
    with open(HISTORY_FILE, "w") as f:
        json.dump(hist, f, indent=2)


def find_launcher_for_game(game):
    for item in load_launchers():
        if not isinstance(item, dict):
            continue
        itype = item.get("type") or "source"
        name = item.get("name", "")
        match = False
        if itype == "source":
            if (game.get("service") or "").lower() == str(item.get("source") or name).lower():
                match = True
        elif itype == "runner":
            if (game.get("runner") or "").lower() == str(item.get("runner") or name).lower():
                match = True
        elif itype == "platform":
            if (game.get("platform") or "").lower() == str(item.get("platform") or name).lower():
                match = True
        elif itype == "exematch":
            if game_executable(game) == item.get("match"):
                match = True
        if match:
            display = item.get("displayname") or name
            icon = item.get("icon", "")
            if icon:
                if os.path.isabs(icon):
                    pth = icon
                else:
                    pth = os.path.join(os.path.dirname(WRAPPER_DB), icon)
                if os.path.exists(pth):
                    return display, pth
            return display, None
    return None, None


class ConfigureDialog(QDialog):
    def __init__(self, game, parent=None):
        super().__init__(parent)
        self.game = game
        self.setWindowTitle(f"Configure - {game.get('name')}")
        self.resize(520, 420)
        self.setStyleSheet("""
            QLineEdit { border: 1px solid #555; border-radius: 4px; padding: 4px; background: #2b2b2b; color: #fcfcfc; }
            QComboBox { border: 1px solid #555; border-radius: 4px; padding: 4px; background: #2b2b2b; color: #fcfcfc; }
            QPushButton { background: #3a3a3a; color: #fcfcfc; border: 1px solid #555; border-radius: 4px; padding: 6px 12px; }
            QPushButton:pressed { background: #1e1e1e; }
            QPushButton:hover { background: #4a4a4a; }
        """)
        layout = QVBoxLayout(self)

        self.form = QFormLayout()
        layout.addLayout(self.form)

        self.launcher_combo = QComboBox()
        launchers = load_launchers()
        disp_names = [l.get("displayname") or l.get("name") for l in launchers if isinstance(l, dict)]
        if not disp_names:
            disp_names = ["Installed"]
        self.launcher_combo.addItems(disp_names)
        cur = None
        for l in launchers:
            if not isinstance(l, dict):
                continue
            itype = l.get("type") or "source"
            match = False
            if itype == "source" and (game.get("service") or "").lower() == str(l.get("source") or l.get("name","")).lower():
                match = True
            elif itype == "runner" and (game.get("runner") or "").lower() == str(l.get("runner") or l.get("name","")).lower():
                match = True
            elif itype == "platform" and (game.get("platform") or "").lower() == str(l.get("platform") or l.get("name","")).lower():
                match = True
            elif itype == "exematch" and game_executable(game) == l.get("match"):
                match = True
            if match:
                cur = l.get("displayname") or l.get("name")
                break
        if cur and cur in disp_names:
            self.launcher_combo.setCurrentText(cur)
        self.launcher_combo.currentTextChanged.connect(self._on_launcher_changed)
        self.form.addRow("Launcher:", self.launcher_combo)

        self.name_edit = QLineEdit(game.get("name") or "")
        self.form.addRow("Name:", self.name_edit)

        self.sortname_edit = QLineEdit(game.get("sortname") or "")
        self.form.addRow("Sort name:", self.sortname_edit)

        self.runner_combo = QComboBox()
        rdir = os.path.expanduser("~/.local/share/lutris/runners")
        runners = []
        if os.path.isdir(rdir):
            for f in sorted(os.listdir(rdir)):
                if f.endswith(".yml") or f.endswith(".yaml"):
                    runners.append(os.path.splitext(f)[0])
        for extra in ("wine", "flatpak", "linux", "steam"):
            if extra not in runners:
                runners.append(extra)
        if "linux" not in runners:
            runners = ["linux"] + runners
        if not runners:
            runners = ["linux"]
        # map runner internal name to display name from launchers
        runner_display = {
            "linux": "Linux",
            "desmume": "DeSmuME",
            "mgba": "mGBA",
            "scummvm": "ScummVM",
            "steam": "Steam",
        }
        for r in runners:
            disp = runner_display.get(r.lower(), r)
            self.runner_combo.addItem(disp, r)
        cur_runner = game.get("runner") or ""
        idx = self.runner_combo.findData(cur_runner)
        if idx >= 0:
            self.runner_combo.setCurrentIndex(idx)
        self.form.addRow("Runner:", self.runner_combo)

        self.year_edit = QLineEdit(str(game.get("year") or ""))
        self.form.addRow("Release year:", self.year_edit)

        self.playtime_edit = QLineEdit(fmt_playtime_input(game.get("playtime")))
        self.form.addRow("Playtime (hr:min):", self.playtime_edit)

        # config file
        self.config_path = None
        cfg = game.get("configpath")
        if cfg:
            for base in (os.path.expanduser("~/.local/share/lutris/games"),):
                for ext in (".yml", ".yaml", ".json"):
                    pth = os.path.join(base, str(cfg) + ext)
                    if os.path.exists(pth):
                        self.config_path = pth
                        break
                if self.config_path:
                    break

        cfg_data = {}
        if self.config_path and self.config_path.endswith(".json"):
            try:
                with open(self.config_path) as f:
                    cfg_data = json.load(f)
            except Exception:
                cfg_data = {}
        elif self.config_path:
            try:
                import yaml
                with open(self.config_path) as f:
                    cfg_data = yaml.safe_load(f) or {}
            except Exception:
                cfg_data = {}

        game_cfg = cfg_data.get("game", {}) if isinstance(cfg_data, dict) else {}

        self.exe_edit = QLineEdit(game_cfg.get("exe", ""))
        exe_btn = QPushButton("Browse")
        exe_btn.setIcon(QIcon("/usr/share/icons/Tela-dark/symbolic/actions/document-open-symbolic.svg"))
        exe_btn.clicked.connect(lambda: self.browse(self.exe_edit))
        exe_row = QHBoxLayout()
        exe_row.addWidget(self.exe_edit)
        exe_row.addWidget(exe_btn)
        self.form.addRow("Executable:", exe_row)

        self.args_edit = QLineEdit(game_cfg.get("args", ""))
        self.form.addRow("Arguments:", self.args_edit)

        self.workdir_edit = QLineEdit(game_cfg.get("working_dir", ""))
        wd_btn = QPushButton("Browse")
        wd_btn.setIcon(QIcon("/usr/share/icons/Tela-dark/symbolic/actions/document-open-symbolic.svg"))
        wd_btn.clicked.connect(lambda: self.browse(self.workdir_edit, dir_mode=True))
        self.workdir_row_widget = QWidget()
        wd_row = QHBoxLayout(self.workdir_row_widget)
        wd_row.setContentsMargins(0,0,0,0)
        wd_row.addWidget(self.workdir_edit, 1)
        wd_btn2 = wd_btn
        wd_row.addWidget(wd_btn2)
        self.form.addRow("Working directory:", self.workdir_row_widget)

        self.appid_edit = QLineEdit(str(game.get("service_id") or game_cfg.get("appid", "")))
        self.appid_row_widget = QWidget()
        appid_row = QHBoxLayout(self.appid_row_widget)
        appid_row.setContentsMargins(0,0,0,0)
        appid_row.addWidget(self.appid_edit)
        self.form.addRow("Application ID:", self.appid_row_widget)

        cfg = game.get("configpath")
        game_cfg = {}
        if cfg:
            for base in (os.path.expanduser("~/.local/share/lutris/games"),):
                for ext in (".yml", ".yaml", ".json"):
                    pth = os.path.join(base, str(cfg) + ext)
                    if os.path.exists(pth):
                        try:
                            if ext == ".json":
                                import json as _j
                                game_cfg = _j.load(open(pth)).get("game", {})
                            else:
                                import yaml as _y
                                game_cfg = (_y.safe_load(open(pth)) or {}).get("game", {})
                        except Exception:
                            game_cfg = {}
                        break
                if game_cfg:
                    break

        self.game_id_edit = QLineEdit(game_cfg.get("game_id", ""))
        self.form.addRow("Game Identifier:", self.game_id_edit)

        self.game_files_edit = QLineEdit(game_cfg.get("path", ""))
        gf_btn = QPushButton("Browse")
        gf_btn.setIcon(QIcon("/usr/share/icons/Tela-dark/symbolic/actions/document-open-symbolic.svg"))
        gf_btn.clicked.connect(lambda: self.browse(self.game_files_edit, dir_mode=True))
        self.game_files_row_widget = QWidget()
        gf_row = QHBoxLayout(self.game_files_row_widget)
        gf_row.setContentsMargins(0,0,0,0)
        gf_row.addWidget(self.game_files_edit, 1)
        gf_row.addWidget(gf_btn)
        self.form.addRow("Game Files Location:", self.game_files_row_widget)

        self.coverart_edit = QLineEdit("")
        try:
            import sqlite3 as _sq
            con = _sq.connect(WRAPPER_DB)
            row = con.execute("SELECT path FROM coverart WHERE game_name=?", (game.get("name"),)).fetchone()
            con.close()
            if row and row[0]:
                ca = row[0]
                self.coverart_edit.setText(ca if os.path.isabs(ca) else os.path.join(os.path.dirname(WRAPPER_DB), ca))
        except Exception:
            pass
        ca_btn = QPushButton("Browse")
        ca_btn.setIcon(QIcon("/usr/share/icons/Tela-dark/symbolic/actions/document-open-symbolic.svg"))
        ca_btn.clicked.connect(lambda: self.browse(self.coverart_edit))
        ca_row = QHBoxLayout()
        ca_row.addWidget(self.coverart_edit)
        ca_row.addWidget(ca_btn)
        self.form.addRow("CoverArt:", ca_row)

        self.rom_edit = QLineEdit(game_cfg.get("main_file", ""))
        rom_btn = QPushButton("Browse")
        rom_btn.setIcon(QIcon("/usr/share/icons/Tela-dark/symbolic/actions/document-open-symbolic.svg"))
        rom_btn.clicked.connect(lambda: self.browse(self.rom_edit))
        self.rom_row_widget = QWidget()
        rom_row = QHBoxLayout(self.rom_row_widget)
        rom_row.setContentsMargins(0,0,0,0)
        rom_row.addWidget(self.rom_edit)
        rom_row.addWidget(rom_btn)
        self.form.addRow("ROM File:", self.rom_row_widget)

        # initial visibility
        self._on_launcher_changed(self.launcher_combo.currentText())

        btn_row = QHBoxLayout()
        adv_btn = QPushButton("Advanced")
        adv_btn.setIcon(QIcon("/usr/share/icons/Tela-dark/symbolic/actions/window-pop-out-symbolic.svg"))
        adv_btn.clicked.connect(self.open_advanced)
        save_btn = QPushButton("Save")
        save_btn.setIcon(QIcon("/usr/share/icons/Tela-dark/symbolic/actions/document-save-symbolic.svg"))
        save_btn.clicked.connect(self.save)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setIcon(QIcon("/usr/share/icons/Tela-dark/symbolic/actions/window-close-symbolic.svg"))
        cancel_btn.clicked.connect(self.reject)
        for b in (adv_btn, save_btn, cancel_btn):
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        btn_row.addWidget(adv_btn)
        btn_row.addWidget(save_btn)
        btn_row.addWidget(cancel_btn)
        layout.addLayout(btn_row)

    def browse(self, line_edit, dir_mode=False):
        from PyQt6.QtWidgets import QFileDialog
        if dir_mode:
            path = QFileDialog.getExistingDirectory(self, "Select directory")
        else:
            path, _ = QFileDialog.getOpenFileName(self, "Select executable")
        if path:
            line_edit.setText(path)

    def open_advanced(self):
        subprocess.Popen(["lutris"])

    def _is_nds_gba(self, text):
        t = text.lower()
        return "nds" in t or "game boy" in t or "gba" in t

    def _on_launcher_changed(self, text):
        # clear fields only for new games
        if not self.game.get("id"):
            self.name_edit.clear()
            self.sortname_edit.clear()
            self.year_edit.clear()
            self.playtime_edit.clear()
            self.exe_edit.clear()
            self.args_edit.clear()
            self.workdir_edit.clear()
            self.rom_edit.clear()
            self.coverart_edit.clear()
        # autofill from launcher
        for l in load_launchers():
            disp = l.get("displayname") or l.get("name")
            if disp == text:
                runner = l.get("runner")
                itype = l.get("type", "")
                if not runner:
                    if itype == "runner":
                        runner = l.get("name", "").lower()
                    elif itype == "platform":
                        # map platform to runner via known games
                        pass
                    elif itype in ("exematch", "misc", "source"):
                        runner = "linux"
                if runner:
                    idx = self.runner_combo.findData(runner)
                    if idx >= 0:
                        self.runner_combo.setCurrentIndex(idx)
                # autofill executable
                if not self.exe_edit.text():
                    if l.get("match"):
                        self.exe_edit.setText(l.get("match"))
                    else:
                        # try runner config
                        rname = runner or l.get("runner") or ""
                        if rname:
                            cfg = os.path.join(os.path.expanduser("~/.local/share/lutris/runners"), rname + ".yml")
                            if os.path.exists(cfg):
                                try:
                                    for line in open(cfg):
                                        line=line.strip()
                                        if line.startswith("runner_executable:"):
                                            val=line.split(":",1)[1].strip().strip(chr(39)).strip(chr(34))
                                            if val:
                                                self.exe_edit.setText(val)
                                except Exception:
                                    pass
                        # source steam
                        if not self.exe_edit.text() and (l.get("source") or "").lower() == "steam":
                            self.exe_edit.setText("steam")
                if l.get("working_dir") and not self.workdir_edit.text():
                    self.workdir_edit.setText(l.get("working_dir"))
                break
        nds = self._is_nds_gba(text)
        is_steam = (text.lower() == "steam")
        self.args_edit.setVisible(not nds and not is_steam)
        self.workdir_row_widget.setVisible(not nds and not is_steam and text.lower() != "scummvm")
        self.rom_row_widget.setVisible(nds)
        self.appid_row_widget.setVisible(is_steam and not nds)
        self.game_id_edit.setVisible(text.lower() == "scummvm" and not nds)
        self.game_files_row_widget.setVisible(text.lower() == "scummvm" and not nds)
        for w in (self.args_edit,):
            lab = self.form.labelForField(w)
            if lab:
                lab.setVisible(not nds and not is_steam)
        for w in (self.workdir_row_widget,):
            lab = self.form.labelForField(w)
            if lab:
                lab.setVisible(not nds and not is_steam and text.lower() != "scummvm")
        lab = self.form.labelForField(self.rom_row_widget)
        if lab:
            lab.setVisible(nds)
        lab = self.form.labelForField(self.appid_row_widget)
        if lab:
            lab.setVisible(is_steam and not nds)
        for w in (self.game_id_edit, self.game_files_row_widget):
            lab = self.form.labelForField(w)
            if lab:
                lab.setVisible(text.lower() == "scummvm" and not nds)

    def _autofill_from_type(self, text):
        name = self.name_edit.text().strip() or self.item.get("name", "")
        if text == "Source" and name.lower() == "steam":
            if not self.exe_edit.text():
                self.exe_edit.setText("steam")
        elif text == "Runner":
            rdir = os.path.expanduser("~/.local/share/lutris/runners")
            rname = self.runner_combo.currentData() or self.runner_combo.currentText()
            cfg = os.path.join(rdir, rname + ".yml")
            if os.path.exists(cfg):
                try:
                    for line in open(cfg):
                        line=line.strip()
                        if line.startswith("runner_executable:"):
                            val=line.split(":",1)[1].strip().strip(chr(39)).strip(chr(34))
                            if val and not self.exe_edit.text():
                                self.exe_edit.setText(val)
                except Exception:
                    pass

    def save(self):
        # Update DB
        try:
            con = sqlite3.connect(DB)
            gid = self.game.get("id")
            name = self.name_edit.text().strip()
            sortname = self.sortname_edit.text().strip()
            runner = self.runner_combo.currentData() or self.runner_combo.currentText()
            year = int(self.year_edit.text()) if self.year_edit.text().isdigit() else None
            playtime = parse_playtime(self.playtime_edit.text())
            if gid:
                con.execute(
                    "UPDATE games SET name=?, sortname=?, runner=?, year=?, playtime=? WHERE id=?",
                    (name, sortname, runner, year, playtime, gid)
                )
            else:
                import time, re
                slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
                cfgpath = f"{slug}-{int(time.time())}"
                con.execute(
                    "INSERT INTO games (name, sortname, runner, year, playtime, configpath, installed, installed_at) VALUES (?,?,?,?,?,?,1,?)",
                    (name, sortname, runner, year, playtime, cfgpath, int(time.time()))
                )
                gid = con.execute("SELECT last_insert_rowid()").fetchone()[0]
                self.game["id"] = gid
                self.game["configpath"] = cfgpath
                self.config_path = os.path.join(os.path.expanduser("~/.local/share/lutris/games"), cfgpath + ".yml")
            con.commit()
            # update service_id if appid present
            if self.appid_row_widget.isVisible():
                try:
                    con2 = sqlite3.connect(DB)
                    con2.execute("UPDATE games SET service_id=? WHERE id=?", (self.appid_edit.text().strip(), gid))
                    con2.commit()
                    con2.close()
                except Exception:
                    pass
            con.close()
        except Exception as e:
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.warning(self, "DB Error", str(e))

        # Update wrapper SQLite CoverArt
        try:
            import sqlite3 as _sq
            name = self.name_edit.text() or self.game.get("name")
            ca = self.coverart_edit.text().strip()
            con = _sq.connect(WRAPPER_DB)
            con.execute("CREATE TABLE IF NOT EXISTS coverart (game_name TEXT PRIMARY KEY, path TEXT)")
            if ca:
                con.execute("INSERT OR REPLACE INTO coverart (game_name, path) VALUES (?,?)", (name, ca))
            else:
                con.execute("DELETE FROM coverart WHERE game_name=?", (name,))
            con.commit()
            con.close()
        except Exception as e:
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.warning(self, "Config Error", str(e))

        # Update config file
        if self.config_path:
            try:
                if self.config_path.endswith(".json"):
                    import json as _j
                    data = {}
                    if os.path.exists(self.config_path):
                        with open(self.config_path) as f:
                            data = _j.load(f)
                    data.setdefault("game", {})
                    data["game"]["exe"] = self.exe_edit.text()
                    data["game"]["args"] = self.args_edit.text()
                    data["game"]["working_dir"] = self.workdir_edit.text()
                    if self.workdir_row_widget.isVisible():
                        data["game"]["working_dir"] = self.workdir_edit.text()
                    if self.rom_row_widget.isVisible():
                        data["game"]["main_file"] = self.rom_edit.text()
                    if self.appid_row_widget.isVisible():
                        data["game"]["appid"] = self.appid_edit.text()
                    if self.game_id_edit.isVisible():
                        data["game"]["game_id"] = self.game_id_edit.text()
                    if self.game_files_row_widget.isVisible():
                        data["game"]["path"] = self.game_files_edit.text()
                    with open(self.config_path, "w") as f:
                        _j.dump(data, f, indent=2)
                else:
                    import yaml
                    data = {}
                    if os.path.exists(self.config_path):
                        with open(self.config_path) as f:
                            data = yaml.safe_load(f) or {}
                    data.setdefault("game", {})
                    data["game"]["exe"] = self.exe_edit.text()
                    data["game"]["args"] = self.args_edit.text()
                    data["game"]["working_dir"] = self.workdir_edit.text()
                    if self.rom_row_widget.isVisible():
                        data["game"]["main_file"] = self.rom_edit.text()
                    with open(self.config_path, "w") as f:
                        yaml.safe_dump(data, f, default_flow_style=False, sort_keys=False)
            except Exception as e:
                from PyQt6.QtWidgets import QMessageBox
                QMessageBox.warning(self, "Config Error", str(e))
                return
        self.accept()


class LauncherForm(QDialog):
    def __init__(self, item=None, parent=None):
        super().__init__(parent)
        self.item = item or {}
        self.setWindowTitle("Launcher")
        self.resize(420, 320)
        self.setStyleSheet("""
            QLineEdit { border: 1px solid #555; border-radius: 4px; padding: 4px; background: #2b2b2b; color: #fcfcfc; }
            QComboBox { border: 1px solid #555; border-radius: 4px; padding: 4px; background: #2b2b2b; color: #fcfcfc; }
            QPushButton { background: #3a3a3a; color: #fcfcfc; border: 1px solid #555; border-radius: 4px; padding: 6px 12px; }
            QPushButton:pressed { background: #1e1e1e; }
            QPushButton:hover { background: #4a4a4a; }
        """)
        layout = QVBoxLayout(self)
        self.form = QFormLayout()
        layout.addLayout(self.form)

        self.name_edit = QLineEdit(self.item.get("name", ""))
        self.form.addRow("Name:", self.name_edit)

        self.type_combo = QComboBox()
        self.type_combo.addItems(["Source", "Runner", "Platform", "Executable", "Misc"])
        cur_type = self.item.get("type", "source")
        type_map = {"source":"Source", "runner":"Runner", "platform":"Platform", "exematch":"Executable", "misc":"Misc"}
        disp = type_map.get(cur_type, "Source")
        self.type_combo.setCurrentText(disp)
        self.form.addRow("Type:", self.type_combo)

        self.displayname_edit = QLineEdit(self.item.get("displayname", ""))
        self.form.addRow("Display name:", self.displayname_edit)

        self.runner_combo = QComboBox()
        rdir = os.path.expanduser("~/.local/share/lutris/runners")
        runners = []
        if os.path.isdir(rdir):
            for f in sorted(os.listdir(rdir)):
                if f.endswith(".yml") or f.endswith(".yaml"):
                    runners.append(os.path.splitext(f)[0])
        for extra in ("wine", "flatpak", "linux", "steam"):
            if extra not in runners:
                runners.append(extra)
        if "linux" not in runners:
            runners = ["linux"] + runners
        if not runners:
            runners = ["linux"]
        pretty = {"linux":"Linux","desmume":"DeSmuME","mgba":"mGBA","scummvm":"ScummVM","steam":"Steam","wine":"Wine","flatpak":"Flatpak"}
        for r in runners:
            self.runner_combo.addItem(pretty.get(r, r), r)
        cur = self.item.get("runner", "")
        idx = self.runner_combo.findData(cur)
        if idx >= 0:
            self.runner_combo.setCurrentIndex(idx)
        self.form.addRow("Runner:", self.runner_combo)

        self.workingdir_edit = QLineEdit(self.item.get("working_dir", ""))
        wd_btn = QPushButton("Browse")
        wd_btn.setIcon(QIcon("/usr/share/icons/Tela-dark/symbolic/actions/document-open-symbolic.svg"))
        wd_btn.clicked.connect(lambda: self.browse(self.workingdir_edit, dir_mode=True))
        self.workingdir_row = QWidget()
        wd_row = QHBoxLayout(self.workingdir_row)
        wd_row.setContentsMargins(0,0,0,0)
        wd_row.addWidget(self.workingdir_edit, 1)
        wd_row.addWidget(wd_btn)
        self.form.addRow("Working directory:", self.workingdir_row)

        self.icon_edit = QLineEdit(self.item.get("icon", ""))
        icon_btn = QPushButton("Browse")
        icon_btn.setIcon(QIcon("/usr/share/icons/Tela-dark/symbolic/actions/document-open-symbolic.svg"))
        icon_btn.clicked.connect(lambda: self.browse(self.icon_edit))
        icon_row = QHBoxLayout()
        icon_row.addWidget(self.icon_edit)
        icon_row.addWidget(icon_btn)
        self.form.addRow("Icon override:", icon_row)

        self.exe_edit = QLineEdit(self.item.get("match", "") or self.item.get("executable", ""))
        self.form.addRow("Executable:", self.exe_edit)

        self.launcher_cmd_edit = QLineEdit(self.item.get("launcher_cmd", ""))
        self.form.addRow("Launcher CMD:", self.launcher_cmd_edit)

        # initial visibility
        self._update_match_visibility()
        self.type_combo.currentTextChanged.connect(self._update_match_visibility)

        btn_row = QHBoxLayout()
        save_btn = QPushButton("Save")
        save_btn.setIcon(QIcon("/usr/share/icons/Tela-dark/symbolic/actions/document-save-symbolic.svg"))
        save_btn.clicked.connect(self.save)
        del_btn = QPushButton("Delete")
        del_btn.setIcon(QIcon("/usr/share/icons/Tela-dark/symbolic/actions/process-stop-symbolic.svg"))
        del_btn.clicked.connect(self.delete)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setIcon(QIcon("/usr/share/icons/Tela-dark/symbolic/actions/window-close-symbolic.svg"))
        cancel_btn.clicked.connect(self.reject)
        for b in (save_btn, del_btn, cancel_btn):
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        btn_row.addWidget(save_btn)
        btn_row.addWidget(del_btn)
        btn_row.addWidget(cancel_btn)
        layout.addLayout(btn_row)

    def browse(self, line_edit, dir_mode=False):
        from PyQt6.QtWidgets import QFileDialog
        if dir_mode:
            path = QFileDialog.getExistingDirectory(self, "Select directory")
        else:
            path, _ = QFileDialog.getOpenFileName(self, "Select icon", os.path.expanduser("~/.local/share/lutris-wrapper/icons"))
        if path:
            line_edit.setText(path)

    def _update_match_visibility(self, text=None):
        if text is None:
            text = self.type_combo.currentText()
        # autofill executable/working_dir for source or runner
        if text in ("Source", "Runner"):
            self._autofill_from_type(text)

    def _autofill_from_type(self, text):
        name = self.name_edit.text().strip() or self.item.get("name", "")
        if text == "Source" and name.lower() == "steam":
            if not self.exe_edit.text():
                self.exe_edit.setText("steam")
        elif text == "Runner":
            rdir = os.path.expanduser("~/.local/share/lutris/runners")
            rname = self.runner_combo.currentData() or self.runner_combo.currentText()
            cfg = os.path.join(rdir, rname + ".yml")
            if os.path.exists(cfg):
                try:
                    for line in open(cfg):
                        line=line.strip()
                        if line.startswith("runner_executable:"):
                            val=line.split(":",1)[1].strip().strip(chr(39)).strip(chr(34))
                            if val and not self.exe_edit.text():
                                self.exe_edit.setText(val)
                except Exception:
                    pass

    def save(self):
        name = self.name_edit.text().strip()
        if not name:
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.warning(self, "Error", "Name is required")
            return
        disp = self.displayname_edit.text().strip() or name
        disp_type = self.type_combo.currentText()
        type_map_rev = {"Source":"source", "Runner":"runner", "Platform":"platform", "Executable":"exematch", "Misc":"misc"}
        itype = type_map_rev.get(disp_type, "source")
        icon = self.icon_edit.text().strip()
        match = self.exe_edit.text().strip()
        # preserve existing source/runner/platform unless type implies
        source = self.item.get("source", "")
        runner = self.runner_combo.currentData() or self.runner_combo.currentText()
        platform = self.item.get("platform", "")
        if itype == "source":
            source = name
        elif itype == "platform":
            platform = name
        elif itype == "exematch":
            source = ""
            runner = ""
            platform = ""
        # keep path as entered (absolute or relative)
        item = {
            "name": name,
            "type": itype,
            "displayname": disp,
            "icon": icon,
            "match": match,
            "source": source,
            "runner": runner,
            "platform": platform,
            "working_dir": self.workingdir_edit.text().strip(),
            "launcher_cmd": self.launcher_cmd_edit.text().strip(),
        }
        old_name = self.item.get("name")
        if old_name and old_name != name:
            delete_launcher(old_name)
        save_launcher(item)
        self.accept()

    def delete(self):
        name = self.name_edit.text().strip() or self.item.get("name")
        if name:
            delete_launcher(name)
        self.accept()

class GameCard(QWidget):
    def __init__(self, game, select_cb, parent=None):
        super().__init__(parent)
        self.game = game
        self.select_cb = select_cb
        self.selected = False
        self.setFixedSize(200, 280)
        v = QVBoxLayout(self)
        v.setContentsMargins(6, 6, 6, 6)
        v.setSpacing(4)
        self.art = QLabel()
        self.art.setFixedSize(188, 240)
        self.art.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.art.setStyleSheet("background:#3a3a3a; border-radius:6px;")
        self.art.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        bp = find_banner(game)
        if bp:
            pm = QPixmap(bp)
            if not pm.isNull():
                pm = pm.scaled(188, 240, Qt.AspectRatioMode.KeepAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
                self.art.setPixmap(pm)
        v.addWidget(self.art)
        self.name = QLabel(game["name"])
        self.name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.name.setStyleSheet("color:#fcfcfc;")
        self.name.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        v.addWidget(self.name)
        self.setStyleSheet(f"QWidget {{ background:{BG}; border-radius:8px; }}")
        if not game.get("installed"):
            self.setStyleSheet(f"QWidget {{ background:{BG}; border-radius:8px; }}")
            self.name.setStyleSheet("color:#888;")
            eff = QGraphicsOpacityEffect(self.art)
            eff.setOpacity(0.45)
            self.art.setGraphicsEffect(eff)

    def set_selected(self, sel):
        self.selected = sel
        if sel:
            self.art.setStyleSheet(f"background:#3a3a3a; border:2px solid {ACCENT}; border-radius:6px;")
            self.name.setStyleSheet(f"color:{ACCENT}; font-weight:bold;")
        else:
            self.art.setStyleSheet("background:#3a3a3a; border-radius:6px;")
            self.name.setStyleSheet("color:#fcfcfc;")

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.select_cb(self.game, self)
        super().mousePressEvent(e)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.contract()
            save_history(self.game["name"])
            if self.game.get("id"):
                subprocess.Popen(["lutris", f"lutris:rungameid/{self.game['id']}"])
            QTimer.singleShot(3000, self.window().close)
        super().mouseDoubleClickEvent(e)

    def _open_configure(self):
        dlg = ConfigureDialog(self.game, self)
        if dlg.exec():
            # find parent window and refresh
            w = self.window()
            if hasattr(w, "refresh_data"):
                w.refresh_data()

    def contextMenuEvent(self, e):
        menu = QMenu(self)
        act = menu.addAction("Configure")
        act.triggered.connect(self._open_configure)
        act2 = menu.addAction("Show Logs")
        act2.triggered.connect(lambda: self._show_logs())
        act3 = menu.addAction("Open File Location")
        act3.triggered.connect(lambda: self._open_file_location())
        act4 = menu.addAction("Toggle Favorite")
        act4.triggered.connect(lambda: self._toggle_favorite())
        act5 = menu.addAction("Remove")
        act5.triggered.connect(lambda: self._remove_game())
        menu.exec(e.globalPos())

    def _remove_game(self):
        g = self.game
        gid = g.get("id")
        cfg = g.get("configpath")
        # remove config file
        if cfg:
            for base in (os.path.expanduser("~/.local/share/lutris/games"),):
                for ext in (".yml", ".yaml", ".json"):
                    pth = os.path.join(base, str(cfg) + ext)
                    if os.path.exists(pth):
                        try:
                            os.remove(pth)
                        except Exception:
                            pass
        # remove from games table
        try:
            con = sqlite3.connect(DB)
            if gid:
                con.execute("DELETE FROM games WHERE id=?", (gid,))
            else:
                con.execute("DELETE FROM games WHERE name=?", (g.get("name"),))
            # remove from service_games if present
            if g.get("service") and g.get("service_id"):
                con.execute("DELETE FROM service_games WHERE service=? AND appid=?", (g.get("service"), g.get("service_id")))
            con.commit()
            con.close()
        except Exception:
            pass
        # remove coverart override
        try:
            import sqlite3 as _sq
            con = _sq.connect(WRAPPER_DB)
            con.execute("DELETE FROM coverart WHERE game_name=?", (g.get("name"),))
            con.commit()
            con.close()
        except Exception:
            pass
        w = self.window()
        if hasattr(w, "refresh_data"):
            w.refresh_data()

    def _show_logs(self):
        logp = os.path.expanduser("~/.cache/lutris/lutris.log")
        if not os.path.exists(logp):
            return
        # create a game-specific filtered log
        outdir = os.path.expanduser("~/.cache/lutris-wrapper")
        os.makedirs(outdir, exist_ok=True)
        outp = os.path.join(outdir, f"{self.game.get('name','game')}.log")
        try:
            with open(logp) as f, open(outp, "w") as o:
                for line in f:
                    if self.game.get("name", "").lower() in line.lower():
                        o.write(line)
            if os.path.getsize(outp) == 0:
                # fallback to full log
                import shutil
                shutil.copyfile(logp, outp)
        except Exception:
            outp = logp
        subprocess.Popen(["xdg-open", outp])

    def _open_file_location(self):
        g = self.game
        # try working_dir / game files location from config
        path = None
        cfg = g.get("configpath")
        if cfg:
            for base in (os.path.expanduser("~/.local/share/lutris/games"),):
                for ext in (".yml", ".yaml", ".json"):
                    pth = os.path.join(base, str(cfg) + ext)
                    if os.path.exists(pth):
                        try:
                            if ext == ".json":
                                import json as _j
                                d = _j.load(open(pth))
                                gc = d.get("game", {})
                            else:
                                import yaml as _y
                                d = _y.safe_load(open(pth)) or {}
                                gc = d.get("game", {}) if isinstance(d, dict) else {}
                            path = gc.get("working_dir") or gc.get("path") or gc.get("main_file")
                            if path and os.path.isfile(path):
                                path = os.path.dirname(path)
                        except Exception:
                            pass
                        break
                if path:
                    break
        if path and os.path.isdir(path):
            subprocess.Popen(["xdg-open", path])

    def _toggle_favorite(self):
        gid = self.game.get("id")
        if not gid:
            return
        try:
            con = sqlite3.connect(DB)
            cur = con.execute("SELECT favorite FROM games WHERE id=?", (gid,)).fetchone()
            val = 0
            if cur and cur[0]:
                val = 0
            else:
                val = 1
            con.execute("UPDATE games SET favorite=? WHERE id=?", (val, gid))
            con.commit()
            con.close()
            self.game["favorite"] = val
            w = self.window()
            if hasattr(w, "refresh_data"):
                w.refresh_data()
        except Exception:
            pass


    def contract(self):
        orig = self.geometry()
        cx, cy = orig.center().x(), orig.center().y()
        w, h = int(orig.width()*0.9), int(orig.height()*0.9)
        shrunk = QRect(cx - w//2, cy - h//2, w, h)
        self._c1 = QPropertyAnimation(self, b"geometry")
        self._c1.setDuration(120)
        self._c1.setStartValue(orig)
        self._c1.setEndValue(shrunk)
        self._c1.setEasingCurve(QEasingCurve.Type.InOutQuad)
        self._c2 = QPropertyAnimation(self, b"geometry")
        self._c2.setDuration(120)
        self._c2.setStartValue(shrunk)
        self._c2.setEndValue(orig)
        self._c2.setEasingCurve(QEasingCurve.Type.InOutQuad)
        self._c1.finished.connect(self._c2.start)
        self._c1.start()

class DetailLine(QWidget):
    def __init__(self, title, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.title = QLabel(title)
        self.title.setStyleSheet("color:#aaa; font-size:10px; line-height:100%;")
        self.title.setFixedHeight(14)
        v.addWidget(self.title)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        self.icon = QLabel()
        self.icon.hide()
        row.addWidget(self.icon)
        self.value = QLabel("")
        self.value.setStyleSheet("color:#fcfcfc; font-size:12px; line-height:100%; text-align:left;")
        self.value.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.value.setFixedHeight(16)
        row.addWidget(self.value)
        v.addLayout(row)
        v.setAlignment(row, Qt.AlignmentFlag.AlignLeft)

    def set_value(self, text, icon=None):
        self.value.setText(text)
        if icon is not None:
            self.icon.setPixmap(icon)
            self.icon.show()
        else:
            self.icon.hide()


class CollapsibleSection(QWidget):
    def __init__(self, title, items, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 4, 0, 0)
        v.setSpacing(2)
        btn = QToolButton()
        btn.setText(title)
        btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        btn.setArrowType(Qt.ArrowType.DownArrow)
        btn.setCheckable(True)
        btn.setChecked(True)
        btn.setStyleSheet("QToolButton { border:none; color:#aaa; font-weight:bold; }")
        v.addWidget(btn)
        content = QWidget()
        cl = QVBoxLayout(content)
        cl.setContentsMargins(8, 0, 0, 0)
        cl.setSpacing(2)
        for it in items:
            lbl = QLabel(it)
            lbl.setStyleSheet("color:#fcfcfc; font-size:11px;")
            cl.addWidget(lbl)
        v.addWidget(content)
        def toggle():
            content.setVisible(btn.isChecked())
            btn.setArrowType(Qt.ArrowType.DownArrow if btn.isChecked() else Qt.ArrowType.RightArrow)
        btn.toggled.connect(lambda: toggle())
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("My Games")
        self.resize(1080, 700)
        self.games = load_games()
        self.selected_card = None
        self.selected_game = None
        self.library_sections = load_library_sections()
        self.current_category = self.library_sections[0] if self.library_sections else "Installed"
        self.sort_mode = "Title"
        self.view_mode = "Grid"
        self.selected_filter = None

        main = QHBoxLayout(self)
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(0)

        # Sidebar
        sidebar = QWidget()
        sidebar.setFixedWidth(180)
        sidebar.setStyleSheet(f"background:{SIDEBAR_BG};")
        sv = QVBoxLayout(sidebar)
        sv.setContentsMargins(8, 8, 8, 8)
        sv.setSpacing(6)
        # top icons
        iconrow = QHBoxLayout()
        menu_btn = QToolButton()
        menu_btn.setFixedSize(32,32)
        menu_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        menu_btn.setIcon(QIcon("/usr/share/icons/Tela-dark/symbolic/actions/application-menu-symbolic.svg"))
        menu_btn.setIconSize(QSize(16,16))
        menu_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        menu_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu_btn.setIconSize(QSize(16,16))
        menu = QMenu()
        sort_menu = menu.addMenu("Sort By")
        self._sort_actions = []
        for opt in ("Title", "Date installed", "Date played"):
            act = sort_menu.addAction(opt)
            act.setCheckable(True)
            act.setChecked(opt == self.sort_mode)
            act.triggered.connect(lambda checked, o=opt: self.set_sort(o))
            self._sort_actions.append((opt, act))
        # Launchers submenu
        launchers_menu = menu.addMenu("Launchers")
        for item in load_launchers():
            if not isinstance(item, dict):
                continue
            name = item.get("name", "")
            disp = item.get("displayname") or name
            act = launchers_menu.addAction(disp)
            act.triggered.connect(lambda checked, it=item: self._open_launcher(it))
        new_act = launchers_menu.addAction("New Launcher")
        new_act.triggered.connect(lambda checked: self._open_launcher(None))
        menu.addSeparator()
        adv_act = menu.addAction("Advanced")
        adv_act.triggered.connect(lambda: subprocess.Popen(["lutris"]))
        menu_btn.setMenu(menu)
        iconrow.addWidget(menu_btn)
        # grid icon (non-functional)
        grid_btn = QToolButton()
        grid_btn.setFixedSize(32,32)
        grid_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        grid_btn.setIcon(QIcon("/usr/share/icons/Tela-dark/symbolic/actions/view-grid-symbolic.svg"))
        grid_btn.setIconSize(QSize(16,16))
        grid_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        grid_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        grid_btn.setIconSize(QSize(16,16))
        grid_menu = QMenu()
        self._view_actions = []
        for opt in ("Grid", "List"):
            act = grid_menu.addAction(opt)
            act.setCheckable(True)
            act.setChecked(opt == self.view_mode)
            act.triggered.connect(lambda checked, o=opt: self.set_view(o))
            self._view_actions.append((opt, act))
        grid_btn.setMenu(grid_menu)
        iconrow.addWidget(grid_btn)
        # reload
        reload_btn = QToolButton()
        reload_btn.setFixedSize(32,32)
        reload_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        reload_btn.setIcon(self.style().standardIcon(self.style().StandardPixmap.SP_BrowserReload))
        reload_btn.setIconSize(QSize(16,16))
        reload_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        reload_btn.clicked.connect(self.refresh_data)
        iconrow.addWidget(reload_btn)
        # plus
        add_btn = QToolButton()
        add_btn.setFixedSize(32,32)
        add_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        add_btn.setIcon(QIcon("/usr/share/icons/Tela-dark/symbolic/actions/list-add-symbolic.svg"))
        add_btn.setIconSize(QSize(16,16))
        add_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        add_btn.setIconSize(QSize(16,16))
        add_btn.setToolTip("Add game")
        add_btn.clicked.connect(self.add_game)
        iconrow.addWidget(add_btn)
        sv.addLayout(iconrow)
        # Library subtitle
        lib_row = QHBoxLayout()
        lib_label = QLabel("Library")
        lib_label.setStyleSheet("color:#aaa; font-size:11px; font-weight:bold;")
        lib_row.addWidget(lib_label)
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet("background:#444;")
        line.setFixedHeight(1)
        lib_row.addWidget(line, 1)
        sv.addLayout(lib_row)
        self.sidebar_buttons = []
        icons = {"Installed":"🎮", "Recent":"🕒", "Favorites":"★"}
        sidebar_icons = load_sidebar_icons()
        self.cat_buttons = {}
        for cat in self.library_sections:
            btn = QPushButton(cat)
            ip = sidebar_icons.get(cat)
            if ip:
                btn.setIcon(QIcon(ip))
            else:
                btn.setText(f"  {icons.get(cat, "📁")}  {cat}")
            btn.setCheckable(True)
            btn.setStyleSheet(f"QPushButton {{ text-align:left; border:none; outline:none; background:transparent; color:#fcfcfc; padding:6px 10px; border-radius:4px; }} QPushButton:hover {{ background: palette(highlight); color: palette(highlighted-text); }} QPushButton:checked {{ background:{ACCENT}; color:#fff; font-weight:bold; }}")
            btn.filter = None
            btn.category = cat
            btn.clicked.connect(lambda checked, c=cat, b=btn: (self.set_category(c), self.select_sidebar_button(b)))
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            sv.addWidget(btn)
            self.cat_buttons[cat] = btn
            self.sidebar_buttons.append(btn)
        if self.library_sections:
            self.cat_buttons[self.library_sections[0]].setChecked(True)
        # Categories (Launchers) section (draggable)
        cat_title_row = QHBoxLayout()
        cat_label = QLabel("Launchers")
        cat_label.setStyleSheet("color:#aaa; font-size:11px; font-weight:bold;")
        cat_title_row.addWidget(cat_label)
        cat_line = QFrame()
        cat_line.setFrameShape(QFrame.Shape.HLine)
        cat_line.setStyleSheet("background:#444;")
        cat_line.setFixedHeight(1)
        cat_title_row.addWidget(cat_line, 1)
        sv.addLayout(cat_title_row)
        self.launchers_container = QWidget()
        self.launchers_layout = QVBoxLayout(self.launchers_container)
        self.launchers_layout.setContentsMargins(0, 0, 0, 0)
        self.launchers_layout.setSpacing(2)
        self.launchers_container.setAcceptDrops(False)
        sv.addWidget(self.launchers_container)
        for item in load_launchers():
            if not isinstance(item, dict):
                continue
            name = item.get("name", "")
            display = item.get("displayname") or name
            btn = QPushButton(display)
            ip = item.get("icon", "")
            if not ip:
                ip = find_platform_icon(item.get("runner") or item.get("platform") or item.get("source") or name)
            if ip:
                pth = ip if os.path.isabs(ip) else os.path.join(os.path.dirname(WRAPPER_DB), ip)
                if os.path.exists(pth):
                    btn.setIcon(QIcon(pth))
            btn.setCheckable(True)
            btn.setStyleSheet(f"QPushButton {{ text-align:left; border:none; outline:none; background:transparent; color:#fcfcfc; padding:6px 10px; border-radius:4px; }} QPushButton:hover {{ background: palette(highlight); color: palette(highlighted-text); }} QPushButton:checked {{ background:{ACCENT}; color:#fff; font-weight:bold; }}")
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            itype = item.get("type") or "source"
            if itype == "source":
                btn.filter = ("service", item.get("source") or name)
            elif itype == "runner":
                btn.filter = ("runner", item.get("runner") or name)
            elif itype == "platform":
                btn.filter = ("platform", item.get("platform") or name)
            elif itype == "exematch":
                btn.filter = ("exematch", item.get("match"))
            elif itype == "misc":
                btn.filter = ("misc", None)
            else:
                btn.filter = ("category", name)
            btn.setProperty("launcher_name", name)
            btn.clicked.connect(lambda checked, b=btn: self.select_sidebar_button(b))
            btn.installEventFilter(self)
            self.launchers_layout.addWidget(btn)
            self.sidebar_buttons.append(btn)
        sv.addStretch()

        sv.addStretch()
        main.addWidget(sidebar)

        # Main area
        main_area = QWidget()
        mv = QVBoxLayout(main_area)
        mv.setContentsMargins(8, 8, 8, 8)
        mv.setSpacing(8)
        # search bar
        search_row = QHBoxLayout()
        search_icon = QLabel()
        search_icon.setPixmap(QPixmap("/usr/share/icons/Tela-dark/symbolic/actions/file-search-symbolic.svg").scaled(16,16,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))
        search_row.addWidget(search_icon)
        self.search = QLineEdit()
        self.search.setPlaceholderText(f"Search Games ({len(self.games)})...")
        self.search.setStyleSheet("background:#3a3a3a; color:#fcfcfc; border:none; border-radius:6px; padding:6px;")
        self.search.textChanged.connect(self.refresh)
        search_row.addWidget(self.search, 1)
        mv.addLayout(search_row)
        # scroll grid
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.container = QWidget()
        self.grid = QGridLayout(self.container)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.scroll.setWidget(self.container)
        self.scroll.viewport().installEventFilter(self)
        self.container.installEventFilter(self)
        mv.addWidget(self.scroll, 1)
        # bottom detail
        self.detail = QFrame()
        self.detail.setStyleSheet(f"QFrame {{ background:{BG}; border:none; }}")
        self.detail.hide()
        outer = QVBoxLayout(self.detail)
        outer.setContentsMargins(12, 4, 12, 4)
        outer.setSpacing(4)
        self.game_title = QLabel("")
        self.game_title.setStyleSheet("color:#fcfcfc; font-size:20px; font-weight:bold;")
        outer.addWidget(self.game_title)
        row = QHBoxLayout()
        row.setSpacing(24)
        self.play_btn = QPushButton("Play")
        self.play_btn.setFixedWidth(60)
        self.play_btn.setStyleSheet(f"background:{ACCENT}; color:#fff; border:none; padding:2px 8px; border-radius:6px; font-weight:bold; font-size:13px; QPushButton:pressed {{ background:#a02448; }} QPushButton:disabled {{ background:#555; color:#999; border:1px solid #444; }}")
        self.play_btn.clicked.connect(self.play_selected)
        row.addWidget(self.play_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addSpacing(24)
        self.d_launcher = DetailLine("Launcher:")
        self.d_last = DetailLine("Last played:")
        self.d_time = DetailLine("Time played:")
        right = QHBoxLayout()
        right.setSpacing(12)
        right.addWidget(self.d_launcher)
        div1 = QFrame(); div1.setFixedWidth(1); div1.setFixedHeight(40); div1.setStyleSheet("background:#555;")
        right.addWidget(div1)
        right.addWidget(self.d_last)
        div2 = QFrame(); div2.setFixedWidth(1); div2.setFixedHeight(40); div2.setStyleSheet("background:#555;")
        right.addWidget(div2)
        right.addWidget(self.d_time)
        row.addLayout(right)
        outer.addLayout(row)
        mv.addWidget(self.detail)
        main.addWidget(main_area, 1)

        QTimer.singleShot(0, self.refresh)

    def set_sort(self, mode):
        self.sort_mode = mode
        for opt, act in getattr(self, "_sort_actions", []):
            act.setChecked(opt == mode)
        self.refresh()

    def set_view(self, mode):
        self.view_mode = mode
        for opt, act in getattr(self, "_view_actions", []):
            act.setChecked(opt == mode)
        self.refresh()

    def select_sidebar_button(self, btn):
        for b in getattr(self, "sidebar_buttons", []):
            if b is not btn:
                b.setChecked(False)
        btn.setChecked(True)
        if getattr(btn, "filter", None):
            self.selected_filter = btn.filter
            self.current_category = None
        else:
            self.selected_filter = None
            if hasattr(btn, "category"):
                self.current_category = btn.category
        self.refresh()

    def set_category(self, cat):
        self.current_category = cat
        self.selected_filter = None
        self.refresh()
        for name, btn in self.cat_buttons.items():
            btn.setChecked(name == cat)
        self.refresh()

    def filtered_games(self):
        games = list(self.games)
        if self.selected_filter:
            col, val = self.selected_filter
            if col == "exematch":
                games = [g for g in games if game_executable(g) == val]
            elif col == "misc":
                # games not in any other category
                other = set()
                for item in load_launchers():
                    if item.get("type") == "misc":
                        continue
                    # compute membership
                    pass
                # determine excluded games
                excluded = set()
                for g in list(games):
                    for item in load_launchers():
                        if item.get("type") == "misc":
                            continue
                        itype = item.get("type") or "source"
                        if itype == "source":
                            if (g.get("service") or "").lower() == str(item.get("source") or item.get("name","")).lower():
                                excluded.add(id(g)); break
                        elif itype == "runner":
                            if (g.get("runner") or "").lower() == str(item.get("runner") or item.get("name","")).lower():
                                excluded.add(id(g)); break
                        elif itype == "platform":
                            if (g.get("platform") or "").lower() == str(item.get("platform") or item.get("name","")).lower():
                                excluded.add(id(g)); break
                        elif itype == "exematch":
                            if game_executable(g) == item.get("match"):
                                excluded.add(id(g)); break
                games = [g for g in games if id(g) not in excluded]
            elif col in ("service", "runner", "platform"):
                games = [g for g in games if (g.get(col) or "").lower() == str(val).lower()]
            else:
                games = [g for g in games if g.get(col) == val]
        if self.current_category == "Installed":
            games = [g for g in games if g.get("installed")]
        elif self.current_category == "Recent":
            hist = load_history()
            games = [g for g in games if g["name"] in hist]
            games.sort(key=lambda g: hist.get(g["name"], 0), reverse=True)
            games = games[:12]
        elif self.current_category == "Favorites":
            games = [g for g in games if g.get("favorite")]
        q = self.search.text().lower()
        games = [g for g in games if q in (g["name"] or "").lower()]
        if self.current_category != "Recent":
            if self.sort_mode == "Title":
                games.sort(key=lambda g: (g["name"] or "").lower())
            elif self.sort_mode == "Date installed":
                games.sort(key=lambda g: g["installed_at"] or 0, reverse=True)
            else:
                games.sort(key=lambda g: g["lastplayed"] or 0, reverse=True)
            # installed games first (stable)
            games.sort(key=lambda g: 0 if g.get("installed") else 1)
        return games

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.play_selected()
            return
        super().keyPressEvent(event)

    def jiggle_icon(self, row):
        lbl = getattr(row, "icon_label", None)
        if lbl is None:
            return
        orig = lbl.geometry()
        offsets = (-6, 6, -4, 4, -2, 2, 0)
        # chain animations
        self._jig = []
        cur = orig
        for off in offsets:
            nxt = QRect(orig.x()+off, orig.y(), orig.width(), orig.height())
            anim = QPropertyAnimation(lbl, b"geometry")
            anim.setDuration(60)
            anim.setStartValue(cur)
            anim.setEndValue(nxt)
            self._jig.append(anim)
            cur = nxt
        for i in range(len(self._jig)-1):
            self._jig[i].finished.connect(self._jig[i+1].start)
        self._jig[0].start()

    def _open_configure_row(self, row):
        dlg = ConfigureDialog(row.game, self)
        if dlg.exec():
            self.refresh_data()

    def show_row_menu(self, row, pos):
        menu = QMenu(self)
        act = menu.addAction("Configure")
        act.triggered.connect(lambda: self._open_configure_row(row))
        act2 = menu.addAction("Show Logs")
        act2.triggered.connect(lambda: self._show_logs_row(row))
        act3 = menu.addAction("Open File Location")
        act3.triggered.connect(lambda: self._open_file_location_row(row))
        act4 = menu.addAction("Toggle Favorite")
        act4.triggered.connect(lambda: self._toggle_favorite_row(row))
        act5 = menu.addAction("Remove")
        act5.triggered.connect(lambda: self._remove_game_row(row))
        menu.exec(row.mapToGlobal(pos))

    def _remove_game_row(self, row):
        g = getattr(row, "game", None)
        if not g:
            return
        gid = g.get("id")
        cfg = g.get("configpath")
        if cfg:
            for base in (os.path.expanduser("~/.local/share/lutris/games"),):
                for ext in (".yml", ".yaml", ".json"):
                    pth = os.path.join(base, str(cfg) + ext)
                    if os.path.exists(pth):
                        try:
                            os.remove(pth)
                        except Exception:
                            pass
        try:
            con = sqlite3.connect(DB)
            if gid:
                con.execute("DELETE FROM games WHERE id=?", (gid,))
            else:
                con.execute("DELETE FROM games WHERE name=?", (g.get("name"),))
            if g.get("service") and g.get("service_id"):
                con.execute("DELETE FROM service_games WHERE service=? AND appid=?", (g.get("service"), g.get("service_id")))
            con.commit()
            con.close()
        except Exception:
            pass
        try:
            import sqlite3 as _sq
            con = _sq.connect(WRAPPER_DB)
            con.execute("DELETE FROM coverart WHERE game_name=?", (g.get("name"),))
            con.commit()
            con.close()
        except Exception:
            pass
        if hasattr(self, "refresh_data"):
            self.refresh_data()

    def _show_logs_row(self, row):
        g = getattr(row, "game", None)
        if not g:
            return
        logp = os.path.expanduser("~/.cache/lutris/lutris.log")
        if not os.path.exists(logp):
            return
        outdir = os.path.expanduser("~/.cache/lutris-wrapper")
        os.makedirs(outdir, exist_ok=True)
        outp = os.path.join(outdir, f"{g.get('name','game')}.log")
        try:
            with open(logp) as f, open(outp, "w") as o:
                for line in f:
                    if g.get("name", "").lower() in line.lower():
                        o.write(line)
            if os.path.getsize(outp) == 0:
                import shutil
                shutil.copyfile(logp, outp)
        except Exception:
            outp = logp
        subprocess.Popen(["xdg-open", outp])

    def _open_file_location_row(self, row):
        g = getattr(row, "game", None)
        if not g:
            return
        path = None
        cfg = g.get("configpath")
        if cfg:
            for base in (os.path.expanduser("~/.local/share/lutris/games"),):
                for ext in (".yml", ".yaml", ".json"):
                    pth = os.path.join(base, str(cfg) + ext)
                    if os.path.exists(pth):
                        try:
                            if ext == ".json":
                                import json as _j
                                d = _j.load(open(pth))
                                gc = d.get("game", {})
                            else:
                                import yaml as _y
                                d = _y.safe_load(open(pth)) or {}
                                gc = d.get("game", {}) if isinstance(d, dict) else {}
                            path = gc.get("working_dir") or gc.get("path") or gc.get("main_file")
                            if path and os.path.isfile(path):
                                path = os.path.dirname(path)
                        except Exception:
                            pass
                        break
                if path:
                    break
        if path and os.path.isdir(path):
            subprocess.Popen(["xdg-open", path])

    def _toggle_favorite_row(self, row):
        g = getattr(row, "game", None)
        if not g or not g.get("id"):
            return
        gid = g.get("id")
        try:
            con = sqlite3.connect(DB)
            cur = con.execute("SELECT favorite FROM games WHERE id=?", (gid,)).fetchone()
            val = 0 if (cur and cur[0]) else 1
            con.execute("UPDATE games SET favorite=? WHERE id=?", (val, gid))
            con.commit()
            con.close()
            g["favorite"] = val
            if hasattr(self, "refresh_data"):
                self.refresh_data()
        except Exception:
            pass

    def _open_launcher(self, item):
        dlg = LauncherForm(item, self)
        if dlg.exec():
            # restart to rebuild sidebar
            import sys as _sys, os as _os
            _os.execv(_sys.executable, [_sys.executable] + _sys.argv)

    def _update_launcher_order(self):
        import sqlite3 as _sq
        con = _sq.connect(WRAPPER_DB)
        try:
            con.execute("ALTER TABLE launchers ADD COLUMN sort_order INTEGER DEFAULT 0")
            con.commit()
        except Exception:
            pass
        for i in range(self.launchers_layout.count()):
            w = self.launchers_layout.itemAt(i).widget()
            if w and hasattr(w, "property") and w.property("launcher_name"):
                con.execute("UPDATE launchers SET sort_order=? WHERE name=?", (i, w.property("launcher_name")))
        con.commit()
        con.close()

    def add_game(self):
        dlg = ConfigureDialog({}, self)
        if dlg.exec():
            self.refresh_data()

    def refresh_data(self):
        self.games = load_games()
        self.search.setPlaceholderText(f"🔍 Search Games ({len(self.games)})...")
        self.refresh()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.refresh()

    def refresh(self):
        while self.grid.count():
            item = self.grid.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        self.selected_card = None
        self.selected_game = None
        self.detail.hide()
        games = self.filtered_games()
        if self.view_mode == "List":
            for i, g in enumerate(games):
                roww = QWidget()
                rl = QHBoxLayout(roww)
                rl.setContentsMargins(4, 2, 4, 2)
                icon_lbl = QLabel()
                icon_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                roww.icon_label = icon_lbl
                bp = find_banner(g)
                if bp:
                    pm = QPixmap(bp).scaled(32, 32, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                    icon_lbl.setPixmap(pm)
                else:
                    icon_lbl.setText("🎮")
                rl.addWidget(icon_lbl)
                name_lbl = QLabel(g["name"])
                name_lbl.setStyleSheet("color:#fcfcfc;")
                name_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                rl.addWidget(name_lbl)
                rl.addStretch()
                if g.get("installed"):
                    roww.setStyleSheet("QWidget { background:#2b2b2b; } QWidget:hover { background: palette(highlight); }")
                else:
                    roww.setStyleSheet("QWidget { background:#2b2b2b; color:#888; } QWidget:hover { background: palette(highlight); }")
                    eff = QGraphicsOpacityEffect(roww)
                    eff.setOpacity(0.45)
                    roww.setGraphicsEffect(eff)
                roww.installEventFilter(self)
                # store game on widget
                roww.game = g
                self.grid.addWidget(roww, i, 0)
        else:
            vp_w = self.scroll.viewport().width()
            cols = max(1, vp_w // 210)
            self.grid.setHorizontalSpacing(6)
            self.grid.setVerticalSpacing(6)
            for i, g in enumerate(games):
                card = GameCard(g, self.select_game, self.container)
                card.installEventFilter(self)
                self.grid.addWidget(card, i // cols, i % cols)

    def eventFilter(self, obj, event):
        # Launcher double-click to run command
        if hasattr(obj, "property") and obj.property("launcher_name") is not None:
            if event.type() == event.Type.MouseButtonDblClick:
                name = obj.property("launcher_name")
                for l in load_launchers():
                    if l.get("name") == name:
                        cmd = l.get("launcher_cmd", "")
                        if cmd:
                            subprocess.Popen(cmd, shell=True)
                        break
                return True
        if event.type() == event.Type.MouseButtonPress:
            if isinstance(obj, GameCard):
                self.select_game(obj.game, obj)
                return True
            if hasattr(obj, "game") and not isinstance(obj, GameCard):
                self.select_game(obj.game, obj)
                return True
            self._deselect()
        return super().eventFilter(obj, event)

    def _deselect(self):
        if self.selected_card:
            if hasattr(self.selected_card, "set_selected"):
                self.selected_card.set_selected(False)
            else:
                self.selected_card.setStyleSheet("QWidget { background:#2b2b2b; }")
            self.selected_card = None
            self.selected_game = None
            self._anim = QPropertyAnimation(self.detail, b"maximumHeight")
            self._anim.setDuration(150)
            self._anim.setStartValue(self.detail.height())
            self._anim.setEndValue(0)
            self._anim.setEasingCurve(QEasingCurve.Type.InCubic)
            self._anim.finished.connect(self.detail.hide)
            self._anim.start()

    def select_game(self, game, card):
        if self.selected_card and self.selected_card is not card:
            if hasattr(self.selected_card, "set_selected"):
                self.selected_card.set_selected(False)
            else:
                self.selected_card.setStyleSheet("QWidget { background:#2b2b2b; }")
        self.selected_card = card
        self.selected_game = game
        if hasattr(card, "set_selected"):
            card.set_selected(True)
        else:
            card.setStyleSheet("QWidget { background: palette(highlight); }")
        self.game_title.setText(game["name"])
        disp, ip = find_launcher_for_game(game)
        if disp is None:
            launcher = game.get("runner") or game.get("platform") or "Unknown"
            disp = launcher.capitalize()
            ip = find_platform_icon(launcher)
        if ip is None:
            ip = find_platform_icon(game.get("runner") or game.get("platform"))
        if ip:
            pml = QPixmap(ip).scaled(16,16,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation)
            self.d_launcher.set_value(disp, pml)
        else:
            self.d_launcher.set_value(disp)
        self.d_last.set_value(fmt_time(game.get("lastplayed")))
        self.d_time.set_value(fmt_playtime(game.get("playtime")))
        if not (self.detail.isVisible() and self.detail.maximumHeight() > 0):
            self.detail.setMaximumHeight(0)
            self.detail.show()
            self._anim = QPropertyAnimation(self.detail, b"maximumHeight")
            self._anim.setDuration(180)
            self._anim.setStartValue(0)
            self._anim.setEndValue(120)
            self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._anim.start()

    def play_selected(self):
        g = self.selected_game
        if not g or not self.selected_card:
            return
        save_history(g["name"])
        if hasattr(self.selected_card, "contract"):
            self.selected_card.contract()
        else:
            self.jiggle_icon(self.selected_card)
        if g.get("id"):
            subprocess.Popen(["lutris", f"lutris:rungameid/{g['id']}"])
        else:
            subprocess.Popen(["lutris"])

if __name__ == "__main__":
    app = QApplication([])
    app.setDesktopFileName("lutris-wrapper")
    app.setWindowIcon(QIcon("/usr/share/icons/Tela/scalable/apps/lutris.svg"))
    w = Window()
    w.setWindowIcon(QIcon("/usr/share/icons/Tela/scalable/apps/lutris.svg"))
    w.show()
    app.exec()
