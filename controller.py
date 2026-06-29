#!/usr/bin/env python3
"""ERM v2 — Hardcore Controller with Three-Brain Architecture.

Usage:
    python controller.py session/                  # single round
    python controller.py --max-rounds 10 session/  # autonomous N rounds
    python controller.py --taste my.yaml session/  # custom TASTE

Environment:
    DEEPSEEK_API_KEY    (required) — DeepSeek API key
    DEEPSEEK_BASE_URL   (optional) — API base URL
    ERM_MODEL           (optional) — model name (default: deepseek-chat)
"""

import os
import re
import sys
import json
import yaml
import argparse
from pathlib import Path
from datetime import datetime, timezone

from openai import OpenAI

from lib.wikilink import normalize_link, resolve, to_wikilink, display_link
from lib.parser import (
    parse_frontmatter, parse_json_response, parse_status_updates, ParseError
)
from lib.tree import build_tree, serialize_tree, get_open_conjectures, get_active_items
from lib.validate import (
    validate_meta, validate_b_output, ValidationError,
    CRITIQUE_MOVES, WORKING_MOVES, ALL_MOVE_CODES,
    VALID_DIRECTIONS, VALID_STATUSES
)

CONTENT_DIRS = {
    "motivation", "conjecture", "definition", "proof", "citation",
    "question", "idea", "axiom", "theorem", "example", "computation"
}
META_DIRS = {"meta", "critique", ".erm", "refine"}
ACTIVE_STATUSES = {"open", "review", "active"}


