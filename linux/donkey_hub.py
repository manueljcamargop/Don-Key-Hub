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
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
import zipfile
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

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

APP_VERSION = "1.0.7"
MANIFEST_URL = "https://raw.githubusercontent.com/manueljcamargop/Don-Key-Hub/main/plugins-manifest.json"
ALLOWED_PREFIXES = (
    "https://github.com/manueljcamargop/",
    "https://raw.githubusercontent.com/manueljcamargop/",
)
ALLOWED_SAMPLE_PREFIXES = (
    "https://freepats.zenvoid.org/Piano/",
    "https://archive.org/download/httpswww.ir.isas.jaxa.jpcyamauchaccuratesalamander/",
    "https://archive.org/download/bitKlavierGrand_",
)
VST3_USER_DIR = Path.home() / ".vst3"
STATE_DIR = Path.home() / ".local" / "share" / "don-key-hub"
INSTALLED_DB = STATE_DIR / "installed.json"
INSTALLED_SAMPLES_DB = STATE_DIR / "installed-samples.json"
SHA256_RE = re.compile(r"^[a-fA-F0-9]{64}$")
SHA1_RE = re.compile(r"^[a-fA-F0-9]{40}$")

APP_DIR = Path(__file__).resolve().parent
ICON_PATH = APP_DIR / "app.png"


def get_piano_samples_dir() -> Path:
    try:
        res = subprocess.run(["xdg-user-dir", "MUSIC"], capture_output=True, text=True, timeout=3)
        if res.returncode == 0 and res.stdout.strip():
            music_dir = Path(res.stdout.strip())
            if music_dir.is_absolute():
                return music_dir / "DonKeyPiano" / "Samples"
    except Exception:
        pass
    return Path.home() / "Music" / "DonKeyPiano" / "Samples"


PIANO_SAMPLES_DIR = get_piano_samples_dir()


def is_allowed_url(url: str) -> bool:
    if not url or not url.startswith("https://"):
        return False
    return any(url.lower().startswith(p.lower()) for p in ALLOWED_PREFIXES)


def is_allowed_sample_url(url: str) -> bool:
    if not url or not url.startswith("https://"):
        return False
    return any(url.lower().startswith(p.lower()) for p in ALLOWED_SAMPLE_PREFIXES)


def is_allowed_sample_host(host: str) -> bool:
    h = (host or "").lower()
    return h == "freepats.zenvoid.org" or h == "archive.org" or h.endswith(".archive.org")


def is_safe_relative_subdir(subdir: str) -> bool:
    if not subdir:
        return True
    if os.path.isabs(subdir) or ".." in subdir or ":" in subdir:
        return False
    parts = [p for p in re.split(r"[/\\]+", subdir) if p]
    return bool(parts) and all(p not in (".", "..") for p in parts)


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


def extract_sha1(text: str) -> Optional[str]:
    if not text:
        return None
    token = text.strip().split()[0]
    return token.lower() if SHA1_RE.match(token) else None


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


def load_installed_samples() -> set[str]:
    try:
        if not INSTALLED_SAMPLES_DB.exists():
            return set()
        data = json.loads(INSTALLED_SAMPLES_DB.read_text(encoding="utf-8"))
        return set(data) if isinstance(data, list) else set()
    except Exception:
        return set()


