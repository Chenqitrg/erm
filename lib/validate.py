"""Validation for META output and Agent B output envelopes."""

from lib.wikilink import normalize_link

CRITIQUE_MOVES = {"REFLECT", "FOCUS", "EXPLORE", "GAP_SCAN", "STRESS_TEST",
                  "RE_ALIGN", "STEP_BACK", "RECOVER"}
WORKING_MOVES = {"AXIOM", "DEFINITION", "IDEA", "MOTIVATION", "QUESTION",
                 "CONJECTURE", "EXAMPLE", "COMPUTATION", "CITATION",
                 "PROOF", "THEOREM", "REFINE"}
ALL_MOVE_CODES = CRITIQUE_MOVES | WORKING_MOVES
STATUS_BEARING = {"AXIOM", "IDEA", "MOTIVATION", "QUESTION", "CONJECTURE", "THEOREM"}
NON_STATUS_BEARING = {"DEFINITION", "EXAMPLE", "COMPUTATION", "CITATION", "PROOF", "REFINE"}
VALID_DIRECTIONS = {"converging", "diverging", "blocked", "drifting", "neutral"}
VALID_STATUSES = {"open", "resolved", "disproved", "review", "active", "satisfied", "shelved", "∅"}


class ValidationError(ValueError):
    pass


def validate_meta(meta: dict) -> None:
    """Validate META output envelope."""
    assert "round" in meta, "META missing 'round'"
    assert "action" in meta, "META missing 'action'"
    assert meta["action"]["kind"] in ("DISPATCH", "NEED_CONTEXT"), \
        f"Invalid action kind: {meta['action']['kind']}"

    if meta["action"]["kind"] == "DISPATCH":
        code = meta["action"].get("move_code")
        assert code in ALL_MOVE_CODES, f"Invalid move_code: {code}"
        assert meta["action"].get("distilled"), "DISPATCH missing 'distilled'"
        assert "judgment" in meta, "DISPATCH missing 'judgment'"
        direction = meta["judgment"].get("direction")
        assert direction in VALID_DIRECTIONS, f"Invalid direction: {direction}"

    if meta["action"]["kind"] == "NEED_CONTEXT":
        assert meta["action"].get("links"), "NEED_CONTEXT missing 'links'"
        assert meta["action"].get("reason"), "NEED_CONTEXT missing 'reason'"

    assert "comment" in meta, "META missing 'comment'"


def validate_b_output(env: dict) -> None:
    """Validate Agent B output envelope."""
    t = env.get("type")
    assert t in WORKING_MOVES, f"Invalid type: {t}"
    assert env.get("title"), "Missing 'title'"
    assert "status" in env, "Missing 'status'"
    assert env.get("body"), "Missing 'body'"

    s = env["status"]

    if t in NON_STATUS_BEARING:
        assert s == "∅", f"{t} must have status '∅', got '{s}'"

    if t == "REFINE":
        assert env.get("target"), "REFINE requires 'target'"
        assert env.get("trigger") in CRITIQUE_MOVES, \
            f"REFINE trigger must be a critique code, got '{env.get('trigger')}'"
        assert env.get("changes"), "REFINE requires 'changes' list"

    if t in ("AXIOM", "THEOREM"):
        assert s == "resolved", f"{t} must have status 'resolved', got '{s}'"

    if t == "IDEA":
        assert s in ("open", "shelved"), f"IDEA status must be open or shelved, got '{s}'"

    if t == "MOTIVATION":
        assert s in ("active", "satisfied"), \
            f"MOTIVATION status must be active or satisfied, got '{s}'"

    if t == "QUESTION":
        assert s in ("review", "resolved"), \
            f"QUESTION status must be review or resolved, got '{s}'"

    if t == "CONJECTURE":
        assert s in ("open", "resolved", "disproved"), \
            f"CONJECTURE status must be open/resolved/disproved, got '{s}'"

    # Validate status_updates if present
    for upd in env.get("status_updates", []):
        link = normalize_link(upd.get("target", ""))
        assert link, "status_update missing target"
        assert upd.get("old") in VALID_STATUSES, \
            f"Invalid old status: {upd.get('old')}"
        assert upd.get("new") in VALID_STATUSES, \
            f"Invalid new status: {upd.get('new')}"