class ERMController:
    def __init__(self, session_dir: str, taste_path: str = None,
                 prompts_dir: str = None):
        self.session_dir = Path(session_dir).resolve()
        self.taste_path = taste_path or str(
            Path(__file__).parent / "TASTE.yaml")
        self.prompts_dir = prompts_dir or str(
            Path(__file__).parent / "prompts")

        self.taste = self._load_yaml(self.taste_path)
        self.prompts = self._load_prompts(self.prompts_dir)

        self.events_path = self.session_dir / ".erm" / "events.jsonl"
        self.events_path.parent.mkdir(parents=True, exist_ok=True)

        # Ensure all content directories exist
        for d in CONTENT_DIRS | META_DIRS:
            (self.session_dir / d).mkdir(parents=True, exist_ok=True)

        self.client = OpenAI(
            base_url=os.environ.get(
                "DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
            api_key=os.environ["DEEPSEEK_API_KEY"]
        )
        self.blocked_count = 0

    # ── Main Loop ────────────────────────────────────────

    def run(self, max_rounds: int = 1):
        """Execute the reasoning loop for up to max_rounds."""
        for i in range(1, max_rounds + 1):
            print(f"\n{'='*60}")
            print(f"Round {i}/{max_rounds}")
            print(f"{'='*60}")

            tree = build_tree(str(self.session_dir))
            self._update_index(tree)

            meta = self._meta_decide(i, max_rounds, tree)
            self._write_meta_comment(meta, i)

            action = meta["action"]
            code = action["move_code"]
            target = action.get("target", "")
            distilled = action["distilled"]

            print(f"  META → {code}")
            if target:
                print(f"  Target: {target}")
            print(f"  Direction: {meta.get('judgment', {}).get('direction', '?')}")

            if code in CRITIQUE_MOVES:
                envelope = self._call_agent_a(code, distilled, target)
                self._write_critique(envelope, i)
                print(f"  Agent A ({code}) → {envelope.get('title', '?')[:60]}")
            elif code == "REFINE":
                envelope = self._call_agent_b(code, distilled, target)
                self._apply_refine(envelope)
                self._write_refine_record(envelope, i)
                self._apply_status_updates(envelope)
                print(f"  Agent B (REFINE) → {envelope.get('title', '?')[:60]}")
            else:
                envelope = self._call_agent_b(code, distilled, target)
                self._write_working(envelope, i)
                self._apply_status_updates(envelope)
                print(f"  Agent B ({code}) → {envelope.get('title', '?')[:60]}")

            # Rebuild tree after mutations
            tree = build_tree(str(self.session_dir))
            self._update_index(tree)

            if self._check_convergence(tree, meta):
                print(f"\n  ✓ Converged: {meta.get('judgment', {}).get('summary', '')}")
                break

        print(f"\nDone. {i} round(s) completed.")

    # ── META Decision ────────────────────────────────────

    def _meta_decide(self, round_i: int, max_rounds: int, tree: dict) -> dict:
        context = {
            "tree": serialize_tree(tree),
            "recent": self._recent_blocks(3),
            "deep": {},
            "move_history": self._recent_moves(10),
            "strategy_log": self._recent_meta_comments(5),
        }

        for attempt in range(2):
            prefs = self.taste.get("preferences", {})
            raw = self._call_llm("meta", {
                "round": f"{round_i}/{max_rounds}",
                "rigor_over_speed": prefs.get("rigor_over_speed", 0.8),
                "depth_over_breadth": prefs.get("depth_over_breadth", 0.7),
                "structural_over_computational": prefs.get("structural_over_computational", 0.6),
                "skepticism": prefs.get("skepticism", 0.5),
                "novelty_tolerance": prefs.get("novelty_tolerance", 0.4),
                "tree": context["tree"],
                "recent": context["recent"],
                "deep": context["deep"],
                "move_history": context["move_history"],
                "strategy_log": context["strategy_log"],
            })
            meta = self._parse_json(raw, "META")
            try:
                validate_meta(meta)
            except (AssertionError, ValidationError) as e:
                print(f"  ⚠ META validation failed: {e}")
                self._log("meta_validation_error", error=str(e),
                          round=f"{round_i}/{max_rounds}")
                # Fallback: force a REFLECT dispatch on the root
                meta = {
                    "round": f"{round_i}/{max_rounds}",
                    "action": {
                        "kind": "DISPATCH",
                        "move_code": "REFLECT",
                        "target": "",
                        "distilled": "META validation failed — falling back to REFLECT. Audit the full tree for gaps."
                    },
                    "judgment": {"direction": "neutral",
                                 "summary": "Fallback after META validation error."},
                    "comment": f"## [META] — FALLBACK\n\n>> REFLECT: META validation error ({e})\n"
                }

            self._log("meta_decision", action=meta["action"]["kind"],
                      move_code=meta["action"].get("move_code"),
                      target=meta["action"].get("target"))

            if meta["action"]["kind"] == "DISPATCH":
                return meta

            if meta["action"]["kind"] == "NEED_CONTEXT":
                links = meta["action"].get("links", [])
                if not links:
                    print("  ⚠ NEED_CONTEXT missing links — falling back to DISPATCH")
                    meta = {
                        "round": f"{round_i}/{max_rounds}",
                        "action": {
                            "kind": "DISPATCH",
                            "move_code": "EXPLORE",
                            "target": "",
                            "distilled": "NEED_CONTEXT failed — explore alternative directions based on current tree."
                        },
                        "judgment": {"direction": "neutral",
                                     "summary": "Fallback after NEED_CONTEXT had no links."},
                        "comment": "## [META] — FALLBACK\n\n>> EXPLORE: NEED_CONTEXT without links\n"
                    }
                    return meta
                links = [normalize_link(x) for x in links]
                context["deep"].update(self._deep_read(links))
                print(f"  META → NEED_CONTEXT: {links}")
                continue

        raise RuntimeError("META failed to dispatch within context budget")

    # ── Agent A (Critic) ─────────────────────────────────

    def _call_agent_a(self, code: str, distilled: str, target: str) -> dict:
        target_content = ""
        if target:
            target_path = resolve(target, str(self.session_dir))
            if target_path.exists():
                target_content = target_path.read_text()

        deps_content = self._augment_agent_context(
            target, self._read_dependencies(target), move_code=code)

        raw = self._call_llm("critique", {
            "code": code,
            "distilled": distilled,
            "target": target,
            "target_content": target_content,
            "dep_content": deps_content
        }, code=code)
        env = self._parse_json(raw, f"Agent A ({code})")
        assert env.get("critique_code") == code, \
            f"Expected critique_code={code}, got {env.get('critique_code')}"
        self._log("agent_call", agent="A", critique_code=code)
        return env

    # ── Agent B (Executor) ───────────────────────────────

    def _call_agent_b(self, code: str, distilled: str, target: str) -> dict:
        target_content = ""
        if target:
            target_path = resolve(target, str(self.session_dir))
            if target_path.exists():
                target_content = target_path.read_text()

        deps_content = self._augment_agent_context(
            target, self._read_dependencies(target), move_code=code)

        raw = self._call_llm("working", {
            "code": code,
            "distilled": distilled,
            "target": target,
            "target_content": target_content,
            "dep_content": deps_content
        }, code=code)
        env = self._parse_json(raw, f"Agent B ({code})")
        assert env.get("type") == code, \
            f"Expected type={code}, got {env.get('type')}"
        validate_b_output(env)
        self._log("agent_call", agent="B", move_code=code)
        return env

    # ── File I/O ─────────────────────────────────────────

    def _write_meta_comment(self, meta: dict, round_i: int):
        slug = f"round-{round_i:03d}"
        path = self.session_dir / "meta" / f"{slug}.md"
        comment = meta.get("comment", f"## [META] — Round {round_i}\n\n"
                           f">> {meta['action'].get('move_code', '?')}\n")
        # Inject timestamp into comment if missing
        if "—" not in comment[:80]:
            ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
            comment = comment.replace("## [META]", f"## [META] — {ts}")
        path.write_text(comment)
        self._log("file_write", path=str(path.relative_to(self.session_dir)),
                  agent="META")

    def _write_critique(self, env: dict, round_i: int):
        slug = self._slugify(env.get("title", f"critique-{round_i}"))
        path = self.session_dir / "critique" / f"{slug}.md"

        fm = {
            "type": "CRITIQUE",
            "critique_code": env["critique_code"],
            "title": env["title"],
            "target": env.get("target", ""),
            "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "round": round_i,
            "agent": "A"
        }
        self._write_markdown(path, fm, env["body"])
        self._log("file_write", path=str(path.relative_to(self.session_dir)),
                  agent="A")

    def _write_working(self, env: dict, round_i: int):
        t = env["type"].lower()
        slug = self._slugify(env.get("title", f"{t}-{round_i}"))
        path = self.session_dir / t / f"{slug}.md"

        fm = {
            "type": env["type"],
            "title": env["title"],
            "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "status": env.get("status", "∅"),
            "parent": env.get("parent"),
            "depends": [normalize_link(d) for d in env.get("depends", [])],
            "children": [],
            "round": round_i,
            "agent": "B"
        }
        self._write_markdown(path, fm, env["body"])
        self._log("file_write", path=str(path.relative_to(self.session_dir)),
                  agent="B")

    def _write_refine_record(self, env: dict, round_i: int):
        """Write a record of the REFINE operation."""
        slug = self._slugify(env.get("title", f"refine-{round_i}"))
        path = self.session_dir / "refine" / f"{slug}.md"

        fm = {
            "type": "REFINE",
            "title": env["title"],
            "target": env.get("target", ""),
            "trigger": env.get("trigger", ""),
            "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "round": round_i,
            "agent": "B"
        }
        self._write_markdown(path, fm, env["body"])
        self._log("file_write", path=str(path.relative_to(self.session_dir)),
                  agent="B")

    def _apply_refine(self, env: dict):
        """Apply REFINE changes to target file."""
        target = env.get("target", "")
        if not target:
            raise ValidationError("REFINE requires 'target'")
        target_path = resolve(target, str(self.session_dir))
        if not target_path.exists():
            raise FileNotFoundError(f"REFINE target not found: {target_path}")

        original = target_path.read_text()
        modified = original

        for ch in env.get("changes", []):
            loc = ch.get("location", "")
            action = ch.get("action", "")
            content = ch.get("content", "")

            if action == "insert":
                if loc in modified:
                    # Insert after the location paragraph
                    idx = modified.find(loc)
                    end_idx = idx + len(loc)
                    # Find end of line after loc
                    nl = modified.find("\n", end_idx)
                    if nl == -1:
                        nl = len(modified)
                    modified = (modified[:nl+1] + "\n" + content + "\n" +
                                modified[nl+1:])
                else:
                    # Append to end if location not found
                    modified += "\n" + content + "\n"

            elif action == "replace":
                if loc in modified:
                    modified = modified.replace(loc, content)
                else:
                    print(f"  ⚠ REFINE replace: location not found: {loc[:60]}...")

            elif action == "delete":
                if loc in modified:
                    modified = modified.replace(loc, "")
                else:
                    print(f"  ⚠ REFINE delete: location not found: {loc[:60]}...")

        target_path.write_text(modified)
        self._log("refine", target=target, trigger=env.get("trigger", ""))

    def _apply_status_updates(self, env: dict):
        """Apply status transitions signaled by Agent B."""
        for upd in env.get("status_updates", []):
            link = normalize_link(upd["target"])
            path = resolve(link, str(self.session_dir))

            if not path.exists():
                print(f"  ⚠ Status update target not found: {link}")
                continue

            raw = path.read_text()
            fm, body = parse_frontmatter(raw)

            current = fm.get("status", "∅")
            expected_old = upd.get("old", "")
            if current != expected_old:
                print(f"  ⚠ Status mismatch in {link}: "
                      f"expected {expected_old}, got {current}")
                # Proceed anyway — the status might have been updated by a
                # concurrent operation

            fm["status"] = upd["new"]
            self._write_markdown(path, fm, body)
            self._log("status_update", target=link,
                      old=upd.get("old", ""), new=upd.get("new", ""),
                      reason=upd.get("reason", ""))

    # ── Convergence ──────────────────────────────────────

    def _check_convergence(self, tree: dict, meta: dict) -> bool:
        direction = meta.get("judgment", {}).get("direction", "")

        if direction == "blocked":
            self.blocked_count += 1
            if self.blocked_count >= 3:
                self._log("convergence", reason="blocked_3x")
                return True
        else:
            self.blocked_count = 0

        # Check if any active items remain
        active = get_active_items(tree)
        if not active:
            self._log("convergence", reason="no_active_statuses")
            return True

        return False

    # ── Index Maintenance ────────────────────────────────

    def _update_index(self, tree: dict):
        """Auto-generate session/index.md with current tree + status summary."""
        active = get_active_items(tree)
        open_conj = get_open_conjectures(tree)

        lines = [
            f"# Session Index — {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')} UTC",
            "",
            f"**Active items:** {len(active)} (⏳ Open / ？ Review / 📌 Active)",
            f"**Open conjectures:** {len(open_conj)}",
            "",
            "## Dependency Tree",
            "",
            serialize_tree(tree),
            "",
            "## Active Items",
            "",
        ]

        for link in active:
            node = tree.get(link, {})
            status = node.get("status", "∅")
            lines.append(
                f"- {display_link(link)} ({node.get('type', '?')}) "
                f"— {node.get('title', '')[:80]} [{status}]"
            )

        if not active:
            lines.append("*(none)*")

        lines.append("")

        index_path = self.session_dir / "index.md"
        index_path.write_text("\n".join(lines))

    # ── LLM Call ─────────────────────────────────────────

    def _call_llm(self, role: str, context: dict, code: str = None) -> str:
        """Call the LLM with the appropriate role prompt.

        For 'meta' role: uses prompts/meta.md with system/user split.
        For 'critique' role: uses prompts/critique/{code}.md template.
        For 'working' role: uses prompts/working/{code}.md template.
        """
        if role == "meta":
            template = self.prompts["meta"]
            system = template["system"]
            user = template["user"]
        elif role == "critique":
            template = self.prompts["critique"].get(code, "")
            system = template
            user = ""
        elif role == "working":
            template = self.prompts["working"].get(code, "")
            system = template
            user = ""
        else:
            raise ValueError(f"Unknown role: {role}")

        # Format template variables
        taste_voice = self.taste.get("voice", "")
        system = system.replace("{taste_voice}", taste_voice)

        # Replace remaining template variables in both system and user
        for key, val in context.items():
            placeholder = "{" + key + "}"
            val_str = json.dumps(val) if isinstance(val, (dict, list)) else str(val)
            system = system.replace(placeholder, val_str)
            user = user.replace(placeholder, val_str)

        messages = [{"role": "system", "content": system}]
        if user.strip():
            messages.append({"role": "user", "content": user})

        # Determine if we should request JSON mode
        use_json = role in ("critique", "working")

        kwargs = dict(
            model=os.environ.get("ERM_MODEL", "deepseek-chat"),
            messages=messages,
            temperature=0.3
        )
        if use_json:
            kwargs["response_format"] = {"type": "json_object"}

        resp = self.client.chat.completions.create(**kwargs)
        return resp.choices[0].message.content

    # ── Helpers ──────────────────────────────────────────

    def _parse_json(self, raw: str, label: str) -> dict:
        """Parse LLM JSON output with error context."""
        try:
            return parse_json_response(raw)
        except ParseError as e:
            self._log("parse_error", label=label, error=str(e))
            raise

    def _deep_read(self, links: list[str]) -> dict:
        """Read full text of linked files for META context."""
        result = {}
        for link in links:
            path = resolve(link, str(self.session_dir))
            if path.exists():
                result[link] = path.read_text()
            else:
                result[link] = f"[MISSING: {link}]"
        return result

    def _read_dependencies(self, target: str) -> dict:
        """Read dependency files for Agent A/B context."""
        if not target:
            return {}
        target_path = resolve(target, str(self.session_dir))
        if not target_path.exists():
            return {}

        fm, _ = parse_frontmatter(target_path.read_text())
        deps = {}
        for d in fm.get("depends", []):
            dep_path = resolve(d, str(self.session_dir))
            if dep_path.exists():
                deps[d] = dep_path.read_text()
        return deps

    def _augment_agent_context(self, target: str, existing_deps: dict,
                               move_code: str = "") -> dict:
        """Augment Agent A/B context with structural dependencies from the tree.

        For PROOF/CITATION/GAP_SCAN/STRESS_TEST moves, automatically inject:
        - All DEFINITION nodes (the vocabulary)
        - All AXIOM nodes (the foundations)
        - Parent CONJECTURE chain (what's being proved)
        - Existing explicit depends
        """
        tree = build_tree(str(self.session_dir))
        deps = dict(existing_deps)  # copy

        # Always include all DEFINITION and AXIOM nodes (they define the language)
        for link, node in tree.items():
            if node.get("type") in ("DEFINITION", "AXIOM"):
                path = Path(node["_path"])
                if path.exists() and link not in deps:
                    deps[link] = path.read_text()

        # For PROOF: include parent CONJECTURE chain
        if move_code in ("PROOF", "GAP_SCAN", "STRESS_TEST", "CITATION",
                         "STEP_BACK", "RECOVER", "REFLECT"):
            if target and target in tree:
                parent = tree[target].get("parent")
                while parent and parent in tree:
                    if parent not in deps:
                        parent_path = Path(tree[parent]["_path"])
                        if parent_path.exists():
                            deps[parent] = parent_path.read_text()
                    parent = tree[parent].get("parent")

        return deps

    def _recent_moves(self, n: int) -> list[str]:
        """Return list of last N move codes with agent tag: 'B:PROOF', 'A:GAP_SCAN'."""
        moves = []
        # Scan events log for recent agent calls
        events_path = self.session_dir / ".erm" / "events.jsonl"
        if events_path.exists():
            lines = events_path.read_text().strip().split("\n")
            for line in reversed(lines):
                try:
                    ev = json.loads(line)
                    if ev.get("event") == "agent_call":
                        agent = ev.get("agent", "?")
                        code = ev.get("move_code") or ev.get("critique_code", "?")
                        moves.append(f"{agent}:{code}")
                        if len(moves) >= n:
                            break
                except (json.JSONDecodeError, KeyError):
                    continue
        return moves

    def _recent_meta_comments(self, n: int) -> str:
        """Return the last N META comments for strategic continuity."""
        meta_dir = self.session_dir / "meta"
        if not meta_dir.exists():
            return "(no previous META decisions)"
        files = sorted(meta_dir.glob("round-*.md"), reverse=True)
        comments = []
        for f in files[:n]:
            text = f.read_text().strip()
            if len(text) > 2000:
                text = text[:2000] + "\n... (truncated)"
            comments.append(f"--- {f.stem} ---\n{text}")
        return "\n\n".join(comments) if comments else "(no previous META decisions)"

    def _recent_blocks(self, n: int) -> dict:
        """Get n most recently modified content files for META context."""
        files = []
        for d in CONTENT_DIRS | {"critique", "meta"}:
            dpath = self.session_dir / d
            if dpath.exists():
                files.extend(dpath.glob("*.md"))

        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        result = {}
        for p in files[:n]:
            link = to_wikilink(p, str(self.session_dir))
            result[link] = p.read_text()
        return result

    def _write_markdown(self, path: Path, fm: dict, body: str):
        """Write a file with YAML frontmatter + Markdown body."""
        # Clean None values from fm
        fm_clean = {k: v for k, v in fm.items() if v is not None}
        yaml_str = yaml.dump(fm_clean, allow_unicode=True,
                             default_flow_style=False).strip()
        content = f"---\n{yaml_str}\n---\n\n{body}\n"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)

    def _log(self, event: str, **kwargs):
        """Append immutable event to .erm/events.jsonl."""
        entry = {"ts": datetime.now(timezone.utc).isoformat(),
                 "event": event, **kwargs}
        with open(self.events_path, "a") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    @staticmethod
    def _slugify(title: str) -> str:
        """Create a filesystem-safe slug from a title."""
        slug = re.sub(r'[^\w\s-]', '', title.lower()).strip()
        slug = re.sub(r'[-\s]+', '-', slug)
        return slug[:60]

    @staticmethod
    def _load_yaml(path: str) -> dict:
        with open(path) as f:
            return yaml.safe_load(f)

    @staticmethod
    def _load_prompts(prompts_dir: str) -> dict:
        """Load all prompt templates from the prompts/ directory."""
        prompts = {"critique": {}, "working": {}}

        # Load META prompt (split by ---USER--- marker)
        meta_path = Path(prompts_dir) / "meta.md"
        if meta_path.exists():
            raw = meta_path.read_text()
            parts = raw.split("---USER---")
            prompts["meta"] = {
                "system": parts[0].strip(),
                "user": parts[1].strip() if len(parts) > 1 else ""
            }

        # Load critique prompts
        critique_dir = Path(prompts_dir) / "critique"
        if critique_dir.exists():
            for p in critique_dir.glob("*.md"):
                code = p.stem.upper()
                prompts["critique"][code] = p.read_text()

        # Load working prompts
        working_dir = Path(prompts_dir) / "working"
        if working_dir.exists():
            for p in working_dir.glob("*.md"):
                code = p.stem.upper()
                prompts["working"][code] = p.read_text()

        return prompts


