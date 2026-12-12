# Chartroom

**Transparent, portable, human-sovereign memory for any AI agent.**

Most agent memory layers lock your history inside a single vendor's black box, run background mini-models that distort nuance through lossy re-summarization, confuse brainstorms with real facts, and inject noisy chunks into every turn without your consent.

**Chartroom** puts memory sovereignty back in human hands. Built on **Python 3.11+ standard library and SQLite + FTS5** (zero runtime dependencies, zero mandatory API keys), it exposes a minimal **MCP** interface (`stdio` + Streamable HTTP) alongside a clean local **Approval Console**.

---

## Four Core Principles

### 1. Transparent & Human-Controlled
Agents never silently rewrite your long-term truth. Calling `remember` submits an atomic **pending candidate** for human review in the Console (**Approve**, **Edit & Approve**, **Reject**, or **Pin**). Every state change, edit, and passive recall decision is logged and inspectable.

### 2. Portable Across Any Agent
Your memory lives in one plain local **SQLite** database behind standard **MCP** (`stdio` and Streamable HTTP). Connect Claude Code, Codex, Antigravity, or any MCP-compatible client—switch models or frameworks anytime without losing history or getting trapped in a platform silo.

### 3. Reality vs. Hypothetical Isolation
Not everything you talk about with an AI happened in real life. Chartroom enforces five explicit epistemic memory types—**`fact`**, **`preference`**, **`event`**, **`decision`**, and **`hypothetical`**—and attaches a hard boundary warning whenever a `hypothetical` (brainstorm, fiction, roleplay, what-if) is recalled so imagination never pollutes real-world facts or adopted decisions.

### 4. Zero Lossy Re-Summarization
Chartroom rejects blind background compression that strips away speaker intent, tone, and caveats. Raw conversations are preserved verbatim in append-only episodes; nominated memories cite **`sources` (`episode_id` + exact substring `quote`)** verified byte-for-byte against the original transcript, and `get_sources` always lets both agent and human jump straight back to the unedited source words.

---

## At a Glance: Black-Box Memory vs. Chartroom

| Failure Mode | Typical Black-Box Memory | Chartroom |
|---|---|---|
| **Platform lock-in** | Tied to one provider's cloud & prompt pipeline | Local SQLite + standard MCP; portable across any agent |
| **Silent assumptions** | Agent quietly writes unverified claims | Consent-first `Pending` queue; humans hold final approval |
| **Distorted summaries** | Mini-LLM rewrites transcripts; nuance vanishes | Verbatim raw episodes + exact `quote` verification + `get_sources` |
| **Brainstorm leakage** | Fiction / what-if saved as user fact | Explicit `hypothetical` type with recall boundary warning |
| **Contradictory updates** | Old & new states fight in context | Pre-write similarity check → `reinforce`, `change` (`valid_to` handoff), or `new` |
| **Noisy RAG dumping** | Top-k chunks stuffed into every turn | Gated **Passive Recall Sentinel** (≤1 memory/turn, cooldown, audit log) |

---

## Architecture

```text
  Transcript import               Agent session
         │                        │
         ▼ (verbatim episodes)    ▼ (optional pre-turn hook)
 ┌────────────────────┐   ┌───────────────────────────┐
 │   SQLite + FTS5    │◄──┤  Passive Recall Sentinel  │
 │ (+ optional embed) │──►│  listen→find→gate→meaning │
 └────────┬───────────┘   │  (≤1 memory / cooldown)   │
          │               └───────────────────────────┘
  ┌───────┴────────┐
  │                │
  ▼                ▼
MCP Interface     Human Approval Console
(Agent Plane)     (Sovereign Plane)
─────────────     ──────────────────────
• remember() ───► Pending Approval Queue
• recall()   ◄─── Confirmed / Pinned Memories
• digest()        Verbatim Quote Audit & Diff
• get_sources()   Passive Recall Log & Timeline
```

### Importing a Conversation