def save_installed_samples(ids: set[str]) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = INSTALLED_SAMPLES_DB.with_suffix(".tmp")
    tmp.write_text(json.dumps(sorted(ids), indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(INSTALLED_SAMPLES_DB)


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


def download_sample_file(url: str, dest: Path, timeout: int = 120, progress_cb=None) -> None:
    if not is_allowed_sample_url(url):
        raise ValueError("URL de samples no permitida por política de seguridad.")

    class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            parsed = urllib.parse.urlparse(newurl)
            if parsed.scheme != "https" or not is_allowed_sample_host(parsed.hostname or ""):
                raise ValueError(f"Redirección de samples no permitida hacia {parsed.hostname}.")
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    opener = urllib.request.build_opener(_SafeRedirectHandler())
    req = urllib.request.Request(url, headers={"User-Agent": f"DonKeyHub-Linux/{APP_VERSION}"})
    with opener.open(req, timeout=timeout) as resp:
        parsed_final = urllib.parse.urlparse(resp.geturl())
        if parsed_final.scheme != "https" or not is_allowed_sample_host(parsed_final.hostname or ""):
            raise ValueError(f"Redirección de samples no permitida hacia {parsed_final.hostname}.")
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        with dest.open("wb") as out:
            while True:
                chunk = resp.read(262144)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if progress_cb and total > 0:
                    progress_cb(min(100, int(done * 100 / total)))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def sha1_file(path: Path) -> str:
    h = hashlib.sha1()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def safe_extract(archive_path: Path, dest_dir: Path) -> None:
    dest_dir.mkdir(parents=True, exist_ok=True)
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
    elif name.endswith(".7z"):
        seven_zip = shutil.which("7z") or shutil.which("7zz")
        if not seven_zip:
            raise ValueError("Se necesita '7zip' o 'p7zip-full' para extraer archivos .7z.")
        list_res = subprocess.run([seven_zip, "l", "-slt", str(archive_path)], capture_output=True, text=True, check=True)
        for line in list_res.stdout.splitlines():
            if line.startswith("Path = "):
                entry_rel = line[7:].strip()
                if entry_rel == str(archive_path):
                    continue
                target = (dest_dir / entry_rel).resolve()
                if not str(target).startswith(str(dest_resolved) + os.sep) and target != dest_resolved:
                    raise ValueError("Archivo 7z con ruta insegura.")
        subprocess.run([seven_zip, "x", "-y", f"-o{dest_dir}", str(archive_path)], check=True, capture_output=True)
    else:
        raise ValueError("Formato de paquete no soportado.")


_BK_NOTE_OFFSETS = {
    "C": 0, "C#": 1, "DB": 1, "D": 2, "D#": 3, "EB": 3, "E": 4,
    "F": 5, "F#": 6, "GB": 6, "G": 7, "G#": 8, "AB": 8, "A": 9,
    "A#": 10, "BB": 10, "B": 11,
}
_BK_MAIN_RE = re.compile(r"^([A-Ga-g][#b]?)(-?\d+)v(\d+)\.(wav|flac)$", re.IGNORECASE)
_BK_HARM_RE = re.compile(r"^harm([A-Ga-g][#b]?)(-?\d+)v(\d+)\.(wav|flac)$", re.IGNORECASE)
_BK_REL_RE = re.compile(r"^rel(\d+)\.(wav|flac)$", re.IGNORECASE)
_BK_PEDAL_RE = re.compile(r"^pedal([DUdu])(\d+)\.(wav|flac)$", re.IGNORECASE)


def _bk_note_to_midi(name: str, oct_str: str) -> Optional[int]:
    off = _BK_NOTE_OFFSETS.get(name.upper())
    if off is None:
        return None
    midi = (int(oct_str) + 1) * 12 + off
    return midi if 0 <= midi <= 127 else None


def _bk_split_ranges(values: List[int], lo_b: int, hi_b: int) -> List[Tuple[int, int, int]]:
    s = sorted(set(values))
    if not s:
        return []
    if len(s) == 1:
        return [(s[0], lo_b, hi_b)]
    out = []
    for i, v in enumerate(s):
        lo = lo_b if i == 0 else (s[i - 1] + v) // 2 + 1
        hi = hi_b if i == len(s) - 1 else (v + s[i + 1]) // 2
        out.append((v, lo, hi))
    return out


def _bk_split_vels(vels: List[int]) -> List[Tuple[int, int, int]]:
    s = sorted(set(vels))
    n = len(s)
    if n == 1:
        return [(s[0], 1, 127)]
    out = []
    for i, v in enumerate(s):
        lo = 1 if i == 0 else int(round(i * 127 / n)) + 1
        hi = 127 if i == n - 1 else int(round((i + 1) * 127 / n))
        out.append((v, max(1, min(lo, hi)), hi))
    return out


def generate_bitklavier_sfz(samples_root: Path, output_sfz: Path) -> int:
    main_notes: Dict[int, Dict[int, str]] = defaultdict(dict)
    harm_notes: Dict[int, Dict[int, str]] = defaultdict(dict)
    rel_notes: Dict[int, str] = {}
    pedal_down: Dict[int, str] = {}
    pedal_up: Dict[int, str] = {}
    base_dir = output_sfz.parent.resolve()

    for root, dirs, files in os.walk(samples_root):
        dirs[:] = [d for d in dirs if d != "__MACOSX"]
        for fname in sorted(files):
            if fname.startswith("._"):
                continue
            rel_path = os.path.relpath((Path(root) / fname).resolve(), base_dir).replace("\\", "/")
            if m := _BK_HARM_RE.match(fname):
                midi = _bk_note_to_midi(m.group(1), m.group(2))
                if midi is not None:
                    harm_notes[midi][int(m.group(3))] = rel_path
            elif m := _BK_MAIN_RE.match(fname):
                midi = _bk_note_to_midi(m.group(1), m.group(2))
                if midi is not None:
                    main_notes[midi][int(m.group(3))] = rel_path
            elif m := _BK_REL_RE.match(fname):
                k = int(m.group(1))
                if 1 <= k <= 88:
                    rel_notes[20 + k] = rel_path
            elif m := _BK_PEDAL_RE.match(fname):
                target = pedal_down if m.group(1).upper() == "D" else pedal_up
                target[int(m.group(2))] = rel_path

    if not main_notes:
        raise ValueError(f"No se encontraron muestras de bitKlavier Grand en {samples_root}.")

    lines = [
        "// Concert Grand D — The bitKlavier Grand (Steinway Model D)",
        "// Source: Dan Trueman / Princeton University (CC-BY 4.0)",
        "// Generated by Don-Key Hub",
        "",
        "<global>",
        "ampeg_attack=0.001",
        "ampeg_release=0.45",
        "amp_veltrack=96",
        "",
        "<group>",
        "loop_mode=no_loop",
    ]
    count = 0
    for pitch, lokey, hikey in _bk_split_ranges(list(main_notes.keys()), 21, 108):
        vmap = main_notes[pitch]
        for vel, lovel, hivel in _bk_split_vels(list(vmap.keys())):
            lines.append(f"<region> lokey={lokey} hikey={hikey} pitch_keycenter={pitch} lovel={lovel} hivel={hivel} sample={vmap[vel]}")
            count += 1
    if harm_notes:
        lines += ["", "<group>", "trigger=release", "volume=-10", "ampeg_release=0.35"]
        for pitch, lokey, hikey in _bk_split_ranges(list(harm_notes.keys()), 21, 108):
            vmap = harm_notes[pitch]
            for vel, lovel, hivel in _bk_split_vels(list(vmap.keys())):
                lines.append(f"<region> lokey={lokey} hikey={hikey} pitch_keycenter={pitch} lovel={lovel} hivel={hivel} sample={vmap[vel]}")
                count += 1
    if rel_notes:
        lines += ["", "<group>", "trigger=release_key", "volume=-18", "loop_mode=one_shot"]
        for midi in sorted(rel_notes.keys()):
            lines.append(f"<region> key={midi} sample={rel_notes[midi]}")
            count += 1
    if pedal_down:
        lines += ["", "<group>", "lokey=-1 hikey=-1", "volume=-14", "loop_mode=one_shot", "on_locc64=64 on_hicc64=127"]
        lines.append(f"<region> sample={sorted(pedal_down.items())[0][1]}")
        count += 1
    if pedal_up:
        lines += ["", "<group>", "lokey=-1 hikey=-1", "volume=-16", "loop_mode=one_shot", "on_locc64=0 on_hicc64=63"]
        lines.append(f"<region> sample={sorted(pedal_up.items())[0][1]}")
        count += 1

    output_sfz.parent.mkdir(parents=True, exist_ok=True)
    output_sfz.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return count


@dataclass
class SamplePackItem:
    id: str
    name: str
    url: str
    target_subdir: str
    detect_path: str
    detect_pattern: str
    sha256: str
    sha1: str
    generate_sfz: str
    size_mb: int
    license: str


def is_sample_pack_installed(pack: SamplePackItem, root_dir: Path = PIANO_SAMPLES_DIR) -> bool:
    if not root_dir.is_dir():
        return False
    root_resolved = root_dir.resolve()
    if pack.detect_path and is_safe_relative_subdir(pack.detect_path):
        cand = (root_dir / pack.detect_path).resolve()
        if str(cand).startswith(str(root_resolved) + os.sep) and cand.exists():
            return True
    if pack.detect_pattern and ".." not in pack.detect_pattern and "/" not in pack.detect_pattern and "\\" not in pack.detect_pattern:
        for d in root_dir.glob(pack.detect_pattern):
            if d.is_dir() and any(d.rglob("*.sfz")):
                return True
    return False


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
    sample_packs: List[SamplePackItem] = field(default_factory=list)
    installed_sample_ids: set[str] = field(default_factory=set)

    @property
    def has_sample_packs(self) -> bool:
        return bool(self.sample_packs)

    @property
    def installed_sample_count(self) -> int:
        return sum(1 for sp in self.sample_packs if sp.id in self.installed_sample_ids)

    @property
    def all_samples_installed(self) -> bool:
        return self.has_sample_packs and self.installed_sample_count >= len(self.sample_packs)

    @property
    def total_samples_size_mb(self) -> int:
        return sum(sp.size_mb for sp in self.sample_packs)

    @property
    def total_samples_size_text(self) -> str:
        mb = self.total_samples_size_mb
        return f"{mb / 1024.0:.1f} GB" if mb >= 1024 else f"{mb} MB"

    @property
    def samples_tooltip(self) -> str:
        if not self.has_sample_packs:
            return ""
        lines = [
            f"{'✓' if sp.id in self.installed_sample_ids else '○'} {sp.name} (~{sp.size_mb} MB · {sp.license})"
            for sp in self.sample_packs
        ]
        return (
            f"Bancos de samples ({self.installed_sample_count}/{len(self.sample_packs)} · ~{self.total_samples_size_text}):\n"
            + "\n".join(lines)
            + "\n\nNota: Concert Grand D usa más RAM (1–2+ GB)."
        )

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

                sample_packs: List[SamplePackItem] = []
                installed_sample_ids: set[str] = set()
                for sp in p.get("samplePacks") or []:
                    pack = SamplePackItem(
                        id=sp.get("id", ""),
                        name=sp.get("name", ""),
                        url=sp.get("url", ""),
                        target_subdir=sp.get("targetSubdir", ""),
                        detect_path=sp.get("detectPath", ""),
                        detect_pattern=sp.get("detectPattern", ""),
                        sha256=sp.get("sha256", ""),
                        sha1=sp.get("sha1", ""),
                        generate_sfz=sp.get("generateSfz", ""),
                        size_mb=int(sp.get("sizeMb", 0) or 0),
                        license=sp.get("license", ""),
                    )
                    sample_packs.append(pack)
                    if is_sample_pack_installed(pack):
                        installed_sample_ids.add(pack.id)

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
                        sample_packs=sample_packs,
                        installed_sample_ids=installed_sample_ids,
                    )
                )

            self.loaded.emit(items, f"Catálogo actualizado · {len(items)} plugins · Destino: ~/.vst3/")
        except Exception as exc:
            self.failed.emit(f"No se pudo cargar el catálogo: {exc}")


