# Working in fin-docs-rag

Run commands from the repository root. Start with `git status --short` and preserve unrelated edits. Use [the code map](docs/07-code-architecture.md) to select the relevant modules and tests. Read only the guides needed for the task.

## Required coding principles

1. **Think before coding.** State assumptions that affect the implementation. Check the code and docs for answers you can verify yourself. If multiple interpretations would change the result, explain the tradeoffs and ask before implementing. Surface conflicting guidance or an unresolved choice and get a decision before coding that part. Point out a simpler approach when it meets the goal.
2. **Keep the implementation simple.** Write the minimum code that solves the requested problem. Skip speculative features, configuration, single-use abstractions, and handling for impossible cases. Simplify the implementation when a shorter approach preserves correctness and readability.
3. **Keep changes surgical.** Match the surrounding style. Every changed line should serve the request. Leave unrelated code, comments, formatting, and existing dead code alone. Flag unrelated issues you find. Remove imports, variables, and functions made unused by your changes.
4. **Define success and verify it.** For multi-step work, pair each step with a check. For a bug fix, reproduce the bug with a failing test before fixing it. For validation, test invalid inputs first. For refactors, run the relevant tests before and after the change. Iterate until the checks pass and disclose any verification gaps.

## Checks

- [First-time setup](README.md#quick-checks) installs Python dependencies and downloads the public corpus. PDF tests use ignored files in `data/pdfs/`.
- Run focused tests with `uv run pytest tests/pipeline` or another path from the code map. Run the full local suite with `uv run pytest --ignore=tests/integration`. Unfiltered pytest can use real services when `POSTGRES_HOST` or `AZURE_SEARCH_API_KEY` is exported.
- For UI changes run `node --test frontend/board.test.js frontend/report.test.js` and `npm run build --prefix frontend`. Install dependencies first with `npm ci --prefix frontend` on a fresh checkout. FastAPI serves `frontend/dist`.
- Treat ingestion, live evaluation, worker execution and deployment as external operations. Check [ingestion side effects](docs/03-architecture.md#shelf-ingestion) and [live evaluation prerequisites](docs/03-architecture.md#live-evaluation) before running those commands. Keep credentials and uploaded documents out of logs and commits.

## Change boundaries

- Preserve owner and document filters through retrieval. Keep arithmetic and quote checks in `src/fin_docs_rag/domain/`. Exercise refusals and missing evidence alongside successful answers.
- Files in `prompts/` are runtime inputs. Check the matching step, schema, trace and golden cases when changing a prompt.
- Update the guide that owns a changed contract. Keep dated environment observations in [HANDOFF](docs/HANDOFF.md). Use Git for branch and commit history. Verify Markdown links and run `git diff --check` before finishing.
