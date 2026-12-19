"""Deterministic manufacturing/tolerance Normalizer and Decimal Verifier."""
from __future__ import annotations

import json
import re
from decimal import Decimal, DecimalException, ROUND_HALF_UP
from typing import Any

from .base import NormalizationResult, Normalizer, VerificationResult, Verifier

_INCH_TO_MM = Decimal("25.4")
_THREAD_RE = re.compile(
    r"(?<![\w#./])(#10|\d+)(?:\s*/\s*(\d+))?\s*-\s*(\d+)\s*(UNC|UNF|UNEF|UN)(?:-[123][AB])?\b",
    re.IGNORECASE,
)
_TB_RULE_RE = re.compile(r"(\.X{1,4})\s*(?:±|\+/-)\s*(\d*\.\d+|\d+)", re.I)
_NOMINAL_DIA_RE = re.compile(r"Ø\s*(\d*\.\d+)")
_FCF_RE = re.compile(r"\|[^|\n]{1,8}(?:\|[^|\n]{1,8})*\|")
_DATUM_CELL_RE = re.compile(r"^\s*[.~`'|\s]*([A-Z])(?:\s*(\([ML]\)))?[.~`'|\s]*$")
_CONV_LINE_RE = re.compile(
    r"(?:CONVERT|report)\s+([~`'|.]?\d+(?:\.\d+)*)\s*[~`'|.]?(mm|in|um|µm|μm|cm|m)\s*[~`'|.]?(?:TO|->|in)\s*[~`'|.]?(mm|in|um|µm|μm|cm|m)\b",
    re.IGNORECASE,
)
_CONV_LIST_RE = re.compile(
    r"conversion=\[\s*(\d+(?:\.\d+)?)\s*,\s*[\"'](mm|in|um|cm|m)[\"']\s*,\s*[\"'](mm|in|um|cm|m)[\"']\s*\]"
)
_UNIT_ALIASES = {"µm": "um", "μm": "um", "microns": "um", "inch": "in", "inches": "in"}

_SPECKLE = re.compile(r"[`'~]+(?=(?:[ØO]?\d|\([ML]\)))|(?<=\d)[`'~]+|(?<=\([ML]\))[`'~]+")
_NUMBER = r"(?:\d+(?:[ .]\d+)?|\.\d+)"
_DIMENSION = re.compile(
    rf"^DIA +[ØO]?({_NUMBER}) *(?:\+/-|±) *({_NUMBER}) +(HOLE|SHAFT) *$"
    rf"\nINSPECTED SIZE:? +({_NUMBER}) *$"
    rf"\nPOS +[ØO]?({_NUMBER}) *(?:\((M|L|RFS)\))? *(?=\||$)",
    re.M | re.I,
)
_STRUCTURED = re.compile(
    r"\bsize=\(([\d.]+), *([\d.]+), *([\d.]+)\), actual=([\d.]+), "
    r"feature='(hole|shaft)', modifier='(MMC|LMC|RFS)', geometric=([\d.]+)"
)

REQUIRED_KEYS = ("low", "high", "bonus", "total", "pitch_mm", "drill_mm", "converted", "datums")
REFUSAL_STATUSES = {"ERROR", "CONFLICT", "INVALID", "UNREADABLE", "NEEDS_REVIEW"}
MM = {
    "mm": Decimal("1"),
    "in": Decimal("25.4"),
    "inch": Decimal("25.4"),
    "inches": Decimal("25.4"),
    "um": Decimal("0.001"),
    "µm": Decimal("0.001"),
    "μm": Decimal("0.001"),
    "microns": Decimal("0.001"),
    "cm": Decimal("10"),
    "m": Decimal("1000"),
}


def _d(val: Any) -> Decimal:
    number = Decimal(str(val))
    if not number.is_finite():
        raise ValueError("nonfinite number")
    return number


def _r6(val: Decimal) -> float:
    return float(val.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP))


def _print_body(text: str) -> str:
    idx = text.find("PRINT TEXT")
    return text[idx:] if idx != -1 else text


def _norm_unit(u: str) -> str:
    low = u.strip().lower()
    return _UNIT_ALIASES.get(low, low)


def parse_imperial_threads(text: str) -> list[dict[str, Any]]:
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for m in _THREAD_RE.finditer(text):
        raw = m.group(0).strip()
        if raw in seen:
            continue
        seen.add(raw)
        num = Decimal("0.190" if m[1] == "#10" else m[1])
        den, tpi = Decimal(m[2] or "1"), Decimal(m[3])
        if den <= 0 or tpi <= 0:
            continue
        major_mm = (num / den) * _INCH_TO_MM
        pitch_mm = _INCH_TO_MM / tpi
        drill_mm = major_mm - pitch_mm
        out.append({
            "raw": raw,
            "major_mm": _r6(major_mm),
            "tpi": int(tpi),
            "pitch_mm": _r6(pitch_mm),
            "drill_mm": _r6(drill_mm),
        })
    return out


