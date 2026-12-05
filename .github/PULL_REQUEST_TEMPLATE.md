## Summary

What does this PR change, and why? One or two sentences.

## Type

- [ ] Bug fix (non-breaking change which fixes an issue)
- [ ] New feature (non-breaking change which adds functionality)
- [ ] Breaking change (fix or feature that would change existing behavior)
- [ ] Refactor / internal change (no user-visible behavior change)
- [ ] Docs only

## Checklist

- [ ] Tests added / updated for new behavior
- [ ] `make lint` passes
- [ ] `make typecheck` passes
- [ ] `make test` passes
- [ ] If this changes the schema: `alembic revision --autogenerate` produced a clean diff
- [ ] If this adds an LLM call: it goes through `pathyderm.llm.dispatcher.dispatch()`
- [ ] If this changes a public API: `CHANGELOG.md` updated
- [ ] No prompts or PII committed in tests/fixtures (use synthetic data)

## How to test

Steps a reviewer can run to verify this works. Be specific.

## Related issues

Closes #
