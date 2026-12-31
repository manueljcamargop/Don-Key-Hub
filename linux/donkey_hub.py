#!/usr/bin/env python3
"""Don-Key Hub para Linux (Python 3 + PyQt6).

Instala, actualiza y desinstala plugins VST3 de Don-Key Audio en ~/.vst3/
sin permisos de administrador (sin sudo), verificando SHA-256 desde GitHub.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import tarfile
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QIcon, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

APP_VERSION = "1.0.6"
MANIFEST_URL = "https://raw.githubusercontent.com/manueljcamargop/Don-Key-Hub/main/plugins-manifest.json"
ALLOWED_PREFIXES = (
    "https://github.com/manueljcamargop/",
    "https://raw.githubusercontent.com/manueljcamargop/",
)
VST3_USER_DIR = Path.home() / ".vst3"
STATE_DIR = Path.home() / ".local" / "share" / "don-key-hub"
INSTALLED_DB = STATE_DIR / "installed.json"
SHA256_RE = re.compile(r"^[a-fA-F0-9]{64}$")

APP_DIR = Path(__file__).resolve().parent
ICON_PATH = APP_DIR / "app.png"


def is_allowed_url(url: str) -> bool:
    if not url or not url.startswith("https://"):
        return False
    return any(url.lower().startswith(p.lower()) for p in ALLOWED_PREFIXES)


def is_safe_bundle_name(name: str) -> bool:
    if not name or not name.lower().endswith(".vst3"):
        return False
    if not name.lower().startswith("don"):
        return False
    if ".." in name or "/" in name or "\\" in name:
        return False
    return name == os.path.basename(name)


def parse_version(v: str) -> tuple[int, ...]:
    cleaned = v.strip().lstrip("vV")
    parts = []
    for p in cleaned.split("."):
        m = re.match(r"(\d+)", p)
        if not m:
            break
        parts.append(int(m.group(1)))
    return tuple(parts) if parts else (0,)


def is_newer(latest: str, installed: str) -> bool:
    if not installed or installed.lower() == "detectado":
        return False
    return parse_version(latest) > parse_version(installed)


def extract_sha256(text: str) -> Optional[str]:
    if not text:
        return None
    token = text.strip().split()[0]
    return token.lower() if SHA256_RE.match(token) else None


def load_installed() -> Dict[str, dict]:
    try:
        if not INSTALLED_DB.exists():
            return {}
        data = json.loads(INSTALLED_DB.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_installed(records: Dict[str, dict]) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = INSTALLED_DB.with_suffix(".tmp")
    tmp.write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(INSTALLED_DB)


def fetch_url_bytes(url: str, timeout: int = 30) -> bytes:
    if not is_allowed_url(url):
        raise ValueError("URL no permitida por política de seguridad.")
    req = urllib.request.Request(url, headers={"User-Agent": f"DonKeyHub-Linux/{APP_VERSION}"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        final_host = urllib.parse.urlparse(resp.geturl()).hostname or ""
        if not (
            final_host == "github.com"
            or final_host == "raw.githubusercontent.com"
            or final_host.endswith(".githubusercontent.com")
        ):
            raise ValueError(f"Redirección no permitida hacia {final_host}.")
        return resp.read()


def download_file(url: str, dest: Path, timeout: int = 600) -> None:
    if not is_allowed_url(url):
        raise ValueError("URL no permitida por política de seguridad.")
    req = urllib.request.Request(url, headers={"User-Agent": f"DonKeyHub-Linux/{APP_VERSION}"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        final_host = urllib.parse.urlparse(resp.geturl()).hostname or ""
        if not (
            final_host == "github.com"
            or final_host == "raw.githubusercontent.com"
            or final_host.endswith(".githubusercontent.com")
        ):
            raise ValueError(f"Redirección no permitida hacia {final_host}.")
        with dest.open("wb") as out:
            shutil.copyfileobj(resp, out)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def safe_extract(archive_path: Path, dest_dir: Path) -> None:
    dest_resolved = dest_dir.resolve()
    name = archive_path.name.lower()
    if name.endswith((".tar.gz", ".tgz")):
        with tarfile.open(archive_path, "r:gz") as tf:
            for member in tf.getmembers():
                target = (dest_dir / member.name).resolve()
                if not str(target).startswith(str(dest_resolved) + os.sep) and target != dest_resolved:
                    raise ValueError("Archivo comprimido con ruta insegura.")
            tf.extractall(dest_dir)
    elif name.endswith(".zip"):
        with zipfile.ZipFile(archive_path, "r") as zf:
            for member in zf.infolist():
                target = (dest_dir / member.filename).resolve()
                if not str(target).startswith(str(dest_resolved) + os.sep) and target != dest_resolved:
                    raise ValueError("Archivo ZIP con ruta insegura.")
            zf.extractall(dest_dir)
    else:
        raise ValueError("Formato de paquete no soportado.")


@dataclass
class PluginItem:
    id: str
    name: str
    category: str
    repository: str
    vst3_bundle_name: str
    latest_version: str
    changelog: str
    linux_url: str
    linux_sha256_url: str
    linux_sha256: str
    installed_version: Optional[str] = None

    @property
    def is_installed(self) -> bool:
        return bool(self.installed_version)

    @property
    def is_detected_only(self) -> bool:
        return (self.installed_version or "").lower() == "detectado"

    @property
    def has_update(self) -> bool:
        return self.is_installed and not self.is_detected_only and is_newer(self.latest_version, self.installed_version or "")

    @property
    def has_linux_asset(self) -> bool:
        return bool(self.linux_url)

    @property
    def release_url(self) -> str:
        return f"https://github.com/{self.repository}/releases/latest"


class ManifestWorker(QThread):
    loaded = pyqtSignal(list, str)
    failed = pyqtSignal(str)

    def run(self) -> None:
        try:
            raw = fetch_url_bytes(MANIFEST_URL, timeout=20).decode("utf-8")
            manifest = json.loads(raw)
            db = load_installed()
            items: List[PluginItem] = []

            for p in manifest.get("plugins", []):
                pid = p.get("id", "")
                bundle = p.get("vst3BundleName", "")
                linux = p.get("linux") or {}
                inst_ver: Optional[str] = None

                if pid in db and isinstance(db[pid], dict):
                    inst_ver = db[pid].get("version")

                if is_safe_bundle_name(bundle) and (VST3_USER_DIR / bundle).is_dir():
                    if not inst_ver:
                        inst_ver = "detectado"
                elif inst_ver and not (VST3_USER_DIR / bundle).is_dir():
                    inst_ver = None

                items.append(
                    PluginItem(
                        id=pid,
                        name=p.get("name", pid),
                        category=p.get("category", "Effect"),
                        repository=p.get("repository", ""),
                        vst3_bundle_name=bundle,
                        latest_version=p.get("latestVersion", "0.0.0"),
                        changelog=p.get("changelog", "Sin notas de versión."),
                        linux_url=linux.get("archiveUrl") or linux.get("vst3Url") or "",
                        linux_sha256_url=linux.get("sha256Url", ""),
                        linux_sha256=linux.get("sha256", ""),
                        installed_version=inst_ver,
                    )
                )

            self.loaded.emit(items, f"Catálogo actualizado · {len(items)} plugins · Destino: ~/.vst3/")
        except Exception as exc:
            self.failed.emit(f"No se pudo cargar el catálogo: {exc}")


class InstallWorker(QThread):
    finished_ok = pyqtSignal(str, str)
    failed = pyqtSignal(str, str)

    def __init__(self, item: PluginItem) -> None:
        super().__init__()
        self.item = item

    def run(self) -> None:
        item = self.item
        temp_root = Path(tempfile.mkdtemp(prefix="donkey-hub-"))
        try:
            if not is_safe_bundle_name(item.vst3_bundle_name):
                raise ValueError("Nombre de bundle VST3 no permitido.")
            if not is_allowed_url(item.linux_url):
                raise ValueError("URL de descarga no permitida.")

            expected_sha = extract_sha256(item.linux_sha256)
            if not expected_sha:
                if not is_allowed_url(item.linux_sha256_url):
                    raise ValueError("Falta hash SHA-256 oficial para verificar el paquete.")
                sha_text = fetch_url_bytes(item.linux_sha256_url, timeout=20).decode("utf-8", errors="replace")
                expected_sha = extract_sha256(sha_text)
                if not expected_sha:
                    raise ValueError("El archivo SHA-256 oficial no es válido.")

            suffix = ".tar.gz" if item.linux_url.lower().endswith((".tar.gz", ".tgz")) else ".zip"
            archive_path = temp_root / f"plugin{suffix}"
            download_file(item.linux_url, archive_path)

            actual_sha = sha256_file(archive_path)
            if actual_sha != expected_sha:
                raise ValueError("Verificación SHA-256 fallida. Instalación cancelada.")

            extract_dir = temp_root / "extracted"
            extract_dir.mkdir(parents=True, exist_ok=True)
            safe_extract(archive_path, extract_dir)

            matches = [d for d in extract_dir.rglob(item.vst3_bundle_name) if d.is_dir()]
            if not matches:
                raise ValueError(f"El paquete no contiene '{item.vst3_bundle_name}'.")

            source_bundle = matches[0]
            VST3_USER_DIR.mkdir(parents=True, exist_ok=True)
            target = VST3_USER_DIR / item.vst3_bundle_name
            backup = VST3_USER_DIR / (item.vst3_bundle_name + ".donkey-backup")

            if backup.exists():
                shutil.rmtree(backup)
            if target.exists():
                target.rename(backup)
            try:
                shutil.copytree(source_bundle, target, symlinks=True)
                if backup.exists():
                    shutil.rmtree(backup)
            except Exception:
                if target.exists():
                    shutil.rmtree(target)
                if backup.exists():
                    backup.rename(target)
                raise

            db = load_installed()
            db[item.id] = {
                "id": item.id,
                "version": item.latest_version,
                "vst3BundleName": item.vst3_bundle_name,
                "installedAtUtc": datetime.now(timezone.utc).isoformat(),
            }
            save_installed(db)
            self.finished_ok.emit(item.id, f"{item.name} v{item.latest_version} instalado en ~/.vst3/.")
        except Exception as exc:
            self.failed.emit(item.id, str(exc))
        finally:
            shutil.rmtree(temp_root, ignore_errors=True)


STYLE_SHEET = """
QMainWindow, QWidget#Root {
    background-color: #18181B;
    color: #F4F4F5;
    font-family: "Inter", "Segoe UI", "Ubuntu", sans-serif;
}
QFrame#TopBar {
    background-color: #141417;
    border-bottom: 1px solid #303036;
}
QFrame#Sidebar {
    background-color: #141417;
    border-right: 1px solid #303036;
}
QFrame#Footer {
    background-color: #141417;
    border-top: 1px solid #303036;
}
QFrame#Card {
    background-color: #222226;
    border: 1px solid #303036;
    border-radius: 12px;
}
QLabel#Title {
    font-size: 24px;
    font-weight: 700;
    color: #F4F4F5;
}
QLabel#Subtitle {
    font-size: 13px;
    color: #A1A1AA;
}
QLabel#CardTitle {
    font-size: 16px;
    font-weight: 600;
    color: #F4F4F5;
}
QLabel#Tag {
    background-color: #2D2D33;
    color: #A1A1AA;
    border-radius: 6px;
    padding: 2px 8px;
    font-size: 11px;
}
QLabel#Version {
    color: #F59E0B;
    font-size: 12px;
    font-weight: 500;
}
QLabel#StatusPill {
    background-color: #132F22;
    color: #34D399;
    border-radius: 12px;
    padding: 5px 12px;
    font-size: 12px;
    font-weight: 600;
}
QLabel#IconBadge {
    background-color: #36270D;
    border: 1px solid #4A3714;
    border-radius: 12px;
    color: #F59E0B;
    font-size: 15px;
    font-weight: 700;
}
QPushButton#NavBtn {
    background-color: transparent;
    color: #A1A1AA;
    border: none;
    border-radius: 8px;
    padding: 10px 14px;
    text-align: left;
    font-size: 13px;
    font-weight: 500;
}
QPushButton#NavBtn:hover {
    background-color: #222226;
    color: #F4F4F5;
}
QPushButton#NavBtn[active="true"] {
    background-color: #222226;
    color: #F4F4F5;
}
QPushButton#FilterBtn {
    background-color: transparent;
    color: #F4F4F5;
    border: 1px solid #3F3F46;
    border-radius: 16px;
    padding: 6px 16px;
    font-size: 12px;
    font-weight: 500;
}
QPushButton#FilterBtn[active="true"] {
    background-color: #F59E0B;
    color: #141417;
    border: none;
    font-weight: 600;
}
QPushButton#PrimaryBtn {
    background-color: #F59E0B;
    color: #141417;
    border: none;
    border-radius: 8px;
    padding: 8px 18px;
    font-size: 13px;
    font-weight: 600;
}
QPushButton#PrimaryBtn:hover {
    background-color: #FBBF24;
}
QPushButton#SecondaryBtn {
    background-color: transparent;
    color: #F4F4F5;
    border: 1px solid #52525B;
    border-radius: 8px;
    padding: 8px 16px;
    font-size: 12px;
    font-weight: 600;
}
QPushButton#SecondaryBtn:hover {
    background-color: #2D2D33;
}
QPushButton#SecondaryBtn:disabled {
    color: #71717A;
    border-color: #3F3F46;
}
QPushButton#LinkBtn {
    background: transparent;
    border: none;
    color: #A1A1AA;
    font-size: 12px;
    text-align: left;
    padding: 0;
}
QPushButton#LinkBtn:hover {
    color: #F4F4F5;
}
"""


class DonKeyHubWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"Don-Key Hub v{APP_VERSION}")
        self.resize(1040, 640)
        self.setMinimumSize(820, 520)
        if ICON_PATH.exists():
            self.setWindowIcon(QIcon(str(ICON_PATH)))

        self.all_plugins: List[PluginItem] = []
        self.active_nav = "Catalog"
        self.active_filter = "All"
        self.busy_ids: set[str] = set()
        self.workers: List[QThread] = []

        self._build_ui()
        self.setStyleSheet(STYLE_SHEET)
        self.refresh_catalog()

    def _build_ui(self) -> None:
        root = QWidget(objectName="Root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Top bar
        top = QFrame(objectName="TopBar")
        top.setFixedHeight(58)
        top_layout = QHBoxLayout(top)
        top_layout.setContentsMargins(20, 0, 20, 0)

        logo_lbl = QLabel()
        if ICON_PATH.exists():
            pix = QPixmap(str(ICON_PATH)).scaled(30, 30, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            logo_lbl.setPixmap(pix)
        title_lbl = QLabel("Don-Key Hub")
        title_lbl.setStyleSheet("font-size: 17px; font-weight: 600;")
        top_layout.addWidget(logo_lbl)
        top_layout.addSpacing(8)
        top_layout.addWidget(title_lbl)
        top_layout.addStretch()

        pill = QLabel("● Listo")
        pill.setObjectName("StatusPill")
        top_layout.addWidget(pill)
        top_layout.addSpacing(10)

        refresh_btn = QPushButton("↻  Refrescar")
        refresh_btn.setObjectName("SecondaryBtn")
        refresh_btn.clicked.connect(self.refresh_catalog)
        top_layout.addWidget(refresh_btn)
        outer.addWidget(top)

        # Body
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        sidebar = QFrame(objectName="Sidebar")
        sidebar.setFixedWidth(210)
        sb = QVBoxLayout(sidebar)
        sb.setContentsMargins(12, 20, 12, 16)
        sb.setSpacing(4)

        self.nav_catalog = QPushButton("Catálogo")
        self.nav_installed = QPushButton("Instalados")
        self.nav_updates = QPushButton("Actualizaciones")
        for key, btn in [
            ("Catalog", self.nav_catalog),
            ("Installed", self.nav_installed),
            ("Updates", self.nav_updates),
        ]:
            btn.setObjectName("NavBtn")
            btn.clicked.connect(lambda _=False, k=key: self.set_nav(k))
            sb.addWidget(btn)

        sb.addStretch()
        settings_btn = QPushButton("Ajustes")
        settings_btn.setObjectName("NavBtn")
        settings_btn.clicked.connect(self.show_settings)
        sb.addWidget(settings_btn)
        body.addWidget(sidebar)

        right_panel = QWidget()
        right_panel.setStyleSheet("background: transparent;")
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        header_box = QWidget()
        header_box.setStyleSheet("background: transparent;")
        header_layout = QVBoxLayout(header_box)
        header_layout.setContentsMargins(34, 28, 34, 14)
        header_layout.setSpacing(10)

        h = QLabel("Suite Don-Key Audio", objectName="Title")
        sub = QLabel("Instala y actualiza tus plugins VST3 en Linux.", objectName="Subtitle")
        header_layout.addWidget(h)
        header_layout.addWidget(sub)
        header_layout.addSpacing(6)

        filters_row = QHBoxLayout()
        filters_row.setSpacing(10)
        self.f_all = QPushButton("Todos")
        self.f_eff = QPushButton("Efectos")
        self.f_ins = QPushButton("Instrumentos")
        for key, btn in [("All", self.f_all), ("Effect", self.f_eff), ("Instrument", self.f_ins)]:
            btn.setObjectName("FilterBtn")
            btn.setMinimumHeight(34)
            btn.setMinimumWidth(96)
            btn.clicked.connect(lambda _=False, k=key: self.set_filter(k))
            filters_row.addWidget(btn)
        filters_row.addStretch()
        header_layout.addLayout(filters_row)
        right_layout.addWidget(header_box, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background: transparent;")

        content = QWidget()
        content.setStyleSheet("background: transparent;")
        self.content_layout = QVBoxLayout(content)
        self.content_layout.setContentsMargins(34, 4, 34, 28)
        self.content_layout.setSpacing(12)

        self.cards_layout = QVBoxLayout()
        self.cards_layout.setSpacing(12)
        self.content_layout.addLayout(self.cards_layout)
        self.content_layout.addStretch()

        scroll.setWidget(content)
        right_layout.addWidget(scroll, 1)
        body.addWidget(right_panel, 1)
        outer.addLayout(body, 1)

        # Footer
        footer = QFrame(objectName="Footer")
        footer.setFixedHeight(34)
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(18, 0, 18, 0)
        self.footer_lbl = QLabel("Listo · Verificación SHA-256 activa")
        self.footer_lbl.setStyleSheet("color: #A1A1AA; font-size: 11px;")
        fl.addWidget(self.footer_lbl)
        fl.addStretch()
        brand = QLabel(f"Don-Key Audio · v{APP_VERSION}")
        brand.setStyleSheet("color: #A1A1AA; font-size: 11px;")
        fl.addWidget(brand)
        outer.addWidget(footer)

    def _update_nav_filter_styles(self) -> None:
        for key, btn in [
            ("Catalog", self.nav_catalog),
            ("Installed", self.nav_installed),
            ("Updates", self.nav_updates),
        ]:
            btn.setProperty("active", key == self.active_nav)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        for key, btn in [("All", self.f_all), ("Effect", self.f_eff), ("Instrument", self.f_ins)]:
            btn.setProperty("active", key == self.active_filter)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        updates = sum(1 for p in self.all_plugins if p.has_update)
        self.nav_updates.setText(f"Actualizaciones ({updates})" if updates > 0 else "Actualizaciones")

    def set_nav(self, nav: str) -> None:
        self.active_nav = nav
        self.render_cards()

    def set_filter(self, flt: str) -> None:
        self.active_filter = flt
        self.render_cards()

    def refresh_catalog(self) -> None:
        self.footer_lbl.setText("Actualizando catálogo desde GitHub...")
        self._update_nav_filter_styles()
        worker = ManifestWorker()
        worker.loaded.connect(self._on_manifest_loaded)
        worker.failed.connect(self._on_manifest_failed)
        worker.finished.connect(lambda: self._cleanup_worker(worker))
        self.workers.append(worker)
        worker.start()

    def _cleanup_worker(self, w: QThread) -> None:
        if w in self.workers:
            self.workers.remove(w)

    def _on_manifest_loaded(self, items: list, msg: str) -> None:
        self.all_plugins = items
        self.footer_lbl.setText(msg)
        self.render_cards()

    def _on_manifest_failed(self, err: str) -> None:
        self.footer_lbl.setText(err)

    def render_cards(self) -> None:
        self._update_nav_filter_styles()
        while self.cards_layout.count():
            child = self.cards_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

        items = self.all_plugins
        if self.active_nav == "Installed":
            items = [p for p in items if p.is_installed]
        elif self.active_nav == "Updates":
            items = [p for p in items if p.has_update]

        if self.active_filter != "All":
            items = [p for p in items if p.category.lower() == self.active_filter.lower()]

        if not items:
            empty = QLabel("No hay plugins en esta vista.")
            empty.setStyleSheet("color: #A1A1AA; font-size: 13px; padding: 28px;")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.cards_layout.addWidget(empty)
            return

        for item in items:
            self.cards_layout.addWidget(self._build_card(item))

    def _build_card(self, item: PluginItem) -> QFrame:
        card = QFrame(objectName="Card")
        row = QHBoxLayout(card)
        row.setContentsMargins(20, 18, 20, 18)
        row.setSpacing(16)

        badge = QLabel("EQ" if item.category.lower() == "effect" else "IN", objectName="IconBadge")
        badge.setFixedSize(54, 54)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(badge)

        info = QVBoxLayout()
        info.setSpacing(4)

        head = QHBoxLayout()
        head.setSpacing(8)
        name_lbl = QLabel(item.name, objectName="CardTitle")
        cat_lbl = QLabel("Efecto" if item.category.lower() == "effect" else "Instrumento", objectName="Tag")
        head.addWidget(name_lbl)
        head.addWidget(cat_lbl)
        head.addStretch()
        info.addLayout(head)

        if item.has_update:
            ver_text = f"Instalada v{item.installed_version}  →  Disponible v{item.latest_version}"
        elif item.is_detected_only:
            ver_text = f"Instalado (detectado en ~/.vst3/) · Disponible v{item.latest_version}"
        elif item.is_installed:
            ver_text = f"Instalada v{item.installed_version} · Actualizado"
        elif not item.has_linux_asset:
            ver_text = f"v{item.latest_version} · Paquete Linux en preparación"
        else:
            ver_text = f"v{item.latest_version} · No instalado"

        ver_lbl = QLabel(ver_text, objectName="Version")
        desc_lbl = QLabel(item.changelog)
        desc_lbl.setWordWrap(True)
        desc_lbl.setStyleSheet("color: #A1A1AA; font-size: 12px;")

        link_btn = QPushButton("Qué cambió ↗", objectName="LinkBtn")
        link_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        link_btn.clicked.connect(lambda _=False, url=item.release_url: webbrowser.open(url))

        info.addWidget(ver_lbl)
        info.addWidget(desc_lbl)
        info.addSpacing(2)
        info.addWidget(link_btn)
        row.addLayout(info, 1)

        actions = QHBoxLayout()
        actions.setSpacing(8)

        busy = item.id in self.busy_ids
        if item.is_installed:
            uninst_btn = QPushButton("Desinstalar", objectName="SecondaryBtn")
            uninst_btn.setEnabled(not busy)
            uninst_btn.clicked.connect(lambda _=False, it=item: self.uninstall_plugin(it))
            actions.addWidget(uninst_btn)

        if busy:
            act_btn = QPushButton("Procesando...", objectName="SecondaryBtn")
            act_btn.setEnabled(False)
        elif not item.has_linux_asset:
            act_btn = QPushButton("Próximamente", objectName="SecondaryBtn")
            act_btn.setEnabled(False)
        elif item.has_update:
            act_btn = QPushButton("Actualizar", objectName="PrimaryBtn")
            act_btn.clicked.connect(lambda _=False, it=item: self.install_plugin(it))
        elif item.is_detected_only:
            act_btn = QPushButton("Reinstalar", objectName="SecondaryBtn")
            act_btn.clicked.connect(lambda _=False, it=item: self.install_plugin(it))
        elif item.is_installed:
            act_btn = QPushButton("Al día", objectName="SecondaryBtn")
            act_btn.setEnabled(False)
        else:
            act_btn = QPushButton("Instalar", objectName="SecondaryBtn")
            act_btn.clicked.connect(lambda _=False, it=item: self.install_plugin(it))

        act_btn.setMinimumWidth(112)
        actions.addWidget(act_btn)
        row.addLayout(actions)
        return card

    def install_plugin(self, item: PluginItem) -> None:
        self.busy_ids.add(item.id)
        self.footer_lbl.setText(f"Descargando y verificando {item.name} v{item.latest_version}...")
        self.render_cards()

        worker = InstallWorker(item)
        worker.finished_ok.connect(self._on_install_ok)
        worker.failed.connect(self._on_install_failed)
        worker.finished.connect(lambda: self._cleanup_worker(worker))
        self.workers.append(worker)
        worker.start()

    def _on_install_ok(self, plugin_id: str, msg: str) -> None:
        self.busy_ids.discard(plugin_id)
        self.footer_lbl.setText(msg)
        self.refresh_catalog()

    def _on_install_failed(self, plugin_id: str, err: str) -> None:
        self.busy_ids.discard(plugin_id)
        self.footer_lbl.setText(err)
        self.render_cards()
        QMessageBox.warning(self, "Don-Key Hub", err)

    def uninstall_plugin(self, item: PluginItem) -> None:
        reply = QMessageBox.question(
            self,
            "Don-Key Hub",
            f"¿Desinstalar {item.name}?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            target = VST3_USER_DIR / item.vst3_bundle_name
            if is_safe_bundle_name(item.vst3_bundle_name) and target.is_dir():
                shutil.rmtree(target)
            db = load_installed()
            if item.id in db:
                del db[item.id]
                save_installed(db)
            self.footer_lbl.setText(f"{item.name} desinstalado.")
            self.refresh_catalog()
        except Exception as exc:
            QMessageBox.warning(self, "Don-Key Hub", f"No se pudo desinstalar: {exc}")

    def show_settings(self) -> None:
        QMessageBox.information(
            self,
            "Ajustes — Don-Key Hub",
            f"Carpeta VST3: {VST3_USER_DIR}\n"
            f"Base local: {INSTALLED_DB}\n"
            f"Manifiesto: {MANIFEST_URL}",
        )


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Don-Key Hub")
    app.setDesktopFileName("don-key-hub")
    if ICON_PATH.exists():
        app.setWindowIcon(QIcon(str(ICON_PATH)))
    win = DonKeyHubWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