def _seed_vault(session: Path, move_type: str, text: str):
    """Create a seed file in the vault before starting the controller.

    move_type: 'question', 'idea', 'motivation', or 'conjecture'
    text: one-line prompt for Agent B to expand into a full move block
    """
    from datetime import datetime, timezone

    status_map = {
        "question": "review",
        "idea": "open",
        "motivation": "active",
        "conjecture": "open",
    }
    marker_map = {
        "question": "？ (Under Review)",
        "idea": "⏳ (Open)",
        "motivation": "📌 (Active)",
        "conjecture": "⏳ (Open)",
    }
    type_upper = move_type.upper()
    status = status_map.get(move_type, "review")
    marker = marker_map.get(move_type, "？ (Under Review)")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")

    slug = f"seed-{move_type}"
    path = session / move_type / f"{slug}.md"

    fm = {
        "type": type_upper,
        "title": text[:80],
        "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "status": status,
        "depends": [],
        "children": [],
        "round": 0,
        "agent": "human",
    }
    body = f"## [{type_upper}] {text[:80]} — {now} {marker}\n\n{text}\n\n---\n"

    yaml_str = yaml.dump({k: v for k, v in fm.items() if v is not None},
                         allow_unicode=True, default_flow_style=False).strip()
    content = f"---\n{yaml_str}\n---\n\n{body}\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    print(f"  Seeded: {move_type}/{slug}.md — {text[:60]}...")


