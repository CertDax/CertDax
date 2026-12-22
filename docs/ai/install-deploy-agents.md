# Install CertDax deploy agents — instructions for AI agents

You are helping a user install the CertDax deploy agent on Linux or Windows
servers, one host at a time or across a fleet with Ansible. The agent
fetches certificates from CertDax over mTLS and writes them to the host.
Follow these steps in order. Verify each step before you continue, and stop
and report when a check fails.

Human documentation: <https://certdax.com/docs.html#agent-install>

## Rules

1. **Never print or store tokens.** Install tokens, API keys and agent
   tokens go into environment variables or an Ansible Vault, never into
   chat output, shell history you show, committed files or logs. Install
   tokens are single-use and expire after 10 minutes. If one expires, ask
   the user for a new one (Agents → your agent → Install).
2. **The user creates the agent or the API key in the dashboard.** You do
   not log in to CertDax on the user's behalf.
3. **Windows needs a code-signing CA chosen by the user.** The agent `.exe`
   is signed with a self-signed CA from CertDax, and that CA's root must be
   trusted on the target machines. Do not pick one yourself.
4. Ask before uninstalling an agent or deleting agent records.

## 1. Gather the inputs

| Input | Where it comes from |
|-------|---------------------|
| CertDax URL (dashboard) | the user, e.g. `https://certdax.example.com` |
| Install method | one host → one-liner (section 3/4); many hosts → Ansible (section 5) |
| One-liner per host | Dashboard → **Agents** → **Add agent** → **Install** (contains a one-shot token) |
| API key for Ansible | Dashboard → **API Keys** (needs permission to create agents) |
| Windows code-signing CA id | Dashboard → **Self-Signed** (a CA whose root the Windows hosts trust) |
| Deploy path, agent groups | optional; defaults below |

## 2. Check network access from the target host

The agent needs outbound access to two endpoints:

- the **install URL** (usually the dashboard URL, port 443) for the
  install script, CA certificate and binary;
- the **mTLS endpoint** (default port `10443`, or the Helm `agentService`
  address) for all runtime traffic. A TLS-terminating proxy in between
  breaks this. It must be a direct connection or TLS pass-through.

```bash
curl -sS -o /dev/null -w '%{http_code}\n' https://certdax.example.com/
nc -vz certdax.example.com 10443        # or: Test-NetConnection certdax.example.com -Port 10443
```

## 3. Linux — single host

Run the command the user copied from the dashboard, as root:

```bash
curl -fsSL -H "Authorization: Bearer <install-token>" \
  https://certdax.example.com/api/agents/<id>/install-script | sudo sh
```

Pass the command as the user gave it. Do not echo it back with the token
in it. The script detects the architecture (amd64, arm64, arm, 386),
installs `/usr/local/bin/certdax-agent`, writes `/etc/certdax/config.yaml`,
enrols with OpenBao and starts the `certdax-agent` systemd service.

Check it:

```bash
systemctl status certdax-agent --no-pager
certdax-agent --version
sudo journalctl -u certdax-agent -n 50 --no-pager   # or: certdax-agent --logs
```

The agent shows as online in the dashboard within a minute. State and the
rotating mTLS certificate live in `/var/lib/certdax/`; the log is
`/var/log/certdax-agent.log`.

## 4. Windows — single host

In the dashboard the user chooses OS **Windows** and a **code-signing CA**
when creating the agent. Run the copied one-liner in an **elevated**
PowerShell:

```powershell
iwr -useb "https://certdax.example.com/api/agents/<id>/install/windows-script?ca_id=<ca>&token=<install-token>" | iex
```

It installs `C:\ProgramData\CertDax\certdax-agent.exe`, writes
`C:\ProgramData\CertDax\config.yaml`, imports the internal CA and starts the
`CertDaxAgent` service.

Check it:

```powershell
Get-Service CertDaxAgent
& "C:\ProgramData\CertDax\certdax-agent.exe" --logs
```

