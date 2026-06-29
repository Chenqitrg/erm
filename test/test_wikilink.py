"""Tests for lib/wikilink.py"""
import pytest
from pathlib import Path
from lib.wikilink import (
    normalize_link, display_link, resolve, to_wikilink, extract_wikilinks
)


class TestNormalizeLink:
    def test_bare_link(self):
        assert normalize_link("conjecture/foo") == "conjecture/foo"

    def test_wrapped_link(self):
        assert normalize_link("[[conjecture/foo]]") == "conjecture/foo"

    def test_strips_whitespace(self):
        assert normalize_link("  conjecture/bar  ") == "conjecture/bar"

    def test_rejects_path_traversal(self):
        with pytest.raises(ValueError):
            normalize_link("../escape")
        with pytest.raises(ValueError):
            normalize_link("conjecture/../../etc")

    def test_rejects_backslash(self):
        with pytest.raises(ValueError):
            normalize_link("conjecture\\foo")

    def test_rejects_absolute(self):
        with pytest.raises(ValueError):
            normalize_link("/etc/passwd")


class TestDisplayLink:
    def test_wraps(self):
        assert display_link("conjecture/foo") == "[[conjecture/foo]]"

    def test_normalizes_first(self):
        assert display_link("[[conjecture/foo]]") == "[[conjecture/foo]]"


class TestResolve:
    def test_resolves_to_path(self, tmp_path):
        result = resolve("conjecture/foo", str(tmp_path))
        assert result == tmp_path / "conjecture/foo.md"


class TestToWikilink:
    def test_converts_path(self, tmp_path):
        p = tmp_path / "conjecture" / "foo.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("test")
        assert to_wikilink(p, str(tmp_path)) == "conjecture/foo"

    def test_rejects_outside(self, tmp_path):
        outside = Path("/tmp/outside.md")
        with pytest.raises(ValueError):
            to_wikilink(outside, str(tmp_path))


class TestExtractWikilinks:
    def test_extracts_multiple(self):
        text = "see [[definition/foo]] and [[conjecture/bar]]"
        result = extract_wikilinks(text)
        assert result == ["definition/foo", "conjecture/bar"]

    def test_no_links(self):
        assert extract_wikilinks("no links here") == []

    def test_normalizes_extracted(self):
        text = "[[  conjecture/spaced  ]]"
        result = extract_wikilinks(text)
        assert result == ["conjecture/spaced"]
