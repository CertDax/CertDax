# CertDax instruction sets for AI agents

These files are base instructions for AI coding and ops agents (Claude Code,
GitHub Copilot, Cursor, Codex, ChatGPT, Gemini, ...) that help you deploy
CertDax. Point your agent at the file that matches what you want to do. Each
file stands on its own.

| Task | File |
|------|------|
| Run CertDax on one host with Docker Compose | [deploy-docker-compose.md](deploy-docker-compose.md) |
| Run CertDax on Kubernetes with the Helm chart | [deploy-kubernetes-helm.md](deploy-kubernetes-helm.md) |
| Install deploy agents on Linux / Windows servers (incl. Ansible) | [install-deploy-agents.md](install-deploy-agents.md) |
| Sync CertDax certificates into Kubernetes with the operator | [install-kubernetes-operator.md](install-kubernetes-operator.md) |

The same files are published at `https://certdax.com/ai/` and listed in
`https://certdax.com/llms.txt`.

## How to use them

Give your agent the file and the goal, for example:

```text
Follow https://certdax.com/ai/deploy-docker-compose.md and install CertDax
on this server. The dashboard will be reached at certdax.example.com behind
my existing nginx.
```

```text
Read docs/ai/deploy-kubernetes-helm.md and install CertDax into the
"certdax" namespace of my current kube context. Ask me before you change
anything in the cluster.
```

## What every instruction set enforces

- The agent asks before anything destructive or hard to undo (wiping
  volumes, deleting PVCs or Secrets, restoring a snapshot, uninstalling).
- The agent never prints, pastes or commits secrets: OpenBao unseal keys and
  root token, API keys, install and wrap tokens, `SECRET_KEY`, database
  passwords. It writes them to files with restricted permissions and tells
  you where they are.
- The agent verifies each step and stops on errors instead of guessing.
- The agent hands the steps that only you can do back to you: creating the
  first admin account, storing the recovery file off-host, choosing which CA
  your servers trust.

The full human documentation is at <https://certdax.com/docs.html>.
