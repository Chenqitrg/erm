"""Tests for lib/tree.py"""
import pytest
from pathlib import Path
from lib.tree import build_tree, serialize_tree, get_active_items, get_open_conjectures


def _make_vault(tmp_path):
    """Create a minimal vault with a few content files."""
    # Axiom
    (tmp_path / "axiom").mkdir(parents=True)
    (tmp_path / "axiom" / "axiom-1.md").write_text(
        "---\ntype: AXIOM\ntitle: Test Axiom\ndate: 2026-06-29\n"
        "status: resolved\n---\n\n## [AXIOM] Test Axiom — 2026-06-29 10:00 ✅ (Proved)\n\n"
        "A statement accepted without proof.\n"
    )

    # Definition
    (tmp_path / "definition").mkdir(parents=True)
    (tmp_path / "definition" / "def-1.md").write_text(
        "---\ntype: DEFINITION\ntitle: Test Definition\ndate: 2026-06-29\n"
        "status: ∅\n---\n\n## [DEFINITION] Test Definition — 2026-06-29 10:05\n\n"
        "X is *foo* iff ...\n"
    )

    # Conjecture (open, depends on definition)
    (tmp_path / "conjecture").mkdir(parents=True)
    (tmp_path / "conjecture" / "conj-1.md").write_text(
        "---\ntype: CONJECTURE\ntitle: Test Conjecture\ndate: 2026-06-29\n"
        "status: open\n"
        "parent: motivation/mot-1\n"
        "depends:\n  - definition/def-1\n"
        "---\n\n## [CONJECTURE] Test Conjecture — 2026-06-29 10:10 ⏳ (Open)\n\n"
        "Statement: ...\n"
    )

    # Motivation (active, parent of conjecture)
    (tmp_path / "motivation").mkdir(parents=True)
    (tmp_path / "motivation" / "mot-1.md").write_text(
        "---\ntype: MOTIVATION\ntitle: Test Motivation\ndate: 2026-06-29\n"
        "status: active\n---\n\n## [MOTIVATION] Test Motivation — 2026-06-29 10:00 📌 (Active)\n\n"
        "(a) Concern. (b) Success. (c) Path.\n"
    )


class TestBuildTree:
    def test_builds_graph(self, tmp_path):
        _make_vault(tmp_path)
        tree = build_tree(str(tmp_path))

        assert "axiom/axiom-1" in tree
        assert "definition/def-1" in tree
        assert "conjecture/conj-1" in tree
        assert "motivation/mot-1" in tree

        # Check parent relationship
        conj = tree["conjecture/conj-1"]
        assert conj["parent"] == "motivation/mot-1"
        assert "definition/def-1" in conj["depends"]

        # Check reverse edge (children auto-populated)
        mot = tree["motivation/mot-1"]
        assert "conjecture/conj-1" in mot["children"]

    def test_skips_meta_dirs(self, tmp_path):
        _make_vault(tmp_path)
        (tmp_path / "meta").mkdir(exist_ok=True)
        (tmp_path / "meta" / "round-001.md").write_text("not a node")

        tree = build_tree(str(tmp_path))
        assert "meta/round-001" not in tree


class TestSerializeTree:
    def test_serializes(self, tmp_path):
        _make_vault(tmp_path)
        tree = build_tree(str(tmp_path))
        text = serialize_tree(tree)
        assert "AXIOM" in text or "axiom" in text
        assert "CONJECTURE" in text or "conjecture" in text
        assert "⏳" in text  # open conjecture marker
        assert "📌" in text  # active motivation marker

    def test_empty_tree(self, tmp_path):
        tree = {}
        assert serialize_tree(tree) == ""


class TestGetActiveItems:
    def test_finds_active(self, tmp_path):
        _make_vault(tmp_path)
        tree = build_tree(str(tmp_path))
        active = get_active_items(tree)
        assert "conjecture/conj-1" in active  # open
        assert "motivation/mot-1" in active   # active
        assert "axiom/axiom-1" not in active  # resolved
        assert "definition/def-1" not in active  # ∅


class TestGetOpenConjectures:
    def test_finds_open_conjectures(self, tmp_path):
        _make_vault(tmp_path)
        tree = build_tree(str(tmp_path))
        open_conj = get_open_conjectures(tree)
        assert "conjecture/conj-1" in open_conj
        assert len(open_conj) == 1
