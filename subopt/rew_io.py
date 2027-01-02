"""Reading measurements: REW text export (Measurement as text) and .frd.

REW files on a Russian Windows can be in cp1251, so several encodings are tried.
Impulse WAV files are read with the standard wave module.
"""
from __future__ import annotations

import copy
import hashlib
import os
import re
import struct
from dataclasses import dataclass, field

import numpy as np

ENCODINGS = ("utf-8", "cp1251", "latin-1")


def curve_key(freq, re_, im) -> str:
    """Name of a curve made from its numbers: equal curves have equal names. Adding zero makes no difference between 0.0 and -0.0."""
    return hashlib.sha1(b"".join((np.asarray(x, float) + 0.0).tobytes() for x in (freq, re_, im))).hexdigest()


@dataclass
class Measurement:
    id: str
    filename: str
    freq: np.ndarray            # Hz
    H: np.ndarray               # complex response (linear amplitude, radians)
    meta: dict = field(default_factory=dict)
    pos: str | None = None      # id of the position
    source: str | None = None   # 'sub:<id>' | 'sum' | 'verify' | 'nf_cone:<id>' | 'nf_port:<id>'
    excluded: bool = False
    auto: bool = True           # the label was recognised automatically (False: corrected by hand)

    @property
    def db(self) -> np.ndarray:
        return 20 * np.log10(np.maximum(np.abs(self.H), 1e-12))

    def frozen(self) -> dict:
        """The same as to_dict, for the history: the numbers are shared by all versions while the curve stays the same, and "curve" is its name."""
        k = curve_key(self.freq, self.H.real, self.H.imag); c = self.__dict__.get("_curve")
        if c is None or c["curve"] != k:
            c = self.__dict__["_curve"] = dict(curve=k, freq=self.freq.tolist(), re=self.H.real.tolist(), im=self.H.imag.tolist())
        return dict(id=self.id, filename=self.filename, meta=copy.deepcopy(self.meta), pos=self.pos, source=self.source, excluded=self.excluded, auto=self.auto, **c)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "filename": self.filename,
            "freq": self.freq.tolist(),
            "re": self.H.real.tolist(), "im": self.H.imag.tolist(),
            "meta": self.meta, "pos": self.pos, "source": self.source,
            "excluded": self.excluded, "auto": self.auto,
        }

    @staticmethod
    def from_dict(d: dict) -> "Measurement":
        return Measurement(
            id=d["id"], filename=d["filename"], freq=np.array(d["freq"], float),
            H=np.array(d["re"], float) + 1j * np.array(d["im"], float),
            meta=d.get("meta", {}), pos=d.get("pos"), source=d.get("source"),
            excluded=d.get("excluded", False), auto=d.get("auto", True),
        )


def _read_text(path: str) -> str:
    with open(path, "rb") as fh:
        raw = fh.read()
    for enc in (("utf-16",) if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig",) + ENCODINGS[1:]):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")


def _num(s: str) -> float:
    return float(s.replace(",", "."))


def parse_header(lines: list[str]) -> dict:
    meta: dict = {"has_phase": False}
    for ln in lines:
        t = ln.lstrip("*").strip()
        low = t.lower()
        m = re.search(r"sweep(?:s)? at\s*(-?[\d.,]+)\s*dbfs", low)
        if m:
            meta["sweep_dbfs"] = _num(m.group(1))
        if "acoustic timing reference" in low or "acoustic reference" in low:
            meta["timing_ref"] = True
        m = re.search(r"delay\s*(-?[\d.,]+)\s*ms", low)
        if m:
            meta["delay_ms"] = _num(m.group(1))
        if low.startswith("dated:"):
            meta["dated"] = t.split(":", 1)[1].strip()
        if low.startswith("measurement:"):
            meta["name"] = t.split(":", 1)[1].strip()
        m = re.search(r"measured by rew\s*v?([\w.\s]+)", low)
        if m:
            meta["rew"] = m.group(1).strip()
        if "smoothing:" in low:
            meta["smoothing"] = t.split(":", 1)[1].strip()
    meta.setdefault("timing_ref", False)
    return meta


