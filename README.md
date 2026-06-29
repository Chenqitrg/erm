# ERM — Euclidean Reasoning Machine

**v0.1.0** — a three-brain AI architecture for structured abstract reasoning.

ERM is an experiment: can three LLM agents (META, Critic A, Executor B) run an autonomous mathematical reasoning loop over a multi-file vault of definitions, conjectures, and proofs? It doesn't do math — it *narrates* mathematical reasoning in a structured format, catching its own gaps and contradictions along the way.

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Tests](https://img.shields.io/badge/tests-46%2F46%20passing-brightgreen.svg)](test/)

## How it works

```
                       ┌──────────────────────┐
                       │   Prefrontal META     │
                       │   (Judgment / Filter) │
                       │   1 decision/round    │
                       └──────┬───┬────────────┘
                              │   │
         B's raw output ─────┘   └── A's raw critique
         (never seen by A)         (never seen by B)
                              │   │
             ┌────────────────┘   └────────────────┐
             ▼                                     ▼
   ┌─────────────────┐                   ┌─────────────────┐
   │  Left Brain B    │                   │  Right Brain A   │
   │  Working moves   │                   │  Critique moves  │
   │  (12 moves)      │                   │  (8 moves)       │
   └─────────────────┘                   └─────────────────┘
```

- **META** (strategist) skims the dependency tree, picks a target and a move, and dispatches to A or B. It sees its own previous decisions for strategic continuity.
- **Agent B** (executor) produces formal reasoning blocks: axioms, definitions, conjectures, proofs, theorems.
- **Agent A** (critic) performs adversarial review: gap scans, stress tests, consistency checks, motivation alignment.

A **signal firewall** (enforced by the Python controller) ensures A and B never see each other's raw output — all cross-agent influence is mediated by META's distilled instruction.

## Quick start

```bash
# Install
pip install -e .

# Set your DeepSeek API key (or any OpenAI-compatible endpoint)
export DEEPSEEK_API_KEY="sk-..."
export ERM_MODEL="deepseek-v4-flash"

# Run a single round
python controller.py session/

# Seed with a question and run 10 autonomous rounds
python controller.py --max-rounds 10 \
  --question "What is the connection between CFT and number theory?" \
  session/

# Run the test suite
python -m pytest test/ -v
```

## What it produces

Each round writes to a **multi-file vault** under `session/`:

```
session/
├── index.md              # auto-generated tree + status summary
├── question/             # open questions
├── conjecture/           # ⏳ falsifiable claims
├── proof/                # proofs (update conjecture status)
├── definition/           # precise concept definitions
├── theorem/              # ✅ milestone results
├── idea/                 # 💤 vague intuitions
├── motivation/           # 📌 direction steering
├── axiom/                # ✅ foundational truths
├── citation/             # imported external theorems
├── example/              # concrete instances
├── computation/          # explicit calculations
├── critique/             # Agent A adversarial review
├── meta/                 # META decision log
└── .erm/events.jsonl    # immutable audit log
```

Every file has YAML frontmatter with `type`, `status`, `parent`, `depends`, `children` — forming a dependency graph the controller walks to build context for each agent.

## What works (v0.1.0)

- Three-brain loop: META → A/B → file write → repeat
- 20 move codes (12 working + 8 critique)
- Tree-based context injection: Agent B sees all definitions/axioms + parent chain when proving
- META strategy continuity: sees its own last 5 decisions
- Critique quota enforcement: forces Agent A review after 3+ consecutive B moves
- YAML frontmatter vault with `[[wikilinks]]`
- Immutable `.erm/events.jsonl` audit log
- 46 tests, all passing

## What doesn't work yet

- **No mathematical verification.** ERM produces *narrative* proofs, not machine-checked ones. A "proof" is correct only if the LLM happened to get it right.
- **Context window saturation.** After ~30 rounds, META's strategy log + tree + recent blocks can overflow the LLM context. No automatic summarization yet.
- **REFINE is rudimentary.** Insert/replace/delete work on string matching — fragile when the target file has been edited.
- **Single LLM provider.** Hardcoded to OpenAI-compatible API. Ollama/local models untested.
- **No concurrent rounds.** Single-threaded Python loop. Could fan out A and B in parallel.
- **Status updates fragile.** Depends on Agent B correctly formatting `[[link]]: old -> new` annotations.

## Design

See [docs/superpowers/specs/2026-06-29-erm-v2-hardcore-controller.md](docs/superpowers/specs/2026-06-29-erm-v2-hardcore-controller.md) for the full architecture spec.

Key design decisions:
- **Append-only vault with immutability log.** Files are the source of truth; `.erm/events.jsonl` is the audit trail.
- **Wikilink system.** `conjecture/foo` internally, `[[conjecture/foo]]` in Markdown. `normalize_link()` at every ingestion boundary.
- **Machine status codes.** `open`/`resolved`/`disproved`/`review`/`active`/`satisfied`/`shelved`/`∅` — emoji display derived, not stored.
- **Pure parser functions.** All `lib/parser.py` functions are `str → data`, no side effects. Regex quarantined.

## Why "Euclidean"?

The name isn't about geometry — it's about Euclid's *Elements*: start from axioms and definitions, build theorems through proof, all in a self-contained system. ERM automates that narrative structure, not the math itself.

## License

MIT
