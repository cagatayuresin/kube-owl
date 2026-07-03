# Security Policy

## Reporting a Vulnerability

Please report vulnerabilities privately via
[GitHub security advisories](https://github.com/cagatayuresin/kube-owl/security/advisories/new)
or by email to <cagatayuresin@gmail.com>. Do not open public issues for
security reports.

## Threat Model & Accepted Risks

KubeOwl is designed for operator-driven use on trusted networks. The following
risks are known and accepted for that scope:

- **No authentication by default.** The API and UI are open unless you set
  `API_KEY` (which enables the `X-API-Key` check on `/api/*`). Do not expose
  the service to untrusted networks without it — and ideally put a reverse
  proxy with real authentication in front.
- **SSH session credentials are stored in plaintext** in `data/sessions.json`
  (written with file mode `0600`). Prefer key-based authentication
  (`auth_type: key`) over passwords, and treat the `data/` directory as
  sensitive.
- **Prompt injection surface.** Runbook content, kubectl output, and prior
  conversation turns are placed into the LLM prompt. kubectl output is
  sanitized (secrets/tokens/base64 redacted) and the agent's kubectl access is
  read-only and allowlist-validated, which bounds the blast radius; agent
  answers are additionally sanitized with DOMPurify before rendering.
- **`SSH_AUTO_ADD_HOST_KEYS=true` disables host-key verification** and is
  intended only for throwaway lab clusters.

## Dependency Advisories (assessed, ignored in CI)

| Advisory | Package | Assessment |
| -------- | ------- | ---------- |
| PYSEC-2026-311 | chromadb | The vulnerability is in Chroma's HTTP server API. KubeOwl uses the embedded `PersistentClient`; the vulnerable server endpoint never runs. |
| PYSEC-2026-597 | nltk | Path traversal in `nltk.data` loaders. nltk is a transitive llama-index dependency; user-controlled input never reaches those APIs. |

No fixed releases were available when these were assessed (2026-07). The CI
`pip-audit` step ignores exactly these two IDs; remove the ignores once fixed
versions ship.

## Supported Versions

Only the latest release receives security fixes.
