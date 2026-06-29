"""Wikilink normalization, resolution, and display.

All controller-internal variables, dict keys, and JSON fields use canonical form (no [[ ]]).
Only Markdown body text uses [[...]] display form.
"""

import re
from pathlib import Path

WIKILINK_RE = re.compile(r'^\[\[(.+)\]\]$')
WIKILINK_EXTRACT_RE = re.compile(r'\[\[([^\]]+)\]\]')


def normalize_link(s: str) -> str:
    """'[[conjecture/foo]]' → 'conjecture/foo'; 'conjecture/foo' → 'conjecture/foo'"""
    s = s.strip()
    m = WIKILINK_RE.match(s)
    if m:
        s = m.group(1).strip()
    if ".." in s or s.startswith("/") or "\\" in s:
        raise ValueError(f"Unsafe wikilink: {s}")
    return s


def display_link(link: str) -> str:
    """'conjecture/foo' → '[[conjecture/foo]]'"""
    return f"[[{normalize_link(link)}]]"


def resolve(link: str, session_dir: str) -> Path:
    """Canonical link → filesystem path"""
    link = normalize_link(link)
    return Path(session_dir) / f"{link}.md"


def to_wikilink(filepath: Path, session_dir: str) -> str:
    """Filesystem path → canonical link"""
    try:
        return str(filepath.relative_to(session_dir).with_suffix(""))
    except ValueError:
        raise ValueError(f"File {filepath} is not under session dir {session_dir}")


def extract_wikilinks(text: str) -> list[str]:
    """'see [[definition/foo]] and [[conjecture/bar]]' → ['definition/foo', 'conjecture/bar']"""
    return [normalize_link(m.group(1)) for m in WIKILINK_EXTRACT_RE.finditer(text)]