def main():
    parser = argparse.ArgumentParser(
        description="ERM v2 — Euclidean Reasoning Machine Controller")
    parser.add_argument("session_dir", help="Path to session vault directory")
    parser.add_argument("--max-rounds", type=int, default=1,
                        help="Number of autonomous rounds (default: 1)")
    parser.add_argument("--taste", dest="taste_path",
                        help="Path to custom TASTE.yaml")
    parser.add_argument("--prompts", dest="prompts_dir",
                        help="Path to custom prompts directory")
    parser.add_argument("--question", dest="seed_question",
                        help="Seed the session with a QUESTION (one-line prompt)")
    parser.add_argument("--idea", dest="seed_idea",
                        help="Seed the session with an IDEA (one-line prompt)")
    parser.add_argument("--motivation", dest="seed_motivation",
                        help="Seed the session with a MOTIVATION (one-line prompt)")
    parser.add_argument("--conjecture", dest="seed_conjecture",
                        help="Seed the session with a CONJECTURE (one-line prompt)")
    args = parser.parse_args()

    # Validate session_dir
    session = Path(args.session_dir)
    if not session.exists():
        print(f"Creating new session vault: {session}")
        session.mkdir(parents=True, exist_ok=True)
    for d in CONTENT_DIRS | META_DIRS:
        (session / d).mkdir(parents=True, exist_ok=True)

    # Seed initial content if requested
    for move_type, text in [
        ("question", args.seed_question),
        ("idea", args.seed_idea),
        ("motivation", args.seed_motivation),
        ("conjecture", args.seed_conjecture),
    ]:
        if text:
            _seed_vault(session, move_type, text)

    controller = ERMController(
        str(session.resolve()),
        taste_path=args.taste_path,
        prompts_dir=args.prompts_dir
    )
    controller.run(max_rounds=args.max_rounds)


if __name__ == "__main__":
    main()
