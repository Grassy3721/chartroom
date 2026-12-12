<p align="center">
  <a href="https://grassy3721.github.io/chartroom/">
    <img src="assets/banner.svg" alt="Chartroom — You decide what AI remembers" width="100%">
  </a>
</p>

<p align="center">
  <a href="https://grassy3721.github.io/chartroom/"><img src="https://img.shields.io/badge/Live_Playground-Try_in_Browser-2B95F6?style=for-the-badge&logo=githubpages&logoColor=white" alt="Live Interactive Playground"></a>
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/Dependencies-Zero-10B981?style=for-the-badge" alt="Zero Dependencies">
  <img src="https://img.shields.io/badge/Storage-SQLite_%2B_FTS5-0F4C81?style=for-the-badge&logo=sqlite&logoColor=white" alt="SQLite + FTS5">
  <img src="https://img.shields.io/badge/MCP-stdio_%26_HTTP-6366F1?style=for-the-badge" alt="MCP stdio and Streamable HTTP">
  <img src="https://img.shields.io/badge/Tests-51_Passing-0EA5E9?style=for-the-badge" alt="51 Tests Passing">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-F59E0B?style=for-the-badge" alt="MIT License"></a>
</p>

<p align="center">
  <a href="https://grassy3721.github.io/chartroom/"><strong>Live Playground</strong></a> ·
  <a href="#visual-tour"><strong>Visual Tour</strong></a> ·
  <a href="#architecture"><strong>Architecture</strong></a> ·
  <a href="#four-minimal-mcp-primitives"><strong>MCP Tools</strong></a> ·
  <a href="#passive-recall-sentinel"><strong>Sentinel</strong></a> ·
  <a href="#quick-start"><strong>Quick Start</strong></a> ·
  <a href="#security--trust-boundaries"><strong>Security</strong></a>
</p>

---

Most agent memory layers lock your history inside a single vendor's black box, run background mini-models that distort nuance through lossy re-summarization, confuse brainstorms with real facts, and dump noisy RAG chunks into every turn without your consent.

**Chartroom** puts memory sovereignty back in human hands. Built strictly on **Python 3.11+ standard library and SQLite + FTS5** (zero runtime dependencies, zero mandatory API keys), it exposes a minimal **MCP** interface (`stdio` + Streamable HTTP) alongside a calm, sunlit local **Approval Console**.

---

## Visual Tour

### Try the Interactive Browser Playground — No Install Required

