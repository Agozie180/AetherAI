# AetherAI — Bitget AI Base Camp Hackathon S2 · Submission master

Paste-ready copy for the Google Form: https://forms.gle/GyWZCMCPocgJdJon6

> Confirm each field label against the **live** form before submitting — the section
> titles below are organized by the content the handbook asks for and map onto the
> form's parts, but the form is the source of truth for exact field names.
>
> **Nothing in this document is fabricated.** The paper track record is honestly
> empty (0 settled trades) until a Bitget **Demo** API key is minted — see
> *Honest status* at the end. We do not seed trades, invent fills, or quote metrics
> we have not earned. That discipline is the pitch, not a footnote.

## At a glance

| Field | Value |
| --- | --- |
| Track | Agentic Trading |
| Sub-theme | **Event-Driven Agent** |
| Mode shown to judges | PAPER / Bitget Demo (`paptrading: 1`). Live only with real receipts. |
| Competition window | 2026-09-03 → **2026-09-27 23:59 UTC+8** |
| Repo | `<fill: GitHub URL>` |
| Demo URL / video | `<fill: Vercel deploy or recorded walkthrough>` |
| Tests | 79 passing (21 files) — `npm test` |
| Live instrument coverage | 300 online stock perps on UTA v3 (verified 2026-09-09) |

---

## 1. Project name & one-liner

**AetherAI** — an autonomous, *auditable* trading desk for Bitget stock perpetuals.
It researches the catalyst, lets seven specialist agents debate it, sizes risk by
formula, executes on Bitget Demo — and says **NO TRADE**, with reasons, when the
edge isn't there.

## 2. Thesis — the problem, and our bet

The gap in agentic trading isn't a shortage of signals. It's **trust**. Retail
"signal bots" print BUY/SELL with a confidence number the model made up, no sources,
and screenshots of a track record nobody can audit. The first time they meet a real
market they blow up — and you can't even tell *why*.

Our bet: the agent that earns a real mandate is the one that **shows its work
end-to-end and is willing to refuse.** AetherAI is architected so the LLM *reasons*
but never *decides alone* — **LLM reasons, math scores, policy gates, Bitget
executes, memory records.** Every confidence number is a visible formula, every gate
carries its reason, and a fill is either a real Bitget `orderId` or explicitly
labeled `SIMULATED`. It never fabricates a result. Honesty isn't a disclaimer here;
it *is* the product.

## 3. Target user & value  *(not "all traders")*

**Primary user:** the crypto-native Bitget derivatives trader who now has access to
300+ **US-stock perpetuals** (`NVDAUSDT`, `AAPLUSDT`, `TSLAUSDT`, …) but has **no
equities research workflow** — they don't read 10-Qs, they don't track 8-K
catalysts — and who has been burned by opaque "signal" bots.

**Value delivered to that specific user:**
- **A research process they don't have.** AetherAI answers *"why is this moving?"*
  from SEC filings + news + live market structure — each item sourced, timestamped,
  and reliability-scored. No hallucinated headlines.
- **A debate, not a hot take.** Seven specialist agents (including an Adversarial
  elder whose job is to *disprove* the setup) vote before anything trades.
- **Risk they can leave running.** Positions are sized from real account equity with
  a hard 5× leverage cap, an EV gate, and a kill switch the LLM cannot reset.
- **Trust through refusal.** When data is missing/stale or expected value is
  negative, it **stands down and explains why** — so the user can defend every
  decision after the fact, and trust the desk when it *does* act.

This is deliberately **not** "for all traders." It is for the self-directed Bitget
stock-perp trader who values auditability over hype.

## 4. What it does / how it works

```
Discover stock perp (UTA v3, symbolType=stock)
  → Research (SEC + news + Bitget market structure, every item sourced)
  → Market intelligence (MTF confluence, book, CVD, funding, OI, regime, session)
  → Thesis draft (deterministic structure + optional LLM narrative)
  → Confidence (weighted evidence → visible penalties → calibrated; NOT an LLM number)
  → Council of Seven Elders (structured JSON votes; 4/7 quorum)
  → Gate stack: data · research · regime · MTF · micro · catalyst · confidence
               · session · council · risk · EV · execution-safety
  → NO TRADE  or  execute (real Bitget orderId — or explicit SIMULATED)
  → Monitor tick-by-tick · invalidate · self-review · memory
```

