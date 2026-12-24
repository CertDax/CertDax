import { useEffect, useMemo, useState, useRef } from 'react';
import { useParams, useNavigate, useLocation } from 'react-router-dom';
import { format } from 'date-fns';
import {
  ArrowLeft,
  Trash2,
  RefreshCw,
  Copy,
  Check,
  Eye,
  EyeOff,
  Wifi,
  WifiOff,
  Container,
  Cpu,
  ShieldCheck,
  AlertTriangle,
  Server,
  ScrollText,
  Lock,
  Unlock,
  CheckCircle,
  XCircle,
  Clock,
  Globe,
  BookOpen,
  ChevronDown,
  ChevronRight,
  Plus,
  X,
  KeyRound,
  Network,
  Route,
  Box,
  Database,
} from 'lucide-react';
import api from '../services/api';
import type { K8sOperator, K8sManagedCert, Certificate, SelfSignedCertificate } from '../types';
import StatusBadge from '../components/StatusBadge';

export default function K8sOperatorDetailPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const location = useLocation();
  const [operator, setOperator] = useState<K8sOperator | null>(null);
  const [loading, setLoading] = useState(true);
  const [newToken, setNewToken] = useState('');
  const [showToken, setShowToken] = useState(false);
  const [copied, setCopied] = useState('');
  const [patchShell, setPatchShell] = useState<'bash' | 'pwsh7' | 'pwsh5'>('bash');
  const [helmShell, setHelmShell] = useState<'bash' | 'powershell'>('bash');
  const [autoScroll, setAutoScroll] = useState(true);
  const [showSetupGuide, setShowSetupGuide] = useState<boolean | null>(null);
  const [showUsageGuide, setShowUsageGuide] = useState(false);
  const logContainerRef = useRef<HTMLDivElement>(null);
  const prevLogCountRef = useRef(0);

  // Admin flag controls whether the lock toggle is shown.
  const [isAdmin, setIsAdmin] = useState(false);
  const [togglingLock, setTogglingLock] = useState(false);

  useEffect(() => {
    api.get('/auth/me')
      .then(({ data }) => setIsAdmin(!!data?.is_admin))
      .catch(() => setIsAdmin(false));
  }, []);

  // Credentials passed from create flow (only available once)
  const initialCredentials = useRef(
    (location.state as {
      operatorToken?: string;
      apiKey?: string;
      enrolment?: {
        vault_addr?: string;
        role_id?: string;
        wrap_token?: string;
        common_name?: string;
        ca_chain_pem?: string;
        backend_url?: string;
        error?: string;
      };
    } | null) ?? {}
  );
  const [credentials, setCredentials] = useState<{
    operatorToken?: string;
    apiKey?: string;
    enrolment?: {
      vault_addr?: string;
      role_id?: string;
      wrap_token?: string;
      common_name?: string;
      ca_chain_pem?: string;
      backend_url?: string;
      error?: string;
    };
  }>(initialCredentials.current);

  // Deploy certificate modal state
  const [showDeployModal, setShowDeployModal] = useState(false);
  const [deployCertType, setDeployCertType] = useState<'selfsigned' | 'acme'>('selfsigned');
  const [deployCertId, setDeployCertId] = useState<number | ''>('');
  const [deploySecretName, setDeploySecretName] = useState('');
  const [deployNamespace, setDeployNamespace] = useState('default');
  const [deploySyncInterval, setDeploySyncInterval] = useState('1h');
  const [deployIncludeCA, setDeployIncludeCA] = useState(true);
  const [deploySubmitting, setDeploySubmitting] = useState(false);
  const [availableCerts, setAvailableCerts] = useState<(Certificate | SelfSignedCertificate)[]>([]);
  const [deployments, setDeployments] = useState<{ id: number; certificate_id: number; certificate_type: string; secret_name: string; namespace: string }[]>([]);
  const [deletingKeys, setDeletingKeys] = useState<Set<string>>(new Set());
  const [showLogsModal, setShowLogsModal] = useState(false);

  // Uninstall modal: shows the user the helm uninstall command they need to
  // run themselves, instead of having CertDax silently delete the operator's
  // Deployment from the cluster (which is risky for cluster-scoped workloads).
  const [showUninstallModal, setShowUninstallModal] = useState(false);
  const [removingRecord, setRemovingRecord] = useState(false);

  const helmInstallCmd = useMemo(() => {
    const isLocal = ['localhost', '127.0.0.1'].includes(window.location.hostname);
    // Dev-mode (localhost): assume kind on host. Use chart from local clone,
    // local image already loaded via `kind load docker-image`, and override
    // apiUrl/vault.addr to the host-visible address from inside kind pods.
    const apiUrl = isLocal
      ? 'https://frontend.certdax.internal:8443/api'
      : `${window.location.origin}/api`;
    const esc = helmShell === 'bash' ? '\\' : '`';
    const cluster = operator?.cluster_name || 'my-cluster';
    const apiKey = credentials.apiKey || '<YOUR_API_KEY>';
    const operatorToken = credentials.operatorToken || '<OPERATOR_TOKEN>';
    const chartRef = isLocal
      ? './kubernetes-operator/helm/certdax-operator'
      : 'certdax/certdax-operator';

    const enr = credentials.enrolment;
    const hasVault = !!(enr && !enr.error && enr.role_id && enr.wrap_token && enr.common_name && enr.ca_chain_pem);

    if (!hasVault) {
      // Legacy bearer-only flow (kept as fallback when Vault enrolment failed
      // or this build/cluster has no OpenBao).
      return `helm install certdax-operator ${chartRef} ${esc}\n  --namespace certdax-system --create-namespace ${esc}\n  --set certdax.apiUrl=${apiUrl} ${esc}\n  --set certdax.apiKey=${apiKey} ${esc}\n  --set certdax.operatorToken=${operatorToken} ${esc}\n  --set clusterName=${cluster}`;
    }

    // RFC 0001 §6.3: AppRole + mTLS heartbeat. The operator must unwrap a
    // wrap_token via OpenBao before it talks to the backend, so we ship
    // the wrap_token, role_id, common_name and CA bundle alongside the
    // legacy api_key (kept for now for the certificate-fetch path).
    // Trust the backend's bundle.vault_addr (driven by VAULT_AGENT_ADDR or
    // derived from AGENT_BACKEND_URL). In dev mode the host part of that URL
    // is whatever hostname the admin is browsing on (typically `localhost`),
    // but the operator pod runs in kind where `localhost` is the pod itself.
    // Rewrite to the kind-reachable hostAlias so it matches `apiUrl`.
    let vaultAddr = enr!.vault_addr || '';
    if (isLocal) {
      vaultAddr = vaultAddr.replace(
        /^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?/i,
        'https://frontend.certdax.internal:8443',
      );
    }
    const roleId = enr!.role_id || '';
    const wrapToken = enr!.wrap_token || '';
    const commonName = enr!.common_name || '';
    const caPem = (enr!.ca_chain_pem || '').trimEnd();
    // Backend's AGENT_BACKEND_URL is the mTLS endpoint the heartbeat
    // must hit (e.g. https://host:10443). The /api suffix is the same
    // path layout as apiUrl, so we just append it.
    let mtlsApiUrl = (enr!.backend_url || '').replace(/\/+$/, '');
    if (mtlsApiUrl) {
      mtlsApiUrl = `${mtlsApiUrl}/api`;
      if (isLocal) {
        mtlsApiUrl = mtlsApiUrl.replace(
          /^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?/i,
          'https://frontend.certdax.internal:8443',
        );
      }
    }

    // Dev-only `--set` lines: pull the operator image from the host's local
    // store (loaded via `kind load docker-image`) and resolve the made-up
    // hostnames `frontend.certdax.internal` to the kind-pod-reachable host IP.
    const devExtraBash = isLocal
      ? [
          `  --set image.repository=localhost/certdax-operator ${esc}`,
          `  --set image.tag=dev ${esc}`,
          `  --set image.pullPolicy=IfNotPresent ${esc}`,
          `  --set hostAliases[0].ip=169.254.1.2 ${esc}`,
          `  --set 'hostAliases[0].hostnames[0]=frontend.certdax.internal' ${esc}`,
        ]
      : [];
    const devExtraPwsh = isLocal
      ? ` --set image.repository=localhost/certdax-operator --set image.tag=dev --set image.pullPolicy=IfNotPresent --set hostAliases[0].ip=169.254.1.2 --set 'hostAliases[0].hostnames[0]=frontend.certdax.internal'`
      : '';

    if (helmShell === 'bash') {
      return [
        `cat > ca.pem <<'EOF'`,
        caPem,
        `EOF`,
        ``,
        `helm install certdax-operator ${chartRef} ${esc}`,
        `  --namespace certdax-system --create-namespace ${esc}`,
        `  --set certdax.apiUrl=${apiUrl} ${esc}`,
        ...(mtlsApiUrl ? [`  --set certdax.mtlsApiUrl=${mtlsApiUrl} ${esc}`] : []),
        `  --set certdax.apiKey=${apiKey} ${esc}`,
        `  --set clusterName=${cluster} ${esc}`,
        `  --set vault.enabled=true ${esc}`,
        `  --set vault.addr=${vaultAddr} ${esc}`,
        `  --set vault.roleId=${roleId} ${esc}`,
        `  --set vault.wrapToken=${wrapToken} ${esc}`,
        `  --set vault.commonName=${commonName} ${esc}`,
        ...devExtraBash,
        `  --set-file certdax.caBundle=./ca.pem`,
      ].join('\n');
    }

    // PowerShell: paste-proof variant. Here-strings + backtick-continuations
    // get mangled by PSReadLine bracketed-paste in some terminals, so we
    // base64-encode the PEM and chain both statements on one line with `;`
    // to guarantee write-then-install order. NOTE: [IO.File]::WriteAllBytes
    // uses [Environment]::CurrentDirectory, NOT $PWD — so we explicitly
    // resolve against $PWD to match helm's `./ca.pem` lookup.
    const caB64 = btoa(caPem + '\n');
    const pwshMtls = mtlsApiUrl ? ` --set certdax.mtlsApiUrl=${mtlsApiUrl}` : '';
    return `[IO.File]::WriteAllBytes((Join-Path $PWD 'ca.pem'),[Convert]::FromBase64String("${caB64}"));helm install certdax-operator ${chartRef} --namespace certdax-system --create-namespace --set certdax.apiUrl=${apiUrl}${pwshMtls} --set certdax.apiKey=${apiKey} --set clusterName=${cluster} --set vault.enabled=true --set vault.addr=${vaultAddr} --set vault.roleId=${roleId} --set vault.wrapToken=${wrapToken} --set vault.commonName=${commonName}${devExtraPwsh} --set-file certdax.caBundle=./ca.pem`;
  }, [helmShell, credentials.apiKey, credentials.operatorToken, credentials.enrolment, operator?.cluster_name]);

  const fetchOperator = async () => {
    try {
      const { data } = await api.get(`/k8s-operators/${id}`);
      setOperator(data);
      // Also fetch deployments so we know the deployment IDs for delete
      try {
        const { data: deps } = await api.get(`/k8s-operators/${id}/deployments`);
        setDeployments(deps);
      } catch {}
    } catch (err: unknown) {
      // Only bounce back to the overview when the backend explicitly says
      // the operator no longer exists (most commonly because it finished
      // self-uninstalling). Transient network errors / 5xx must NOT trigger
      // a redirect or the user gets booted off the page during a hiccup.
      const e = err as { response?: { status?: number } };
      if (e?.response?.status === 404) {
        navigate('/k8s-operators');
        return;
      }
      // For other errors, swallow silently — the next poll will retry.
    }
    setLoading(false);
  };

  useEffect(() => {
    fetchOperator();
    const interval = setInterval(fetchOperator, 5000);
    return () => clearInterval(interval);
  }, [id]);

  // Clear deletingKeys when deleted certs disappear from the operator's reported list
  useEffect(() => {
    if (!operator?.certificates || deletingKeys.size === 0) return;
    const reportedKeys = new Set(
      operator.certificates.map((c: any) => `${c.certificate_id}:${c.type}`),
    );
    setDeletingKeys((prev) => {
      let changed = false;
      const next = new Set(prev);
      for (const key of next) {
        if (!reportedKeys.has(key)) {
          next.delete(key);
          changed = true;
        }
      }
      return changed ? next : prev;
    });
  }, [operator?.certificates]);

  useEffect(() => {
    const newCount = operator?.recent_logs?.length || 0;
    if (autoScroll && logContainerRef.current && newCount !== prevLogCountRef.current) {
      logContainerRef.current.scrollTop = logContainerRef.current.scrollHeight;
    }
    prevLogCountRef.current = newCount;
  }, [operator?.recent_logs, autoScroll]);

  // Auto-show setup guide when operator hasn't connected yet, auto-collapse once online
  useEffect(() => {
    if (!operator) return;
    if (showSetupGuide === null) {
      setShowSetupGuide(!operator.last_seen);
    } else if (showSetupGuide && operator.last_seen) {
      setShowSetupGuide(false);
    }
  }, [operator?.last_seen]);

  const helmUninstallCmd = useMemo(() => {
    const ns = operator?.namespace || 'certdax-system';
    // Helm release name defaults to `certdax-operator` per the install
    // instructions we render elsewhere on this page. Users who chose a
    // different release name will need to adjust this themselves.
    const release = 'certdax-operator';
    return `helm uninstall ${release} --namespace ${ns}`;
  }, [operator?.namespace]);

  const handleDelete = async (force = false) => {
    if (!operator) return;
    if (operator.protected && !isAdmin) {
      alert('This operator is locked. Ask an administrator to unlock it before deleting.');
      return;
    }

    // Force-delete path (only reachable from the "Force delete" button that
    // appears while a pending_uninstall is in progress) skips the modal and
    // just removes the DB record — the user has already been warned.
    if (force) {
      const ok = confirm('Force delete operator?\n\nThis will remove the record immediately without waiting for the operator to delete its own Deployment. Use this when the operator is running an old version that does not support remote uninstall. Any remaining in-cluster resources (Deployment, helm release, RBAC) will need to be cleaned up manually. This cannot be undone.');
      if (!ok) return;
      try {
        await api.delete(`/k8s-operators/${id}?force=true`);
        navigate('/k8s-operators');
      } catch (err: unknown) {
        const e = err as { response?: { data?: { detail?: string } }; message?: string };
        alert(e?.response?.data?.detail || e?.message || 'Failed to delete operator');
      }
      return;
    }

    // Normal delete: open the uninstall instructions modal.
    setShowUninstallModal(true);
  };

  // Called from the modal after the user has run `helm uninstall` themselves.
  // Removes only the CertDax DB record (no remote uninstall request to the
  // operator) so we never silently delete cluster-scoped workloads.
  const handleConfirmRemoveRecord = async () => {
    if (!operator) return;
    setRemovingRecord(true);
    try {
      await api.delete(`/k8s-operators/${id}?force=true`);
      setShowUninstallModal(false);
      navigate('/k8s-operators');
    } catch (err: unknown) {
      const e = err as { response?: { data?: { detail?: string } }; message?: string };
      alert(e?.response?.data?.detail || e?.message || 'Failed to delete operator');
    } finally {
      setRemovingRecord(false);
    }
  };

  const handleToggleLock = async () => {
    if (!operator) return;
    setTogglingLock(true);
    try {
      await api.put(`/k8s-operators/${id}/protected`, { protected: !operator.protected });
      await fetchOperator();
    } catch (err: unknown) {
      const e = err as { response?: { data?: { detail?: string } }; message?: string };
      alert(e?.response?.data?.detail || e?.message || 'Failed to toggle lock');
    } finally {
      setTogglingLock(false);
    }
  };

  const handleReenrol = async () => {
    if (!confirm('Issue a new Vault enrolment bundle? The previous bundle stops working. The new wrap token is single-use and valid for 10 minutes, so install or update the operator right after.')) return;
    try {
      const { data } = await api.post(`/k8s-operators/${id}/enroll`);
      setCredentials((c) => ({ ...c, enrolment: data }));
      setShowSetupGuide(true);
    } catch (err: unknown) {
      const e = err as { response?: { data?: { detail?: string } }; message?: string };
      alert(e?.response?.data?.detail || e?.message || 'Failed to issue enrolment bundle');
    }
  };

  const handleRegenerateToken = async () => {
    if (!confirm('Regenerate operator token? The current token will stop working immediately.')) return;
    const { data } = await api.post(`/k8s-operators/${id}/regenerate-token`);
    setNewToken(data.operator_token);
    setShowToken(true);
  };

  const copyToClipboard = (text: string, key: string) => {
    if (navigator.clipboard) {
      navigator.clipboard.writeText(text);
    } else {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      document.body.removeChild(ta);
    }
    setCopied(key);
    setTimeout(() => setCopied(''), 2000);
  };

  const openDeployModal = async () => {
    setDeployCertType('selfsigned');
    setDeployCertId('');
    setDeploySecretName('');
    setDeployNamespace(
      operator?.available_namespaces?.includes('default')
        ? 'default'
        : operator?.available_namespaces?.[0] || 'default'
    );
    setDeploySyncInterval('1h');
    setDeployIncludeCA(true);
    setShowDeployModal(true);
    // Fetch available certificates
    try {
      const { data } = await api.get('/self-signed');
      setAvailableCerts(data);
    } catch {
      setAvailableCerts([]);
    }
  };

  const onDeployCertTypeChange = async (type: 'selfsigned' | 'acme') => {
    setDeployCertType(type);
    setDeployCertId('');
    try {
      const endpoint = type === 'selfsigned' ? '/self-signed' : '/certificates';
      const { data } = await api.get(endpoint);
      setAvailableCerts(data);
    } catch {
      setAvailableCerts([]);
    }
  };

  const handleDeleteDeployment = async (certId: number, certType: string, dashboardManaged?: boolean) => {
    const dep = deployments.find(d => d.certificate_id === certId && d.certificate_type === certType);
    const key = `${certId}:${certType}`;
    if (dep || dashboardManaged) {
      // Dashboard-deployed cert: remove the deployment record
      if (!confirm('Remove this certificate deployment? The operator will delete the TLS secret from the cluster.')) return;
      setDeletingKeys(prev => new Set(prev).add(key));
      try {
        if (dep) {
          await api.delete(`/k8s-operators/${id}/deployments/${dep.id}`);
        }
        fetchOperator();
      } catch (err) {
        console.error('Delete deployment failed', err);
        setDeletingKeys(prev => { const s = new Set(prev); s.delete(key); return s; });
      }
    } else {
      // YAML-created cert: request CR deletion via the operator
      if (!confirm('Delete this certificate CR from the cluster? The operator will remove the TLS secret and the CRD.')) return;
      setDeletingKeys(prev => new Set(prev).add(key));
      try {
        await api.post(`/k8s-operators/${id}/delete-cr`, {
          certificate_id: certId,
          certificate_type: certType,
        });
        fetchOperator();
      } catch (err) {
        console.error('Delete CR failed', err);
        setDeletingKeys(prev => { const s = new Set(prev); s.delete(key); return s; });
      }
    }
  };

  const handleDeploy = async () => {
    if (!deployCertId || !deploySecretName) return;
    setDeploySubmitting(true);
    try {
      await api.post(`/k8s-operators/${id}/deployments`, {
        certificate_id: deployCertId,
        certificate_type: deployCertType,
        secret_name: deploySecretName,
        namespace: deployNamespace,
        sync_interval: deploySyncInterval,
        include_ca: deployIncludeCA,
      });
      setShowDeployModal(false);
      fetchOperator();
    } catch (err) {
      console.error('Deploy failed', err);
    }
    setDeploySubmitting(false);
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-emerald-500" />
      </div>
    );
  }

  if (!operator) return null;

  return (
    <div>
      {/* Header */}
      <div className="mb-6">
        <div className="flex items-start gap-3">
          <button
            onClick={() => navigate('/k8s-operators')}
            className="p-2 text-slate-400 hover:text-slate-600 hover:bg-slate-100 rounded-lg mt-0.5 shrink-0"
          >
            <ArrowLeft className="w-5 h-5" />
          </button>
          <div
            className={`w-10 h-10 rounded-lg flex items-center justify-center shrink-0 ${
              operator.status === 'online'
                ? 'bg-emerald-100'
                : 'bg-red-100'
            }`}
          >
            {operator.status === 'online' ? (
              <Wifi className="w-5 h-5 text-emerald-600" />
            ) : (
              <WifiOff className="w-5 h-5 text-red-600" />
            )}
          </div>
          <div className="flex-1 min-w-0">
            <h1 className="text-2xl font-bold text-slate-900 break-words">{operator.name}</h1>
            <div className="flex flex-wrap items-center gap-2 mt-0.5">
              <StatusBadge status={operator.status} />
              {operator.operator_version && (
                <span className="text-xs text-slate-400">v{operator.operator_version}</span>
              )}
            </div>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2 mt-3">
          <button
            onClick={handleRegenerateToken}
            className="flex items-center gap-1.5 px-3 py-1.5 text-blue-600 bg-blue-50 hover:bg-blue-100 rounded-lg text-sm font-medium transition-colors"
          >
            <RefreshCw className="w-4 h-4" />
            Regenerate token
          </button>
          <button
            onClick={handleReenrol}
            className="flex items-center gap-1.5 px-3 py-1.5 text-indigo-600 bg-indigo-50 hover:bg-indigo-100 rounded-lg text-sm font-medium transition-colors"
          >
            <KeyRound className="w-4 h-4" />
            New enrolment
          </button>
          <button
            onClick={() => setShowLogsModal(true)}
            className="flex items-center gap-1.5 px-3 py-1.5 text-slate-600 border border-slate-200 rounded-lg hover:bg-slate-50 text-sm font-medium transition-colors"
          >
            <ScrollText className="w-4 h-4" />
            Live Logs
            {(operator.recent_logs?.length || 0) > 0 && (
              <span className="inline-flex items-center justify-center w-5 h-5 bg-emerald-100 text-emerald-700 rounded-full text-xs font-bold">
                {(operator.recent_logs?.length || 0) > 99 ? '99+' : operator.recent_logs?.length}
              </span>
            )}
          </button>
          {isAdmin && (
            <button
              onClick={handleToggleLock}
              disabled={togglingLock}
              title={operator.protected ? 'Unlock: allow this operator to be deleted' : 'Lock: prevent this operator from being deleted by non-administrators'}
              className={`flex items-center gap-1.5 px-3 py-1.5 border rounded-lg text-sm font-medium transition-colors disabled:opacity-50 ${
                operator.protected
                  ? 'text-amber-700 border-amber-200 bg-amber-50 hover:bg-amber-100'
                  : 'text-slate-600 border-slate-200 hover:bg-slate-50'
              }`}
            >
              {operator.protected ? <Lock className="w-4 h-4" /> : <Unlock className="w-4 h-4" />}
              {operator.protected ? 'Locked' : 'Unlocked'}
            </button>
          )}
          {operator.protected && !isAdmin && (
            <span
              className="flex items-center gap-1.5 px-3 py-1.5 bg-amber-50 text-amber-700 border border-amber-200 rounded-lg text-sm font-medium"
              title="This operator is locked by an administrator and cannot be deleted."
            >
              <Lock className="w-4 h-4" />
              Locked
            </span>
          )}
          {operator.pending_uninstall && (
            <span
              className="flex items-center gap-1.5 px-3 py-1.5 bg-orange-50 text-orange-700 border border-orange-200 rounded-lg text-sm font-medium"
              title="Uninstall requested; waiting for the operator to remove itself from the cluster."
            >
              <Trash2 className="w-4 h-4" />
              Uninstalling…
            </span>
          )}
          {operator.pending_uninstall && isAdmin ? (
            <button
              onClick={() => handleDelete(true)}
              title="Force delete this record without waiting for the operator to self-uninstall (use for old operator versions that do not support remote uninstall)."
              className="flex items-center gap-1.5 px-3 py-1.5 text-white bg-red-600 hover:bg-red-700 rounded-lg text-sm font-medium transition-colors"
            >
              <Trash2 className="w-4 h-4" />
              Force delete
            </button>
          ) : (
            <button
              onClick={() => handleDelete(false)}
              disabled={(operator.protected && !isAdmin) || operator.pending_uninstall}
              title={operator.protected && !isAdmin ? 'Locked by an administrator' : operator.pending_uninstall ? 'Uninstall already in progress' : 'Show uninstall instructions and remove this operator from CertDax'}
              className="flex items-center gap-1.5 px-3 py-1.5 text-red-600 bg-red-50 hover:bg-red-100 rounded-lg text-sm font-medium transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
            >
              <Trash2 className="w-4 h-4" />
              Delete
            </button>
          )}
        </div>
      </div>

      {/* New token banner */}
      {newToken && (
        <div className="bg-amber-50 border border-amber-200 rounded-xl p-4 mb-6">
          <p className="text-sm font-medium text-amber-800 mb-2">New operator token (shown once)</p>
          <div className="flex items-center gap-2">
            <div className="flex-1 bg-white rounded-lg px-4 py-2 font-mono text-sm break-all border border-amber-200">
              {showToken ? newToken : '•'.repeat(40)}
            </div>
            <button
              onClick={() => setShowToken(!showToken)}
              className="p-2 text-amber-600 hover:text-amber-700 rounded-lg"
            >
              {showToken ? <EyeOff className="w-5 h-5" /> : <Eye className="w-5 h-5" />}
            </button>
            <button
              onClick={() => copyToClipboard(newToken, 'new-token')}
              className="p-2 text-amber-600 hover:text-amber-700 rounded-lg"
            >
              {copied === 'new-token' ? (
                <Check className="w-5 h-5 text-emerald-500" />
              ) : (
                <Copy className="w-5 h-5" />
              )}
            </button>
          </div>
          <div className="mt-3">
            <div className="flex items-center justify-between mb-1">
              <p className="text-xs font-medium text-amber-700">Apply to Kubernetes:</p>
              <div className="flex rounded-md overflow-hidden border border-amber-300 text-xs">
                <button
                  onClick={() => setPatchShell('bash')}
                  className={`px-2.5 py-0.5 font-medium transition-colors ${patchShell === 'bash' ? 'bg-amber-200 text-amber-900' : 'bg-white text-amber-600 hover:bg-amber-50'}`}
                >
                  Bash
                </button>
                <button
                  onClick={() => setPatchShell('pwsh7')}
                  className={`px-2.5 py-0.5 font-medium transition-colors border-l border-amber-300 ${patchShell === 'pwsh7' ? 'bg-amber-200 text-amber-900' : 'bg-white text-amber-600 hover:bg-amber-50'}`}
                >
                  PowerShell 7+
                </button>
                <button
                  onClick={() => setPatchShell('pwsh5')}
                  className={`px-2.5 py-0.5 font-medium transition-colors border-l border-amber-300 ${patchShell === 'pwsh5' ? 'bg-amber-200 text-amber-900' : 'bg-white text-amber-600 hover:bg-amber-50'}`}
                >
                  PowerShell 5
                </button>
              </div>
            </div>
            <div className="relative bg-slate-900 rounded-lg p-3">
              <pre className="text-xs text-emerald-400 font-mono whitespace-pre-wrap break-all">
{patchShell === 'bash'
  ? `kubectl patch secret certdax-operator-operator-token -n certdax-system \\\n  -p '{"data":{"operator-token":"${btoa(newToken)}"}}' && \\\nkubectl rollout restart deployment certdax-operator -n certdax-system`
  : patchShell === 'pwsh7'
  ? `$json = '{"data":{"operator-token":"${btoa(newToken)}"}}'
kubectl patch secret certdax-operator-operator-token -n certdax-system -p $json
kubectl rollout restart deployment certdax-operator -n certdax-system`
  : `kubectl patch secret certdax-operator-operator-token -n certdax-system --% -p "{\\"data\\":{\\"operator-token\\":\\"${btoa(newToken)}\\"}}"
kubectl rollout restart deployment certdax-operator -n certdax-system`}
              </pre>
              <button
                onClick={() => copyToClipboard(
                  patchShell === 'bash'
                    ? `kubectl patch secret certdax-operator-operator-token -n certdax-system \\\n  -p '{"data":{"operator-token":"${btoa(newToken)}"}}' && \\\nkubectl rollout restart deployment certdax-operator -n certdax-system`
                    : patchShell === 'pwsh7'
                    ? `$json = '{"data":{"operator-token":"${btoa(newToken)}"}}'\nkubectl patch secret certdax-operator-operator-token -n certdax-system -p $json\nkubectl rollout restart deployment certdax-operator -n certdax-system`
                    : `kubectl patch secret certdax-operator-operator-token -n certdax-system --% -p "{\\"data\\":{\\"operator-token\\":\\"${btoa(newToken)}\\"}}"
kubectl rollout restart deployment certdax-operator -n certdax-system`,
                  'patch-cmd'
                )}
                className="absolute top-2 right-2 p-1.5 text-slate-500 hover:text-slate-300 rounded"
              >
                {copied === 'patch-cmd' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Install Guide - shown until the operator connects, or right after a new enrolment */}
      {(!operator.last_seen || credentials.enrolment) && (
      <div className="bg-white rounded-xl shadow-sm border border-slate-200 mb-6 overflow-hidden">
        <button
          onClick={() => setShowSetupGuide(!showSetupGuide)}
          className="w-full flex items-center justify-between px-6 py-4 text-left hover:bg-slate-50 transition-colors"
        >
          <h2 className="text-lg font-semibold text-slate-900 flex items-center gap-2">
            <BookOpen className="w-5 h-5 text-indigo-500" />
            Install the Operator
          </h2>
          {showSetupGuide ? (
            <ChevronDown className="w-5 h-5 text-slate-400" />
          ) : (
            <ChevronRight className="w-5 h-5 text-slate-400" />
          )}
        </button>
        {showSetupGuide && (
          <div className="px-6 pb-6 border-t border-slate-100">
            {/* Step 1 */}
            <div className="mt-4">
              <h3 className="text-sm font-semibold text-slate-700 flex items-center gap-2 mb-2">
                <span className="w-6 h-6 rounded-full bg-indigo-100 text-indigo-700 text-xs font-bold flex items-center justify-center">1</span>
                Add the Helm repository
              </h3>
              <div className="relative bg-slate-900 rounded-lg p-3">
                <pre className="text-xs text-emerald-400 font-mono whitespace-pre-wrap break-all">
{`helm repo add certdax https://charts.certdax.com
helm repo update`}
                </pre>
                <button
                  onClick={() => copyToClipboard('helm repo add certdax https://charts.certdax.com\nhelm repo update', 'step1')}
                  className="absolute top-2 right-2 p-1.5 text-slate-500 hover:text-slate-300 rounded"
                >
                  {copied === 'step1' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                </button>
              </div>
            </div>

            {/* Step 2 */}
            <div className="mt-4">
              <div className="flex items-center justify-between mb-2">
                <h3 className="text-sm font-semibold text-slate-700 flex items-center gap-2">
                  <span className="w-6 h-6 rounded-full bg-indigo-100 text-indigo-700 text-xs font-bold flex items-center justify-center">2</span>
                  Install the operator
                </h3>
                <div className="flex rounded-md overflow-hidden border border-slate-300 text-xs">
                  <button
                    onClick={() => setHelmShell('bash')}
                    className={`px-2.5 py-0.5 font-medium transition-colors ${helmShell === 'bash' ? 'bg-indigo-100 text-indigo-800' : 'bg-white text-slate-600 hover:bg-slate-50'}`}
                  >
                    Bash
                  </button>
                  <button
                    onClick={() => setHelmShell('powershell')}
                    className={`px-2.5 py-0.5 font-medium transition-colors border-l border-slate-300 ${helmShell === 'powershell' ? 'bg-indigo-100 text-indigo-800' : 'bg-white text-slate-600 hover:bg-slate-50'}`}
                  >
                    PowerShell
                  </button>
                </div>
              </div>
              <div className="relative bg-slate-900 rounded-lg p-3">
                <pre className="text-xs text-emerald-400 font-mono whitespace-pre-wrap break-all">
{helmInstallCmd}
                </pre>
                <button
                  onClick={() => copyToClipboard(helmInstallCmd, 'step2')}
                  className="absolute top-2 right-2 p-1.5 text-slate-500 hover:text-slate-300 rounded"
                >
                  {copied === 'step2' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                </button>
              </div>
              {credentials.apiKey && credentials.operatorToken ? (
                <p className="text-xs text-emerald-600 mt-2">
                  API key and operator token are pre-filled. You can copy the command above and run it directly.
                </p>
              ) : (
                <p className="text-xs text-slate-500 mt-2">
                  Replace <code className="bg-slate-100 px-1.5 py-0.5 rounded text-slate-700">&lt;YOUR_API_KEY&gt;</code> with your CertDax API key and <code className="bg-slate-100 px-1.5 py-0.5 rounded text-slate-700">&lt;OPERATOR_TOKEN&gt;</code> with the token shown when you created this operator.
                </p>
              )}
            </div>

          </div>
        )}
      </div>
      )}

      {/* Usage Guide - always available; collapsed by default */}
      <div className="bg-white rounded-xl shadow-sm border border-slate-200 mb-6 overflow-hidden">
        <button
          onClick={() => setShowUsageGuide(!showUsageGuide)}
          className="w-full flex items-center justify-between px-6 py-4 text-left hover:bg-slate-50 transition-colors"
        >
          <h2 className="text-lg font-semibold text-slate-900 flex items-center gap-2">
            <BookOpen className="w-5 h-5 text-indigo-500" />
            Usage Guide
            <span className="text-xs font-normal text-slate-500">— verify, deploy and inspect certificates</span>
          </h2>
          {showUsageGuide ? (
            <ChevronDown className="w-5 h-5 text-slate-400" />
          ) : (
            <ChevronRight className="w-5 h-5 text-slate-400" />
          )}
        </button>
        {showUsageGuide && (
          <div className="px-6 pb-6 border-t border-slate-100">
            {/* Verify */}
            <div className="mt-4">
              <h3 className="text-sm font-semibold text-slate-700 flex items-center gap-2 mb-2">
                <span className="w-6 h-6 rounded-full bg-indigo-100 text-indigo-700 text-xs font-bold flex items-center justify-center">1</span>
                Verify the installation
              </h3>
              <div className="relative bg-slate-900 rounded-lg p-3">
                <pre className="text-xs text-emerald-400 font-mono whitespace-pre-wrap break-all">
{`# Check the operator pod is running
kubectl get pods -n certdax-system

# Check operator logs
kubectl logs -n certdax-system -l app.kubernetes.io/name=certdax-operator -f`}
                </pre>
                <button
                  onClick={() => copyToClipboard('kubectl get pods -n certdax-system\nkubectl logs -n certdax-system -l app.kubernetes.io/name=certdax-operator -f', 'step3')}
                  className="absolute top-2 right-2 p-1.5 text-slate-500 hover:text-slate-300 rounded"
                >
                  {copied === 'step3' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                </button>
              </div>
            </div>

            {/* Deploy */}
            <div className="mt-4">
              <h3 className="text-sm font-semibold text-slate-700 flex items-center gap-2 mb-2">
                <span className="w-6 h-6 rounded-full bg-indigo-100 text-indigo-700 text-xs font-bold flex items-center justify-center">2</span>
                Deploy a certificate
              </h3>
              <div className="relative bg-slate-900 rounded-lg p-3">
                <pre className="text-xs text-emerald-400 font-mono whitespace-pre-wrap break-all">
{`apiVersion: certdax.com/v1alpha1
kind: CertDaxCertificate
metadata:
  name: my-cert
spec:
  certificateId: 42        # Certificate ID from CertDax
  type: selfsigned          # selfsigned or acme
  secretName: my-app-tls    # TLS secret to create
  syncInterval: "1h"        # Re-sync interval`}
                </pre>
                <button
                  onClick={() => copyToClipboard(`apiVersion: certdax.com/v1alpha1
kind: CertDaxCertificate
metadata:
  name: my-cert
spec:
  certificateId: 42
  type: selfsigned
  secretName: my-app-tls
  syncInterval: "1h"`, 'step4')}
                  className="absolute top-2 right-2 p-1.5 text-slate-500 hover:text-slate-300 rounded"
                >
                  {copied === 'step4' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                </button>
              </div>
              <p className="text-xs text-slate-500 mt-2">
                The operator will fetch the certificate and create a standard <code className="bg-slate-100 px-1.5 py-0.5 rounded text-slate-700">kubernetes.io/tls</code> secret. Use it in any Ingress or Traefik IngressRoute.
              </p>
              <p className="text-xs text-slate-500 mt-1">
                Operator v7.14.0+: a hand-written <code className="bg-slate-100 px-1.5 py-0.5 rounded text-slate-700">certificateId</code> only works in namespaces listed in the Helm value <code className="bg-slate-100 px-1.5 py-0.5 rounded text-slate-700">security.certificateIdNamespaces</code>. Without that, deploy the certificate from this dashboard, or use a <code className="bg-slate-100 px-1.5 py-0.5 rounded text-slate-700">request</code> block.
              </p>
            </div>

            {/* Status */}
            <div className="mt-4">
              <h3 className="text-sm font-semibold text-slate-700 flex items-center gap-2 mb-2">
                <span className="w-6 h-6 rounded-full bg-indigo-100 text-indigo-700 text-xs font-bold flex items-center justify-center">3</span>
                Check certificate status
              </h3>
              <div className="relative bg-slate-900 rounded-lg p-3">
                <pre className="text-xs text-emerald-400 font-mono whitespace-pre-wrap break-all">
{`kubectl get certdaxcertificates
# or use the short name:
kubectl get cdxcert`}
                </pre>
                <button
                  onClick={() => copyToClipboard('kubectl get certdaxcertificates', 'step5')}
                  className="absolute top-2 right-2 p-1.5 text-slate-500 hover:text-slate-300 rounded"
                >
                  {copied === 'step5' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                </button>
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Info cards */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 mb-6">
        {/* Cluster info */}
        <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-6">
          <h2 className="text-lg font-semibold text-slate-900 mb-4 flex items-center gap-2">
            <Container className="w-5 h-5 text-blue-500" />
            Cluster Information
          </h2>
          <dl className="space-y-3">
            <div className="flex justify-between gap-3">
              <dt className="text-sm text-slate-500 shrink-0">Cluster</dt>
              <dd className="text-sm font-medium text-slate-900 text-right break-all min-w-0">{operator.cluster_name || '-'}</dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-sm text-slate-500 shrink-0">Namespace</dt>
              <dd className="text-sm font-medium text-slate-900 font-mono text-right break-all min-w-0">{operator.namespace || '-'}</dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-sm text-slate-500 shrink-0">Deployment</dt>
              <dd className="text-sm font-medium text-slate-900 font-mono text-right break-all min-w-0">{operator.deployment_name || '-'}</dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-sm text-slate-500 shrink-0">Kubernetes version</dt>
              <dd className="text-sm font-medium text-slate-900 text-right break-all min-w-0">{operator.kubernetes_version || '-'}</dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-sm text-slate-500 shrink-0">External IP</dt>
              <dd className="text-sm font-medium text-slate-900 font-mono text-right break-all min-w-0">{operator.cluster_external_ip || '-'}</dd>
            </div>
          </dl>
        </div>

        {/* Pod info */}
        <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-6">
          <h2 className="text-lg font-semibold text-slate-900 mb-4 flex items-center gap-2">
            <Server className="w-5 h-5 text-purple-500" />
            Pod Information
          </h2>
          <dl className="space-y-3">
            <div className="flex justify-between gap-3">
              <dt className="text-sm text-slate-500 shrink-0">Pod name</dt>
              <dd className="text-sm font-medium text-slate-900 font-mono text-right break-all min-w-0">{operator.pod_name || '-'}</dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-sm text-slate-500 shrink-0">Pod IP</dt>
              <dd className="text-sm font-medium text-slate-900 font-mono text-right break-all min-w-0">{operator.pod_ip || '-'}</dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-sm text-slate-500 shrink-0">Node</dt>
              <dd className="text-sm font-medium text-slate-900 text-right break-all min-w-0">{operator.node_name || '-'}</dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-sm text-slate-500 shrink-0">Operator version</dt>
              <dd className="text-sm font-medium text-slate-900 text-right break-all min-w-0">
                {operator.operator_version ? `v${operator.operator_version}` : '-'}
              </dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-sm text-slate-500 shrink-0">Last seen</dt>
              <dd className="text-sm font-medium text-slate-900 text-right break-all min-w-0">
                {operator.last_seen
                  ? format(new Date(operator.last_seen), 'd MMM yyyy HH:mm:ss')
                  : 'Never'}
              </dd>
            </div>
          </dl>
        </div>
      </div>

      {/* Resource usage & certificate stats */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 mb-6">
        {/* Resource usage */}
        <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-6">
          <h2 className="text-lg font-semibold text-slate-900 mb-4 flex items-center gap-2">
            <Cpu className="w-5 h-5 text-orange-500" />
            Resource Usage
          </h2>
          <dl className="space-y-3">
            <div className="flex justify-between gap-3">
              <dt className="text-sm text-slate-500 shrink-0">CPU usage</dt>
              <dd className="text-sm font-medium text-slate-900 text-right break-all min-w-0">{operator.cpu_usage || '-'}</dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-sm text-slate-500 shrink-0">Memory usage</dt>
              <dd className="text-sm font-medium text-slate-900 text-right break-all min-w-0">{operator.memory_usage || '-'}</dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-sm text-slate-500 shrink-0">Memory limit</dt>
              <dd className="text-sm font-medium text-slate-900 text-right break-all min-w-0">{operator.memory_limit || '-'}</dd>
            </div>
          </dl>
        </div>

        {/* Certificate stats */}
        <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-6">
          <h2 className="text-lg font-semibold text-slate-900 mb-4 flex items-center gap-2">
            <ShieldCheck className="w-5 h-5 text-emerald-500" />
            Certificate Statistics
          </h2>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 sm:gap-4">
            <div className="text-center p-3 bg-blue-50 rounded-lg">
              <p className="text-2xl font-bold text-blue-600">{operator.managed_certificates}</p>
              <p className="text-xs text-blue-700 mt-1">Managed</p>
            </div>
            <div className="text-center p-3 bg-emerald-50 rounded-lg">
              <p className="text-2xl font-bold text-emerald-600">{operator.ready_certificates}</p>
              <p className="text-xs text-emerald-700 mt-1">Ready</p>
            </div>
            <div className="text-center p-3 bg-amber-50 rounded-lg">
              <p className="text-2xl font-bold text-amber-600">{operator.pending_certificates}</p>
              <p className="text-xs text-amber-700 mt-1">Pending</p>
            </div>
            <div className="text-center p-3 bg-red-50 rounded-lg">
              <p className="text-2xl font-bold text-red-600">{operator.failed_certificates}</p>
              <p className="text-xs text-red-700 mt-1">Failed</p>
            </div>
          </div>
        </div>
      </div>

      {/* Last error */}
      {operator.last_error && (
        <div className="bg-red-50 border border-red-200 rounded-xl p-6 mb-6">
          <h2 className="text-lg font-semibold text-red-900 mb-2 flex items-center gap-2">
            <AlertTriangle className="w-5 h-5 text-red-500" />
            Last Error
          </h2>
          <pre className="text-sm text-red-800 font-mono whitespace-pre-wrap break-all bg-red-100/50 rounded-lg p-4">
            {operator.last_error}
          </pre>
        </div>
      )}

      {/* Live Logs modal */}
      {showLogsModal && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4">
          <div className="bg-slate-900 rounded-2xl shadow-2xl w-full max-w-4xl flex flex-col max-h-[85vh]">
            <div className="flex items-center justify-between px-5 py-4 border-b border-slate-700 flex-shrink-0">
              <h2 className="text-sm font-semibold text-slate-300 flex items-center gap-2">
                <ScrollText className="w-4 h-4 text-emerald-400" />
                Live Logs — {operator.name}
                <span className="text-xs text-slate-500">
                  ({operator.recent_logs?.length || 0} lines)
                </span>
              </h2>
              <div className="flex items-center gap-4">
                <label className="flex items-center gap-1.5 text-xs text-slate-400 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={autoScroll}
                    onChange={(e) => setAutoScroll(e.target.checked)}
                    className="rounded border-slate-600 bg-slate-800 text-emerald-500 focus:ring-emerald-500 focus:ring-offset-0"
                  />
                  Auto-scroll
                </label>
                <button
                  onClick={() => {
                    const text = (operator.recent_logs || []).join('\n');
                    copyToClipboard(text, 'logs');
                  }}
                  className="text-xs text-slate-400 hover:text-slate-200 flex items-center gap-1"
                >
                  {copied === 'logs' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                  Copy
                </button>
                <button
                  onClick={() => setShowLogsModal(false)}
                  className="p-1.5 text-slate-400 hover:text-slate-200 hover:bg-slate-800 rounded-lg transition-colors"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>
            <div
              ref={logContainerRef}
              className="overflow-auto flex-1 p-4 font-mono text-xs leading-5"
            >
              {operator.recent_logs && operator.recent_logs.length > 0 ? (
                operator.recent_logs.map((line, i) => {
                  const isError = /\bERROR\b/i.test(line);
                  const isWarn = /\bWARN/i.test(line);
                  return (
                    <div
                      key={i}
                      className={isError ? 'text-red-400' : isWarn ? 'text-amber-400' : 'text-slate-300'}
                    >
                      {line}
                    </div>
                  );
                })
              ) : (
                <div className="text-slate-500 text-center py-12">
                  No logs available yet. Logs appear after the first heartbeat.
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Uninstall instructions modal */}
      {showUninstallModal && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-2xl shadow-2xl w-full max-w-2xl flex flex-col max-h-[90vh]">
            <div className="flex items-center justify-between px-6 py-4 border-b border-slate-200 flex-shrink-0">
              <h2 className="text-lg font-semibold text-slate-900 flex items-center gap-2">
                <AlertTriangle className="w-5 h-5 text-amber-500" />
                Uninstall CertDax operator from cluster
              </h2>
              <button
                onClick={() => setShowUninstallModal(false)}
                className="p-1.5 text-slate-400 hover:text-slate-700 hover:bg-slate-100 rounded-lg transition-colors"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="overflow-auto flex-1 px-6 py-5 space-y-4">
              <p className="text-sm text-slate-600">
                Because the CertDax operator runs as a cluster-scoped workload, CertDax will
                <strong> not </strong>
                automatically remove it from your cluster. Run the command below on a machine that
                has <code className="px-1 py-0.5 bg-slate-100 rounded text-xs">kubectl</code> /{' '}
                <code className="px-1 py-0.5 bg-slate-100 rounded text-xs">helm</code> access to{' '}
                <strong>{operator.cluster_name || 'this cluster'}</strong>, then confirm below to
                remove the record from CertDax.
              </p>

              {operator.certificates && operator.certificates.length > 0 && (
                <div className="bg-amber-50 border border-amber-200 rounded-lg p-3">
                  <p className="text-sm font-medium text-amber-900 mb-1 flex items-center gap-1.5">
                    <AlertTriangle className="w-4 h-4" />
                    {operator.certificates.length} certificate secret(s) still managed
                  </p>
                  <p className="text-xs text-amber-800 mb-2">
                    Removing the operator will stop syncing these secrets. The certificates remain
                    in CertDax but will no longer be renewed or pushed to this cluster.
                  </p>
                  <ul className="text-xs text-amber-900 font-mono space-y-0.5 max-h-32 overflow-auto">
                    {operator.certificates.slice(0, 10).map((c, i) => (
                      <li key={i}>• {c.namespace}/{c.secret_name}</li>
                    ))}
                    {operator.certificates.length > 10 && (
                      <li>…and {operator.certificates.length - 10} more</li>
                    )}
                  </ul>
                </div>
              )}

              <div>
                <p className="text-xs font-medium text-slate-700 mb-1.5">
                  Helm uninstall command
                </p>
                <div className="relative">
                  <pre className="bg-slate-900 text-slate-100 rounded-lg px-4 py-3 pr-12 text-xs font-mono overflow-auto">
                    {helmUninstallCmd}
                  </pre>
                  <button
                    onClick={() => copyToClipboard(helmUninstallCmd, 'helm-uninstall')}
                    className="absolute top-2 right-2 p-1.5 text-slate-400 hover:text-slate-100 hover:bg-slate-700 rounded-md transition-colors"
                    title="Copy command"
                  >
                    {copied === 'helm-uninstall' ? (
                      <Check className="w-3.5 h-3.5 text-emerald-400" />
                    ) : (
                      <Copy className="w-3.5 h-3.5" />
                    )}
                  </button>
                </div>
                <p className="text-xs text-slate-500 mt-1.5">
                  Namespace was taken from the operator's last heartbeat. If you installed the
                  helm release under a different name, replace{' '}
                  <code className="px-1 py-0.5 bg-slate-100 rounded">certdax-operator</code> with
                  the correct release name (use{' '}
                  <code className="px-1 py-0.5 bg-slate-100 rounded">helm list -A</code> to find
                  it).
                </p>
              </div>

              <div className="bg-slate-50 border border-slate-200 rounded-lg p-3 text-xs text-slate-600 space-y-1">
                <p className="font-medium text-slate-700">After running the helm uninstall:</p>
                <ul className="list-disc list-inside space-y-0.5 ml-1">
                  <li>The operator's Deployment, ServiceAccount and RBAC are removed.</li>
                  <li>Existing secrets created by the operator are <strong>not</strong> deleted by helm.</li>
                  <li>Click "Remove from CertDax" below to clean up the database record.</li>
                </ul>
              </div>
            </div>

            <div className="flex items-center justify-end gap-2 px-6 py-4 border-t border-slate-200 flex-shrink-0">
              <button
                onClick={() => setShowUninstallModal(false)}
                disabled={removingRecord}
                className="px-4 py-2 text-sm font-medium text-slate-700 bg-slate-100 hover:bg-slate-200 rounded-lg transition-colors disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                onClick={handleConfirmRemoveRecord}
                disabled={removingRecord}
                className="flex items-center gap-2 px-4 py-2 text-sm font-medium text-white bg-red-600 hover:bg-red-700 rounded-lg transition-colors disabled:opacity-50"
              >
                <Trash2 className="w-4 h-4" />
                {removingRecord ? 'Removing…' : 'Remove from CertDax'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Deployed Certificates */}
      <div className="bg-white rounded-xl shadow-sm border border-slate-200 mb-6 overflow-hidden">
        <div className="px-6 py-4 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-lg font-semibold text-slate-900 flex items-center gap-2">
            <Lock className="w-5 h-5 text-blue-500" />
            Deployed Certificates
            <span className="text-sm font-normal text-slate-400">
              ({operator.certificates?.length || 0})
            </span>
          </h2>
          <button
            onClick={openDeployModal}
            className="flex items-center gap-1.5 px-3 py-1.5 text-sm font-medium text-emerald-700 bg-emerald-50 hover:bg-emerald-100 rounded-lg transition-colors"
          >
            <Plus className="w-4 h-4" />
            Deploy Certificate
          </button>
        </div>
        {operator.certificates && operator.certificates.length > 0 ? (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="bg-slate-50 text-left text-xs font-medium text-slate-500 uppercase tracking-wider">
                  <th className="px-6 py-3">Status</th>
                  <th className="px-6 py-3">Common Name</th>
                  <th className="px-6 py-3">Type</th>
                  <th className="px-6 py-3">Secret</th>
                  <th className="px-6 py-3">Namespace</th>
                  <th className="px-6 py-3">Used by</th>
                  <th className="px-6 py-3">Expires</th>
                  <th className="px-6 py-3">Last Synced</th>
                  <th className="px-6 py-3"></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {operator.certificates.map((cert, i) => (
                  <tr key={i} className="hover:bg-slate-50 transition-colors">
                    <td className="px-6 py-3">
                      {deletingKeys.has(`${cert.certificate_id}:${cert.type}`) ? (
                        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600 bg-slate-100 px-2.5 py-1 rounded-full">
                          <Clock className="w-3.5 h-3.5 animate-spin" />
                          Deleting
                        </span>
                      ) : cert.ready ? (
                        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-emerald-700 bg-emerald-50 px-2.5 py-1 rounded-full">
                          <CheckCircle className="w-3.5 h-3.5" />
                          Ready
                        </span>
                      ) : (cert as any).dashboard_pending || cert.message === 'Waiting for certificate to be issued' || !cert.message ? (
                        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-amber-700 bg-amber-50 px-2.5 py-1 rounded-full" title={cert.message || 'Pending'}>
                          <Clock className="w-3.5 h-3.5" />
                          Pending
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-red-700 bg-red-50 px-2.5 py-1 rounded-full" title={cert.message || undefined}>
                          <XCircle className="w-3.5 h-3.5" />
                          Failed
                        </span>
                      )}
                    </td>
                    <td className="px-6 py-3 text-sm font-medium text-slate-900">
                      {cert.common_name || '-'}
                    </td>
                    <td className="px-6 py-3">
                      <span className={`inline-flex items-center text-xs font-medium px-2.5 py-1 rounded-full ${
                        cert.type === 'acme'
                          ? 'bg-blue-50 text-blue-700'
                          : 'bg-violet-50 text-violet-700'
                      }`}>
                        {cert.type}
                      </span>
                    </td>
                    <td className="px-6 py-3 text-sm font-mono text-slate-600">
                      {cert.secret_name}
                    </td>
                    <td className="px-6 py-3 text-sm font-mono text-slate-600">
                      {cert.namespace}
                    </td>
                    <td className="px-6 py-3 text-sm text-slate-600">
                      <UsedBy cert={cert} />
                    </td>
                    <td className="px-6 py-3 text-sm text-slate-600">
                      {cert.expires_at
                        ? format(new Date(cert.expires_at), 'd MMM yyyy')
                        : '-'}
                    </td>
                    <td className="px-6 py-3 text-sm text-slate-600">
                      {cert.last_synced_at
                        ? format(new Date(cert.last_synced_at), 'd MMM yyyy HH:mm')
                        : '-'}
                    </td>
                    <td className="px-6 py-3">
                      <button
                        onClick={() => handleDeleteDeployment(cert.certificate_id, cert.type, cert.dashboard_managed)}
                        disabled={deletingKeys.has(`${cert.certificate_id}:${cert.type}`)}
                        className="p-1.5 text-slate-400 hover:text-red-600 hover:bg-red-50 rounded-lg transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
                        title="Remove deployment"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="px-6 py-12 text-center text-sm text-slate-400">
            No certificates deployed by this operator yet.
          </div>
        )}
      </div>

      {/* Metadata */}
      <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-6">
        <h2 className="text-sm font-semibold text-slate-500 uppercase mb-3">Metadata</h2>
        <dl className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <dt className="text-xs text-slate-400">Operator ID</dt>
            <dd className="text-sm font-mono text-slate-700">{operator.id}</dd>
          </div>
          <div>
            <dt className="text-xs text-slate-400">Created</dt>
            <dd className="text-sm text-slate-700">
              {format(new Date(operator.created_at), 'd MMM yyyy HH:mm')}
            </dd>
          </div>
        </dl>
      </div>

      {/* Deploy Certificate Modal */}
      {showDeployModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40">
          <div className="bg-white rounded-xl shadow-xl w-full max-w-lg mx-4">
            <div className="flex items-center justify-between px-6 py-4 border-b border-slate-200">
              <h3 className="text-lg font-semibold text-slate-900">Deploy Certificate to Cluster</h3>
              <button onClick={() => setShowDeployModal(false)} className="p-1 text-slate-400 hover:text-slate-600 rounded">
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="px-6 py-4 space-y-4">
              {/* Certificate type */}
              <div>
                <label className="block text-sm font-medium text-slate-700 mb-1">Certificate Type</label>
                <div className="flex gap-2">
                  <button
                    onClick={() => onDeployCertTypeChange('selfsigned')}
                    className={`flex-1 py-2 px-3 text-sm font-medium rounded-lg border transition-colors ${
                      deployCertType === 'selfsigned'
                        ? 'bg-violet-50 border-violet-300 text-violet-700'
                        : 'bg-white border-slate-200 text-slate-600 hover:bg-slate-50'
                    }`}
                  >
                    Self-Signed / CA
                  </button>
                  <button
                    onClick={() => onDeployCertTypeChange('acme')}
                    className={`flex-1 py-2 px-3 text-sm font-medium rounded-lg border transition-colors ${
                      deployCertType === 'acme'
                        ? 'bg-blue-50 border-blue-300 text-blue-700'
                        : 'bg-white border-slate-200 text-slate-600 hover:bg-slate-50'
                    }`}
                  >
                    ACME (Let's Encrypt)
                  </button>
                </div>
              </div>

              {/* Certificate select */}
              <div>
                <label className="block text-sm font-medium text-slate-700 mb-1">Certificate</label>
                <select
                  value={deployCertId}
                  onChange={(e) => {
                    const certId = Number(e.target.value);
                    setDeployCertId(certId || '');
                    if (certId && !deploySecretName) {
                      const cert = availableCerts.find((c) => c.id === certId);
                      if (cert) {
                        const slug = cert.common_name
                          .replace(/^\*\.?/, 'wildcard-')
                          .replace(/[^a-z0-9.-]/gi, '-')
                          .replace(/^[-.]+|[-.]+$/g, '')
                          .toLowerCase();
                        setDeploySecretName(`${slug}-tls`);
                      }
                    }
                  }}
                  className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500"
                >
                  <option value="">Select a certificate…</option>
                  {availableCerts.map((cert) => (
                    <option key={cert.id} value={cert.id}>
                      {cert.common_name} (ID: {cert.id})
                    </option>
                  ))}
                </select>
              </div>

              {/* Secret name */}
              <div>
                <label className="block text-sm font-medium text-slate-700 mb-1">Secret Name</label>
                <input
                  type="text"
                  value={deploySecretName}
                  onChange={(e) => setDeploySecretName(e.target.value)}
                  placeholder="my-cert-tls"
                  className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm font-mono focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500"
                />
              </div>

              {/* Namespace */}
              <div>
                <label className="block text-sm font-medium text-slate-700 mb-1">Namespace</label>
                {operator.available_namespaces && operator.available_namespaces.length > 0 ? (
                  <select
                    value={deployNamespace}
                    onChange={(e) => setDeployNamespace(e.target.value)}
                    className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm font-mono focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500"
                  >
                    {operator.available_namespaces.map((ns) => (
                      <option key={ns} value={ns}>{ns}</option>
                    ))}
                  </select>
                ) : (
                  <input
                    type="text"
                    value={deployNamespace}
                    onChange={(e) => setDeployNamespace(e.target.value)}
                    placeholder="default"
                    className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm font-mono focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500"
                  />
                )}
              </div>

              {/* Advanced: sync interval + include CA */}
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">Sync Interval</label>
                  <input
                    type="text"
                    value={deploySyncInterval}
                    onChange={(e) => setDeploySyncInterval(e.target.value)}
                    placeholder="1h"
                    className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm font-mono focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500"
                  />
                </div>
                <div className="flex items-end pb-1">
                  <label className="flex items-center gap-2 text-sm text-slate-700 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={deployIncludeCA}
                      onChange={(e) => setDeployIncludeCA(e.target.checked)}
                      className="rounded border-slate-300 text-emerald-600 focus:ring-emerald-500"
                    />
                    Include CA chain
                  </label>
                </div>
              </div>
            </div>
            <div className="px-6 py-4 border-t border-slate-200 flex justify-end gap-2">
              <button
                onClick={() => setShowDeployModal(false)}
                className="px-4 py-2 text-sm font-medium text-slate-600 hover:text-slate-800 transition-colors"
              >
                Cancel
              </button>
              <button
                onClick={handleDeploy}
                disabled={!deployCertId || !deploySecretName || deploySubmitting}
                className="px-4 py-2 text-sm font-medium text-white bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 disabled:cursor-not-allowed rounded-lg transition-colors"
              >
                {deploySubmitting ? 'Deploying…' : 'Deploy'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

const USAGE_STYLE: Record<string, { icon: typeof Globe; cls: string }> = {
  Ingress: { icon: Globe, cls: 'text-sky-700 bg-sky-50' },
  IngressRoute: { icon: Globe, cls: 'text-sky-700 bg-sky-50' },
  Gateway: { icon: Network, cls: 'text-indigo-700 bg-indigo-50' },
  HTTPRoute: { icon: Route, cls: 'text-violet-700 bg-violet-50' },
  CephCluster: { icon: Database, cls: 'text-amber-700 bg-amber-50' },
};
const WORKLOAD_STYLE = { icon: Box, cls: 'text-emerald-700 bg-emerald-50' };

/** "Used by" cell: Ingresses, IngressRoutes, Gateways, HTTPRoutes, Rook
 *  CephClusters and workloads that mount the secret. Older operators only send ingresses. */
function UsedBy({ cert }: { cert: K8sManagedCert }) {
  const refs = cert.used_by && cert.used_by.length > 0
    ? cert.used_by
    : (cert.ingresses || []).map((name) => ({ kind: 'Ingress', name, hosts: null }));
  if (refs.length === 0) return <span className="text-slate-400">-</span>;
  return (
    <div className="flex flex-col gap-1 min-w-[18rem]">
      {refs.map((r, j) => {
        const style = USAGE_STYLE[r.kind] || WORKLOAD_STYLE;
        const Icon = style.icon;
        const hosts = r.hosts && r.hosts.length > 0 ? r.hosts.join(', ') : '';
        return (
          <span
            key={j}
            title={`${r.kind} ${r.name}${hosts ? ` (${hosts})` : ''}`}
            className={`inline-flex items-start gap-1 text-xs font-medium px-2 py-0.5 rounded-xl w-fit max-w-full ${style.cls}`}
          >
            <Icon className="w-3 h-3 shrink-0 mt-0.5" />
            <span className="min-w-0 break-words [overflow-wrap:anywhere]">
              <span className="opacity-70">{r.kind}</span> {r.name}
              {hosts && <span className="opacity-70"> · {hosts}</span>}
            </span>
          </span>
        );
      })}
      {cert.used_by_truncated ? (
        <span className="text-xs text-slate-400">+{cert.used_by_truncated} more</span>
      ) : null}
    </div>
  );
}