class InstallSamplesWorker(QThread):
    progress = pyqtSignal(str)
    finished_ok = pyqtSignal(str, str)
    failed = pyqtSignal(str, str)

    def __init__(self, item: PluginItem) -> None:
        super().__init__()
        self.item = item

    def run(self) -> None:
        item = self.item
        installed_ids = load_installed_samples()
        downloaded = 0
        skipped = 0
        temp_root: Optional[Path] = None
        try:
            PIANO_SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
            total_packs = len(item.sample_packs)
            for idx, pack in enumerate(item.sample_packs, start=1):
                if is_sample_pack_installed(pack):
                    installed_ids.add(pack.id)
                    skipped += 1
                    continue
                if not is_allowed_sample_url(pack.url):
                    raise ValueError(f"URL de samples no permitida: {pack.name}")
                if not is_safe_relative_subdir(pack.target_subdir):
                    raise ValueError(f"Carpeta destino inválida: {pack.name}")

                temp_root = Path(tempfile.mkdtemp(prefix="donkey-samples-"))
                fname = Path(urllib.parse.urlparse(pack.url).path).name or f"{pack.id}.zip"
                archive_path = temp_root / fname

                last_pct = [-1]

                def _on_pct(pct: int) -> None:
                    if pct != last_pct[0] and (pct % 5 == 0 or pct == 100):
                        last_pct[0] = pct
                        self.progress.emit(f"Descargando ({idx}/{total_packs}) {pack.name}: {pct}%")

                self.progress.emit(f"Descargando ({idx}/{total_packs}) {pack.name} (~{pack.size_mb} MB)...")
                download_sample_file(pack.url, archive_path, timeout=120, progress_cb=_on_pct)

                exp_sha256 = extract_sha256(pack.sha256)
                if exp_sha256:
                    self.progress.emit(f"Verificando SHA-256 de {pack.name}...")
                    if sha256_file(archive_path) != exp_sha256:
                        raise ValueError(f"Verificación SHA-256 fallida para {pack.name}.")
                else:
                    exp_sha1 = extract_sha1(pack.sha1)
                    if exp_sha1:
                        self.progress.emit(f"Verificando SHA-1 de {pack.name}...")
                        if sha1_file(archive_path) != exp_sha1:
                            raise ValueError(f"Verificación SHA-1 fallida para {pack.name}.")

                target_dir = PIANO_SAMPLES_DIR if not pack.target_subdir else (PIANO_SAMPLES_DIR / pack.target_subdir)
                if pack.target_subdir:
                    root_resolved = PIANO_SAMPLES_DIR.resolve()
                    if not str(target_dir.resolve()).startswith(str(root_resolved) + os.sep):
                        raise ValueError(f"Ruta destino inválida: {pack.name}")

                self.progress.emit(f"Extrayendo ({idx}/{total_packs}) {pack.name}...")
                safe_extract(archive_path, target_dir)

                if pack.generate_sfz.lower() == "bitklavier":
                    self.progress.emit("Generando mapa bitKlavierGrand.sfz...")
                    generate_bitklavier_sfz(target_dir, target_dir / "bitKlavierGrand.sfz")

                installed_ids.add(pack.id)
                save_installed_samples(installed_ids)
                downloaded += 1
                shutil.rmtree(temp_root, ignore_errors=True)
                temp_root = None

            msg = (
                f"Samples de {item.name} listos ({downloaded} descargados, {skipped} ya instalados) en {PIANO_SAMPLES_DIR}."
                if downloaded > 0
                else f"Todos los samples de {item.name} ya estaban instalados en {PIANO_SAMPLES_DIR}."
            )
            self.finished_ok.emit(item.id, msg)
        except Exception as exc:
            self.failed.emit(item.id, f"Error descargando samples: {exc}")
        finally:
            if temp_root is not None:
                shutil.rmtree(temp_root, ignore_errors=True)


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
        self.samples_busy_ids: set[str] = set()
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

        if item.has_sample_packs:
            s_busy = item.id in self.samples_busy_ids
            if s_busy:
                s_btn = QPushButton("Bajando...", objectName="SecondaryBtn")
                s_btn.setEnabled(False)
            elif item.all_samples_installed:
                s_btn = QPushButton("Samples ✓", objectName="SecondaryBtn")
                s_btn.setEnabled(False)
            elif item.installed_sample_count > 0:
                s_btn = QPushButton(f"Samples ({item.installed_sample_count}/{len(item.sample_packs)})", objectName="SecondaryBtn")
                s_btn.clicked.connect(lambda _=False, it=item: self.install_samples(it))
            else:
                s_btn = QPushButton("Bajar samples", objectName="SecondaryBtn")
                s_btn.clicked.connect(lambda _=False, it=item: self.install_samples(it))
            s_btn.setToolTip(item.samples_tooltip)
            s_btn.setMinimumWidth(112)
            actions.addWidget(s_btn)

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

    def install_samples(self, item: PluginItem) -> None:
        if not item.has_sample_packs:
            return
        pack_lines = "\n".join(f"• {sp.name} (~{sp.size_mb} MB · {sp.license})" for sp in item.sample_packs)
        reply = QMessageBox.question(
            self,
            "Descargar samples — Don-Key Hub",
            f"Se descargarán e instalarán los bancos faltantes de {item.name} (~{item.total_samples_size_text} en total si no tienes ninguno):\n\n"
            f"{pack_lines}\n\n"
            f"Destino: {PIANO_SAMPLES_DIR}\n"
            "Aviso: Concert Grand D (bitKlavier) consume mucha más RAM al cargarse (1–2+ GB).\n\n"
            "¿Continuar?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        self.samples_busy_ids.add(item.id)
        self.footer_lbl.setText(f"Preparando descarga de samples de {item.name}...")
        self.render_cards()

        worker = InstallSamplesWorker(item)
        worker.progress.connect(lambda msg: self.footer_lbl.setText(msg))
        worker.finished_ok.connect(self._on_samples_ok)
        worker.failed.connect(self._on_samples_failed)
        worker.finished.connect(lambda: self._cleanup_worker(worker))
        self.workers.append(worker)
        worker.start()

    def _on_samples_ok(self, plugin_id: str, msg: str) -> None:
        self.samples_busy_ids.discard(plugin_id)
        self.footer_lbl.setText(msg)
        QMessageBox.information(self, "Don-Key Hub", msg)
        self.refresh_catalog()

    def _on_samples_failed(self, plugin_id: str, err: str) -> None:
        self.samples_busy_ids.discard(plugin_id)
        self.footer_lbl.setText(err)
        self.render_cards()
        QMessageBox.warning(self, "Don-Key Hub", err)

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
            f"Samples de Piano: {PIANO_SAMPLES_DIR}\n"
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
