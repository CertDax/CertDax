import { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import {
  Settings as SettingsIcon,
  Mail,
  Server,
  Save,
  Send,
  ShieldCheck,
  Loader2,
  CheckCircle,
  AlertCircle,
  KeyRound,
  Globe,
  Users,
  ShieldHalf,
  ChevronRight,
  ArrowLeft,
  FileText,
  Plus,
  Trash2,
  Copy,
  Download,
  Archive,
} from 'lucide-react';
import api from '../services/api';

type SettingsSection = 'overview' | 'smtp' | 'sso' | 'app' | 'internal_acme';

const SECTION_TITLES: Record<Exclude<SettingsSection, 'overview'>, string> = {
  smtp: 'Email notifications (SMTP)',
  sso: 'Single Sign-On (OIDC / OAuth2)',
  app: 'Application Settings',
  internal_acme: 'Internal ACME Server',
};

export default function Settings() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const sectionParam = searchParams.get('section');
  const section: SettingsSection =
    sectionParam === 'smtp' || sectionParam === 'sso' || sectionParam === 'app' || sectionParam === 'internal_acme'
      ? sectionParam
      : 'overview';

  const goToSection = (s: SettingsSection) => {
    setSuccess('');
    setError('');
    if (s === 'overview') {
      setSearchParams({});
    } else {
      setSearchParams({ section: s });
    }
    // Scroll to top so users (especially on mobile) don't land halfway
    // down the destination section after tapping a tile near the bottom
    // of the overview.
    if (typeof window !== 'undefined') {
      window.scrollTo({ top: 0, left: 0, behavior: 'auto' });
    }
  };

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [success, setSuccess] = useState('');
  const [error, setError] = useState('');

  const [host, setHost] = useState('');
  const [port, setPort] = useState(587);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [hasExistingPassword, setHasExistingPassword] = useState(false);
  const [useTls, setUseTls] = useState(true);
  const [fromEmail, setFromEmail] = useState('');
  const [fromName, setFromName] = useState('');
  const [enabled, setEnabled] = useState(false);

  const [testEmail, setTestEmail] = useState('');
  const [showTestForm, setShowTestForm] = useState(false);

  // OIDC state
  const [oidcLoading, setOidcLoading] = useState(true);
  const [oidcSaving, setOidcSaving] = useState(false);
  const [oidcTesting, setOidcTesting] = useState(false);
  const [oidcEnabled, setOidcEnabled] = useState(false);
  const [providerName, setProviderName] = useState('oidc');
  const [displayName, setDisplayName] = useState('SSO');
  const [clientId, setClientId] = useState('');
  const [clientSecret, setClientSecret] = useState('');
  const [hasExistingClientSecret, setHasExistingClientSecret] = useState(false);
  const [issuerUrl, setIssuerUrl] = useState('');
  const [scopes, setScopes] = useState('openid profile email');
  const [autoCreateUsers, setAutoCreateUsers] = useState(true);
  const [defaultGroupId, setDefaultGroupId] = useState<number | null>(null);
  const [adminGroup, setAdminGroup] = useState('');
  const [groupClaim, setGroupClaim] = useState('groups');
  const [groups, setGroups] = useState<{ id: number; name: string }[]>([]);

  // App settings state
  const [appSettingsLoading, setAppSettingsLoading] = useState(true);
  const [appSettingsSaving, setAppSettingsSaving] = useState(false);
  const [defaultCasEnabled, setDefaultCasEnabled] = useState(true);
  const [appTimezone, setAppTimezone] = useState('UTC');
  const [apiBaseUrl, setApiBaseUrl] = useState('');
  const [agentExtraCaPem, setAgentExtraCaPem] = useState('');
  const [agentTrust, setAgentTrust] = useState<{ url: string; status: string; ca_name: string; detail: string; manual_count: number } | null>(null);
  const [agentTrustChecking, setAgentTrustChecking] = useState(false);
  const loadAgentTrust = (refresh: boolean) => {
    setAgentTrustChecking(true);
    api.get('/settings/app/agent-trust', { params: { refresh } })
      .then(({ data }) => setAgentTrust(data))
      .catch(() => setAgentTrust(null))
      .finally(() => setAgentTrustChecking(false));
  };
  const [requireTotp, setRequireTotp] = useState(true);
  const [renewalThresholdDays, setRenewalThresholdDays] = useState('30');
  const [timezones, setTimezones] = useState<string[]>([]);
  const [tzFilter, setTzFilter] = useState('');

  // Internal ACME state
  type EabCredential = {
    id: number;
    kid: string;
    name: string;
    created_at: string;
    last_used_at: string | null;
    revoked_at: string | null;
  };
  const [acmeLoading, setAcmeLoading] = useState(true);
  const [acmeSaving, setAcmeSaving] = useState(false);
  const [acmeEnabled, setAcmeEnabled] = useState(false);
  // False when the ACME-DNS server (certdax-acme-server) is not part of
  // this deployment: dns-01 through the built-in resolver, ACME-DNS and
  // Internal DNS are then unavailable; tls-alpn-01 still works.
  const [acmeServerInstalled, setAcmeServerInstalled] = useState(true);
  // ACME domain auto-defaults to the dashboard host (where Settings is
  // being viewed) — that's the same hostname clients use to reach the
  // backend, which is by far the most common deployment shape. The
  // operator can still override it for split front/back hostnames.
  const [acmeDomain, setAcmeDomain] = useState(
    typeof window !== 'undefined' ? window.location.host : '',
  );
  const [acmeDirectoryUrl, setAcmeDirectoryUrl] = useState('');
  const [acmeDnsApiBase, setAcmeDnsApiBase] = useState('');
  const [acmeRuntimeEnabled, setAcmeRuntimeEnabled] = useState(false);
  const [eabList, setEabList] = useState<EabCredential[]>([]);
  const [showRevokedEab, setShowRevokedEab] = useState(false);
  const [newEabName, setNewEabName] = useState('');
  const [creatingEab, setCreatingEab] = useState(false);
  const [newEabResult, setNewEabResult] = useState<
    { kid: string; hmac_key: string; acme_directory: string; name: string } | null
  >(null);

  // EAB HMAC reveal state (RFC 0002 — internal-only HMAC re-display
  // gated by admin password re-auth + audit log).
  type RevealState = {
    kid: string;
    name: string;
    password: string;
    hmac_key?: string;
    error?: string;
    busy: boolean;
  };
  const [revealState, setRevealState] = useState<RevealState | null>(null);

  // Live ACME activity feed (SSE).
  type AcmeActivityEvent = {
    id?: number;
    occurred_at: string;
    kind: string;
    fqdn?: string | null;
    eab_kid?: string | null;
    source_ip?: string | null;
    success?: boolean | null;
    details?: Record<string, unknown> | null;
  };
  const [activityEvents, setActivityEvents] = useState<AcmeActivityEvent[]>([]);
  const [activityConnected, setActivityConnected] = useState(false);

  // DNS zones served by the bundled certdax-acme-server. Operators
  // pre-populate /etc/lego/acme-dns.json with one entry per FQDN they
  // intend to request a certificate for, and the dashboard knows the
  // authoritative zones already — surface them as a multi-select so
  // the example snippet (and the downloadable acme-dns.json file)
  // ship with the right defaults.
  const [dnsZones, setDnsZones] = useState<{ id: number; name: string }[]>([]);
  const [selectedZoneNames, setSelectedZoneNames] = useState<string[]>([]);
  const [extraDomains, setExtraDomains] = useState('');
  // Optional ip[:port] of certdax-acme-server reachable from the lego
  // host. When set we tell lego to do the SOA/TXT pre-check against
  // it directly via --dns.resolvers, which is the right answer for
  // private TLDs that public DNS doesn't know about. Empty falls back
  // to --dns.disable-cp.
  const [legoResolverHost, setLegoResolverHost] = useState('');

  useEffect(() => {
    api
      .get('/settings')
      .then(({ data }) => {
        if (data) {
          setHost(data.host);
          setPort(data.port);
          setUsername(data.username || '');
          setHasExistingPassword(data.has_password);
          setUseTls(data.use_tls);
          setFromEmail(data.from_email);
          setFromName(data.from_name || '');
          setEnabled(data.enabled);
        }
      })
      .finally(() => setLoading(false));

    api
      .get('/settings/oidc')
      .then(({ data }) => {
        if (data) {
          setOidcEnabled(data.enabled);
          setProviderName(data.provider_name);
          setDisplayName(data.display_name);
          setClientId(data.client_id);
          setHasExistingClientSecret(data.has_client_secret);
          setIssuerUrl(data.issuer_url);
          setScopes(data.scopes);
          setAutoCreateUsers(data.auto_create_users);
          setDefaultGroupId(data.default_group_id);
          setAdminGroup(data.admin_group || '');
          setGroupClaim(data.group_claim);
        }
      })
      .finally(() => setOidcLoading(false));

    api.get('/users/groups').then(({ data }) => setGroups(data)).catch(() => {});

    api
      .get('/settings/app')
      .then(({ data }) => {
        if (data) {
          setDefaultCasEnabled(data.default_cas_enabled);
          setAppTimezone(data.timezone || 'UTC');
          setApiBaseUrl(data.api_base_url || '');
          setAgentExtraCaPem(data.agent_extra_ca_pem || '');
          loadAgentTrust(false);
          setRequireTotp(data.require_totp ?? true);
          setRenewalThresholdDays(String(data.renewal_threshold_days ?? 30));
        }
      })
      .finally(() => setAppSettingsLoading(false));

    api.get('/settings/timezones').then(({ data }) => setTimezones(data)).catch(() => {});

    api
      .get<{ id: number; name: string }[]>('/internal-dns/zones')
      .then(({ data }) => setDnsZones(data || []))
      .catch(() => {
        /* zones endpoint requires admin; ignore on failure */
      });

    Promise.all([
      api.get('/settings/internal-acme'),
      api.get('/acme/eab'),
    ])
      .then(([settingsRes, eabRes]) => {
        const d = settingsRes.data;
        if (d) {
          setAcmeEnabled(!!d.enabled);
          // Fall back to dashboard host if backend hasn't been
          // configured yet, so the field is never empty by default.
          setAcmeDomain(
            d.domain ||
              (typeof window !== 'undefined' ? window.location.host : ''),
          );
          setAcmeDirectoryUrl(d.directory_url || '');
          setAcmeDnsApiBase(d.acme_dns_api_base || '');
          setAcmeRuntimeEnabled(!!d.runtime_enabled);
          setAcmeServerInstalled(d.acme_server_installed !== false);
        }
        setEabList(eabRes.data || []);
      })
      .catch(() => {})
      .finally(() => setAcmeLoading(false));
  }, []);

  const handleAcmeSave = async () => {
    setError('');
    setSuccess('');
    if (acmeEnabled && !acmeDomain.trim()) {
      setError('ACME domain is required when the server is enabled');
      return;
    }
    setAcmeSaving(true);
    try {
      const { data } = await api.put('/settings/internal-acme', {
        enabled: acmeEnabled,
        domain: acmeDomain,
      });
      setAcmeEnabled(!!data.enabled);
      setAcmeDomain(
        data.domain ||
          (typeof window !== 'undefined' ? window.location.host : ''),
      );
      setAcmeDirectoryUrl(data.directory_url || '');
      setAcmeDnsApiBase(data.acme_dns_api_base || '');
      setAcmeRuntimeEnabled(!!data.runtime_enabled);
      setSuccess('Internal ACME settings saved');
    } catch (err: unknown) {
      if (err && typeof err === 'object' && 'response' in err) {
        const axiosErr = err as { response?: { data?: { detail?: string } } };
        setError(axiosErr.response?.data?.detail || 'Error saving');
      } else {
        setError('Error saving');
      }
    } finally {
      setAcmeSaving(false);
    }
  };

  // Toggle handler that applies immediately. Enabling requires a non-
  // empty domain — if the user tries to flip on without one we keep the
  // toggle off and surface an inline error so it's obvious why.
  const handleAcmeToggle = async (next: boolean) => {
    setError('');
    setSuccess('');
    if (next && !acmeDomain.trim()) {
      setError('Fill in the ACME domain before enabling the server');
      return;
    }
    setAcmeSaving(true);
    // Optimistic flip so the UI feels instant; we revert on failure.
    setAcmeEnabled(next);
    try {
      const { data } = await api.put('/settings/internal-acme', {
        enabled: next,
        domain: acmeDomain,
      });
      setAcmeEnabled(!!data.enabled);
      setAcmeDomain(
        data.domain ||
          (typeof window !== 'undefined' ? window.location.host : ''),
      );
      setAcmeDirectoryUrl(data.directory_url || '');
      setAcmeDnsApiBase(data.acme_dns_api_base || '');
      setAcmeRuntimeEnabled(!!data.runtime_enabled);
      setSuccess(next ? 'Internal ACME server enabled' : 'Internal ACME server disabled');
    } catch (err: unknown) {
      // Revert the optimistic flip.
      setAcmeEnabled(!next);
      if (err && typeof err === 'object' && 'response' in err) {
        const axiosErr = err as { response?: { data?: { detail?: string } } };
        setError(axiosErr.response?.data?.detail || 'Error updating ACME server');
      } else {
        setError('Error updating ACME server');
      }
    } finally {
      setAcmeSaving(false);
    }
  };

  const handleEabCreate = async () => {
    if (!newEabName.trim()) return;
    setError('');
    setSuccess('');
    setCreatingEab(true);
    try {
      const { data } = await api.post('/acme/eab', { name: newEabName.trim() });
      setNewEabResult({
        kid: data.kid,
        hmac_key: data.hmac_key,
        acme_directory: data.acme_directory,
        name: data.name,
      });
      // Pre-select every configured zone so the generated
      // acme-dns.json covers the operator's full DNS footprint by
      // default. They can untick what they don't need.
      setSelectedZoneNames(dnsZones.map((z) => z.name));
      setExtraDomains('');
      setNewEabName('');
      const list = await api.get('/acme/eab');
      setEabList(list.data || []);
    } catch (err: unknown) {
      if (err && typeof err === 'object' && 'response' in err) {
        const axiosErr = err as { response?: { data?: { detail?: string } } };
        setError(axiosErr.response?.data?.detail || 'EAB creation failed');
      } else {
        setError('EAB creation failed');
      }
    } finally {
      setCreatingEab(false);
    }
  };

  const handleEabRevoke = async (kid: string) => {
    if (!confirm('Revoke this EAB credential? Existing ACME accounts will keep working but no new accounts can be created with this key.')) {
      return;
    }
    setError('');
    setSuccess('');
    try {
      await api.delete(`/acme/eab/${encodeURIComponent(kid)}`);
      const list = await api.get('/acme/eab');
      setEabList(list.data || []);
      setSuccess('EAB credential revoked');
    } catch (err: unknown) {
      if (err && typeof err === 'object' && 'response' in err) {
        const axiosErr = err as { response?: { data?: { detail?: string } } };
        setError(axiosErr.response?.data?.detail || 'Revocation failed');
      } else {
        setError('Revocation failed');
      }
    }
  };

  const copyToClipboard = (text: string) => {
    navigator.clipboard?.writeText(text).catch(() => {});
  };

  const handleEabRevealOpen = (eab: EabCredential) => {
    setRevealState({ kid: eab.kid, name: eab.name, password: '', busy: false });
  };

  const handleEabRevealSubmit = async () => {
    if (!revealState) return;
    setRevealState({ ...revealState, busy: true, error: undefined });
    try {
      const { data } = await api.post(`/acme/eab/${encodeURIComponent(revealState.kid)}/reveal-hmac`, {
        password: revealState.password,
      });
      setRevealState({ ...revealState, busy: false, hmac_key: data.hmac_key, password: '' });
    } catch (err: unknown) {
      let detail = 'Reveal failed';
      if (err && typeof err === 'object' && 'response' in err) {
        const axiosErr = err as { response?: { data?: { detail?: string } } };
        detail = axiosErr.response?.data?.detail || detail;
      }
      setRevealState({ ...revealState, busy: false, error: detail });
    }
  };

  // ACME activity SSE — open while the page is mounted and the
  // ACME server toggle is on. EventSource cannot send custom
  // headers, so we use fetch + a streaming reader and feed
  // `data:` lines into a JSON parser.
  useEffect(() => {
    if (!acmeEnabled) {
      setActivityEvents([]);
      setActivityConnected(false);
      return;
    }
    const ctrl = new AbortController();
    let cancelled = false;
    (async () => {
      try {
        const token = localStorage.getItem('token') || '';
        const resp = await fetch('/api/internal-acme/events', {
          headers: { Authorization: `Bearer ${token}` },
          signal: ctrl.signal,
        });
        if (!resp.ok || !resp.body) return;
        setActivityConnected(true);
        const reader = resp.body.getReader();
        const decoder = new TextDecoder();
        let buf = '';
        while (!cancelled) {
          const { value, done } = await reader.read();
          if (done) break;
          buf += decoder.decode(value, { stream: true });
          let idx;
          while ((idx = buf.indexOf('\n\n')) !== -1) {
            const chunk = buf.slice(0, idx);
            buf = buf.slice(idx + 2);
            for (const line of chunk.split('\n')) {
              if (!line.startsWith('data:')) continue;
              try {
                const ev = JSON.parse(line.slice(5).trim()) as AcmeActivityEvent;
                setActivityEvents((prev) => [ev, ...prev].slice(0, 200));
              } catch { /* ignore malformed */ }
            }
          }
        }
      } catch { /* aborted or transport error */ } finally {
        setActivityConnected(false);
      }
    })();
    return () => { cancelled = true; ctrl.abort(); };
  }, [acmeEnabled]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setSuccess('');
    setSaving(true);

    try {
      const body: Record<string, unknown> = {
        host,
        port,
        username: username || null,
        use_tls: useTls,
        from_email: fromEmail,
        from_name: fromName || null,
        enabled,
      };
      if (password) {
        body.password = password;
      }

      const { data } = await api.put('/settings', body);
      setHasExistingPassword(data.has_password);
      setPassword('');
      setSuccess('SMTP settings saved');
    } catch (err: unknown) {
      if (err && typeof err === 'object' && 'response' in err) {
        const axiosErr = err as { response?: { data?: { detail?: string } } };
        setError(axiosErr.response?.data?.detail || 'Error saving');
      } else {
        setError('Error saving');
      }
    } finally {
      setSaving(false);
    }
  };

  const handleTest = async () => {
    if (!testEmail) return;
    setError('');
    setSuccess('');
    setTesting(true);

    try {
      await api.post('/settings/test', { recipient: testEmail });
      setSuccess(`Test email sent to ${testEmail}`);
      setShowTestForm(false);
      setTestEmail('');
    } catch (err: unknown) {
      if (err && typeof err === 'object' && 'response' in err) {
        const axiosErr = err as { response?: { data?: { detail?: string } } };
        setError(axiosErr.response?.data?.detail || 'Test failed');
      } else {
        setError('Test failed');
      }
    } finally {
      setTesting(false);
    }
  };

  const handleOidcSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setSuccess('');
    setOidcSaving(true);

    try {
      const body: Record<string, unknown> = {
        enabled: oidcEnabled,
        provider_name: providerName,
        display_name: displayName,
        client_id: clientId,
        issuer_url: issuerUrl,
        scopes,
        auto_create_users: autoCreateUsers,
        default_group_id: defaultGroupId,
        admin_group: adminGroup || null,
        group_claim: groupClaim,
      };
      if (clientSecret) {
        body.client_secret = clientSecret;
      }

      const { data } = await api.put('/settings/oidc', body);
      setHasExistingClientSecret(data.has_client_secret);
      setClientSecret('');
      setSuccess('OIDC settings saved');
    } catch (err: unknown) {
      if (err && typeof err === 'object' && 'response' in err) {
        const axiosErr = err as { response?: { data?: { detail?: string } } };
        setError(axiosErr.response?.data?.detail || 'Error saving OIDC');
      } else {
        setError('Error saving OIDC');
      }
    } finally {
      setOidcSaving(false);
    }
  };

  const handleAppSettingsSave = async () => {
    setError('');
    setSuccess('');
    setAppSettingsSaving(true);
    try {
      const { data } = await api.put('/settings/app', { default_cas_enabled: defaultCasEnabled, timezone: appTimezone, api_base_url: apiBaseUrl, require_totp: requireTotp, renewal_threshold_days: Math.max(1, Math.min(365, parseInt(renewalThresholdDays) || 30)), agent_extra_ca_pem: agentExtraCaPem });
      setAgentExtraCaPem(data?.agent_extra_ca_pem || '');
      loadAgentTrust(true);
      setSuccess('Application settings saved');
    } catch (err: unknown) {
      if (err && typeof err === 'object' && 'response' in err) {
        const axiosErr = err as { response?: { data?: { detail?: string } } };
        setError(axiosErr.response?.data?.detail || 'Error saving application settings');
      } else {
        setError('Error saving application settings');
      }
    } finally {
      setAppSettingsSaving(false);
    }
  };

  const handleOidcTest = async () => {
    setError('');
    setSuccess('');
    setOidcTesting(true);

    try {
      const { data } = await api.post('/settings/oidc/test');
      setSuccess(`OIDC discovery successful — Issuer: ${data.issuer}`);
    } catch (err: unknown) {
      if (err && typeof err === 'object' && 'response' in err) {
        const axiosErr = err as { response?: { data?: { detail?: string } } };
        setError(axiosErr.response?.data?.detail || 'OIDC test failed');
      } else {
        setError('OIDC test failed');
      }
    } finally {
      setOidcTesting(false);
    }
  };

  if (loading || oidcLoading || appSettingsLoading || acmeLoading) {
    return (
      <div className="flex items-center justify-center h-64">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-emerald-500" />
      </div>
    );
  }

  const tiles: Array<{
    id: Exclude<SettingsSection, 'overview'>;
    title: string;
    description: string;
    icon: typeof Mail;
    iconBg: string;
    iconColor: string;
    status: { label: string; tone: 'on' | 'off' };
    onClick?: () => void;
  }> = [
    {
      id: 'smtp',
      title: 'Email notifications (SMTP)',
      description: 'Configure an SMTP server to send notification emails to group members.',
      icon: Mail,
      iconBg: 'bg-blue-100',
      iconColor: 'text-blue-600',
      status: { label: enabled ? 'Active' : 'Inactive', tone: enabled ? 'on' : 'off' },
    },
    {
      id: 'sso',
      title: 'Single Sign-On (OIDC / OAuth2)',
      description: 'Enable SSO via Authentik, Keycloak, Microsoft Entra or another OIDC provider.',
      icon: KeyRound,
      iconBg: 'bg-rose-100',
      iconColor: 'text-rose-600',
      status: { label: oidcEnabled ? 'Active' : 'Inactive', tone: oidcEnabled ? 'on' : 'off' },
    },
    {
      id: 'app',
      title: 'Application Settings',
      description: 'General settings: API base URL, default CAs and timezone.',
      icon: ShieldHalf,
      iconBg: 'bg-emerald-100',
      iconColor: 'text-emerald-600',
      status: { label: 'Configured', tone: 'on' },
    },
    {
      id: 'app',
      title: 'Email Templates',
      description: 'Customize the subject and body of notification emails sent by CertDax.',
      icon: FileText,
      iconBg: 'bg-amber-100',
      iconColor: 'text-amber-600',
      status: { label: 'Manage', tone: 'on' },
      onClick: () => navigate('/email-templates'),
    },
    {
      id: 'app',
      title: 'DNS Management',
      description: 'Manage authoritative zones and records served by the bundled CertDax resolver. For lab/internal use.',
      icon: Globe,
      iconBg: 'bg-sky-100',
      iconColor: 'text-sky-600',
      status: acmeServerInstalled
        ? { label: 'Advanced', tone: 'on' }
        : { label: 'Not installed', tone: 'off' },
      onClick: () => navigate('/dns'),
    },
    {
      id: 'app',
      title: 'Backups & Restore',
      description: 'Full snapshots of all state, retention policy, and rollback — taken automatically before every update.',
      icon: Archive,
      iconBg: 'bg-indigo-100',
      iconColor: 'text-indigo-600',
      status: { label: 'Manage', tone: 'on' },
      onClick: () => navigate('/backups'),
    },
    {
      id: 'internal_acme',
      title: 'Internal ACME Server',
      description: 'Run your own ACME server (RFC 8555) with EAB-protected accounts for internal certificate issuance.',
      icon: Server,
      iconBg: 'bg-violet-100',
      iconColor: 'text-violet-600',
      status: { label: acmeEnabled ? 'Active' : 'Inactive', tone: acmeEnabled ? 'on' : 'off' },
    },
  ];

  return (
    <div>
      <div className="mb-8">
        {section !== 'overview' && (
          <button
            type="button"
            onClick={() => goToSection('overview')}
            className="mb-3 inline-flex items-center gap-1.5 text-sm text-slate-500 hover:text-slate-700 transition-colors"
          >
            <ArrowLeft className="w-4 h-4" />
            Back to settings
          </button>
        )}
        <h1 className="text-2xl font-bold text-slate-900 flex items-center gap-3">
          <SettingsIcon className="w-7 h-7 text-slate-500" />
          {section === 'overview' ? 'Settings' : SECTION_TITLES[section]}
        </h1>
        <p className="text-slate-500 mt-1">
          {section === 'overview'
            ? 'Manage system settings'
            : 'Manage this section’s configuration'}
        </p>
      </div>

      {success && (
        <div className="mb-6 flex items-center gap-2 bg-emerald-50 text-emerald-700 px-4 py-3 rounded-lg text-sm">
          <CheckCircle className="w-4 h-4 flex-shrink-0" />
          {success}
        </div>
      )}
      {error && (
        <div className="mb-6 flex items-center gap-2 bg-red-50 text-red-700 px-4 py-3 rounded-lg text-sm">
          <AlertCircle className="w-4 h-4 flex-shrink-0" />
          {error}
        </div>
      )}

      {section === 'overview' && (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {tiles.map((tile) => {
            const Icon = tile.icon;
            return (
              <button
                key={tile.title}
                type="button"
                onClick={tile.onClick ?? (() => goToSection(tile.id))}
                className="group text-left bg-white rounded-xl shadow-sm border border-slate-200 p-6 hover:border-emerald-300 hover:shadow-md transition-all"
              >
                <div className="flex items-start justify-between gap-3 mb-4">
                  <div className={`w-11 h-11 rounded-lg flex items-center justify-center ${tile.iconBg}`}>
                    <Icon className={`w-5 h-5 ${tile.iconColor}`} />
                  </div>
                  <span
                    className={`text-xs font-medium px-2 py-0.5 rounded-full ${
                      tile.status.tone === 'on'
                        ? 'bg-emerald-50 text-emerald-700'
                        : 'bg-slate-100 text-slate-500'
                    }`}
                  >
                    {tile.status.label}
                  </span>
                </div>
                <h2 className="text-base font-semibold text-slate-900 mb-1">{tile.title}</h2>
                <p className="text-sm text-slate-500">{tile.description}</p>
                <span className="mt-4 inline-flex items-center gap-1 text-sm font-medium text-emerald-600 group-hover:text-emerald-700">
                  Configure
                  <ChevronRight className="w-4 h-4 transition-transform group-hover:translate-x-0.5" />
                </span>
              </button>
            );
          })}
        </div>
      )}

      {section === 'smtp' && (
      <form onSubmit={handleSave}>
        <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-6 mb-6">
          <div className="flex flex-wrap items-center justify-between gap-4 mb-6">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 shrink-0 bg-blue-100 rounded-lg flex items-center justify-center">
                <Mail className="w-5 h-5 text-blue-600" />
              </div>
              <div>
                <h2 className="text-lg font-semibold text-slate-900">Email notifications (SMTP)</h2>
                <p className="text-sm text-slate-500">
                  Set up an SMTP server to notify group members by email
                </p>
              </div>
            </div>
            <label className="relative inline-flex items-center cursor-pointer">
              <input
                type="checkbox"
                checked={enabled}
                onChange={(e) => setEnabled(e.target.checked)}
                className="sr-only peer"
              />
              <div className="w-11 h-6 bg-slate-200 peer-focus:outline-none peer-focus:ring-2 peer-focus:ring-emerald-300 rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-slate-300 after:border after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-emerald-500"></div>
              <span className="ml-2 text-sm font-medium text-slate-700">
                {enabled ? 'Active' : 'Inactive'}
              </span>
            </label>
          </div>

          <div className="space-y-6">
            {/* Server settings */}
            <div>
              <h3 className="text-sm font-semibold text-slate-700 mb-3 flex items-center gap-2">
                <Server className="w-4 h-4" />
                Server settings
              </h3>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                <div className="md:col-span-2">
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    SMTP Host
                  </label>
                  <input
                    type="text"
                    value={host}
                    onChange={(e) => setHost(e.target.value)}
                    placeholder="e.g. smtp.gmail.com"
                    className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500 outline-none text-sm"
                    required
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    Port
                  </label>
                  <input
                    type="number"
                    value={port}
                    onChange={(e) => setPort(parseInt(e.target.value) || 587)}
                    className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500 outline-none text-sm"
                    required
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mt-4">
                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    Username
                  </label>
                  <input
                    type="text"
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    placeholder="e.g. noreply@example.com"
                    className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500 outline-none text-sm"
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    Password
                  </label>
                  <input
                    type="password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder={hasExistingPassword ? '••••••••  (unchanged)' : 'Password'}
                    className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500 outline-none text-sm"
                  />
                </div>
              </div>

              <div className="flex items-center gap-3 mt-4">
                <label className="relative inline-flex items-center cursor-pointer">
                  <input
                    type="checkbox"
                    checked={useTls}
                    onChange={(e) => setUseTls(e.target.checked)}
                    className="sr-only peer"
                  />
                  <div className="w-9 h-5 bg-slate-200 peer-focus:outline-none peer-focus:ring-2 peer-focus:ring-emerald-300 rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-slate-300 after:border after:rounded-full after:h-4 after:w-4 after:transition-all peer-checked:bg-emerald-500"></div>
                </label>
                <div>
                  <span className="text-sm font-medium text-slate-700">Use STARTTLS</span>
                  <p className="text-xs text-slate-400">Recommended for port 587</p>
                </div>
              </div>
            </div>

            {/* Sender settings */}
            <div>
              <h3 className="text-sm font-semibold text-slate-700 mb-3 flex items-center gap-2">
                <Mail className="w-4 h-4" />
                Sender settings
              </h3>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    Sender email
                  </label>
                  <input
                    type="email"
                    value={fromEmail}
                    onChange={(e) => setFromEmail(e.target.value)}
                    placeholder="e.g. noreply@example.com"
                    className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500 outline-none text-sm"
                    required
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    Sender name
                  </label>
                  <input
                    type="text"
                    value={fromName}
                    onChange={(e) => setFromName(e.target.value)}
                    placeholder="CertDax"
                    className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500 outline-none text-sm"
                  />
                </div>
              </div>
            </div>

            {/* Info box */}
            <div className="bg-blue-50 border border-blue-200 rounded-lg p-4">
              <div className="flex items-start gap-3">
                <ShieldCheck className="w-5 h-5 text-blue-500 mt-0.5 flex-shrink-0" />
                <div>
                  <p className="text-sm font-medium text-blue-900">How do notifications work?</p>
                  <p className="text-sm text-blue-700 mt-1">
                    When a certificate is requested, issued, renewed, revoked, or when an error occurs,
                    all users in the same group will be notified by email.
                  </p>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div className="flex items-center justify-between">
          <div>
            {!showTestForm ? (
              <button
                type="button"
                onClick={() => setShowTestForm(true)}
                className="flex items-center gap-2 px-4 py-2.5 border border-slate-300 text-slate-700 rounded-lg hover:bg-slate-50 transition-colors text-sm font-medium"
              >
                <Send className="w-4 h-4" />
                Send test email
              </button>
            ) : (
              <div className="flex items-center gap-2">
                <input
                  type="email"
                  value={testEmail}
                  onChange={(e) => setTestEmail(e.target.value)}
                  placeholder="test@example.com"
                  className="px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500 outline-none text-sm w-64"
                />
                <button
                  type="button"
                  onClick={handleTest}
                  disabled={testing || !testEmail}
                  className="flex items-center gap-2 px-4 py-2.5 bg-blue-500 text-white rounded-lg hover:bg-blue-600 transition-colors text-sm font-medium disabled:opacity-50"
                >
                  {testing ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <Send className="w-4 h-4" />
                  )}
                  Send
                </button>
                <button
                  type="button"
                  onClick={() => { setShowTestForm(false); setTestEmail(''); }}
                  className="px-3 py-2.5 text-slate-400 hover:text-slate-600 text-sm"
                >
                  Cancel
                </button>
              </div>
            )}
          </div>

          <button
            type="submit"
            disabled={saving}
            className="flex items-center gap-2 bg-emerald-500 hover:bg-emerald-600 disabled:bg-emerald-300 text-white px-6 py-2.5 rounded-lg text-sm font-medium transition-colors"
          >
            {saving ? (
              <Loader2 className="w-4 h-4 animate-spin" />
            ) : (
              <Save className="w-4 h-4" />
            )}
            Save settings
          </button>
        </div>
      </form>
      )}

      {/* OIDC / SSO Settings */}
      {section === 'sso' && (
      <form onSubmit={handleOidcSave} className="mt-8">
        <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-6 mb-6">
          <div className="flex flex-wrap items-center justify-between gap-4 mb-6">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 shrink-0 bg-rose-100 rounded-lg flex items-center justify-center">
                <KeyRound className="w-5 h-5 text-rose-600" />
              </div>
              <div>
                <h2 className="text-lg font-semibold text-slate-900">Single Sign-On (OIDC / OAuth2)</h2>
                <p className="text-sm text-slate-500">
                  Configure SSO via Authentik, Keycloak, Microsoft Entra or another OIDC provider
                </p>
              </div>
            </div>
            <label className="relative inline-flex items-center cursor-pointer">
              <input
                type="checkbox"
                checked={oidcEnabled}
                onChange={(e) => setOidcEnabled(e.target.checked)}
                className="sr-only peer"
              />
              <div className="w-11 h-6 bg-slate-200 peer-focus:outline-none peer-focus:ring-2 peer-focus:ring-rose-300 rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-slate-300 after:border after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-rose-500"></div>
              <span className="ml-2 text-sm font-medium text-slate-700">
                {oidcEnabled ? 'Active' : 'Inactive'}
              </span>
            </label>
          </div>

          <div className="space-y-6">
            {/* Provider settings */}
            <div>
              <h3 className="text-sm font-semibold text-slate-700 mb-3 flex items-center gap-2">
                <Globe className="w-4 h-4" />
                Provider settings
              </h3>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    Provider type
                  </label>
                  <select
                    value={providerName}
                    onChange={(e) => {
                      setProviderName(e.target.value);
                      if (e.target.value === 'authentik') {
                        setDisplayName('Authentik');
                        setGroupClaim('groups');
                      } else if (e.target.value === 'keycloak') {
                        setDisplayName('Keycloak');
                        setGroupClaim('groups');
                      } else if (e.target.value === 'entra') {
                        setDisplayName('Microsoft');
                        setGroupClaim('groups');
                        setScopes('openid profile email');
                      }
                    }}
                    className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-rose-500 focus:border-rose-500 outline-none text-sm"
                  >
                    <option value="authentik">Authentik</option>
                    <option value="keycloak">Keycloak</option>
                    <option value="entra">Microsoft Entra</option>
                    <option value="oidc">Other (OIDC)</option>
                  </select>
                </div>
                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    Login button text
                  </label>
                  <input
                    type="text"
                    value={displayName}
                    onChange={(e) => setDisplayName(e.target.value)}
                    placeholder="e.g. Authentik, Microsoft"
                    className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-rose-500 focus:border-rose-500 outline-none text-sm"
                  />
                </div>
              </div>

              <div className="mt-4">
                <label className="block text-sm font-medium text-slate-700 mb-1">
                  Issuer URL
                </label>
                <input
                  type="url"
                  value={issuerUrl}
                  onChange={(e) => setIssuerUrl(e.target.value)}
                  placeholder={
                    providerName === 'authentik'
                      ? 'https://auth.example.com/application/o/certdax'
                      : providerName === 'keycloak'
                      ? 'https://keycloak.example.com/realms/myrealm'
                      : providerName === 'entra'
                      ? 'https://login.microsoftonline.com/{tenant-id}/v2.0'
                      : 'https://idp.example.com'
                  }
                  className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-rose-500 focus:border-rose-500 outline-none text-sm"
                  required
                />
                <p className="text-xs text-slate-400 mt-1">
                  The base URL of your OIDC provider (discovery endpoint: /.well-known/openid-configuration)
                </p>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mt-4">
                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    Client ID
                  </label>
                  <input
                    type="text"
                    value={clientId}
                    onChange={(e) => setClientId(e.target.value)}
                    className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-rose-500 focus:border-rose-500 outline-none text-sm"
                    required
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    Client Secret
                  </label>
                  <input
                    type="password"
                    value={clientSecret}
                    onChange={(e) => setClientSecret(e.target.value)}
                    placeholder={hasExistingClientSecret ? '••••••••  (unchanged)' : 'Client secret'}
                    className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-rose-500 focus:border-rose-500 outline-none text-sm"
                  />
                </div>
              </div>

              <div className="mt-4">
                <label className="block text-sm font-medium text-slate-700 mb-1">
                  Scopes
                </label>
                <input
                  type="text"
                  value={scopes}
                  onChange={(e) => setScopes(e.target.value)}
                  placeholder="openid profile email"
                  className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-rose-500 focus:border-rose-500 outline-none text-sm"
                />
              </div>
            </div>

            {/* User provisioning */}
            <div>
              <h3 className="text-sm font-semibold text-slate-700 mb-3 flex items-center gap-2">
                <Users className="w-4 h-4" />
                User management
              </h3>

              <div className="flex items-center gap-3 mb-4">
                <label className="relative inline-flex items-center cursor-pointer">
                  <input
                    type="checkbox"
                    checked={autoCreateUsers}
                    onChange={(e) => setAutoCreateUsers(e.target.checked)}
                    className="sr-only peer"
                  />
                  <div className="w-9 h-5 bg-slate-200 peer-focus:outline-none peer-focus:ring-2 peer-focus:ring-rose-300 rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-slate-300 after:border after:rounded-full after:h-4 after:w-4 after:transition-all peer-checked:bg-rose-500"></div>
                </label>
                <div>
                  <span className="text-sm font-medium text-slate-700">Auto-create users</span>
                  <p className="text-xs text-slate-400">Automatically create an account on first SSO login</p>
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    Default group
                  </label>
                  <select
                    value={defaultGroupId ?? ''}
                    onChange={(e) => setDefaultGroupId(e.target.value ? Number(e.target.value) : null)}
                    className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-rose-500 focus:border-rose-500 outline-none text-sm"
                  >
                    <option value="">First group (default)</option>
                    {groups.map((g) => (
                      <option key={g.id} value={g.id}>
                        {g.name}
                      </option>
                    ))}
                  </select>
                  <p className="text-xs text-slate-400 mt-1">
                    Group where new SSO users will be placed
                  </p>
                </div>
                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    Admin group (IdP)
                  </label>
                  <input
                    type="text"
                    value={adminGroup}
                    onChange={(e) => setAdminGroup(e.target.value)}
                    placeholder="e.g. certdax-admins"
                    className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-rose-500 focus:border-rose-500 outline-none text-sm"
                  />
                  <p className="text-xs text-slate-400 mt-1">
                    Users in this IdP group will automatically become administrators
                  </p>
                </div>
              </div>

              <div className="mt-4">
                <label className="block text-sm font-medium text-slate-700 mb-1">
                  Group claim
                </label>
                <input
                  type="text"
                  value={groupClaim}
                  onChange={(e) => setGroupClaim(e.target.value)}
                  placeholder="groups"
                  className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-rose-500 focus:border-rose-500 outline-none text-sm"
                />
                <p className="text-xs text-slate-400 mt-1">
                  Name of the claim in the OIDC token that contains the groups (usually "groups")
                </p>
              </div>
            </div>

            {/* Info box */}
            <div className="bg-rose-50 border border-rose-200 rounded-lg p-4">
              <div className="flex items-start gap-3">
                <ShieldCheck className="w-5 h-5 text-rose-500 mt-0.5 flex-shrink-0" />
                <div>
                  <p className="text-sm font-medium text-rose-900">Redirect URI for your IdP</p>
                  <code className="text-sm text-rose-700 bg-rose-100 px-2 py-0.5 rounded mt-1 inline-block break-all">
                    {window.location.origin}/api/oidc/callback
                  </code>
                  <p className="text-sm text-rose-700 mt-2">
                    Add this URL as a redirect URI in your identity provider configuration.
                  </p>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div className="flex items-center justify-between">
          <button
            type="button"
            onClick={handleOidcTest}
            disabled={oidcTesting || !issuerUrl}
            className="flex items-center gap-2 px-4 py-2.5 border border-slate-300 text-slate-700 rounded-lg hover:bg-slate-50 transition-colors text-sm font-medium disabled:opacity-50"
          >
            {oidcTesting ? (
              <Loader2 className="w-4 h-4 animate-spin" />
            ) : (
              <Globe className="w-4 h-4" />
            )}
            Test discovery
          </button>

          <button
            type="submit"
            disabled={oidcSaving}
            className="flex items-center gap-2 bg-rose-500 hover:bg-rose-600 disabled:bg-rose-300 text-white px-6 py-2.5 rounded-lg text-sm font-medium transition-colors"
          >
            {oidcSaving ? (
              <Loader2 className="w-4 h-4 animate-spin" />
            ) : (
              <Save className="w-4 h-4" />
            )}
            Save OIDC settings
          </button>
        </div>
      </form>
      )}

      {/* Application Settings */}
      {section === 'app' && (
      <div className="mt-8">
        <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-6 mb-6">
          <div className="flex items-center gap-3 mb-6">
            <div className="w-10 h-10 shrink-0 bg-emerald-100 rounded-lg flex items-center justify-center">
              <ShieldHalf className="w-5 h-5 text-emerald-600" />
            </div>
            <div>
              <h2 className="text-lg font-semibold text-slate-900">Application Settings</h2>
              <p className="text-sm text-slate-500">General application configuration</p>
            </div>
          </div>

          <div className="space-y-4">
            <div className="p-4 bg-slate-50 rounded-lg">
              <div className="mb-2">
                <span className="text-sm font-medium text-slate-700">API Base URL</span>
                <p className="text-xs text-slate-400 mt-0.5">
                  Public URL used in agent install scripts. Leave empty to auto-detect from request headers.
                </p>
              </div>
              <input
                type="url"
                placeholder="https://certdax.example.com"
                value={apiBaseUrl}
                onChange={(e) => setApiBaseUrl(e.target.value)}
                className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-emerald-300"
              />
            </div>

            <div className="p-4 bg-slate-50 rounded-lg">
              <div className="mb-2">
                <span className="text-sm font-medium text-slate-700">CA for agents</span>
                <p className="text-xs text-slate-400 mt-0.5">
                  CertDax checks the certificate the API Base URL serves. A publicly trusted one needs nothing extra.
                  For a private CA, the install one-liner, the installer and the agent get that CA automatically,
                  if the server sends it along or CertDax holds it (an imported CA, for instance).
                </p>
              </div>
              <div className="flex items-start justify-between gap-3 mb-3">
                <div className="text-xs">
                  {agentTrust === null ? (
                    <span className="text-slate-400">{agentTrustChecking ? 'Checking…' : 'Status unknown'}</span>
                  ) : agentTrust.status === 'public' ? (
                    <span className="text-emerald-600">Publicly trusted: nothing extra needed. {agentTrust.detail}</span>
                  ) : agentTrust.status === 'private' ? (
                    <span className="text-emerald-600">Private CA detected: {agentTrust.ca_name}. {agentTrust.detail}</span>
                  ) : agentTrust.status === 'unknown' ? (
                    <span className="text-amber-600">
                      {agentTrust.detail}. {agentTrust.manual_count > 0 ? 'The CA below is used instead.' : 'Paste that CA below.'}
                    </span>
                  ) : agentTrust.status === 'unreachable' ? (
                    <span className="text-amber-600">
                      {agentTrust.detail}. {agentTrust.manual_count > 0 ? 'The CA below is used instead.' : 'Paste the CA below if it is a private one.'}
                    </span>
                  ) : (
                    <span className="text-slate-400">{agentTrust.detail || 'No https API Base URL configured'}</span>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => loadAgentTrust(true)}
                  disabled={agentTrustChecking}
                  className="shrink-0 px-3 py-1 text-xs border border-slate-200 rounded-lg hover:bg-slate-100 disabled:opacity-50"
                >
                  {agentTrustChecking ? 'Checking…' : 'Check again'}
                </button>
              </div>
              <div className="mb-2">
                <span className="text-xs font-medium text-slate-600">Fallback CA (optional)</span>
                <p className="text-xs text-slate-400 mt-0.5">
                  PEM certificate(s), only needed when CertDax cannot find the CA itself. Always added to new agent installs when set.
                  Certificates only, never a private key.
                </p>
              </div>
              <textarea
                rows={5}
                spellCheck={false}
                placeholder={'-----BEGIN CERTIFICATE-----\n...\n-----END CERTIFICATE-----'}
                value={agentExtraCaPem}
                onChange={(e) => setAgentExtraCaPem(e.target.value)}
                className="w-full px-3 py-2 text-xs font-mono border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-emerald-300"
              />
            </div>

            <div className="flex items-center justify-between p-4 bg-slate-50 rounded-lg">
              <div>
                <span className="text-sm font-medium text-slate-700">Default Certificate Authorities</span>
                <p className="text-xs text-slate-400 mt-0.5">
                  Include built-in Let's Encrypt (staging &amp; production) CAs for all groups
                </p>
              </div>
              <label className="relative inline-flex items-center cursor-pointer">
                <input
                  type="checkbox"
                  checked={defaultCasEnabled}
                  onChange={(e) => setDefaultCasEnabled(e.target.checked)}
                  className="sr-only peer"
                />
                <div className="w-11 h-6 bg-slate-200 peer-focus:outline-none peer-focus:ring-2 peer-focus:ring-emerald-300 rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-slate-300 after:border after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-emerald-500"></div>
                <span className="ml-2 text-sm font-medium text-slate-700">
                  {defaultCasEnabled ? 'On' : 'Off'}
                </span>
              </label>
            </div>

            <div className="flex items-center justify-between p-4 bg-slate-50 rounded-lg">
              <div>
                <span className="text-sm font-medium text-slate-700">Require two-factor authentication (TOTP)</span>
                <p className="text-xs text-slate-400 mt-0.5">
                  When enabled, every local account must enrol an authenticator app on next login.
                  Users without TOTP are forced through the setup wizard.
                </p>
              </div>
              <label className="relative inline-flex items-center cursor-pointer">
                <input
                  type="checkbox"
                  checked={requireTotp}
                  onChange={(e) => setRequireTotp(e.target.checked)}
                  className="sr-only peer"
                />
                <div className="w-11 h-6 bg-slate-200 peer-focus:outline-none peer-focus:ring-2 peer-focus:ring-emerald-300 rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-slate-300 after:border after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-emerald-500"></div>
                <span className="ml-2 text-sm font-medium text-slate-700">
                  {requireTotp ? 'Required' : 'Optional'}
                </span>
              </label>
            </div>

            <div className="p-4 bg-slate-50 rounded-lg">
              <div className="mb-2">
                <span className="text-sm font-medium text-slate-700">Certificate renewal threshold (days)</span>
                <p className="text-xs text-slate-400 mt-0.5">
                  Certificates expiring within this many days are marked as "expiring soon" and included in renewal checks. Range: 1-365 days.
                </p>
              </div>
              <input
                type="number"
                min="1"
                max="365"
                value={renewalThresholdDays}
                onChange={(e) => setRenewalThresholdDays(e.target.value)}
                onBlur={() => setRenewalThresholdDays(String(Math.max(1, Math.min(365, parseInt(renewalThresholdDays) || 30))))}
                className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-emerald-300"
              />
            </div>

            <div className="p-4 bg-slate-50 rounded-lg">
              <div className="mb-2">
                <span className="text-sm font-medium text-slate-700">Timezone</span>
                <p className="text-xs text-slate-400 mt-0.5">
                  Timezone used for timestamps in email notifications and certificates
                </p>
              </div>
              <div className="relative">
                <input
                  type="text"
                  placeholder="Search timezone..."
                  value={tzFilter}
                  onChange={(e) => setTzFilter(e.target.value)}
                  className="w-full mb-1 px-3 py-2 text-sm border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-emerald-300"
                />
                <ul
                  role="listbox"
                  aria-label="Timezone"
                  className="w-full max-h-40 overflow-y-auto border border-slate-200 rounded-lg bg-white divide-y divide-slate-100"
                >
                  {timezones
                    .filter((tz) => tz.toLowerCase().includes(tzFilter.toLowerCase()))
                    .map((tz) => {
                      const selected = tz === appTimezone;
                      return (
                        <li key={tz} role="option" aria-selected={selected}>
                          <button
                            type="button"
                            onClick={() => { setAppTimezone(tz); setTzFilter(''); }}
                            className={`w-full text-left px-3 py-1.5 text-sm focus:outline-none focus:bg-emerald-50 ${selected ? 'bg-emerald-100 text-emerald-900 font-medium' : 'hover:bg-slate-50 text-slate-700'}`}
                          >
                            {tz}
                          </button>
                        </li>
                      );
                    })}
                </ul>
                <p className="text-xs text-slate-400 mt-1">Current: <strong>{appTimezone}</strong></p>
              </div>
            </div>
          </div>
        </div>

        <div className="flex justify-end">
          <button
            type="button"
            onClick={handleAppSettingsSave}
            disabled={appSettingsSaving}
            className="flex items-center gap-2 bg-emerald-500 hover:bg-emerald-600 disabled:bg-emerald-300 text-white px-6 py-2.5 rounded-lg text-sm font-medium transition-colors"
          >
            {appSettingsSaving ? (
              <Loader2 className="w-4 h-4 animate-spin" />
            ) : (
              <Save className="w-4 h-4" />
            )}
            Save application settings
          </button>
        </div>
      </div>
      )}

      {section === 'internal_acme' && (
      <div className="mt-8">
        <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-6 mb-6">
          <div className="flex items-center gap-3 mb-6">
            <div className="w-10 h-10 shrink-0 bg-violet-100 rounded-lg flex items-center justify-center">
              <Server className="w-5 h-5 text-violet-600" />
            </div>
            <div>
              <h2 className="text-lg font-semibold text-slate-900">Internal ACME Server</h2>
              <p className="text-sm text-slate-500">
                Run an RFC 8555 ACME server with External Account Binding (EAB). Clients use a kid + HMAC key to register, then issue certificates for any name your CA trusts.
              </p>
            </div>
          </div>

          <div className="space-y-4">
            <div className="flex items-center justify-between p-4 bg-slate-50 rounded-lg">
              <div>
                <span className="text-sm font-medium text-slate-700">Enable internal ACME server</span>
                <p className="text-xs text-slate-400 mt-0.5">
                  Activates the dedicated <code>pki_acme</code> mount in OpenBao with EAB enforcement. Toggling this immediately applies the change in OpenBao.
                </p>
              </div>
              <label className={`relative inline-flex items-center ${acmeSaving ? 'cursor-wait opacity-60' : 'cursor-pointer'}`}>
                <input
                  type="checkbox"
                  checked={acmeEnabled}
                  disabled={acmeSaving}
                  onChange={(e) => handleAcmeToggle(e.target.checked)}
                  className="sr-only peer"
                />
                <div className="w-11 h-6 bg-slate-200 peer-focus:outline-none peer-focus:ring-2 peer-focus:ring-violet-300 rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-slate-300 after:border after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-violet-500"></div>
                <span className="ml-2 text-sm font-medium text-slate-700">
                  {acmeSaving ? '…' : acmeEnabled ? 'On' : 'Off'}
                </span>
              </label>
            </div>

            <div className="p-4 bg-slate-50 rounded-lg">
              <div className="mb-2">
                <span className="text-sm font-medium text-slate-700">
                  ACME domain <span className="text-rose-500">*</span>
                </span>
                <p className="text-xs text-slate-400 mt-0.5">
                  Public hostname clients will use to reach the ACME server (e.g. <code>acme.certdax.com</code>). Required to enable the server. You are responsible for terminating TLS on this hostname with your own reverse proxy.
                </p>
              </div>
              <input
                type="text"
                placeholder="acme.example.com"
                value={acmeDomain}
                onChange={(e) => setAcmeDomain(e.target.value)}
                required
                aria-required="true"
                className={`w-full px-3 py-2 text-sm border rounded-lg focus:outline-none focus:ring-2 focus:ring-violet-300 ${
                  acmeEnabled && !acmeDomain.trim()
                    ? 'border-rose-300 bg-rose-50'
                    : 'border-slate-200'
                }`}
              />
              {acmeEnabled && !acmeDomain.trim() && (
                <p className="text-xs text-rose-600 mt-1">
                  Domain is required while the ACME server is enabled.
                </p>
              )}
            </div>


            {acmeEnabled && acmeDirectoryUrl && (
              <div className="p-4 bg-violet-50 border border-violet-200 rounded-lg">
                <div className="flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <span className="text-xs font-medium text-violet-700 uppercase tracking-wide">ACME directory URL</span>
                    <p className="text-sm text-violet-900 mt-0.5 break-all font-mono">{acmeDirectoryUrl}</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => copyToClipboard(acmeDirectoryUrl)}
                    className="flex-shrink-0 inline-flex items-center gap-1 text-xs font-medium text-violet-700 hover:text-violet-900 dark:text-violet-200 dark:hover:text-white px-2 py-1 rounded bg-white/60 hover:bg-white dark:bg-violet-500/20 dark:hover:bg-violet-500/40"
                  >
                    <Copy className="w-3.5 h-3.5" />
                    Copy
                  </button>
                </div>
                {!acmeRuntimeEnabled && (
                  <p className="text-xs text-amber-700 mt-2">
                    Note: OpenBao reports ACME as currently disabled at runtime. Click Save to re-apply the configuration.
                  </p>
                )}
              </div>
            )}
          </div>

          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 mt-6">
            <p className="text-xs text-slate-500 sm:flex-1">
              The toggle applies instantly. Use Save to push domain or description changes after the server is already running.
            </p>
            <button
              type="button"
              onClick={handleAcmeSave}
              disabled={acmeSaving}
              className="flex-shrink-0 inline-flex items-center justify-center gap-2 bg-violet-500 hover:bg-violet-600 disabled:bg-violet-300 text-white px-6 py-2.5 rounded-lg text-sm font-medium transition-colors whitespace-nowrap"
            >
              {acmeSaving ? <Loader2 className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />}
              Save ACME settings
            </button>
          </div>
        </div>

        {/* EAB management */}
        <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-6">
          <div className="flex items-center gap-3 mb-6">
            <div className="w-10 h-10 shrink-0 bg-violet-100 rounded-lg flex items-center justify-center">
              <KeyRound className="w-5 h-5 text-violet-600" />
            </div>
            <div className="flex-1">
              <h2 className="text-lg font-semibold text-slate-900">EAB Credentials</h2>
              <p className="text-sm text-slate-500">
                External Account Binding keys. Every ACME account must register with one of these — clients without a valid kid + HMAC key are rejected.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 mb-6">
            <input
              type="text"
              placeholder="Credential name (e.g. 'team-platform')"
              value={newEabName}
              onChange={(e) => setNewEabName(e.target.value)}
              disabled={!acmeEnabled || creatingEab}
              className="flex-1 px-3 py-2 text-sm border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-violet-300 disabled:bg-slate-50 disabled:text-slate-400"
            />
            <button
              type="button"
              onClick={handleEabCreate}
              disabled={!acmeEnabled || creatingEab || !newEabName.trim()}
              className="flex items-center gap-2 bg-violet-500 hover:bg-violet-600 disabled:bg-violet-300 text-white px-4 py-2 rounded-lg text-sm font-medium transition-colors"
            >
              {creatingEab ? <Loader2 className="w-4 h-4 animate-spin" /> : <Plus className="w-4 h-4" />}
              Create
            </button>
          </div>

          {!acmeEnabled && (
            <p className="text-sm text-slate-500 mb-4">
              Enable the ACME server above before creating EAB credentials.
            </p>
          )}

          {newEabResult && (
            <div className="mb-6 p-4 border-2 border-violet-300 bg-violet-50 rounded-lg">
              <div className="flex items-start justify-between gap-3 mb-3">
                <div>
                  <p className="text-sm font-semibold text-violet-900">
                    EAB credential created — copy these values now
                  </p>
                  <p className="text-xs text-violet-700 mt-0.5">
                    The HMAC key is shown only once. After closing this panel it cannot be retrieved.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setNewEabResult(null)}
                  className="text-xs text-violet-700 hover:text-violet-900 underline"
                >
                  Done
                </button>
              </div>
              <div className="space-y-2">
                <div>
                  <label className="text-xs font-medium text-violet-700">KID</label>
                  <div className="flex items-center gap-2 mt-0.5">
                    <code className="flex-1 text-xs bg-white px-3 py-2 rounded border border-violet-200 break-all">{newEabResult.kid}</code>
                    <button
                      type="button"
                      onClick={() => copyToClipboard(newEabResult.kid)}
                      className="flex-shrink-0 inline-flex items-center gap-1 text-xs font-medium text-violet-700 hover:text-violet-900 px-2 py-2 rounded bg-white border border-violet-200"
                    >
                      <Copy className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
                <div>
                  <label className="text-xs font-medium text-violet-700">HMAC key</label>
                  <div className="flex items-center gap-2 mt-0.5">
                    <code className="flex-1 text-xs bg-white px-3 py-2 rounded border border-violet-200 break-all">{newEabResult.hmac_key}</code>
                    <button
                      type="button"
                      onClick={() => copyToClipboard(newEabResult.hmac_key)}
                      className="flex-shrink-0 inline-flex items-center gap-1 text-xs font-medium text-violet-700 hover:text-violet-900 px-2 py-2 rounded bg-white border border-violet-200"
                    >
                      <Copy className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
                {newEabResult.acme_directory && (
                  <div>
                    <label className="text-xs font-medium text-violet-700">ACME directory</label>
                    <div className="flex items-center gap-2 mt-0.5">
                      <code className="flex-1 text-xs bg-white px-3 py-2 rounded border border-violet-200 break-all">{newEabResult.acme_directory}</code>
                      <button
                        type="button"
                        onClick={() => copyToClipboard(newEabResult.acme_directory)}
                        className="flex-shrink-0 inline-flex items-center gap-1 text-xs font-medium text-violet-700 hover:text-violet-900 px-2 py-2 rounded bg-white border border-violet-200"
                      >
                        <Copy className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                )}
                <div className="text-xs text-violet-700 mt-3 pt-3 border-t border-violet-200">
                  {(() => {
                    const extraList = extraDomains
                      .split(/[\s,]+/)
                      .map((s) => s.trim())
                      .filter(Boolean);
                    const merged = Array.from(
                      new Set([...selectedZoneNames, ...extraList]),
                    );
                    const domains = merged.length ? merged : ['example.com'];
                    const apiBase =
                      acmeDnsApiBase || 'http://certdax-acme-server:8053';
                    const directory =
                      newEabResult.acme_directory || acmeDirectoryUrl;
                    const storage = domains.reduce<Record<string, unknown>>(
                      (acc, d) => {
                        acc[d] = {
                          username: newEabResult.kid,
                          password: newEabResult.hmac_key,
                          fulldomain: `_acme-challenge.${d}`,
                          subdomain: `_acme-challenge.${d}`,
                          allowfrom: [],
                        };
                        return acc;
                      },
                      {},
                    );
                    const storageJson = JSON.stringify(storage, null, 2);
                    const legoArgs = domains.map((d) => `-d ${d}`).join(' ');
                    // Detect non-public TLDs. lego performs a SOA
                    // pre-check against public resolvers before it
                    // even calls /update; for .home / .local / .lan /
                    // .internal / .corp / .test that lookup returns
                    // NXDOMAIN and the run aborts before CertDax ever
                    // sees the challenge. --dns.disable-cp skips the
                    // pre-check for those zones.
                    const PRIVATE_TLDS = new Set([
                      'home',
                      'local',
                      'lan',
                      'internal',
                      'corp',
                      'test',
                      'intranet',
                      'private',
                    ]);
                    const hasPrivateTld = domains.some((d) => {
                      const tld = d.split('.').pop() || '';
                      return PRIVATE_TLDS.has(tld.toLowerCase());
                    });
                    // Resolver host normalisation: bare IP / hostname →
                    // append :53. lego accepts comma-separated lists too,
                    // so we leave that intact.
                    const resolverHost = legoResolverHost.trim();
                    const normalisedResolvers = resolverHost
                      ? resolverHost
                          .split(',')
                          .map((h) => h.trim())
                          .filter(Boolean)
                          .map((h) => (h.includes(':') ? h : `${h}:53`))
                          .join(',')
                      : '';
                    const legoFlags = normalisedResolvers
                      ? `--dns acme-dns --dns.resolvers ${normalisedResolvers}`
                      : hasPrivateTld
                        ? '--dns acme-dns --dns.propagation-disable-ans'
                        : '--dns acme-dns';
                    const downloadJson = () => {
                      const blob = new Blob([storageJson + '\n'], {
                        type: 'application/json',
                      });
                      const url = URL.createObjectURL(blob);
                      const a = document.createElement('a');
                      a.href = url;
                      a.download = 'acme-dns.json';
                      document.body.appendChild(a);
                      a.click();
                      document.body.removeChild(a);
                      URL.revokeObjectURL(url);
                    };
                    const toggleZone = (name: string) => {
                      setSelectedZoneNames((prev) =>
                        prev.includes(name)
                          ? prev.filter((n) => n !== name)
                          : [...prev, name],
                      );
                    };
                    if (!acmeServerInstalled) {
                      return (
                        <>
                          <p className="font-medium mb-1">Example lego command (tls-alpn-01, binds :443 on the target host):</p>
                          <code className="block bg-white px-3 py-2 rounded border border-violet-200 break-all whitespace-pre-wrap">
                            {`lego --server ${directory} --eab --kid ${newEabResult.kid} --hmac ${newEabResult.hmac_key} --email ops@example.com --tls ${legoArgs} run`}
                          </code>
                          <p className="text-[11px] text-violet-600/80 mt-2">
                            dns-01 with this internal CA (for wildcards, or hosts without port 443)
                            needs the self-hosted DNS server (ACME-DNS), which is not installed.
                            Certificates through DNS providers are not affected. Set{' '}
                            <code>ACME_DNS_SERVER=1</code> in{' '}
                            <code>.env</code> and run <code>docker compose up -d</code> to add it.
                          </p>
                        </>
                      );
                    }
                    return (
                      <>
                        <p className="font-medium mb-1">Example lego command (dns-01 via the built-in acme-dns resolver):</p>
                        <p className="text-[11px] text-violet-600/80 mb-2">
                          The CertDax resolver does not implement <code>POST /register</code> — your EAB
                          credentials act as the acme-dns username and password. Pre-create the
                          storage file so lego skips registration.
                        </p>

                        <div className="bg-white border border-violet-200 rounded p-3 mb-2 space-y-2">
                          <p className="text-[11px] font-semibold text-violet-800">
                            Domains to include in <code>acme-dns.json</code>
                          </p>
                          {dnsZones.length > 0 ? (
                            <div className="flex flex-wrap gap-1.5">
                              {dnsZones.map((z) => {
                                const active = selectedZoneNames.includes(z.name);
                                return (
                                  <button
                                    key={z.id}
                                    type="button"
                                    onClick={() => toggleZone(z.name)}
                                    className={
                                      'px-2 py-1 rounded border text-[11px] font-mono transition-colors ' +
                                      (active
                                        ? 'bg-violet-600 text-white border-violet-600'
                                        : 'bg-white text-violet-700 border-violet-200 hover:bg-violet-50')
                                    }
                                  >
                                    {z.name}
                                  </button>
                                );
                              })}
                            </div>
                          ) : (
                            <p className="text-[11px] text-violet-600/80 italic">
                              No DNS zones configured yet — add them under{' '}
                              <a
                                href="/dns"
                                className="underline hover:text-violet-800"
                              >
                                DNS
                              </a>{' '}
                              or list extra FQDNs below.
                            </p>
                          )}
                          <div>
                            <label className="block text-[11px] font-semibold text-violet-800 mb-1">
                              Additional FQDNs (one per line, comma- or space-separated)
                            </label>
                            <textarea
                              value={extraDomains}
                              onChange={(e) => setExtraDomains(e.target.value)}
                              rows={2}
                              placeholder="api.example.com&#10;www.example.com"
                              className="w-full px-2 py-1 border border-violet-200 rounded text-[11px] font-mono outline-none focus:ring-1 focus:ring-violet-400"
                            />
                          </div>
                          <div>
                            <label className="block text-[11px] font-semibold text-violet-800 mb-1">
                              certdax-acme-server reachable from the lego host{' '}
                              <span className="text-violet-500 font-normal">
                                (optional, ip[:53] — wires lego's pre-check via{' '}
                                <code>--dns.resolvers</code>)
                              </span>
                            </label>
                            <input
                              type="text"
                              value={legoResolverHost}
                              onChange={(e) => setLegoResolverHost(e.target.value)}
                              placeholder="10.0.0.5  or  resolver.lan:53"
                              className="w-full px-2 py-1 border border-violet-200 rounded text-[11px] font-mono outline-none focus:ring-1 focus:ring-violet-400"
                            />
                            <p className="text-[11px] text-violet-600/80 mt-1">
                              <strong>Tip:</strong> if you point the lego host's{' '}
                              <code>/etc/resolv.conf</code> at <code>certdax-acme-server</code>{' '}
                              as primary DNS, leave this empty — the configured forwarders
                              (DNS page) handle public lookups, the resolver answers
                              authoritatively for your zones, and lego's standard pre-check
                              just works without any extra flags.
                            </p>
                          </div>
                          <div className="flex flex-wrap items-center gap-2 pt-1">
                            <button
                              type="button"
                              onClick={downloadJson}
                              className="inline-flex items-center gap-1 px-2.5 py-1 text-[11px] font-medium rounded bg-violet-600 text-white hover:bg-violet-700"
                            >
                              <Download className="w-3.5 h-3.5" />
                              Download acme-dns.json
                            </button>
                            <button
                              type="button"
                              onClick={() => copyToClipboard(storageJson)}
                              className="inline-flex items-center gap-1 px-2.5 py-1 text-[11px] font-medium rounded bg-white border border-violet-200 text-violet-700 hover:bg-violet-50"
                            >
                              <Copy className="w-3.5 h-3.5" />
                              Copy JSON
                            </button>
                            <span className="text-[11px] text-violet-600/80">
                              {domains.length} domain{domains.length === 1 ? '' : 's'}
                            </span>
                          </div>
                        </div>

                        <code className="block bg-white px-3 py-2 rounded border border-violet-200 break-all whitespace-pre-wrap">
                          {`# 1. Drop the storage file in place (or use the Download button above):
mkdir -p /etc/lego
cat > /etc/lego/acme-dns.json <<'EOF'
${storageJson}
EOF

# 2. Run lego — registration is skipped because the storage file is pre-populated:
ACME_DNS_API_BASE=${apiBase} \\
ACME_DNS_STORAGE_PATH=/etc/lego/acme-dns.json \\
lego --server ${directory} --eab --kid ${newEabResult.kid} --hmac ${newEabResult.hmac_key} --email ops@example.com ${legoFlags} ${legoArgs} run`}
                        </code>
                        {hasPrivateTld && !normalisedResolvers && (
                          <p className="text-[11px] text-amber-700 bg-amber-50 border border-amber-200 rounded px-2 py-1.5 mt-2">
                            <strong>Private TLD detected.</strong> Added{' '}
                            <code>--dns.propagation-disable-ans</code> so lego skips the public-resolver
                            SOA pre-check (which always returns NXDOMAIN for{' '}
                            <code>.home</code>, <code>.local</code>, <code>.lan</code>,{' '}
                            <code>.internal</code>, etc.). For a real propagation check,
                            fill in the resolver host above so lego queries{' '}
                            <code>certdax-acme-server</code> directly.
                          </p>
                        )}
                        {normalisedResolvers && (
                          <p className="text-[11px] text-emerald-700 bg-emerald-50 border border-emerald-200 rounded px-2 py-1.5 mt-2">
                            Pre-check enabled via{' '}
                            <code>--dns.resolvers {normalisedResolvers}</code>. lego will
                            verify the TXT record against{' '}
                            <code>certdax-acme-server</code> instead of public DNS.
                          </p>
                        )}
                        <p className="text-[11px] text-violet-600/80 mt-2">
                          The <code>fulldomain</code> for each entry is{' '}
                          <code>_acme-challenge.&lt;your-domain&gt;</code> — CertDax keys TXT
                          records by the challenge FQDN, so no CNAME delegation is needed.{' '}
                          <code>ACME_DNS_API_BASE</code> must be reachable from the machine
                          running lego.
                        </p>
                        <details className="mt-2">
                          <summary className="cursor-pointer font-medium">Alternative: tls-alpn-01 (binds :443 on the target host)</summary>
                          <code className="block bg-white px-3 py-2 rounded border border-violet-200 break-all whitespace-pre-wrap mt-1">
                            {`lego --server ${directory} --eab --kid ${newEabResult.kid} --hmac ${newEabResult.hmac_key} --email ops@example.com --tls ${legoArgs} run`}
                          </code>
                        </details>
                      </>
                    );
                  })()}
                </div>
              </div>
            </div>
          )}

          {eabList.length === 0 ? (
            <p className="text-sm text-slate-500 text-center py-8">No EAB credentials yet.</p>
          ) : (() => {
            const revokedCount = eabList.filter((e) => e.revoked_at).length;
            const visibleEab = showRevokedEab ? eabList : eabList.filter((e) => !e.revoked_at);
            const activeCount = eabList.length - revokedCount;
            return (
              <>
                {revokedCount > 0 && (
                  <div className="flex items-center justify-end mb-2">
                    <button
                      type="button"
                      onClick={() => setShowRevokedEab((v) => !v)}
                      className="text-xs text-slate-500 hover:text-slate-700 underline"
                    >
                      {showRevokedEab
                        ? `Hide revoked (${revokedCount})`
                        : `Show revoked (${revokedCount})`}
                    </button>
                  </div>
                )}
                {visibleEab.length === 0 ? (
                  <p className="text-sm text-slate-500 text-center py-8">
                    No active EAB credentials. {revokedCount} revoked credential{revokedCount === 1 ? '' : 's'} hidden.
                  </p>
                ) : (
                  <div className="overflow-x-auto -mx-6 px-6">
                    <table className="min-w-[640px] w-full divide-y divide-slate-200">
                      <thead>
                        <tr>
                          <th className="text-left text-xs font-medium text-slate-500 uppercase tracking-wider py-2 pr-4">Name</th>
                          <th className="text-left text-xs font-medium text-slate-500 uppercase tracking-wider py-2 pr-4">KID</th>
                          <th className="text-left text-xs font-medium text-slate-500 uppercase tracking-wider py-2 pr-4">Created</th>
                          <th className="text-left text-xs font-medium text-slate-500 uppercase tracking-wider py-2 pr-4">Status</th>
                          <th className="text-right text-xs font-medium text-slate-500 uppercase tracking-wider py-2"></th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {visibleEab.map((eab) => (
                          <tr key={eab.id}>
                            <td className="py-3 pr-4 text-sm text-slate-900 font-medium whitespace-nowrap">{eab.name}</td>
                            <td className="py-3 pr-4 text-xs text-slate-500 font-mono whitespace-nowrap">{eab.kid}</td>
                            <td className="py-3 pr-4 text-sm text-slate-600">
                              {new Date(eab.created_at).toLocaleDateString()}
                            </td>
                            <td className="py-3 pr-4">
                              {eab.revoked_at ? (
                                <span className="text-xs font-medium px-2 py-0.5 rounded-full bg-slate-100 text-slate-500">Revoked</span>
                              ) : (
                                <span className="text-xs font-medium px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700">Active</span>
                              )}
                            </td>
                            <td className="py-3 text-right">
                              {!eab.revoked_at && (
                                <div className="inline-flex items-center gap-2">
                                  <button
                                    type="button"
                                    onClick={() => handleEabRevealOpen(eab)}
                                    className="inline-flex items-center gap-1 text-xs font-medium text-slate-600 hover:text-slate-900 px-2 py-1 rounded hover:bg-slate-100"
                                    title="Re-display HMAC (admin password required)"
                                  >
                                    Show HMAC
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => handleEabRevoke(eab.kid)}
                                    className="inline-flex items-center gap-1 text-xs font-medium text-rose-600 hover:text-rose-800 px-2 py-1 rounded hover:bg-rose-50"
                                  >
                                    <Trash2 className="w-3.5 h-3.5" />
                                    Revoke
                                  </button>
                                </div>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
                {activeCount === 0 && revokedCount > 0 && !showRevokedEab && null}
              </>
            );
          })()}
        </div>

        {/* ACME Activity (RFC 0002) — live SSE stream of TXT pushes,
            DNS lookups, validations and auth failures. Renders only
            when the ACME server is enabled. */}
        <div className="bg-white shadow rounded-lg p-6 mt-6">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h2 className="text-lg font-semibold text-slate-900">ACME Activity</h2>
              <p className="text-xs text-slate-500 mt-1">
                Live tail of TXT updates, DNS queries and validation outcomes from the resolver.
              </p>
            </div>
            <span
              className={
                'text-xs font-medium px-2 py-0.5 rounded-full ' +
                (activityConnected
                  ? 'bg-emerald-50 text-emerald-700'
                  : 'bg-slate-100 text-slate-500')
              }
            >
              {activityConnected ? 'Connected' : 'Disconnected'}
            </span>
          </div>
          {activityEvents.length === 0 ? (
            <p className="text-sm text-slate-500 text-center py-8">
              No events yet. Activity appears here as soon as the resolver
              receives a TXT update or a DNS query.
            </p>
          ) : (
            <div className="max-h-96 overflow-y-auto">
              <table className="min-w-full divide-y divide-slate-200">
                <thead className="sticky top-0 bg-white">
                  <tr>
                    <th className="text-left text-xs font-medium text-slate-500 uppercase tracking-wider py-2 pr-4">Time</th>
                    <th className="text-left text-xs font-medium text-slate-500 uppercase tracking-wider py-2 pr-4">Kind</th>
                    <th className="text-left text-xs font-medium text-slate-500 uppercase tracking-wider py-2 pr-4">FQDN</th>
                    <th className="text-left text-xs font-medium text-slate-500 uppercase tracking-wider py-2 pr-4">EAB</th>
                    <th className="text-left text-xs font-medium text-slate-500 uppercase tracking-wider py-2 pr-4">From</th>
                    <th className="text-right text-xs font-medium text-slate-500 uppercase tracking-wider py-2"></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {activityEvents.map((ev, i) => (
                    <tr key={`${ev.id ?? i}-${ev.occurred_at}`}>
                      <td className="py-2 pr-4 text-xs text-slate-500 font-mono">
                        {new Date(ev.occurred_at).toLocaleTimeString()}
                      </td>
                      <td className="py-2 pr-4 text-xs">
                        <span
                          className={
                            'font-medium px-2 py-0.5 rounded-full ' +
                            (ev.success === false
                              ? 'bg-rose-50 text-rose-700'
                              : ev.kind === 'dns_query'
                              ? 'bg-sky-50 text-sky-700'
                              : ev.kind === 'txt_set'
                              ? 'bg-emerald-50 text-emerald-700'
                              : 'bg-slate-100 text-slate-700')
                          }
                        >
                          {ev.kind}
                        </span>
                      </td>
                      <td className="py-2 pr-4 text-xs text-slate-700 font-mono break-all max-w-xs">{ev.fqdn || '—'}</td>
                      <td className="py-2 pr-4 text-xs text-slate-500 font-mono">
                        {ev.eab_kid ? ev.eab_kid.slice(0, 12) + '…' : '—'}
                      </td>
                      <td className="py-2 pr-4 text-xs text-slate-500 font-mono">{ev.source_ip || '—'}</td>
                      <td className="py-2 text-right text-xs text-slate-400">
                        {ev.details ? JSON.stringify(ev.details) : ''}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* HMAC reveal modal */}
        {revealState && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
            <div className="bg-white rounded-lg shadow-xl max-w-md w-full p-6">
              <h3 className="text-lg font-semibold text-slate-900">Reveal EAB HMAC</h3>
              <p className="text-sm text-slate-600 mt-1">
                Re-displays the HMAC for <span className="font-medium">{revealState.name}</span>.
                This action is recorded in the audit log.
              </p>
              {revealState.hmac_key ? (
                <div className="mt-4 space-y-3">
                  <div>
                    <label className="block text-xs font-medium text-slate-500 uppercase tracking-wider">KID</label>
                    <p className="font-mono text-xs text-slate-700 break-all bg-slate-50 p-2 rounded mt-1">{revealState.kid}</p>
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-slate-500 uppercase tracking-wider">HMAC Key</label>
                    <p className="font-mono text-xs text-slate-700 break-all bg-amber-50 p-2 rounded mt-1">{revealState.hmac_key}</p>
                  </div>
                  <div className="flex justify-end gap-2 pt-2">
                    <button
                      type="button"
                      onClick={() => copyToClipboard(revealState.hmac_key!)}
                      className="px-3 py-1.5 text-sm bg-slate-100 hover:bg-slate-200 text-slate-700 rounded"
                    >
                      Copy
                    </button>
                    <button
                      type="button"
                      onClick={() => setRevealState(null)}
                      className="px-3 py-1.5 text-sm bg-slate-900 hover:bg-slate-800 text-white rounded"
                    >
                      Close
                    </button>
                  </div>
                </div>
              ) : (
                <div className="mt-4 space-y-3">
                  <div>
                    <label className="block text-xs font-medium text-slate-500 uppercase tracking-wider">Confirm with your password</label>
                    <input
                      type="password"
                      autoFocus
                      value={revealState.password}
                      onChange={(e) => setRevealState({ ...revealState, password: e.target.value })}
                      onKeyDown={(e) => { if (e.key === 'Enter') handleEabRevealSubmit(); }}
                      className="mt-1 w-full border border-slate-300 rounded px-3 py-2 text-sm"
                    />
                  </div>
                  {revealState.error && (
                    <p className="text-sm text-rose-700 bg-rose-50 px-2 py-1.5 rounded">{revealState.error}</p>
                  )}
                  <div className="flex justify-end gap-2 pt-2">
                    <button
                      type="button"
                      onClick={() => setRevealState(null)}
                      className="px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-100 rounded"
                    >
                      Cancel
                    </button>
                    <button
                      type="button"
                      disabled={revealState.busy || !revealState.password}
                      onClick={handleEabRevealSubmit}
                      className="px-3 py-1.5 text-sm bg-slate-900 hover:bg-slate-800 disabled:bg-slate-400 text-white rounded"
                    >
                      {revealState.busy ? 'Verifying…' : 'Reveal'}
                    </button>
                  </div>
                </div>
              )}
            </div>
          </div>
        )}
      </div>
      )}
    </div>
  );
}
