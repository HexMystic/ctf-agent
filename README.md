# CTF Agent

Autonomous CTF (Capture The Flag) solver powered by a cascade of AI models in isolated Docker sandboxes. Runs a **coordinator LLM** that manages the competition while **solver swarms** attack individual challenges one model at a time — escalating only when needed to conserve API quota.

## How It Works

A **coordinator** LLM monitors CTFd for new challenges and spawns solver swarms. Each swarm tries models **sequentially** (quota-efficient by default) or **in parallel** (`--parallel-models`). The first model to find the flag wins; the rest are cancelled.

```
                    +-----------------+
                    |  CTFd Platform  |
                    +--------+--------+
                             |
                    +--------v--------+
                    |  Poller (5s)    |
                    +--------+--------+
                             |
                    +--------v--------+
                    | Coordinator LLM |
                    | (Codex/Claude)  |
                    +--------+--------+
                             |
          +------------------+------------------+
          |                  |                  |
 +--------v--------+ +------v---------+ +------v---------+
 | Swarm:          | | Swarm:         | | Swarm:         |
 | challenge-1     | | challenge-2    | | challenge-N    |
 |                 | |                | |                |
 | GPT-5.4    (1)  | | GPT-5.4   (1)  | |                |
 | GPT-5.4-mini(2) | | GPT-5.4-mini(2)| |     ...        |
 | GPT-5.3-codex(3)| | GPT-5.3-codex  | |                |
 | Claude Sonnet(4)| | Claude Sonnet  | |                |
 +--------+--------+ +--------+-------+ +----------------+
          |                   |
 +--------v--------+ +-------v--------+
 | Docker Sandbox  | | Docker Sandbox |
 | (isolated)      | | (isolated)     |
 | pwntools, r2,   | | pwntools, r2,  |
 | gdb, python...  | | gdb, python... |
 +-----------------+ +----------------+
```

Each solver runs in an isolated Docker container. The cascade order: **GPT-5.4 → GPT-5.4-mini → GPT-5.3-codex → Claude Sonnet 4.6** (fallback only).

## Quick Start

```bash
# Install
uv sync

# Build sandbox image
docker build -f sandbox/Dockerfile.sandbox -t ctf-sandbox .

# Configure credentials
cp .env.example .env
# Edit .env with your API keys and CTFd token

# Solve a single challenge (flags written to flags.txt, write-up to writeups/)
uv run ctf-solve --challenge challenges/my-challenge -v

# Run against a full CTFd instance (auto-spawn on new challenges)
uv run ctf-solve \
  --ctfd-url https://ctf.example.com \
  --ctfd-token ctfd_your_token \
  --challenges-dir challenges \
  --max-challenges 8 \
  -v

# Auto-submit flags to CTFd (default is write-up only)
uv run ctf-solve --challenge challenges/my-challenge --submit
```

## Coordinator Backends

```bash
# Codex coordinator — GPT-5.4 via JSON-RPC (default)
uv run ctf-solve --coordinator codex ...

# Claude SDK coordinator
uv run ctf-solve --coordinator claude ...
```

## Solver Models

Default cascade order (configurable in `backend/models.py`):

| # | Model | Provider | Notes |
|---|-------|----------|-------|
| 1 | GPT-5.4 | Codex | Primary — best overall solver |
| 2 | GPT-5.4-mini | Codex | Faster, good for easier challenges |
| 3 | GPT-5.3-codex | Codex | Reasoning model (`xhigh` effort) |
| 4 | Claude Sonnet 4.6 | Claude SDK | Last resort fallback |

Models are tried **one at a time**. Pass `--parallel-models` to race all simultaneously (quota-intensive).

## Output

Every solved challenge produces two files automatically:

- `flags.txt` — all flags in one file, one line per challenge
- `writeups/{challenge-name}.md` — full write-up with approach, commands, and solution walkthrough

Both are gitignored so competition results never get accidentally committed.

## Sandbox Tooling

Each solver gets an isolated Docker container pre-loaded with CTF tools:

| Category | Tools |
|----------|-------|
| **Binary** | radare2, GDB, objdump, binwalk, strings, readelf |
| **Pwn** | pwntools, ROPgadget, angr, unicorn, capstone |
| **Crypto** | SageMath, RsaCtfTool, z3, gmpy2, pycryptodome, cado-nfs |
| **Forensics** | volatility3, Sleuthkit (mmls/fls/icat), foremost, exiftool |
| **Stego** | steghide, stegseek, zsteg, ImageMagick, tesseract OCR |
| **Web** | curl, nmap, Python requests, flask |
| **Misc** | ffmpeg, sox, Pillow, numpy, scipy, PyTorch, podman |

## Features

- **Sequential cascade** — try models one at a time to conserve free Codex quota
- **Parallel mode** — `--parallel-models` to race all models simultaneously
- **Auto-spawn** — new challenges detected and attacked automatically via CTFd poller
- **Coordinator LLM** — reads solver traces, crafts targeted technical guidance
- **Cross-solver insights** — findings shared between models via message bus
- **Quota warnings** — prominent alert when Codex quota is exhausted (sign in to new account)
- **Attempt guard** — never exhausts all CTFd submission attempts; keeps spare attempts reserved
- **Write-up generator** — automatic markdown write-ups from solver traces (no AI call, <1s)
- **Docker sandboxes** — isolated containers with full CTF tooling, configurable CPU/memory
- **Operator messaging** — send hints to running solvers mid-competition via `ctf-msg`

## Configuration

Copy `.env.example` to `.env` and fill in your keys:

```env
CTFD_URL=https://ctf.example.com
CTFD_TOKEN=ctfd_your_token
ANTHROPIC_API_KEY=sk-ant-...
OPENAI_API_KEY=sk-...
GEMINI_API_KEY=...
```

All settings can also be passed as environment variables or CLI flags.

| CLI Flag | Default | Description |
|----------|---------|-------------|
| `--max-challenges` | 8 | Max challenges solved concurrently |
| `--nano-cpus` | 4000000000 | CPU limit per container (nanocpus) |
| `--parallel-models` | off | Race all models simultaneously |
| `--submit` | off | Auto-submit flags to CTFd |
| `--coordinator` | codex | Coordinator backend (codex/claude) |
| `-v` | off | Verbose logging |

## Requirements

- Python 3.14+
- Docker
- `codex` CLI (for Codex solver/coordinator)
- `claude` CLI (for Claude SDK solver/coordinator)
- API keys for at least one provider (Anthropic, OpenAI, Google) — or free Codex/Claude subscriptions
