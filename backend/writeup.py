"""Write-up and flag file generator.

Reads a solver's JSONL trace and produces:
  - writeups/{challenge_name}.md  — full write-up in 5-section format
  - flags.txt                     — one line per solved challenge (append-only)
  - writeups/README.md            — index table of all write-ups
"""

from __future__ import annotations

import json
import re
from pathlib import Path


# ---------------------------------------------------------------------------
# Trace parsing helpers
# ---------------------------------------------------------------------------

def _load_events(trace_path: str) -> list[dict]:
    events: list[dict] = []
    try:
        for line in Path(trace_path).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    except (OSError, FileNotFoundError):
        pass
    return events


def _extract_bash_commands(events: list[dict]) -> list[str]:
    seen: set[str] = set()
    commands: list[str] = []
    for e in events:
        if e.get("type") != "tool_call":
            continue
        if e.get("tool", "").lower() not in ("bash",):
            continue
        try:
            raw = e.get("args", "{}")
            args = json.loads(raw) if isinstance(raw, str) else raw
            cmd = (args.get("command") or "").strip()
        except (json.JSONDecodeError, AttributeError):
            continue
        if not cmd or cmd in seen:
            continue
        # Skip trivial / noisy commands
        if re.match(r"^(echo|sleep|pwd|whoami|ls\s*$)", cmd):
            continue
        seen.add(cmd)
        commands.append(cmd)
    return commands


def _extract_tool_sequence(events: list[dict]) -> list[str]:
    seen: set[str] = set()
    seq: list[str] = []
    for e in events:
        if e.get("type") != "tool_call":
            continue
        tool = e.get("tool", "")
        if tool and tool not in seen:
            seen.add(tool)
            seq.append(tool)
    return seq


def _extract_findings(events: list[dict]) -> list[str]:
    findings: list[str] = []
    for e in events:
        if e.get("type") != "model_response":
            continue
        text = (e.get("text") or "").strip()
        if not text or len(text) < 20:
            continue
        if text.startswith(("{", "[")):
            continue
        if re.match(r"^(continue|solving|try|attempt)\b", text, re.IGNORECASE):
            continue
        findings.append(text[:300])
    # Deduplicate while preserving order
    seen: set[str] = set()
    unique: list[str] = []
    for f in findings:
        key = f[:80]
        if key not in seen:
            seen.add(key)
            unique.append(f)
    return unique[:8]


def _infer_approach(commands: list[str], category: str) -> str:
    cat = category.lower()
    parts: list[str] = []

    has_pwntools = any(k in c for k in ("pwntools", "from pwn", "pwn.") for c in commands)
    has_ghidra   = any(k in c for k in ("ghidra", "pyghidra", "radare") for c in commands)
    has_crypto   = any(k in c for k in ("rsa", "aes", "base64", "openssl", "sage", "gmpy") for c in commands)
    has_web      = any(k in c for k in ("curl", "requests", "http", "sql", "burp") for c in commands)
    has_steg     = any(k in c for k in ("steghide", "zsteg", "exiftool", "strings") for c in commands)

    if has_pwntools or "pwn" in cat:
        parts.append("Binary exploitation using pwntools")
    if has_ghidra or "rev" in cat or cat in ("re",):
        parts.append("Reverse engineering with Ghidra/radare2")
    if has_crypto or "crypto" in cat:
        parts.append("Cryptographic analysis")
    if has_web or "web" in cat:
        parts.append("Web exploitation")
    if has_steg or "steg" in cat or "misc" in cat:
        parts.append("Steganography / file analysis")

    return ". ".join(parts) + "." if parts else "Manual analysis and tool-assisted enumeration."


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def generate_writeup(
    challenge_name: str,
    category: str,
    flag: str,
    trace_path: str,
    out_dir: str = "writeups",
) -> str:
    """Generate a write-up markdown file from a solver trace.

    Returns the path to the written file.
    """
    events   = _load_events(trace_path)
    commands = _extract_bash_commands(events)
    tools    = _extract_tool_sequence(events)
    findings = _extract_findings(events)
    approach = _infer_approach(commands, category)

    # Initial observations — top 3 findings
    obs_lines = [f"- {f}" for f in findings[:3]] or ["- Enumerated challenge files and service endpoints."]
    initial_observations = "\n".join(obs_lines)

    # Approach section
    approach_text = approach
    if commands[:3]:
        approach_text += "\n\nFirst steps:\n" + "\n".join(f"- `{c[:120]}`" for c in commands[:3])

    tools_list = ", ".join(tools) if tools else "bash"

    # Commands block
    if commands:
        commands_block = "```bash\n" + "\n".join(commands[:15]) + "\n```"
    else:
        commands_block = "_No commands recorded._"

    # Solution walkthrough — remaining findings
    walkthrough_items = [f"{i}. {f}" for i, f in enumerate(findings[3:7], start=1)]
    walkthrough = "\n".join(walkthrough_items) or "1. Analysis led directly to the flag."

    doc = f"""# {challenge_name} — {category}

## Initial Observations
{initial_observations}

## Approach & Methodology
{approach_text}

**Tools used (in order):** {tools_list}

## Tools & Commands Used
{commands_block}

## Solution Walkthrough
{walkthrough}

## Flag
`{flag}`
"""

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^\w\-]", "_", challenge_name)
    file_path = out_path / f"{safe}.md"
    file_path.write_text(doc, encoding="utf-8")
    return str(file_path)


def append_flag(flags_file: str, challenge_name: str, category: str, flag: str) -> None:
    """Append one line to the shared flags file (creates it if missing)."""
    line = f"[{challenge_name}] ({category}) — {flag}\n"
    with open(flags_file, "a", encoding="utf-8") as fh:
        fh.write(line)


def update_index(writeup_dir: str = "writeups") -> None:
    """Regenerate writeups/README.md as a table of all solved challenges."""
    base = Path(writeup_dir)
    if not base.exists():
        return

    rows: list[tuple[str, str, str]] = []
    for md in sorted(base.glob("*.md")):
        if md.name == "README.md":
            continue
        text = md.read_text(encoding="utf-8")
        # Extract challenge name and category from first heading: # Name — Category
        m = re.match(r"#\s+(.+?)\s+—\s+(.+)", text)
        name = m.group(1).strip() if m else md.stem.replace("_", " ")
        cat  = m.group(2).strip() if m else ""
        # Extract flag
        flag_m = re.search(r"## Flag\s+`([^`]+)`", text)
        flag = flag_m.group(1) if flag_m else ""
        rows.append((name, cat, flag, md.name))  # type: ignore[arg-type]

    if not rows:
        return

    lines = [
        "# CTF Write-ups\n",
        "| Challenge | Category | Flag |",
        "| --- | --- | --- |",
    ]
    for name, cat, flag, filename in rows:  # type: ignore[misc]
        lines.append(f"| [{name}]({filename}) | {cat} | `{flag}` |")

    (base / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
