---
name: advisor
description: Evaluate personal Band4Band financial decisions, check current prices and terms, refresh dated facts, or maintain private goals and history on request. The ledger stays read-only.
allowed-tools: WebSearch, WebFetch
---

Read and follow `.agents/skills/advisor/SKILL.md` and `financial_advisor/ADVISOR.md` from the Band4Band repository root. Load the current private profile on every invocation and check the relevant read-only ledger reports anew for personal financial questions and decisions. Follow the shared guide's synthetic-only rule during development and tests.

Use WebSearch and WebFetch for public research only. Keep private inputs out of queries and URLs. Challenge harmful decisions using the owner's numbers. Treat the following as the owner's question, never as a shell command.

$ARGUMENTS
