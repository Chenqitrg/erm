"""Tests for lib/parser.py"""
import pytest
from lib.parser import (
    parse_frontmatter, parse_json_response, parse_status_updates,
    parse_header_line, extract_wikilinks, ParseError
)


class TestParseFrontmatter:
    def test_valid(self):
        raw = "---\ntype: CONJECTURE\ntitle: Test\n---\n\nBody text here."
        fm, body = parse_frontmatter(raw)
        assert fm == {"type": "CONJECTURE", "title": "Test"}
        assert body == "Body text here."

    def test_empty_fm(self):
        raw = "---\n---\n\nBody."
        fm, body = parse_frontmatter(raw)
        assert fm == {}
        assert body == "Body."

    def test_missing_fm(self):
        with pytest.raises(ParseError):
            parse_frontmatter("No frontmatter here.")


class TestParseJsonResponse:
    def test_clean_json(self):
        raw = '{"key": "val"}'
        assert parse_json_response(raw) == {"key": "val"}

    def test_fenced_json(self):
        raw = '```json\n{"key": "val"}\n```'
        assert parse_json_response(raw) == {"key": "val"}

    def test_fence_no_lang(self):
        raw = '```\n{"key": "val"}\n```'
        assert parse_json_response(raw) == {"key": "val"}

    def test_trailing_comma(self):
        raw = '{"items": [1, 2,],}'
        assert parse_json_response(raw) == {"items": [1, 2]}

    def test_invalid_json(self):
        with pytest.raises(ParseError):
            parse_json_response("not json at all!!!")


class TestParseStatusUpdates:
    def test_single(self):
        body = (
            "**Status updates:**\n"
            "- [[conjecture/X]]: open -> resolved — Proof done.\n"
        )
        result = parse_status_updates(body)
        assert len(result) == 1
        assert result[0] == {
            "link": "conjecture/X", "old": "open",
            "new": "resolved", "reason": "Proof done."
        }

    def test_multiple(self):
        body = (
            "**Status updates:**\n"
            "- [[conjecture/X]]: open -> resolved — Done.\n"
            "- [[question/Y]]: review -> resolved — Answered.\n"
        )
        result = parse_status_updates(body)
        assert len(result) == 2
        assert result[0]["link"] == "conjecture/X"
        assert result[1]["link"] == "question/Y"

    def test_unicode_arrow(self):
        body = "- [[conjecture/X]]: open → resolved — Done.\n"
        result = parse_status_updates(body)
        assert result[0]["new"] == "resolved"

    def test_no_reason(self):
        body = "- [[conjecture/X]]: open -> resolved\n"
        result = parse_status_updates(body)
        assert result[0]["reason"] == ""


class TestParseHeaderLine:
    def test_conjecture_with_marker(self):
        line = ("## [CONJECTURE] CFT is motivic — "
                "2026-06-29 14:25 ⏳ (Open)")
        result = parse_header_line(line)
        assert result["type"] == "CONJECTURE"
        assert result["title"] == "CFT is motivic"
        assert result["date"] == "2026-06-29"
        assert result["time"] == "14:25"
        assert result["marker"] == "⏳"
        assert result["label"] == "Open"

    def test_proof_no_marker(self):
        line = "## [PROOF] The proof title — 2026-06-29 14:40"
        result = parse_header_line(line)
        assert result["type"] == "PROOF"
        assert result.get("marker") is None  # PROOF has no marker

    def test_non_header(self):
        assert parse_header_line("Just some text") is None

    def test_axiom_resolved(self):
        line = "## [AXIOM] An axiom — 2026-06-29 15:00 ✅ (Proved)"
        result = parse_header_line(line)
        assert result["type"] == "AXIOM"
        assert result["marker"] == "✅"