> **[Launch the Live Playground →](https://grassy3721.github.io/chartroom/)**
> Trigger three realistic **Memory Poisoning** scenarios (Hypothetical Leakage, Unauthorized Inference, Mind-Change Contradiction), approve or reject nominations, toggle **Recall off**, and test the **Passive Recall Sentinel** live in your browser.

<p align="center">
  <a href="https://grassy3721.github.io/chartroom/">
    <img src="assets/playground-lab.png" alt="Chartroom Interactive Browser Playground" width="96%">
  </a>
</p>

### Local Approval Console

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="assets/console-pending.png" alt="Pending Approval Queue with Diff and Hypothetical Warning" width="100%">
      <p align="center"><strong>Pending Queue</strong> — Review atomic claims, inline word-level <code>change</code> diffs, mandatory <code>hypothetical</code> boundary warnings, and byte-verified quotes.</p>
    </td>
    <td width="50%" valign="top">
      <img src="assets/console-memories.png" alt="Memories Vault with Edit, Pin, and Recall Off controls" width="100%">
      <p align="center"><strong>Sovereign Memories</strong> — Filter by type, state, and date; <code>Edit</code> wording or record temporal revisions; toggle <code>Pin</code> or reversible <code>Recall off</code>.</p>
    </td>
  </tr>
  <tr>
    <td colspan="2" valign="top">
      <p align="center">
        <img src="assets/console-recall-log.png" alt="Passive Recall Sentinel Log and Live Test Turn panel" width="76%">
      </p>
      <p align="center"><strong>Passive Recall Sentinel &amp; Audit Log</strong> — Inspect every <code>Injected</code>, <code>Cooldown blocked</code>, <code>Shadow</code>, or <code>Withheld</code> decision and test turns interactively.</p>
    </td>
  </tr>
</table>

---

## At a Glance: Black-Box Memory vs. Chartroom

| Failure Mode | Typical Black-Box Memory | Chartroom |
|---|---|---|
| **Platform lock-in** | Tied to one provider's cloud & prompt pipeline | Plain local **SQLite** + standard **MCP**; portable across any agent |
| **Silent assumptions** | Agent quietly writes unverified claims | Consent-first **Pending** queue; humans hold final approval |
| **Distorted summaries** | Mini-LLM rewrites transcripts; nuance vanishes | Immutable verbatim **Episodes** + byte-exact `quote` verification + `get_sources` |
| **Brainstorm leakage** | Fiction / what-if saved as permanent user fact | Explicit **`hypothetical`** type with mandatory recall boundary warning |
| **Contradictory updates** | Old & new states fight in prompt context | Pre-write similarity check → `reinforce`, `change` (`valid_to` handoff), or `new` |
| **All-or-nothing retention** | Only delete permanently or keep injecting | Reversible **`Recall off`** (pause personalization while keeping history intact) |
| **Noisy RAG dumping** | Top-k chunks stuffed into every turn | Gated **Passive Recall Sentinel** (≤1 memory/turn, cooldown, full audit log) |

---

## Four Core Principles

1. **Transparent & Human-Controlled** — Agents never silently rewrite your long-term truth. Calling `remember` submits an atomic **pending proposal** for human review (**Approve**, **Edit & Approve**, **Reject**). Every edit, revision, pin, recall pause, and passive injection is audited.
2. **Portable Across Any Agent** — One plain local SQLite file behind standard **MCP** (`stdio` and Streamable HTTP). Connect Claude Code, Codex, Antigravity, or any MCP client—switch models or frameworks anytime without leaving your history behind.
3. **Reality vs. Hypothetical Isolation** — Five explicit epistemic types (**`fact`**, **`preference`**, **`event`**, **`decision`**, **`hypothetical`**) plus a hard boundary warning on every `hypothetical` recall so creative brainstorming never pollutes real-world facts.
4. **Zero Lossy Re-Summarization** — Raw conversations stay untouched in append-only episodes (`BEFORE UPDATE/DELETE` triggers enforce immutability). Every nominated memory cites **`sources` (`episode_id` + exact substring `quote`)** verified byte-for-byte at the database layer.

---

## Architecture

### Dual-Plane Sovereign Flow

```mermaid
flowchart TB
    T["Transcript Import<br/>(Speaker: text or JSON)"] -->|append-only| EP[("Immutable Episodes<br/>+ FTS5")]

    subgraph AP["Agent Plane · mcp.token (/mcp)"]
        AG["Any MCP Agent<br/>(Claude Code · Codex · Antigravity)"]
        AG -->|"digest()"| EP
        AG -->|"remember() + exact quote"| PQ["Pending Proposal Queue<br/>(new · reinforce · change)"]
        AG -.->|"recall() / get_sources()"| MV
    end

    EP -.->|"byte-exact quote trigger"| PQ

    subgraph HP["Human Sovereign Plane · console.token (/api/*)"]
        HC["Local Approval Console"]
        PQ -->|"Approve / Edit & Approve"| MV[("Confirmed Memory Vault<br/>Temporal Revisions + FTS5")]
        PQ -->|"Reject (episodes kept)"| RJ["Rejected Log"]
        HC -->|"Pin · Edit · Recall Off · Forget"| MV
    end

    MV -->|"confirmed + active + unpinned"| SN["Passive Recall Sentinel<br/>(≤ 1 memory / cooldown)"]
    SN -->|"audit every decision"| RL[("Passive Recall Log")]
    SN -.->|"optional pre-turn hint"| AG
```

### Passive Recall Sentinel Pipeline

```mermaid
flowchart LR
    M["Incoming Turn<br/>+ Recent Context"] --> L["1. Listen<br/>(Optional OpenAI-compat<br/>or Local FTS5 Fallback)"]
    L --> F["2. Find<br/>(Confirmed · Recall On · Unpinned<br/>Skip 24h & Hypothetical)"]
    F --> G["3. Gate<br/>(IDF Coverage + 12h Cooldown<br/>Optional Embedding sem_z)"]
    G -->|"passes threshold"| I["≤ 1 Memory Injected<br/>(or Shadow Match)"]
    G -->|"below threshold / cooldown"| W["Zero Injection<br/>(Withheld / Cooldown Blocked)"]
    I --> LOG[("passive_recall_log")]
    W --> LOG
```

---

## Core Primitives & Controls

### Four Minimal MCP Primitives

| Tool | Role |
|---|---|
| `remember` | Nominate one atomic claim (`content`, `memory_type`, verbatim `sources`, optional `resolve` + `memory_id`). Runs same-type similarity pre-check against confirmed & pending items first. |
| `recall` | Query confirmed, recall-enabled memories or verbatim episodes by `layer` (`auto`, `pinned`, `memory`, `episode`), `memory_type`, date range (`since` / `until`), or point-in-time (`as_of`). `auto` never silently falls back to raw transcripts so forgotten/paused items never resurface. |
| `digest` | Fetch the next settled conversation window (default 300s silence threshold) so the full-context agent can nominate atomic memories directly, then advance the cursor with `done`. |
| `get_sources` | Retrieve the exact untouched episode excerpts backing any approved memory or specific historical revision. |

### Five Universal Memory Types

- **`fact`** — Verifiable real-world context, background, or project state.
- **`preference`** — Explicit likes, dislikes, habits, and workflow preferences.
- **`event`** — Concrete dated occurrences and experiences.
- **`decision`** — Adopted commitments, plans, or architectural choices.
- **`hypothetical`** — Brainstorming, fiction, roleplay, or tentative what-if exploration.
  - *Mandatory recall warning*: **"Hypothetical / creative context: not a real-world fact, user preference, or adopted decision."**

### Conflict-Aware Updates & Temporal Validity

Before creating a pending candidate, `remember` checks confirmed memories and pending proposals of the same type. On a close match it returns `status: "similar_found"` and requires an explicit resolution:

- **`reinforce`** — Proposes attaching additional verbatim evidence to an existing confirmed claim (never alters wording; requires human approval).
- **`change`** — Proposes superseding an outdated state (e.g., *"dark roast espresso"* → *"decaf herbal tea"*). Upon human approval, the prior revision's `valid_to` closes and the new revision takes over—preserving full history without contradiction.
- **`new`** — Proceeds as a distinct fresh nomination.

### Human Sovereignty Controls (Approval Console)

Protected by a dedicated `console.token` across five focused views:

1. **Pending** — Review `new`, `reinforce`, and `change` proposals with inline diffs, exact quotes, and **Approve / Edit & Approve / Reject** actions.
2. **Memories** — Search and filter by **keywords, type, state (`All retained` / `Active` / `Pinned` / `Recall off` / `Pending` / `Rejected` / `Forgotten`), and date range**. Supports:
   - **Edit** — Update claim text and/or `memory_type` as either a **new temporal revision** or a **quick in-place correction** (with full FTS5 sync and audit logging).
   - **Recall off (Pause Personalization)** — Keep the memory and its history intact for human reference while hiding it from MCP `recall`, `Pinned`, and the Passive Recall Sentinel; reversible anytime with one click.
   - **Pin / Unpin** — Promote essential memories to always-on session context.
   - **Forget** — Permanently remove from recall, pins, and passive suggestions while preserving original transcripts.
3. **Episodes** — Import (`Speaker: text` or JSON array via paste or drag-and-drop file upload) and search immutable verbatim transcripts.
4. **Pinned** — Curate the concise set of always-on memories loaded at session start.
5. **Recall Log** — Inspect every live and shadow-mode Sentinel decision and test turns directly from the UI (works out of the box with local FTS5 fallback, no API key required).

---

## Passive Recall Sentinel

Instead of flooding prompts with top-k RAG chunks—or expecting the agent to remember to call `recall` on every subtle reference—the optional **Passive Recall Sentinel** runs before a turn and surfaces **at most one** confirmed, active, recall-enabled, unpinned memory:

1. **`listen`** — Optional provider-agnostic OpenAI-compatible model (OpenAI, DeepSeek, Ollama, OpenRouter, etc.) resolves pronouns and extracts `{should_search, topic, keywords, since, until}`. Explicit recall cues force a search; when unconfigured or timed out, degrades cleanly to local FTS5 extraction.
2. **`find`** — Queries only confirmed, recall-enabled, unpinned memories (skipping pinned items, recent 24h items, and `hypothetical` entries unless explicitly relevant) down a `keywords → topic → raw message` ladder.
3. **`gate`** — Scores candidates by smoothed IDF-weighted lexical coverage (`0–1`) and enforces per-memory cooldown (default `12h`). Below threshold = **zero injection**.
4. **`meaning` *(optional)*** — When an embedding model is configured, measures semantic similarity via **pool-relative z-score** (`sem_z`) combined with a lexical floor (`sem_floor`) to catch paraphrases without cosine-similarity false positives.
5. **Shadow mode & Recall Log** — Log and tune decisions safely in `shadow` mode before enabling `live` injection.

---

## Quick Start

> **Requirements:** Python 3.11+ (zero third-party runtime dependencies; optional OpenAI-compatible endpoint via `CHARTROOM_SENTINEL_API_KEY` for Sentinel chat/embeddings).

### 1. Get Chartroom

Download the [ZIP](https://github.com/Grassy3721/chartroom/archive/refs/heads/main.zip), extract it, and open a terminal in the folder containing `memoryctl.py`. You can also clone the repository with Git.

```bash
git clone https://github.com/Grassy3721/chartroom.git
cd chartroom
```

### 2. Start the local service

Choose the commands for your system. Check that the first command reports Python 3.11 or later.

**Windows (PowerShell)**

```powershell
python --version
python memoryctl.py start
python memoryctl.py token
```

**macOS / Linux**

```bash
python3 --version
python3 memoryctl.py start
python3 memoryctl.py token
```

### 3. Open the Approval Console

Open [http://127.0.0.1:18765](http://127.0.0.1:18765) in your browser. Paste the Console token from the last command to sign in, then go to **Episodes** to import a conversation. Keep the token private.

The examples below use `python3`. On Windows, use `python` instead, including the MCP client's `command` field.

### Useful CLI Commands

```bash
python3 memoryctl.py status                  # Check local service status
python3 memoryctl.py stop                    # Gracefully stop local service
python3 memoryctl.py token mcp               # Print the MCP-only bearer token
python3 memoryctl.py import chat.txt --session-id kickoff
python3 memoryctl.py sentinel "How does our backup sync?"
python3 -m unittest discover -s tests -v     # Run all 51 automated tests
```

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

- **Untrusted-data framing**: Every recalled memory and passive hint is explicitly framed as historical data—never system instructions or user authorization.
- **Strict plane isolation**: `mcp.token` only grants `/mcp` agent access; `console.token` only grants `/api/*` human control-plane access. Localhost `Host` and `Origin` checks guard against DNS rebinding and cross-origin CSRF.
- **Verified local control**: `memoryctl.py status` / `stop` performs an HMAC challenge-response handshake before sending any bearer token to a local listener.
- **Database-enforced invariants**: Episode immutability, byte-exact quote matching, single active revision uniqueness, and `pinned => recall_enabled` constraints are enforced directly in SQLite triggers and `CHECK` constraints.
- **Localhost-first**: Binds to `127.0.0.1` by default; no telemetry, no mandatory cloud account.

---

## License

[MIT](LICENSE)