def parse_metric_threads(text: str) -> list[dict[str, Any]]:
    out = []
    for match in re.finditer(r"\bM(\d+(?:\.\d+)?)\s*[x×]\s*(\d*\.\d+|\d+)\b", text, re.I):
        major, pitch = map(Decimal, match.groups())
        if 0 < pitch < major:
            out.append(dict(raw=match[0], major_mm=_r6(major), pitch_mm=_r6(pitch), drill_mm=_r6(major - pitch)))
    return out


def parse_title_block_tolerances(text: str) -> dict[str, Any]:
    body = _print_body(text)
    rules: dict[int, Decimal] = {}
    for m in _TB_RULE_RE.finditer(body):
        places = len(m.group(1)) - 1
        try:
            rules[places] = Decimal(m.group(2))
        except InvalidOperation:
            continue
    if not rules:
        return {}

    matched: list[dict[str, Any]] = []
    for line in body.splitlines():
        up = line.upper()
        if any(tag in up for tag in ("POS", "CBORE", "CSINK", "(REF)", "UNLESS OTHERWISE")):
            continue
        for dm in _NOMINAL_DIA_RE.finditer(re.sub(r"\[[^]]*\]", "", line)):
            nom_str = dm.group(1)
            places = len(nom_str.split(".", 1)[1])
            if places in rules:
                nom_d = Decimal(nom_str)
                tol_d = rules[places]
                matched.append({
                    "nominal": float(nom_d),
                    "decimals": places,
                    "tol": float(tol_d),
                    "low": _r6(nom_d - tol_d),
                    "high": _r6(nom_d + tol_d),
                })
    return {"rules": {f".{'X' * k}": float(v) for k, v in sorted(rules.items())}, "matched": matched}


def sanitize_ocr_datum_frames(text: str) -> list[dict[str, Any]]:
    body = _print_body(text)
    cleaned_frames: list[dict[str, Any]] = []
    for m in _FCF_RE.finditer(body):
        raw_frame = m.group(0)
        cells = _SPECKLE.sub("", raw_frame).strip("|").split("|")
        datums: list[str] = []
        had_noise = bool(_SPECKLE.search(raw_frame))
        valid = True
        for cell in cells:
            cm = _DATUM_CELL_RE.match(cell)
            if not cm:
                valid = False
                break
            clean_cell = f"{cm.group(1)}{cm.group(2) or ''}"
            if cell.strip() != clean_cell:
                had_noise = True
            datums.append(clean_cell)
        if valid and datums and had_noise:
            cleaned_frames.append({
                "raw": raw_frame,
                "cleaned": "|" + "|".join(datums) + "|",
                "datums": datums,
            })
    return cleaned_frames


def parse_unit_conversion(text: str) -> tuple[float, str, str] | None:
    lm = _CONV_LIST_RE.search(text)
    if lm:
        return float(lm.group(1)), _norm_unit(lm.group(2)), _norm_unit(lm.group(3))

    body = _print_body(text)
    m = _CONV_LINE_RE.search(body)
    if not m:
        return None
    val_tok = m.group(1).lstrip("~`'|")
    if val_tok.count(".") > 1 and val_tok.startswith("."):
        val_tok = val_tok[1:]
    elif val_tok.startswith(".") and "OCR" in text.upper():
        val_tok = val_tok[1:]
    try:
        val = float(Decimal(val_tok))
    except InvalidOperation:
        return None
    return val, _norm_unit(m.group(2)), _norm_unit(m.group(3))