- **Policy lives in one file** (`src/lib/policy.ts`): session thresholds, 4/7 quorum,
  5× leverage cap, kill-switch loss limit. The LLM cannot edit it.
- **Confidence is a formula**, not a vibe: weighted evidence minus completeness,
  conflict, session, and sample-size penalties — each adjustment stored and shown.
- **Execution contract:** instrument/mode/leverage/size/spread/freshness/exposure
  checks, then submit, then persist the Bitget `orderId` **or** label `SIMULATED`,
  then re-read position state. Preset TP/SL is one each (Bitget's real limit) — extra
  targets are labeled reduce-only ideas, never a faked bracket.

## 5. Validation & data

- **79 automated tests (21 files) pass** (`npm test`). They encode the honesty
  guarantees themselves: execution is blocked without credentials, no fabricated
  `orderId`/fill is possible, the gate stack is enforced, the kill switch is
  un-resettable by the LLM, confidence is deterministic, and simulation is always
  labeled `SIMULATED`.
- **Live public-data validation:** discovered **300** online stock perps on UTA v3
  (2026-09-09); research pulls real SEC submissions + Google News RSS + Bitget market
  data, each item carrying source · timestamp · freshness · reliability.
- **Paper trading log** (`data/paper-log.jsonl`) with settled-trade metrics — win
  rate, expectancy, profit factor, Sharpe/Sortino, max drawdown, in USD and R.
  **Current settled count: 0 — honestly empty.** It is not seeded; it accrues only as
  the loop closes real Bitget **Demo** positions. Building the competition-window log
  is gated on minting a Demo API key (see *Honest status*), after which
  `npm run paper-loop` runs the desk continuously through 2026-09-27.

## 6. Role of the LLM

**The LLM does:**
- Draft the thesis *narrative* (the structure is deterministic; the model writes prose).
- Cast the seven elders' structured JSON votes (LONG / SHORT / NO_TRADE) — with a
  **deterministic fallback** so the desk runs even with no LLM key at all.
- Answer natural-language questions grounded strictly in stored run state
  (*"why didn't you trade NVDAUSDT?"* → answered from the actual gates).

**The LLM does NOT:**
- Set the confidence number · size positions · choose leverage · pass or fail any
  gate · place orders · reset the kill switch.

That separation is the point: a hallucination can shape the *narrative*, but it can
never *become a trade*. This is what makes the agent auditable.

---

## X / Twitter post  *(required · compliant)*

Post as a **quote-tweet** of: https://x.com/Bitget_AI/status/2100519318824055159?s=20

> AetherAI 🜁 — an autonomous, *auditable* desk for @Bitget_AI stock perps. It
> researches the catalyst, lets 7 agents debate, gates every trade, and sizes risk by
> formula — then says NO TRADE (with reasons) when the edge isn't there. It never
> fabricates a fill. #BitgetHackathon

*(~250 chars incl. handle + hashtag; the quoted-tweet URL doesn't count against the
limit. Must contain `#BitgetHackathon` **and** `@Bitget_AI` — both present.)*

## Submission checklist (handbook disqualifiers)

- [ ] Google Form six-part description submitted (this doc → the form fields)
- [ ] Role-of-the-LLM field filled (section 6)
- [ ] Accessible demo URL (Vercel deploy **or** recorded walkthrough per `demo.md`)
- [ ] Paper trading log from the competition period (**blocked on Demo key**)
- [ ] X post live with `#BitgetHackathon` + `@Bitget_AI`, quoting the pinned status
- [ ] Track + sub-theme selected on the form (Agentic Trading / Event-Driven Agent)
- [ ] Not an S1 clone — original S2 build

## Honest status & the one thing pending

Everything above is real and runnable **today** except the settled paper-trading log,
which requires a **Bitget Demo API key created inside the Demo Trading environment**
(a live key + `paptrading:1` returns error `40099`). The moment that key exists:

1. `npm run paper-loop` builds a genuine, timestamped track record through 2026-09-27.
2. The demo video's execution beat shows a **real Bitget Demo `orderId`** — the honest
   artifact, no live-money risk required.

We will not fake a fill, seed a trade, or quote a metric to fill this gap. An honest
empty record that fills itself on camera beats a fabricated full one — and the judges
know the difference.