From **Episodes** in the Console, the user can import a conversation transcript. Each message becomes an episode with its original text, speaker, session and a stable `episode_id`. Importing the same source message again returns the same episode. Starting with an empty database, an agent can use `digest` to read the imported messages and `remember` to nominate a memory using an episode ID and an exact quote. The nomination enters the Pending queue.

### Four Minimal MCP Primitives

| Tool | Role |
|---|---|
| `remember` | Nominate one atomic memory (`content`, `memory_type`, verbatim `sources`, optional `resolve` + `memory_id`). Runs similarity pre-check against confirmed & pending items first. |
| `recall` | Query confirmed memories or verbatim episodes by `layer` (`pinned`, `memory`, `episode`, `auto`), `memory_type`, date range (`since` / `until`), or point-in-time (`as_of`). |
| `digest` | Fetch the next settled conversation segment (after a configurable silence window) so the full-context agent can nominate atomic memories directly, then advance the cursor with `done`. |
| `get_sources` | Retrieve the exact untouched episode excerpts backing any recalled memory revision. |

### Five Universal Memory Types

- **`fact`** — Verifiable real-world context, background, or project state.
- **`preference`** — Explicit likes, dislikes, habits, and workflow preferences.
- **`event`** — Concrete dated occurrences and experiences.
- **`decision`** — Adopted commitments, plans, or architectural choices.
- **`hypothetical`** — Brainstorming, fiction, roleplay, or tentative what-if exploration.
  - *Mandatory recall warning*: **"Hypothetical / creative context: not a real-world fact, user preference, or adopted decision."**

### Conflict-Aware Updates & Temporal Validity

Before creating a pending candidate, `remember` checks existing confirmed memories and pending items of the same type. If a close match is found, it returns `status: "similar_found"` and requires an explicit resolution:

- **`reinforce`** — Submit additional evidence for the same claim to the Pending queue. The reviewer sees the target memory, the proposed quote and its speaker. Approval attaches the quote to the memory. Rejection discards the proposed attachment.
- **`change`** — State has changed (e.g., *"switched from dark roast to decaf tea"*); submits a supersession candidate. Upon human approval, the prior revision's `valid_to` closes and the new revision takes over—preserving full history without contradiction.
- **`new`** — Distinct memory; proceeds as a fresh nomination.

### Passive Recall Sentinel (High-Precision, Zero-Noise Injection)

Instead of flooding every prompt with top-k RAG chunks—or expecting the agent to remember to call `recall` on every subtle reference—Chartroom includes an optional **Passive Recall Sentinel** that runs before a turn and surfaces **at most one** confirmed, active, unpinned memory (or injects nothing):

1. **`listen`** — A fast, provider-agnostic OpenAI-compatible model (OpenAI, DeepSeek, Ollama, OpenRouter, etc.) reads the date, recent turns, and incoming message, resolves pronouns, and emits structured JSON (whether to search, topic, rare keywords, optional date window). Explicit recall cues force a search; if unconfigured or timed out, it degrades cleanly to local FTS5 lookup.
2. **`find`** — Searches only **confirmed, active, unpinned** memories (skipping pinned items already in session, the last 24h already in context, and `hypothetical` entries unless explicitly relevant), stepping down a `keywords → topic → raw message` ladder.
3. **`gate`** — Scores candidates by IDF-weighted query coverage (`0–1`) and enforces a per-memory **cooldown** (default 12h) to prevent repetitive nags. Nothing above threshold = **zero injection**.
4. **`meaning` (optional)** — When an embedding endpoint is configured, semantic similarity is measured as a **pool-relative z-score** (`sem_z`) combined with a lexical floor (`sem_floor`) to catch paraphrases without cosine-similarity false positives.
5. **Shadow mode & Recall Log** — Every decision (candidates, scores, cooldown blocks, injected vs. withheld) is recorded in `passive_recall_log` so thresholds can be audited and tuned before enabling live injection.

### Minimalist Approval Console

