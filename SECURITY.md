# Security Policy

## Reporting a vulnerability

Please **do not** open a public issue for security vulnerabilities.

Report privately through GitHub:
**Security → Report a vulnerability** (private vulnerability reporting /
GitHub Security Advisories) on this repository.

Include a description of the issue, steps to reproduce, potential impact, and
a suggested mitigation if you have one. You should receive a response within
5 business days.

## Supported versions

Only the latest version on `main` receives security fixes.

## Good practices in this project

- Secrets are loaded from environment variables only; `.env` is git-ignored
  and `gitleaks` runs in pre-commit and CI.
- Raw prompts are never logged by default (hash only); LLM audit records
  role, model, tokens, latency, cost, and trace id.
- Dependencies are pinned with `uv.lock`.
- Google OAuth is disabled by default and requests read-only Drive access.


## Code execution tool (`run_python`)

The agent's `run_python` tool executes LLM-written Python in-process
(`src/pathyderm/agents/sandbox.py`). Python-level sandboxes are not a hard
security boundary: a prompt injected through an uploaded document could try
to reach it. For that reason the tool is **disabled by default**. Enable it
only on deployments you control by setting `ENABLE_CODE_EXECUTION=true`,
and prefer running such deployments in an isolated container/network.
