"""Tesseract OCR wrapper. Calls the system ``tesseract`` binary; no Python bindings needed."""
from __future__ import annotations

import csv
import io
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

WINDOWS_DEFAULTS = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
)


class OCRUnavailable(RuntimeError):
    pass


@dataclass
class OCRResult:
    text: str
    confidence: float | None  # mean word confidence 0-100, None if no words


def tesseract_cmd() -> str | None:
    """Locate tesseract: $SYNOPTIC_TESSERACT, then PATH, then the usual Windows install."""
    env = os.environ.get("SYNOPTIC_TESSERACT")
    if env and Path(env).exists():
        return env
    found = shutil.which("tesseract")
    if found:
        return found
    for p in WINDOWS_DEFAULTS:
        if Path(p).exists():
            return p
    return None


def tesseract_version() -> str | None:
    cmd = tesseract_cmd()
    if not cmd:
        return None
    out = subprocess.run([cmd, "--version"], capture_output=True, text=True)
    first = (out.stdout or out.stderr).strip().splitlines()
    return first[0] if first else None


def language() -> str:
    return os.environ.get("SYNOPTIC_OCR_LANG", "eng")


def ocr_image(image, lang: str | None = None) -> OCRResult:
    """OCR a PIL image. Returns text (lines/paragraphs preserved) and mean confidence."""
    cmd = tesseract_cmd()
    if not cmd:
        raise OCRUnavailable(
            "Tesseract OCR not found. Install it (see synoptic/README.md) "
            "or set SYNOPTIC_TESSERACT to the tesseract executable.")
    with tempfile.TemporaryDirectory(prefix="syn-ocr-") as tmp:
        img_path = Path(tmp) / "page.png"
        if image.mode not in ("RGB", "L", "1"):
            image = image.convert("RGB")
        image.save(img_path)
        proc = subprocess.run([cmd, str(img_path), "stdout", "-l", lang or language(), "tsv"],
                              capture_output=True, text=True, encoding="utf-8")
    if proc.returncode != 0:
        raise RuntimeError(f"tesseract failed: {proc.stderr.strip()}")
    return parse_tsv(proc.stdout)


def parse_tsv(tsv: str) -> OCRResult:
    """Rebuild text from Tesseract TSV output, keeping line and paragraph breaks."""
    reader = csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE)
    paragraphs: dict[tuple, dict[int, list[str]]] = {}
    order: list[tuple] = []
    confs: list[float] = []
    for row in reader:
        if row.get("level") != "5":
            continue
        word = (row.get("text") or "").strip()
        if not word:
            continue
        try:
            conf = float(row.get("conf", "-1"))
        except ValueError:
            conf = -1
        if conf >= 0:
            confs.append(conf)
        key = (int(row["page_num"]), int(row["block_num"]), int(row["par_num"]))
        if key not in paragraphs:
            paragraphs[key] = {}
            order.append(key)
        paragraphs[key].setdefault(int(row["line_num"]), []).append(word)
    paras = []
    for key in order:
        lines = paragraphs[key]
        paras.append("\n".join(" ".join(lines[n]) for n in sorted(lines)))
    conf = round(sum(confs) / len(confs), 1) if confs else None
    return OCRResult(text="\n\n".join(paras), confidence=conf)