class ToleranceNormalizer(Normalizer):
    """Deterministic normalizer for engineering print / tolerance prompts."""

    def normalize(self, prompt: str) -> NormalizationResult:
        notes: list[str] = []
        for th in parse_imperial_threads(prompt):
            notes.append(
                f"- Thread {th['raw']}: major_mm={th['major_mm']}, tpi={th['tpi']}, "
                f"pitch_mm={th['pitch_mm']}, drill_mm={th['drill_mm']}"
            )
        for th in parse_metric_threads(prompt):
            notes.append(f"- Thread {th['raw']}: pitch_mm={th['pitch_mm']}, drill_mm={th['drill_mm']}")
        tb = parse_title_block_tolerances(prompt)
        for m in tb.get("matched", []):
            notes.append(
                f"- Title-block {m['decimals']}-place tolerance (±{m['tol']}): "
                f"nominal={m['nominal']} -> low={m['low']}, high={m['high']}"
            )
        for df in sanitize_ocr_datum_frames(prompt):
            notes.append(f"- Sanitized datum frame {df['raw']} -> {df['cleaned']} (datums={df['datums']})")

        norm_prompt = prompt
        if notes:
            norm_prompt = (
                prompt
                + "\n\n[PRE-EXTRACTION NORMALIZATION NOTES — raw print above remains authoritative]\n"
                + "\n".join(notes)
            )
        return NormalizationResult(
            normalized_prompt=norm_prompt,
            context=self._extract_single_context(prompt),
            notes=tuple(notes),
        )

    def _extract_single_context(self, prompt: str) -> dict[str, Any]:
        body = _print_body(prompt).split("[PRE-EXTRACTION NORMALIZATION", 1)[0]
        context: dict[str, Any] = {"conversion": parse_unit_conversion(prompt)}
        markers = re.findall(r"(?im)\bDIA\b|^ *FEATURE\b|\bsize=\(", body)
        if len(markers) > 1 or re.search(r"(?i)\b(?:multi[- ]feature|other features)\b", body):
            return context

        clean = _SPECKLE.sub("", body).replace("\r\n", "\n")
        try:
            threads = parse_metric_threads(clean) + parse_imperial_threads(clean)
        except InvalidOperation:
            threads = []
        if len(threads) == 1 and 0 < threads[0]["pitch_mm"] < threads[0]["major_mm"]:
            context["thread_spec"] = threads[0]

        structured = _STRUCTURED.search(body)
        if structured:
            nominal, minus, plus, actual, feature, modifier, geometric = structured.groups()
        else:
            if "OCR" in body.upper():
                clean = re.sub(r"(?<= )[`'~]+|(?<= )[.|](?=[A-Za-z(+])|(?<=\d )\.(?=\d)", "", clean)
                clean = re.sub(r"[`'~]+ *(?=\|)", "", clean)
            dim = _DIMENSION.search(clean)
            notes = re.findall(r"(?im)^MODIFIER NOTE: *(MMC|LMC|RFS) *$", clean)
            if not dim or len(notes) != 1 or len(re.findall(r"(?im)^POS\b", clean)) != 1:
                return context
            nominal, minus, feature, actual, geometric, symbol = dim.groups()
            plus = minus
            modifier = notes[0].upper()
            if symbol and not modifier.startswith(symbol.upper()):
                return context
            if symbol and symbol.upper() in ("M", "L"):
                frame = clean[dim.end() :].partition("\n")[0].strip()
                if _FCF_RE.fullmatch(frame):
                    cells = [_DATUM_CELL_RE.fullmatch(c) for c in frame[1:-1].split("|")]
                    if all(cells):
                        context["frame_datums"] = [c[1] + (c[2] or "") for c in cells if c]

        try:
            nom, lo, hi, act, geom = (
                Decimal(s.replace(" ", ".")) for s in (nominal, minus, plus, actual, geometric)
            )
            if 0 < nom - lo <= act <= nom + hi:
                context.update(
                    nominal=nom,
                    minus=lo,
                    plus=hi,
                    actual=act,
                    feature=feature.lower(),
                    modifier=modifier,
                    geometric=geom,
                )
        except InvalidOperation:
            return context
        return context


def _refusal(reason: str | None) -> VerificationResult:
    msg = reason if isinstance(reason, str) and reason else "conflict or unreadable callout"
    return VerificationResult(
        status="ERROR",
        error_reason=msg,
        payload={
            "status": "ERROR",
            "error_reason": msg,
            "low": None,
            "high": None,
            "bonus": None,
            "total": None,
            "pitch_mm": None,
            "drill_mm": None,
            "converted": None,
            "datums": None,
        },
    )