def load_text(path: str) -> tuple[np.ndarray, np.ndarray, dict]:
    """REW .txt / .frd: columns frequency, dB, [phase in degrees]."""
    text = _read_text(path)
    header, rows = [], []
    for ln in text.splitlines():
        s = ln.strip()
        if not s:
            continue
        if s[0] in "*#;\"" or not (s[0].isdigit() or s[0] in "-+."):
            header.append(s)
            continue
        parts = re.split(r"[\s;,\t]+", s) if s.count(",") != 1 or "." in s else re.split(r"[\s;\t]+", s)
        try:
            vals = [_num(p) for p in parts if p]
        except ValueError:
            header.append(s)
            continue
        if len(vals) >= 2:
            rows.append(vals[:3])
    if not rows:
        raise ValueError("в файле не найдено строк с данными")
    arr = np.array([r + [0.0] * (3 - len(r)) for r in rows], float)
    meta = parse_header(header)
    meta["has_phase"] = any(len(r) >= 3 for r in rows)
    f, db, ph = arr[:, 0], arr[:, 1], arr[:, 2]
    order = np.argsort(f)
    f, db, ph = f[order], db[order], ph[order]
    H = 10 ** (db / 20) * np.exp(1j * np.deg2rad(ph))
    return f, H, meta


def _wav(path):
    """(data, rate, channels, bytes per sample, floating point?). The wave module cannot read 32-bit float, and REW writes it."""
    b = open(path, "rb").read()
    if b[:4] != b"RIFF" or b[8:12] != b"WAVE":
        raise ValueError("это не файл WAV")
    i, fmt = 12, None
    while i + 8 <= len(b):
        k, n = b[i:i + 4], struct.unpack("<I", b[i + 4:i + 8])[0]; d = b[i + 8:i + 8 + n]
        if k == b"fmt ":
            tag, ch, fs, _r, al, bits = struct.unpack("<HHIIHH", d[:16]); tag = struct.unpack("<H", d[24:26])[0] if tag == 0xFFFE else tag; fmt = (fs, ch, bits // 8, tag == 3)
            if tag not in (1, 3) or not 1 <= ch <= 32 or not 8000 <= fs <= 768000:
                raise ValueError("неподдерживаемый формат WAV")
        elif k == b"data" and fmt:
            n = len(d) // (fmt[1] * fmt[2]) * fmt[1] * fmt[2]; return (d[:n], *fmt)
        i += 8 + n + n % 2
    raise ValueError("в файле WAV нет данных")


def load_wav_ir(path: str, fmax: float = 500.0) -> tuple[np.ndarray, np.ndarray, dict]:
    """Impulse response as WAV (REW: Export impulse response as WAV). 16/24/32-bit PCM and 32-bit float."""
    raw, fs, ch, sw, flt = _wav(path)
    if flt:
        x = np.frombuffer(raw, "<f4" if sw == 4 else "<f8").astype(float)
    elif sw == 2:
        x = np.frombuffer(raw, "<i2").astype(float) / 32768
    elif sw == 3:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3)
        x = (b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8) | (b[:, 2].astype(np.int32) << 16))
        x = np.where(x >= 2 ** 23, x - 2 ** 24, x).astype(float) / 2 ** 23
    elif sw == 4:
        x = np.frombuffer(raw, "<i4").astype(float) / 2 ** 31
    else:
        raise ValueError("неподдерживаемый формат WAV")
    x = x.reshape(-1, ch)[:, 0]
    N = 1 << int(np.ceil(np.log2(max(len(x), 2 ** 16))))
    X = np.fft.rfft(x, N)
    f = np.fft.rfftfreq(N, 1 / fs)
    sel = (f >= 5) & (f <= fmax)
    meta = {"timing_ref": True, "has_phase": True, "fs": fs, "note": "WAV: t=0 — начало файла"}
    return f[sel], X[sel], meta


def load_measurement(path: str, mid: str) -> Measurement:
    ext = os.path.splitext(path)[1].lower()
    if ext == ".wav":
        f, H, meta = load_wav_ir(path)
    else:
        f, H, meta = load_text(path)
    return Measurement(id=mid, filename=os.path.basename(path), freq=f, H=H, meta=meta)
