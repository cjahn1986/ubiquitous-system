# Ubiquitous System — Beta 1

A small workshop for seeing the structure under things and putting it to use.
Everything runs in your browser on open, keyless data. Nothing is sent anywhere
except the public APIs; your tracked concepts live only in your browser.

## Run it (pick one)

1. **Live URL (if GitHub Pages is on):** `https://cjahn1986.github.io/ubiquitous-system/`
   — full experience: installable + offline, all knowledge sources reachable.
2. **Local server (most reliable):**
   ```bash
   git clone https://github.com/cjahn1986/ubiquitous-system
   ```
   ```bash
   cd ubiquitous-system/tools && python3 -m http.server 8000 --bind 127.0.0.1
   ```
   then open `http://localhost:8000/`. (A served origin is required for install/offline.)
   Start the server from inside `tools/`, and keep `--bind 127.0.0.1`: `http.server` shares
   the folder it is started in, and without `--bind` it listens on every network interface,
   so starting it in your home folder would offer your whole home folder to your network.
   Stop it with Ctrl+C.
3. **Just a file:** download `tools/index.html` and open it. Works, but no install/offline,
   and some browsers block cross-site API calls from `file://`.

## Install as an app
On the live URL or local server, your browser offers **Install** (desktop) or
**Add to Home Screen** (mobile). After first load it works **offline** (the knowledge
lookups need a connection; the tools themselves don't).

## What to beta-test

**The Orchestra** (`orchestra.html`): the agent team in your browser
- Tap an example. Watch the stage: the conductor's baton moves while it works out what you asked;
  lines grow to the agents it picks (thicker = more relevant); each agent's ring fills as its sources
  answer; dots fly back as findings arrive. **Do the picks feel right?**
- Click a resting agent on the stage to bring it in (or rest a playing one). The score updates.
- Chemist: "What happens when baking soda meets vinegar?" shows structures, atom chips, mass-% bar and
  rule-of-five sliders. Botanist: "How does caffeine affect sleep?" shows the evidence ladder
  (counts only, it says so). Visionary: "Why do poppies grow on battlefields?" shows a timeline + sparks
  with a novelty needle. Pattern: "Is this a real trend? 3, 5, 4, 6, …" runs a live shuffle test.
- Load example data in Pattern Tracker first, then ask "Is my sleep data cyclical?": it should find the
  weekly rhythm and test it against 1,000 shuffles.
- **Copy brief** → paste into Claude Code in this repo. Does the real conductor verify and correct it?
  It should end with a small JSON block (the brief asks for it). **Paste its whole reply back**: the
  Orchestra matches it to your question by its answer-back id and shows the team's answer, including
  *where the browser twins were wrong*. For an older question, use "Paste a team answer for an earlier
  question" under the journal. Anything without the block is saved as plain text.

**Pattern Tracker** (`pattern-tracker.html`)
- Click "Load example data" — trends, a ~weekly cycle, a sleep↔mood correlation, and an
  anomaly should appear under "Patterns found".
- Add your own metric; log a few entries; or import a CSV of real data.
- Check the honesty: cycles/correlations carry a p-value, and correlation is flagged
  "worth investigating", never "X causes Y".

**Node Explorer** (`node-explorer.html`) — the heart of it
- Enter a concept (or 🎲 Surprise). **Tell me which of the four source chips turn green.**
- Node graph: click a node to travel to it.
- Variable Uses → **Theoretic**: these are now **ranked by analogy strength (0–100)** with a
  "why" and a bar. Does the top-ranked analogy feel like the *best* one? (Try "Slime mold" —
  it should favor transport-network / routing, the real-world result.)
- Each theoretic use has a **📚 "who's working where these meet?"** link to the literature.

**Decision Matrix** (`decision-matrix.html`)
- "Load roadmap example", then edit weights/scores. Does the winner + the robust/fragile call
  make sense?

**Hub** (`index.html`)
- Tracked concepts shared across tools; **Export / Import JSON** round-trips cleanly?

## Known limitations (honest)
- The Orchestra's twins **fetch and count; they don't read or judge**. Evidence counts show how much
  something has been studied, not what was found. That's the full team's job (the brief hands it off).
- Routing is a transparent keyword + entity heuristic; it can miss. Click agents to override it.
- Each twin was audited by its own specialist (Dec 2026). The null tests now allow for drift: trends need
  20+ points and must survive an effective-sample-size check before "solid"; cycles need a repeating peak
  after detrending; tracker pairs compare day-to-day changes against the strongest of all pairs tried.
  Europe PMC is searched in titles/abstracts only, and is slow: allow up to 25 s.
- Public APIs sometimes say "busy" (PubChem especially). The app retries politely, then marks that source red.
- The interface is dark-mode only, by design.
- The analogy ranker is a **transparent heuristic**, not an oracle — it scores "test this first,"
  never "this is true." Theoretic uses are prompts, not facts.
- Knowledge sources can rate-limit or momentarily fail; a red chip means that source was
  unreachable, and the app keeps working on the rest.
- Learning model is a simplified FSRS-style approximation; good for intuition, not clinical.

## Feedback that helps most
1. Which source chips were green/red, and on what concept?
2. A theoretic ranking that felt wrong (concept + what it put on top).
3. Anything that broke, on which browser/OS.
4. The one thing that would make this genuinely useful to you.