class ToleranceVerifier(Verifier):
    """Deterministic Decimal verifier for tolerance, GD&T, thread, and unit math."""

    def verify(
        self,
        extracted: dict[str, Any] | None,
        *,
        context: dict[str, Any] | None = None,
    ) -> VerificationResult:
        if not isinstance(extracted, dict):
            return VerificationResult(status="INVALID", payload=None, error_reason="extracted payload must be a dict")

        if not isinstance(extracted.get("status", "OK"), str):
            return _refusal("invalid status")
        status = str(extracted.get("status", "OK")).upper().strip()
        if status in REFUSAL_STATUSES:
            return _refusal(extracted.get("error_reason"))

        out = dict(extracted)
        out["status"] = "OK"
        out.setdefault("error_reason", None)

        try:
            json.dumps(extracted, allow_nan=False)
            if status != "OK":
                return _refusal("unknown status")
            datums = extracted.get("datums")
            if datums is not None and (not isinstance(datums, list) or not all(isinstance(d, str) for d in datums)):
                return _refusal("invalid datums")
            thread = extracted.get("thread_spec")
            if thread is not None and not isinstance(thread, dict):
                return _refusal("invalid thread")
            for fields in (extracted, thread or {}):
                for key in (
                    *REQUIRED_KEYS[:-1],
                    "nominal",
                    "minus",
                    "plus",
                    "actual",
                    "geometric",
                    "major_mm",
                    "tpi",
                    "conv_value",
                ):
                    if fields.get(key) is not None:
                        _d(fields[key])

            if context:
                inputs = ("nominal", "minus", "plus", "actual", "feature", "modifier", "geometric", "thread_spec")
                extracted = {**extracted, **{k: context[k] for k in inputs if k in context}}
                frame = context.get("frame_datums")
                modifier = context.get("modifier")
                if frame and modifier in ("MMC", "LMC") and datums == [modifier[0], *frame]:
                    out["datums"] = frame

            low_d = high_d = None
            if all(extracted.get(k) is not None for k in ("nominal", "minus", "plus")):
                nom, minus, plus = _d(extracted["nominal"]), _d(extracted["minus"]), _d(extracted["plus"])
                if minus < 0 or plus < 0:
                    return _refusal("negative tolerance allowance")
                low_d, high_d = nom - minus, nom + plus
                out["low"], out["high"] = _r6(low_d), _r6(high_d)
            elif extracted.get("low") is not None and extracted.get("high") is not None:
                low_d, high_d = _d(extracted["low"]), _d(extracted["high"])
                if low_d > high_d:
                    return _refusal("invalid tolerance limits (low > high)")
                out["low"], out["high"] = _r6(low_d), _r6(high_d)

            if extracted.get("actual") is not None and low_d is not None and high_d is not None:
                act_d = _d(extracted["actual"])
                if act_d < low_d or act_d > high_d:
                    return _refusal("actual size outside tolerance limits")
                feat = str(extracted.get("feature", "")).lower().strip()
                mod = str(extracted.get("modifier", "")).upper().strip()
                geom_val = extracted.get("geometric")
                if feat in ("hole", "shaft") and mod in ("MMC", "LMC", "RFS") and geom_val is not None:
                    geom_d = _d(geom_val)
                    if geom_d < 0:
                        return _refusal("negative geometric tolerance")
                    if mod == "RFS":
                        bonus_d = Decimal("0")
                    else:
                        at_low = (feat == "hole") == (mod == "MMC")
                        bonus_d = (act_d - low_d) if at_low else (high_d - act_d)
                    out["bonus"] = _r6(bonus_d)
                    out["total"] = _r6(geom_d + bonus_d)

            ts = extracted.get("thread_spec") if isinstance(extracted.get("thread_spec"), dict) else extracted
            if ts.get("major_mm") is not None and (ts.get("pitch_mm") is not None or ts.get("tpi") is not None):
                major_d = _d(ts["major_mm"])
                if ts.get("tpi") is not None:
                    tpi_d = _d(ts["tpi"])
                    if tpi_d <= 0:
                        return _refusal("invalid TPI")
                    pitch_d = Decimal("25.4") / tpi_d
                else:
                    pitch_d = _d(ts["pitch_mm"])
                if pitch_d <= 0 or pitch_d >= major_d:
                    return _refusal("impossible thread geometry")
                out["pitch_mm"] = _r6(pitch_d)
                out["drill_mm"] = _r6(major_d - pitch_d)

            conv = extracted.get("conversion")
            if isinstance(conv, (list, tuple)) and len(conv) == 3:
                cval, csrc, cdst = conv
                if not isinstance(csrc, str) or not isinstance(cdst, str):
                    return _refusal("invalid units")
                _d(cval)
            elif conv is not None:
                return _refusal("invalid conversion")
            elif all(extracted.get(k) is not None for k in ("conv_value", "conv_from", "conv_to")):
                cval, csrc, cdst = extracted["conv_value"], extracted["conv_from"], extracted["conv_to"]
            elif isinstance(context, dict) and isinstance(context.get("conversion"), (list, tuple)) and len(context["conversion"]) == 3:
                cval, csrc, cdst = context["conversion"]
            else:
                cval = csrc = cdst = None

            if cval is not None and isinstance(csrc, str) and isinstance(cdst, str):
                csrc_k, cdst_k = csrc.strip().lower(), cdst.strip().lower()
                if csrc_k in MM and cdst_k in MM:
                    out["converted"] = _r6(_d(cval) * MM[csrc_k] / MM[cdst_k])

            if out.get("bonus") is not None and _d(out["bonus"]) < 0:
                return _refusal("negative bonus tolerance")
            if out.get("bonus") is not None and out.get("total") is not None and _d(out["total"]) < _d(out["bonus"]):
                return _refusal("total tolerance less than bonus tolerance")
        except (DecimalException, ValueError, TypeError, RecursionError, OverflowError):
            return _refusal("invalid numeric field")

        return VerificationResult(status="OK", payload=out, error_reason=None)