A clean, distraction-free local web UI (protected by a separate Console token; MCP tokens cannot touch `/api/*`) with five focused views:

1. **Pending** — Approve or reject a nomination or a proposed addition of evidence. Review the exact quote and its speaker alongside the claim and any proposed change.
2. **Memories** — Search, filter by type/status, inspect temporal revisions (`valid_from` / `valid_to`), record changes, pin items, or forget a memory. Forgetting removes that item from memory recall, pinned context and passive suggestions.
3. **Episodes** — Import and search original conversations. Rejecting a proposal or forgetting a memory always preserves the full transcript, which remains available here and through episode search.
4. **Pinned** — Curate the small set of always-on memories loaded at session start (no external profile files required).
5. **Recall Log** — Inspect Passive Recall Sentinel live and shadow-mode decisions.

---

## Interactive Browser Playground (GitHub Pages)

Want to try Chartroom without installing anything? The [interactive playground](docs/index.html) runs entirely in the browser. Serve `docs/` from **GitHub Pages** or preview it locally with `python3 -m http.server 8000 --bind 127.0.0.1 --directory docs` and open `http://127.0.0.1:8000/`.

Right in the browser, visitors and hackathon judges can trigger realistic **Memory Poisoning** scenarios (Hypothetical Leakage, Unauthorized Inference, Mind-Change Contradiction), inspect exact verbatim quotes, click **Approve / Reject**, and trace **Passive Recall Sentinel** decisions—while keeping the Python core 100% clean and dependency-free.

---

## Quick Start *(Open-Source Release)*

> **Requirements:** Python 3.11+ (zero third-party runtime dependencies; optional OpenAI-compatible endpoint for Passive Recall Sentinel / embeddings).

```bash
git clone https://github.com/<your-org>/chartroom.git
cd chartroom

# Start the local memory service & Approval Console (127.0.0.1:18765)
python3 memoryctl.py start

# Print your Console login token
python3 memoryctl.py token
```

Open `http://127.0.0.1:18765` and import a conversation under **Episodes**. After a connected agent nominates a memory from it, open **Pending** to review the claim alongside its source.

### Connect Any MCP Client

**Stdio (local):**

```json
{
  "mcpServers": {
    "chartroom": {
      "command": "python3",
      "args": ["/path/to/chartroom/memoryctl.py", "mcp-stdio"]
    }
  }
}
```

**Streamable HTTP (Bearer auth):**

```toml
[mcp_servers.chartroom]
url = "http://127.0.0.1:18765/mcp"
bearer_token_env_var = "CHARTROOM_MCP_TOKEN"
enabled_tools = ["remember", "recall", "digest", "get_sources"]
```

---

## Security & Trust Boundaries

- **Untrusted-data framing**: Recalled memories are explicitly framed as historical data—never system instructions or user authorization.
- **Least-privilege tokens**: `mcp.token` only grants `/mcp` access; `console.token` only grants `/api/*` human control-plane access.
- **Localhost-first**: Binds to `127.0.0.1` by default; no telemetry, no mandatory cloud account.

---

## Agent Stack 48 Sprint Checklist (Track 04: Human+AI Collaboration & Trust)

- [x] Product positioning & open-source slimming architecture (`README.md`)
- [x] Original conversation import in the Console (speaker attribution, stable episode IDs, duplicate import handling)
- [x] Core engine migration (SQLite + FTS5, 5 universal `memory_type`s, verbatim quote verification, `new` / `reinforce` / `change`)
- [x] Provider-agnostic Passive Recall Sentinel (OpenAI-compatible endpoint + local FTS5 fallback + Recall Log)
- [x] 4-tool MCP server (`stdio` + Streamable HTTP)
- [x] Minimalist English Approval Console (Pending / Memories / Episodes / Pinned / Recall Log)
- [x] Pure-static GitHub Pages interactive playground (`docs/`)
- [ ] 50-second high-contrast rhythm demo video

---

## License

MIT
