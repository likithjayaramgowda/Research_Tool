# LitLens plan

Placeholder. The slice-by-slice plan will be filled in here.

| Slice | Topic | Status |
|---|---|---|
| 0.1 | Repo skeleton | Done |
| 0.3 | Supabase schema, RLS and isolation tests (`supabase/`) | Done; the `papers` policy followed in 1.1 (D31) |
| 0.3b | Privileged write path: `record_usage` (D22) | Done |
| 0.3c | Quota governance (D24) and activity (D25) | Done |
| 0.3d | Evals on Groq (D24d), activity returns the allowance, race-test guard | Done |
| 0.4 | Google sign-in and anonymous demo sessions (ADR 0012) | Done |
| 0.4b | No faded highlighter anywhere (D27), upload limits and the bucket at 20 MB per file (R4), no visible TODO(copy), no service-role key under the API | Done |
| 0.5 | First deploy: Vercel Services, keep-alive cron, bundle guard (ADR 0013, `docs/deploy.md`) | Done: deployed and verified; Phase 0 closed 2026-12-04 |
| 1.1 | `papers` policy (D31), upload limits, signed direct upload, delete (ADR 0014) | Done |
| 1.2 | Size guard, worker, Docling parsing (ADR 0015) | Code done and tested locally; **not deployed on Modal** (card question, D2) |
| 1.3 | Chunker v0 and gte-small embeddings (ADR 0016) | Done locally |
| 1.4 | Live progress over Realtime | Done |
| 2.1 | Retrieval | Next |
