# 0006. Ship the agent with the Agents Playground in Docker

**Status:** accepted, 11 December 2026

## Context
A Teams install needs an Azure Bot registration and an app upload to a tenant, which no reviewer can do out of the box.

## Decision
`docker compose up` runs two containers: the agent (Agents SDK host plus the chain) and the Microsoft 365 Agents Playground, the Teams-like test client from the Agents Toolkit. The playground shares the agent's network namespace, because it only accepts a loopback Host header and so rejects replies addressed to a compose service name. Both ports are bound to 127.0.0.1, because the agent runs without sign-in in this mode.

## Consequences
- Open http://127.0.0.1:56150 and type `run`. Workbooks land in `./output` on the host, and PDFs dropped into `./files` are read.
- The same code deploys to Teams through the toolkit (`invoice-agent/m365agents.yml`, `infra/`) with the client's own Azure and Microsoft 365 accounts.
