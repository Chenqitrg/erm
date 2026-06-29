"""Dependency graph construction and serialization for the session vault.

build_tree() scans content directories, reads frontmatter, and builds a
{canonical_link → node} dict with parent/children/depends edges.

serialize_tree() renders the tree as text for META's skim input.
"""

from pathlib import Path
from lib.wikilink import normalize_link, to_wikilink, display_link
from lib.parser import parse_frontmatter

CONTENT_DIRS = {
    "motivation", "conjecture", "definition", "proof", "citation",
    "question", "idea", "axiom", "theorem", "example", "computation"
}

STATUS_MARKER_MAP = {
    "open": "⏳", "resolved": "✅", "disproved": "❌", "review": "？",
    "active": "📌", "satisfied": "✔", "shelved": "💤", "∅": ""
}


def iter_node_files(session_dir: str) -> list[Path]:
    """Only scan content directories — skip meta/, critique/, .erm/, index.md."""
    root = Path(session_dir)
    files = []
    for d in CONTENT_DIRS:
        dpath = root / d
        if dpath.exists():
            files.extend(dpath.glob("*.md"))
    return files


def build_tree(session_dir: str) -> dict:
    """
    Returns { canonical_link: { type, title, status, parent, depends,
                                children, _path, _missing_refs } }
    """
    nodes = {}

    # Pass 1: read all frontmatter
    for path in iter_node_files(session_dir):
        raw = path.read_text()
        fm, body = parse_frontmatter(raw)
        link = to_wikilink(path, session_dir)

        parent = fm.get("parent")
        if parent:
            parent = normalize_link(parent)

        depends = [normalize_link(d) for d in fm.get("depends", [])]

        nodes[link] = {
            "type": fm.get("type"),
            "title": fm.get("title", ""),
            "status": fm.get("status", "∅"),
            "parent": parent,
            "depends": depends,
            "children": [],
            "_path": str(path),
            "_missing_refs": []
        }

    # Pass 2: auto-populate children (reverse edges) and check refs
    for link, node in nodes.items():
        refs = []
        if node.get("parent"):
            refs.append(node["parent"])
        refs.extend(node.get("depends", []))

        for ref in refs:
            if ref not in nodes:
                node["_missing_refs"].append(ref)
                continue
            if link not in nodes[ref]["children"]:
                nodes[ref]["children"].append(link)

    return nodes


def serialize_tree(tree: dict) -> str:
    """Tree → text for META. Roots first, then children indented."""
    roots = []
    for link, node in tree.items():
        parent = node.get("parent")
        if not parent or parent not in tree:
            roots.append(link)

    lines = []
    for root in sorted(roots):
        _serialize_node(root, tree[root], tree, lines, indent=0)

    if tree and not lines:
        # Fallback: no roots found (all have parents not in tree)
        # Show everything as roots
        for link in sorted(tree.keys()):
            _serialize_node(link, tree[link], tree, lines, indent=0)

    return "\n".join(lines)


def _serialize_node(link, node, tree, lines, indent):
    prefix = "  " * indent + ("└── " if indent > 0 else "")
    status = node.get("status", "∅")
    marker = STATUS_MARKER_MAP.get(status, "")
    marker_str = f"{marker} " if marker else ""
    lines.append(
        f"{prefix}{marker_str}{display_link(link)} "
        f"({node.get('type', '?')}) — {node.get('title', '')[:60]}"
    )
    for child in sorted(node.get("children", [])):
        if child in tree:
            _serialize_node(child, tree[child], tree, lines, indent + 1)


def get_active_items(tree: dict) -> list[str]:
    """Return links with status in {open, review, active}."""
    active_statuses = {"open", "review", "active"}
    return [link for link, node in tree.items()
            if node.get("status") in active_statuses]


def get_open_conjectures(tree: dict) -> list[str]:
    """Return links for CONJECTURE nodes with status 'open'."""
    return [link for link, node in tree.items()
            if node.get("type") == "CONJECTURE" and node.get("status") == "open"]
