"""Pure text→structured-data parsing functions.

Design principle: Raw text (str) → Parser function → Structured data (dict/list/dataclass).
All functions are pure — no file I/O, no side effects.
"""

import re
import json
import yaml


class ParseError(ValueError):
    def __init__(self, message, context=""):
        ctx = context[:120].replace("\n", "\\n") if context else ""
        super().__init__(f"{message}\n  context: {ctx}..." if ctx else message)


# ── Frontmatter ──────────────────────────────────────────

FM_RE = re.compile(r'^---\s*\n(.*?)\n?---\s*\n', re.DOTALL)


def parse_frontmatter(raw: str) -> tuple[dict, str]:
    """'---\\nkey: val\\n---\\n\\nbody' → ({key: val}, 'body')"""
    m = FM_RE.match(raw)
    if not m:
        raise ParseError("Missing or malformed YAML frontmatter", raw)
    fm = yaml.safe_load(m.group(1)) or {}
    body = raw[m.end():].strip()
    return fm, body


# ── JSON Response ────────────────────────────────────────

FENCE_RE = re.compile(r'```(?:json)?\s*\n?(.*?)\n?```', re.DOTALL)
TRAILING_COMMA_RE = re.compile(r',\s*([}\]])')


def parse_json_response(raw: str) -> dict:
    """LLM raw output → clean dict. Strips fences, fixes common errors."""
    s = raw.strip()
    m = FENCE_RE.match(s)
    if m:
        s = m.group(1).strip()
    s = TRAILING_COMMA_RE.sub(r'\1', s)
    try:
        return json.loads(s)
    except json.JSONDecodeError as e:
        raise ParseError(f"Invalid JSON: {e}", s) from e


# ── Status Updates ───────────────────────────────────────

STATUS_UPDATE_RE = re.compile(
    r'-\s*\[\[(?P<link>[^\]]+)\]\]\s*:\s*'
    r'(?P<old>\S+)\s*(?:->|→)\s*(?P<new>\S+)'
    r'(?:\s*—\s*(?P<reason>.+))?'
)


def parse_status_updates(body: str) -> list[dict]:
    """
    '- [[conjecture/X]]: open -> resolved — Proof done.'
    → [{"link": "conjecture/X", "old": "open", "new": "resolved", "reason": "Proof done."}]
    """
    results = []
    for m in STATUS_UPDATE_RE.finditer(body):
        results.append({
            "link": m.group("link").strip(),
            "old": m.group("old").strip(),
            "new": m.group("new").strip(),
            "reason": (m.group("reason") or "").strip()
        })
    return results


# ── Header Line ──────────────────────────────────────────

HEADER_RE = re.compile(
    r'^##\s*\[(?P<type>[A-Z_]+)\]\s*'
    r'(?P<title>.+?)\s*'
    r'—\s*(?P<date>\d{4}-\d{2}-\d{2})\s+(?P<time>\d{2}:\d{2})'
    r'(?:\s*(?P<marker>[⏳✅❌？📌✔💤])(?:\s*\((?P<label>[^)]+)\))?)?'
)


def parse_header_line(line: str) -> dict | None:
    """
    '## [CONJECTURE] CFT is motivic — 2026-06-29 14:25 ⏳ (Open)'
    → {"type": "CONJECTURE", "title": "CFT is motivic", "date": "2026-06-29",
       "time": "14:25", "marker": "⏳", "label": "Open"}
    """
    m = HEADER_RE.match(line.strip())
    if not m:
        return None
    result = {}
    for k, v in m.groupdict().items():
        if v is not None:
            result[k] = v.strip() if isinstance(v, str) else v
    return result


# ── Wikilink extraction (delegates to wikilink.py) ───────

def extract_wikilinks(text: str) -> list[str]:
    """'see [[definition/foo]] and [[conjecture/bar]]' → ['definition/foo', 'conjecture/bar']"""
    from lib.wikilink import extract_wikilinks as _extract
    return _extract(text)