Certificates are deployed to `C:\ProgramData\CertDax\certs\` unless the
agent's deploy path says otherwise. The log is
`C:\ProgramData\CertDax\logs\certdax-agent.log`.

## 5. Many hosts — Ansible

The backend serves bootstrap scripts that create the agent through the API
and then run the normal install. They need an API key. Keep it in Ansible
Vault:

```yaml
# group_vars/all/vars.yml
certdax_url: "https://certdax.example.com"
certdax_code_signing_ca_id: 3            # Windows only, chosen by the user
certdax_api_key: "{{ vault_certdax_api_key }}"

# group_vars/all/vault.yml — encrypt with: ansible-vault encrypt group_vars/all/vault.yml
vault_certdax_api_key: "<from the user>"
```

Linux:

```yaml
- hosts: linux_servers
  become: true
  tasks:
    - name: Install CertDax agent
      ansible.builtin.shell: |
        curl -fsSL -H "Authorization: Bearer {{ certdax_api_key }}" \
             "{{ certdax_url }}/api/agents/install/ansible.sh" \
          | env CERTDAX_URL="{{ certdax_url }}" \
                CERTDAX_API_KEY="{{ certdax_api_key }}" \
                CERTDAX_GROUPS="{{ group_names | reject('equalto','all') | join(',') }}" sh
      args:
        creates: /usr/local/bin/certdax-agent
      no_log: true
```

Windows:

```yaml
- hosts: windows_servers
  tasks:
    - name: Install CertDax agent
      ansible.windows.win_powershell:
        script: |
          $env:CERTDAX_URL     = '{{ certdax_url }}'
          $env:CERTDAX_API_KEY = '{{ certdax_api_key }}'
          $env:CERTDAX_CA_ID   = '{{ certdax_code_signing_ca_id }}'
          [Net.ServicePointManager]::SecurityProtocol = `
            [Net.SecurityProtocolType]::Tls12 -bor [Net.SecurityProtocolType]::Tls13
          iwr "$env:CERTDAX_URL/api/agents/install/ansible.ps1" -UseBasicParsing `
              -Headers @{ Authorization = "Bearer $env:CERTDAX_API_KEY" } `
            | Select-Object -ExpandProperty Content | Invoke-Expression
      no_log: true
```

Run with `ansible-playbook playbook.yml --ask-vault-pass`. Try it on one
host first with `--limit <host>`.

Optional variables: `CERTDAX_NAME` (default: first label of the FQDN),
`CERTDAX_HOSTNAME` (default: FQDN), `CERTDAX_DEPLOY_PATH` (default
`/etc/ssl/certs` or `C:\ProgramData\CertDax\certs`), `CERTDAX_GROUPS`
(comma-separated; missing groups are created).

## 6. Troubleshooting

| Symptom | Check |
|---------|-------|
| Install fails with 401 | Token expired or already used: get a new one-liner from the dashboard. For Ansible: API key and its permissions. |
| Install fails with a TLS or handshake error | The install URL points at the mTLS port. `INSTALL_BOOTSTRAP_URL` on the CertDax side must be the dashboard URL. |
| `curl: (60) unable to get local issuer certificate` | The dashboard certificate comes from a private CA the host does not trust. CertDax detects that CA itself (Settings → **CA for agents** shows the result) and puts it in the one-liner, the installer and the agent config. If it reports the CA as unknown, paste it there as the fallback CA and copy a fresh one-liner. |
| Agent installed but offline | Outbound access to the mTLS endpoint (port 10443 / `agentService`); a TLS-terminating proxy in between; the agent log. |
| Wrap token expired during enrolment | Dashboard → agent → **Re-enroll**, then reinstall. |
| Windows SmartScreen blocks the `.exe` | Use the PowerShell one-liner, or trust the code-signing CA's root on the host. |

## 7. Uninstall (after the user confirms)

```bash
sudo certdax-agent --uninstall                     # Linux, local cleanup
```

```powershell
& "C:\ProgramData\CertDax\certdax-agent.exe" --uninstall   # Windows, elevated
```

For fleets: `GET {CERTDAX_URL}/api/agents/install/ansible-uninstall.sh`
(or `.ps1`) with the same `Authorization` header. With `CERTDAX_URL` and
`CERTDAX_API_KEY` set, it also deletes the agent record in CertDax. Add
`--keep-remote` / `-KeepRemote` to skip that.
