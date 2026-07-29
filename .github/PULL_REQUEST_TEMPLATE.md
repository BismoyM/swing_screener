## What does this PR do?

<!-- 1-3 sentences. What changed and why. -->


## Type of change

- [ ] Bug fix
- [ ] New feature / dashboard parity
- [ ] Refactor / cleanup
- [ ] Docs / audit document
- [ ] Tests

## Files changed

| File | What changed |
|------|-------------|
|  |  |

## Test results

```
python3 -m pytest tests/ -q
# paste output here
```

- [ ] 212 / 212 tests pass
- [ ] No new warnings introduced

## Architecture checklist

- [ ] No business logic added to `dashboard.py` or `morning_brief.py`
- [ ] No upward imports (analysis → delivery tier, etc.)
- [ ] No hardcoded `300_000`, `5`, or `3_000` — all from `config`
- [ ] Python 3.9 compatible (no `X | Y` union, no `match`/`case`)
- [ ] `@st.cache_data` loaders have all imports inside the function body

## For Codex reviewer

<!-- What specifically should Codex focus on? -->
- [ ] Logic correctness of changed functions
- [ ] Edge cases / None safety
- [ ] Any regression risk

## AGENTS.md updated?

- [ ] Yes — handoff log entry added with branch, PR number, status, open questions
