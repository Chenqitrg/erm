"""Tests for lib/validate.py"""
import pytest
from lib.validate import validate_meta, validate_b_output, ValidationError


class TestValidateMeta:
    def test_valid_dispatch(self):
        meta = {
            "round": "3/10",
            "action": {
                "kind": "DISPATCH",
                "move_code": "PROOF",
                "target": "conjecture/X",
                "distilled": "Prove the conjecture."
            },
            "judgment": {
                "direction": "converging",
                "summary": "Making progress."
            },
            "comment": "## [META]\n\n>> PROOF: prove it\n"
        }
        validate_meta(meta)  # Should not raise

    def test_valid_need_context(self):
        meta = {
            "round": "3/10",
            "action": {
                "kind": "NEED_CONTEXT",
                "links": ["proof/foo", "question/bar"],
                "reason": "Need more context."
            },
            "comment": "Need context."
        }
        validate_meta(meta)  # Should not raise

    def test_missing_action(self):
        with pytest.raises(AssertionError):
            validate_meta({"round": "1/10", "comment": "x"})

    def test_invalid_move_code(self):
        meta = {
            "round": "1/10",
            "action": {
                "kind": "DISPATCH",
                "move_code": "INVALID_MOVE",
                "distilled": "x"
            },
            "judgment": {"direction": "neutral", "summary": "x"},
            "comment": "x"
        }
        with pytest.raises(AssertionError):
            validate_meta(meta)


class TestValidateBOutput:
    def test_valid_conjecture(self):
        env = {
            "type": "CONJECTURE",
            "title": "A test conjecture",
            "status": "open",
            "body": "## [CONJECTURE] ...\n\nStatement..."
        }
        validate_b_output(env)  # Should not raise

    def test_axiom_must_be_resolved(self):
        env = {
            "type": "AXIOM",
            "title": "An axiom",
            "status": "open",
            "body": "..."
        }
        with pytest.raises(AssertionError):
            validate_b_output(env)

    def test_definition_must_be_empty_status(self):
        env = {
            "type": "DEFINITION",
            "title": "A definition",
            "status": "open",
            "body": "..."
        }
        with pytest.raises(AssertionError):
            validate_b_output(env)

    def test_valid_proof(self):
        env = {
            "type": "PROOF",
            "title": "A proof",
            "status": "∅",
            "body": "## [PROOF] ...\n\n**Target:** ...",
            "status_updates": [
                {
                    "target": "conjecture/X",
                    "old": "open",
                    "new": "resolved",
                    "reason": "Proof complete."
                }
            ]
        }
        validate_b_output(env)  # Should not raise

    def test_refine_requires_target(self):
        env = {
            "type": "REFINE",
            "title": "A refinement",
            "trigger": "GAP_SCAN",
            "status": "∅",
            "changes": [{"location": "x", "action": "insert", "content": "y"}],
            "body": "..."
        }
        with pytest.raises(AssertionError):
            validate_b_output(env)

    def test_invalid_status_for_idea(self):
        env = {
            "type": "IDEA",
            "title": "An idea",
            "status": "resolved",
            "body": "..."
        }
        with pytest.raises(AssertionError):
            validate_b_output(env)
