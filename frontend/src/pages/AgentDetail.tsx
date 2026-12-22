import { useEffect, useState, useRef } from 'react';
import { useParams, useNavigate, Link } from 'react-router-dom';
import { format } from 'date-fns';
import { formatDistanceToNowStrict } from 'date-fns';
import {
  ArrowLeft,
  Plus,
  Trash2,
  RefreshCw,
  Terminal,
  Copy,
  Check,
  Eye,
  EyeOff,
  ShieldCheck,
  FileLock2,
  X,
  Wifi,
  WifiOff,
  Pencil,
  FolderTree,
  Download,
  Monitor,
  ChevronRight,
  ScrollText,
  Lock,
  Unlock,
  AlertTriangle,
} from 'lucide-react';
import api from '../services/api';
import type { AgentDetail, Certificate, SelfSignedCertificate } from '../types';
import StatusBadge from '../components/StatusBadge';
import { FontAwesomeIcon } from '@fortawesome/react-fontawesome';
import { faLinux, faWindows } from '@fortawesome/free-brands-svg-icons';
import { withInstallCa } from '../services/installCommand';

export default function AgentDetailPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const [agent, setAgent] = useState<AgentDetail | null>(null);
  const [certificates, setCertificates] = useState<Certificate[]>([]);
  const [selfSignedCerts, setSelfSignedCerts] = useState<SelfSignedCertificate[]>([]);
  const [loading, setLoading] = useState(true);
  const [showAssignForm, setShowAssignForm] = useState(false);
  const [selectedCertId, setSelectedCertId] = useState<string>('');
  const [autoDeploy, setAutoDeploy] = useState(true);
  const [deployFormat, setDeployFormat] = useState('crt');

  // Install modal
  const [showInstallModal, setShowInstallModal] = useState(false);
  const [newToken, setNewToken] = useState('');
  const [showToken, setShowToken] = useState(false);

  // Windows installer state
  interface SelfSignedCA { id: number; common_name: string }
  const [availableCAs, setAvailableCAs] = useState<SelfSignedCA[]>([]);
  const [loadingCAs, setLoadingCAs] = useState(false);
  const [modalCaId, setModalCaId] = useState<number | ''>('');
  const [modalArch, setModalArch] = useState<'amd64' | 'arm64' | '386'>('amd64');
  const [downloadingInstaller, setDownloadingInstaller] = useState(false);
  const [downloadingScript, setDownloadingScript] = useState(false);

  // Origin to use in the install one-liner. See Agents.tsx for context.
  const [installOrigin, setInstallOrigin] = useState<string>(window.location.origin);
  useEffect(() => {
    api.get('/agents/install-bootstrap-url')
      .then(r => {
        const url = (r.data?.bootstrap_url || '').trim();
        if (url) setInstallOrigin(url.replace(/\/$/, ''));
      })
      .catch(() => { /* fall back to window.location.origin */ });
  }, []);

  // CA the install one-liner needs for the dashboard (private CA), if any.
  const [installCaPem, setInstallCaPem] = useState('');
  useEffect(() => {
    api.get('/agents/install-trust')
      .then(r => setInstallCaPem(r.data?.ca_pem || ''))
      .catch(() => { /* plain one-liner */ });
  }, []);

  // Edit settings
  const [editingSettings, setEditingSettings] = useState(false);
  const [editDeployPath, setEditDeployPath] = useState('');
  const [editReloadCommand, setEditReloadCommand] = useState('');
  const [editPreDeployScript, setEditPreDeployScript] = useState('');
  const [editPostDeployScript, setEditPostDeployScript] = useState('');
  const [editPostRemoveScript, setEditPostRemoveScript] = useState('');
  const [savingSettings, setSavingSettings] = useState(false);

  // Live logs modal
  const [showLogsModal, setShowLogsModal] = useState(false);
  const [autoScroll, setAutoScroll] = useState(true);
  const [logMode, setLogMode] = useState<'live' | 'history'>('live');
  const [historyLogs, setHistoryLogs] = useState<Array<{ timestamp: string; line: string }>>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [copied, setCopied] = useState('');
  const logContainerRef = useRef<HTMLDivElement>(null);
  const prevLogCountRef = useRef(0);

  // Deleting state: keyed by "cert:ID" or "ss:ID" — used to disable the
  // delete button immediately after the user clicks (before the next poll).
  const [deletingKeys, setDeletingKeys] = useState<Set<string>>(new Set());
  // Ghost copies of certs that disappeared from assigned_certificates while
  // we were tracking them — keeps the row visible with a "Removed" badge.
  const [ghostCerts, setGhostCerts] = useState<Map<string, import('../types').AgentCertificate>>(new Map());
  // Keys that have been confirmed removed — shown briefly with a green
  // "Removed" badge before the row disappears.
  const [removedKeys, setRemovedKeys] = useState<Set<string>>(new Set());

  // Admin status (controls the protection-lock toggle).
  const [isAdmin, setIsAdmin] = useState(false);
  // Whether we're currently toggling the lock — disables the button.
  const [togglingLock, setTogglingLock] = useState(false);

  // Delete confirmation modal
  const [showDeleteModal, setShowDeleteModal] = useState(false);
  const [deleteForce, setDeleteForce] = useState(false);
  const [deleteFiles, setDeleteFiles] = useState(false);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    api.get('/auth/me')
      .then(({ data }) => setIsAdmin(!!data?.is_admin))
      .catch(() => setIsAdmin(false));
  }, []);

  const fetchAgent = async () => {
    try {
      const { data } = await api.get(`/agents/${id}`);
      setAgent(data);
      setLoading(false);
    } catch (err: unknown) {
      // The agent record disappeared (most commonly because it finished
      // self-uninstalling in the background). Bounce back to the overview
      // instead of leaving the user on a stale detail page.
      const e = err as { response?: { status?: number } };
      if (e?.response?.status === 404) {
        navigate('/agents');
        return;
      }
      throw err;
    }
  };

  const fetchCertificates = async () => {
    const [acmeRes, ssRes] = await Promise.all([
      api.get('/certificates'),
      api.get('/self-signed'),
    ]);
    setCertificates(acmeRes.data);
    setSelfSignedCerts(ssRes.data);
  };

  useEffect(() => {
    fetchAgent();
    fetchCertificates();
    const interval = setInterval(fetchAgent, 5000);
    return () => clearInterval(interval);
  }, [id]);

  // Auto-scroll log modal when new lines arrive
  useEffect(() => {
    const newCount = agent?.recent_logs?.length || 0;
    if (autoScroll && logContainerRef.current && newCount !== prevLogCountRef.current) {
      logContainerRef.current.scrollTop = logContainerRef.current.scrollHeight;
    }
    prevLogCountRef.current = newCount;
  }, [agent?.recent_logs, autoScroll]);

  const loadLogHistory = async () => {
    if (!id) return;
    setHistoryLoading(true);
    try {
      const { data } = await api.get(`/agents/${id}/logs/history`, {
        params: { hours: 48, limit: 5000 },
      });
      setHistoryLogs(Array.isArray(data?.items) ? data.items : []);
    } catch {
      setHistoryLogs([]);
    } finally {
      setHistoryLoading(false);
    }
  };

  // When a cert we were tracking (in deletingKeys) disappears from
  // assigned_certificates, the agent has confirmed removal.  Show a brief
  // "Removed" badge via ghostCerts before the row vanishes.
  useEffect(() => {
    if (!agent || deletingKeys.size === 0) return;
    const assignedCertIds = new Set(
      agent.assigned_certificates.map((ac) => ac.certificate_id).filter(Boolean),
    );
    const assignedSsIds = new Set(
      agent.assigned_certificates.map((ac) => ac.self_signed_certificate_id).filter(Boolean),
    );
    const newlyRemoved: string[] = [];
    setDeletingKeys((prev) => {
      let changed = false;
      const next = new Set(prev);
      for (const key of next) {
        const [type, rawId] = key.split(':');
        const numId = Number(rawId);
        const gone =
          type === 'cert' ? !assignedCertIds.has(numId) : !assignedSsIds.has(numId);
        if (gone) {
          next.delete(key);
          changed = true;
          newlyRemoved.push(key);
        }
      }
      return changed ? next : prev;
    });
    if (newlyRemoved.length > 0) {
      setRemovedKeys((prev) => {
        const next = new Set(prev);
        newlyRemoved.forEach((k) => next.add(k));
        return next;
      });
      setTimeout(() => {
        setRemovedKeys((prev) => {
          const next = new Set(prev);
          newlyRemoved.forEach((k) => next.delete(k));
          return next;
        });
        setGhostCerts((prev) => {
          const next = new Map(prev);
          newlyRemoved.forEach((k) => next.delete(k));
          return next;
        });
      }, 5000);
    }
  }, [agent?.assigned_certificates]);

  // Sync ghostCerts — drop ghosts once neither deletingKeys nor removedKeys holds the key
  useEffect(() => {
    if (ghostCerts.size === 0) return;
    setGhostCerts((prev) => {
      let changed = false;
      const next = new Map(prev);
      for (const key of [...next.keys()]) {
        if (!deletingKeys.has(key) && !removedKeys.has(key)) {
          next.delete(key);
          changed = true;
        }
      }
      return changed ? next : prev;
    });
  }, [deletingKeys, removedKeys]);

  const handleAssign = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedCertId) return;
    const [type, idStr] = selectedCertId.split(':');
    const certId = Number(idStr);
    const body: Record<string, unknown> = {
      auto_deploy: autoDeploy,
      deploy_format: deployFormat,
    };
    if (type === 'ss') {
      body.self_signed_certificate_id = certId;
    } else {
      body.certificate_id = certId;
    }
    await api.post(`/agents/${id}/certificates`, body);
    setShowAssignForm(false);
    setSelectedCertId('');
    setAutoDeploy(true);
    setDeployFormat('crt');
    fetchAgent();
  };

  const handleRetry = async (assignmentId: number) => {
    try {
      await api.post(`/agents/${id}/certificates/${assignmentId}/retry`);
      fetchAgent();
    } catch {
      alert('Error retrying deployment');
    }
  };

  const handleUnassign = async (assignmentId: number) => {
    if (!confirm('Detach certificate from this agent?')) return;
    // Find the cert being removed so we can key by cert ID (not assignment ID,
    // which disappears from the backend immediately after DELETE).
    const ac = agent?.assigned_certificates.find((a) => a.id === assignmentId);
    const key = ac?.certificate_id
      ? `cert:${ac.certificate_id}`
      : ac?.self_signed_certificate_id
        ? `ss:${ac.self_signed_certificate_id}`
        : null;
    if (key && ac) {
      setDeletingKeys((prev) => new Set(prev).add(key));
      setGhostCerts((prev) => new Map(prev).set(key, ac));
    }
    try {
      await api.delete(`/agents/${id}/certificates/${assignmentId}`);
      // For deployed certs the backend keeps the AgentCertificate with
      // deployment_status="pending_removal" until the agent confirms.
      // For never-deployed certs the AC is deleted immediately.
    } catch (err) {
      alert('Error detaching certificate');
      if (key) {
        setDeletingKeys((prev) => { const next = new Set(prev); next.delete(key); return next; });
        setGhostCerts((prev) => { const next = new Map(prev); next.delete(key); return next; });
      }
    }
  };

  const handleDelete = (force = false) => {
    if (!agent) return;
    if (agent.protected && !isAdmin) {
      alert('This agent is locked. Ask an administrator to unlock it before deleting.');
      return;
    }
    setDeleteForce(force);
    setDeleteFiles(false);
    setShowDeleteModal(true);
  };

  const handleConfirmDelete = async () => {
    if (!agent) return;
    setDeleting(true);
    try {
      const params = new URLSearchParams();
      if (deleteForce) params.set('force', 'true');
      if (deleteFiles && !deleteForce) params.set('delete_files', 'true');
      const qs = params.toString();
      const url = qs ? `/agents/${id}?${qs}` : `/agents/${id}`;
      await api.delete(url);
      setShowDeleteModal(false);
      if (deleteForce) {
        // Force delete removes the DB record immediately.
        navigate('/agents');
      } else {
        // Graceful delete only sets pending_uninstall; the record is
        // removed once the agent acknowledges the uninstall. Stay on the
        // detail page so the user can see the "Uninstalling…" state and
        // can force-delete if the agent never acks. The fetchAgent 404
        // handler will redirect to /agents the moment the record is gone.
        await fetchAgent();
      }
    } catch (err: unknown) {
      const e = err as { response?: { data?: { detail?: string } }; message?: string };
      alert(e?.response?.data?.detail || e?.message || 'Failed to delete agent');
    } finally {
      setDeleting(false);
    }
  };

  const handleToggleLock = async () => {
    if (!agent) return;
    setTogglingLock(true);
    try {
      await api.put(`/agents/${id}/protected`, { protected: !agent.protected });
      await fetchAgent();
    } catch (err: unknown) {
      const e = err as { response?: { data?: { detail?: string } }; message?: string };
      alert(e?.response?.data?.detail || e?.message || 'Failed to toggle lock');
    } finally {
      setTogglingLock(false);
    }
  };

  const startEditSettings = () => {
    if (!agent) return;
    setEditDeployPath(agent.deploy_path);
    setEditReloadCommand(agent.reload_command || '');
    setEditPreDeployScript(agent.pre_deploy_script || '');
    setEditPostDeployScript(agent.post_deploy_script || '');
    setEditPostRemoveScript(agent.post_remove_script || '');
    setEditingSettings(true);
  };

  const handleSaveSettings = async () => {
    setSavingSettings(true);
    try {
      await api.put(`/agents/${id}`, {
        deploy_path: editDeployPath,
        reload_command: editReloadCommand,
        pre_deploy_script: editPreDeployScript,
        post_deploy_script: editPostDeployScript,
        post_remove_script: editPostRemoveScript,
      });
      await fetchAgent();
      setEditingSettings(false);
    } catch {
      alert('Error saving settings');
    } finally {
      setSavingSettings(false);
    }
  };

  const handleRegenerateToken = async () => {
    // Mints a fresh enrolment bundle (drops old AppRole + revokes old cert)
    // and a short-lived install-token for the curl one-liner.
    await api.post(`/agents/${id}/re-enroll`);
    const { data } = await api.post(`/agents/${id}/install-token`);
    setNewToken(data.install_token);
    if (agent?.os_type === 'windows' && availableCAs.length === 0) {
      setLoadingCAs(true);
      try {
        const { data: caData } = await api.get('/self-signed');
        setAvailableCAs((caData as any[]).filter((c) => c.is_ca === true));
      } finally {
        setLoadingCAs(false);
      }
    }
    setShowInstallModal(true);
  };

  const downloadWindowsInstaller = async () => {
    if (!modalCaId) return;
    setDownloadingInstaller(true);
    try {
      const resp = await api.get(
        `/agents/${id}/install/windows-installer?ca_id=${modalCaId}&arch=${modalArch}`,
        { responseType: 'blob' }
      );
      const url = URL.createObjectURL(resp.data);
      const a = document.createElement('a');
      a.href = url;
      a.download = `certdax-agent-${(agent?.name ?? id)?.toString().replace(/\s+/g, '_')}-setup.exe`;
      a.click();
      URL.revokeObjectURL(url);
    } finally {
      setDownloadingInstaller(false);
    }
  };

  const downloadWindowsScript = async () => {
    if (!modalCaId) return;
    setDownloadingScript(true);
    try {
      const resp = await api.get(
        `/agents/${id}/install/windows-script?ca_id=${modalCaId}`,
        { responseType: 'blob' }
      );
      const url = URL.createObjectURL(resp.data);
      const a = document.createElement('a');
      a.href = url;
      a.download = `install-certdax-agent-${(agent?.name ?? id)?.toString().replace(/\s+/g, '_')}.ps1`;
      a.click();
      URL.revokeObjectURL(url);
    } finally {
      setDownloadingScript(false);
    }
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

  const getCurlCommand = () => {
    const baseUrl = window.location.origin;
    return withInstallCa(installCaPem, `-H "Authorization: Bearer ${newToken}" ${baseUrl}/api/agents/${id}/install-script`);
  };

  // Which certs are not yet assigned
  const assignedAcmeIds = new Set(
    agent?.assigned_certificates.filter((ac) => ac.certificate_id).map((ac) => ac.certificate_id) ?? []
  );
  const assignedSsIds = new Set(
    agent?.assigned_certificates.filter((ac) => ac.self_signed_certificate_id).map((ac) => ac.self_signed_certificate_id) ?? []
  );
  const availableAcmeCerts = certificates.filter((c) => !assignedAcmeIds.has(c.id));
  // CAs are allowed but only with deploy_format='ca-cert' (public cert only,
  // no private key) — the format dropdown auto-locks to that when a CA is
  // selected.
  const availableSsCerts = selfSignedCerts.filter((c) => !assignedSsIds.has(c.id));

  // Is the currently selected cert a CA? Used to force the format to 'ca-cert'.
  const selectedIsCA = (() => {
    if (!selectedCertId.startsWith('ss:')) return false;
    const sid = Number(selectedCertId.split(':')[1]);
    return selfSignedCerts.find((c) => c.id === sid)?.is_ca === true;
  })();

  // Keep deployFormat in sync with the selected cert: lock to 'ca-cert' for
  // CAs, snap back to 'crt' if the user switches away from a CA.
  useEffect(() => {
    if (selectedIsCA && deployFormat !== 'ca-cert') {
      setDeployFormat('ca-cert');
    } else if (!selectedIsCA && deployFormat === 'ca-cert') {
      setDeployFormat('crt');
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedIsCA]);

  if (loading || !agent) {
    return (
      <div className="flex items-center justify-center h-64">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-emerald-500" />
      </div>
    );
  }

  return (
    <div>
      {/* Header */}
      <div className="mb-6">
        <div className="flex items-start gap-3">
          <Link
            to="/agents"
            className="p-2 text-slate-400 hover:text-slate-600 hover:bg-slate-200 rounded-lg mt-0.5 shrink-0"
          >
            <ArrowLeft className="w-5 h-5" />
          </Link>
          <div className="flex-1 min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-2xl font-bold text-slate-900">{agent.name}</h1>
              <StatusBadge status={agent.status} />
              {agent.os_type === 'windows' ? (
                <span className="inline-flex items-center gap-1.5 px-2 py-1 bg-blue-50 text-blue-700 rounded-md text-xs font-medium">
                  <FontAwesomeIcon icon={faWindows} className="w-3.5 h-3.5" />
                  Windows
                </span>
              ) : (
                <span className="inline-flex items-center gap-1.5 px-2 py-1 bg-slate-100 text-slate-700 rounded-md text-xs font-medium">
                  <FontAwesomeIcon icon={faLinux} className="w-3.5 h-3.5" />
                  Linux
                </span>
              )}
            </div>
            <p className="text-slate-500 text-sm">{agent.hostname}</p>
          </div>
        </div>
        <div className="flex items-center gap-2 mt-3 ml-11">
          <button
            onClick={() => {
              setLogMode('live');
              setShowLogsModal(true);
            }}
            className="flex items-center gap-1.5 px-3 py-1.5 text-slate-600 border border-slate-200 rounded-lg hover:bg-slate-50 text-sm font-medium"
          >
            <ScrollText className="w-4 h-4" />
            Live Logs
            {(agent.recent_logs?.length || 0) > 0 && (
              <span className="inline-flex items-center justify-center w-5 h-5 bg-emerald-100 text-emerald-700 rounded-full text-xs font-bold">
                {agent.recent_logs.length > 99 ? '99+' : agent.recent_logs.length}
              </span>
            )}
          </button>
          {isAdmin && (
            <button
              onClick={handleToggleLock}
              disabled={togglingLock}
              title={agent.protected ? 'Unlock: allow this agent to be deleted' : 'Lock: prevent this agent from being deleted by non-administrators'}
              className={`flex items-center gap-1.5 px-3 py-1.5 border rounded-lg text-sm font-medium disabled:opacity-50 ${
                agent.protected
                  ? 'text-amber-700 border-amber-200 hover:bg-amber-50 bg-amber-50'
                  : 'text-slate-600 border-slate-200 hover:bg-slate-50'
              }`}
            >
              {agent.protected ? <Lock className="w-4 h-4" /> : <Unlock className="w-4 h-4" />}
              {agent.protected ? 'Locked' : 'Unlocked'}
            </button>
          )}
          {agent.protected && !isAdmin && (
            <span
              className="flex items-center gap-1.5 px-3 py-1.5 bg-amber-50 text-amber-700 border border-amber-200 rounded-lg text-sm font-medium"
              title="This agent is locked by an administrator and cannot be deleted."
            >
              <Lock className="w-4 h-4" />
              Locked
            </span>
          )}
          {agent.pending_uninstall && (
            <span
              className="flex items-center gap-1.5 px-3 py-1.5 bg-orange-50 text-orange-700 border border-orange-200 rounded-lg text-sm font-medium"
              title="Uninstall requested; waiting for the agent to remove itself from the host."
            >
              <Trash2 className="w-4 h-4" />
              Uninstalling…
            </span>
          )}
          {agent.pending_uninstall && isAdmin ? (
            <button
              onClick={() => handleDelete(true)}
              title="Force delete this record without waiting for the agent to self-uninstall (use for old agent versions that do not support remote uninstall)."
              className="px-3 py-1.5 text-white bg-red-600 border border-red-700 rounded-lg hover:bg-red-700 text-sm font-medium"
            >
              Force delete
            </button>
          ) : (
            <button
              onClick={() => handleDelete(false)}
              disabled={(agent.protected && !isAdmin) || agent.pending_uninstall}
              title={agent.protected && !isAdmin ? 'Locked by an administrator' : agent.pending_uninstall ? 'Uninstall already in progress' : 'Delete this agent and uninstall it from the target host'}
              className="px-3 py-1.5 text-red-500 border border-red-200 rounded-lg hover:bg-red-50 text-sm font-medium disabled:opacity-50 disabled:cursor-not-allowed"
            >
              Delete
            </button>
          )}
        </div>
      </div>

      {/* Info cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
        <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-5">
          <p className="text-xs text-slate-500 uppercase font-medium mb-1">Status</p>
          <div className="flex items-center gap-2">
            {agent.status === 'online' ? (
              <Wifi className="w-5 h-5 text-emerald-500" />
            ) : (
              <WifiOff className="w-5 h-5 text-red-500" />
            )}
            <span
              className={`font-semibold ${
                agent.status === 'online' ? 'text-emerald-600' : 'text-red-600'
              }`}
            >
              {agent.status === 'online' ? 'Online' : 'Offline'}
            </span>
          </div>
          {agent.status === 'offline' && agent.last_seen && (
            <p className="text-xs text-red-600 mt-1">
              Offline for {formatDistanceToNowStrict(new Date(agent.last_seen))}
            </p>
          )}
        </div>
        <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-5">
          <p className="text-xs text-slate-500 uppercase font-medium mb-1">System</p>
          <p className="font-semibold text-slate-900">
            {agent.agent_os || 'Unknown'}
          </p>
          <p className="text-xs text-slate-500">
            {[agent.agent_arch, agent.agent_version ? `v${agent.agent_version}` : null]
              .filter(Boolean)
              .join(' · ') || 'Agent update needed'}
          </p>
        </div>
        <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-5">
          <p className="text-xs text-slate-500 uppercase font-medium mb-1">IP Address</p>
          <p className="font-semibold text-slate-900 font-mono text-sm break-all">
            {agent.agent_ip || '-'}
          </p>
        </div>
        <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-5">
          <p className="text-xs text-slate-500 uppercase font-medium mb-1">Last seen</p>
          <p className="font-semibold text-slate-900 text-sm">
            {agent.last_seen
              ? format(new Date(agent.last_seen), 'd MMM yyyy HH:mm')
              : 'Never'}
          </p>
          {agent.last_seen && (
            <p className="text-xs text-slate-500 mt-0.5">
              {formatDistanceToNowStrict(new Date(agent.last_seen), { addSuffix: true })}
            </p>
          )}
        </div>
      </div>

      {/* Deployment stats */}
      <div className="grid grid-cols-3 gap-4 mb-6">
        <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-5">
          <p className="text-xs text-slate-500 uppercase font-medium mb-1">
            Total deployments
          </p>
          <p className="text-2xl font-bold text-slate-900">{agent.deployment_count}</p>
        </div>
        <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-5">
          <p className="text-xs text-slate-500 uppercase font-medium mb-1">Successful</p>
          <p className="text-2xl font-bold text-emerald-600">{agent.deployed_count}</p>
        </div>
        <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-5">
          <p className="text-xs text-slate-500 uppercase font-medium mb-1">Failed</p>
          <p className="text-2xl font-bold text-red-600">{agent.failed_count}</p>
        </div>
      </div>

      {/* Agent group memberships */}
      {agent.agent_groups && agent.agent_groups.length > 0 && (
        <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-5 mb-6">
          <p className="text-xs text-slate-500 uppercase font-medium mb-2 flex items-center gap-1.5">
            <FolderTree className="w-3.5 h-3.5" />
            Agent Groups
          </p>
          <div className="flex flex-wrap gap-2">
            {agent.agent_groups.map((g) => (
              <Link
                key={g.id}
                to={`/agent-groups/${g.id}`}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-teal-50 text-teal-700 rounded-lg text-sm font-medium hover:bg-teal-100 transition-colors"
              >
                <FolderTree className="w-3.5 h-3.5" />
                {g.name}
              </Link>
            ))}
          </div>
        </div>
      )}

      {/* Install command section */}
      <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-6 mb-6">
        <div className="flex items-center justify-between mb-3">
          <h2 className="text-lg font-semibold text-slate-900 flex items-center gap-2">
            <Terminal className="w-5 h-5" />
            Agent installation
          </h2>
          <button
            onClick={handleRegenerateToken}
            className="flex items-center gap-2 text-sm text-blue-600 hover:text-blue-700 font-medium"
          >
            <RefreshCw className="w-4 h-4" />
            Generate new installation command
          </button>
        </div>
        <p className="text-sm text-slate-500 mb-3">
          Generate an installation command to install the agent on the target server. A new token will be generated.
        </p>
        {!editingSettings ? (
          <div className="bg-slate-100 rounded-lg p-4 text-sm text-slate-600 relative">
            <button
              onClick={startEditSettings}
              className="absolute top-3 right-3 p-1.5 text-slate-400 hover:text-blue-600 hover:bg-white rounded-lg transition-colors"
              title="Edit settings"
            >
              <Pencil className="w-4 h-4" />
            </button>
            <p>Deploy path: <code className="bg-white px-2 py-0.5 rounded text-slate-900">{agent.deploy_path}</code></p>
            {agent.reload_command && (
              <p className="mt-1">{agent.os_type === 'windows' ? 'PowerShell command:' : 'Reload:'} <code className="bg-white px-2 py-0.5 rounded text-slate-900">{agent.reload_command}</code></p>
            )}
            {agent.pre_deploy_script && (
              <div className="mt-2">
                <p className="text-xs font-medium text-slate-500 mb-1">{agent.os_type === 'windows' ? 'Pre-deploy PowerShell script:' : 'Pre-deploy script:'}</p>
                <pre className="bg-white px-3 py-2 rounded text-xs text-slate-900 whitespace-pre-wrap font-mono">{agent.pre_deploy_script}</pre>
              </div>
            )}
            {agent.post_deploy_script && (
              <div className="mt-2">
                <p className="text-xs font-medium text-slate-500 mb-1">{agent.os_type === 'windows' ? 'Post-deploy PowerShell script:' : 'Post-deploy script:'}</p>
                <pre className="bg-white px-3 py-2 rounded text-xs text-slate-900 whitespace-pre-wrap font-mono">{agent.post_deploy_script}</pre>
              </div>
            )}
            {agent.post_remove_script && (
              <div className="mt-2">
                <p className="text-xs font-medium text-slate-500 mb-1">{agent.os_type === 'windows' ? 'Post-remove PowerShell script:' : 'Post-remove script:'}</p>
                <pre className="bg-white px-3 py-2 rounded text-xs text-slate-900 whitespace-pre-wrap font-mono">{agent.post_remove_script}</pre>
              </div>
            )}
          </div>
        ) : (
          <div className="space-y-4">
            <div>
              <label className="block text-sm font-medium text-slate-700 mb-1">Deploy path</label>
              <input
                type="text"
                value={editDeployPath}
                onChange={(e) => setEditDeployPath(e.target.value)}
                className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500 outline-none"
                required
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-slate-700 mb-1">
                {agent.os_type === 'windows' ? 'PowerShell command after deployment' : 'Reload command'}
              </label>
              <input
                type="text"
                value={editReloadCommand}
                onChange={(e) => setEditReloadCommand(e.target.value)}
                className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500 outline-none"
                placeholder={agent.os_type === 'windows' ? 'e.g. Restart-Service -Name IIS' : 'e.g. systemctl reload nginx'}
              />
              {agent.os_type === 'windows' && (
                <p className="text-xs text-slate-400 mt-1">Runs via <code className="bg-slate-100 px-1 rounded">powershell.exe -Command</code> after each certificate deployment.</p>
              )}
            </div>
            <div>
              <label className="block text-sm font-medium text-slate-700 mb-1">
                {agent.os_type === 'windows' ? 'Pre-deploy PowerShell script' : 'Pre-deploy script'}
              </label>
              <textarea
                value={editPreDeployScript}
                onChange={(e) => setEditPreDeployScript(e.target.value)}
                className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500 outline-none font-mono text-sm"
                rows={4}
                placeholder={agent.os_type === 'windows' ? '# PowerShell script executed before deployment\nStop-Service -Name MyApp' : 'Bash script executed before deployment'}
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-slate-700 mb-1">
                {agent.os_type === 'windows' ? 'Post-deploy PowerShell script' : 'Post-deploy script'}
              </label>
              <textarea
                value={editPostDeployScript}
                onChange={(e) => setEditPostDeployScript(e.target.value)}
                className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500 outline-none font-mono text-sm"
                rows={4}
                placeholder={agent.os_type === 'windows' ? '# PowerShell script executed after deployment\nStart-Service -Name MyApp' : 'Bash script executed after deployment'}
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-slate-700 mb-1">
                {agent.os_type === 'windows' ? 'Post-remove PowerShell script' : 'Post-remove script'}
              </label>
              <textarea
                value={editPostRemoveScript}
                onChange={(e) => setEditPostRemoveScript(e.target.value)}
                className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500 outline-none font-mono text-sm"
                rows={4}
                placeholder={agent.os_type === 'windows' ? '# PowerShell script executed after removal\nRemove-Item -Path "C:\\temp\\certs\\*" -Force -ErrorAction SilentlyContinue' : 'Bash script executed after removal'}
              />
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setEditingSettings(false)}
                className="px-4 py-2 text-slate-600 hover:bg-slate-100 rounded-lg text-sm"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleSaveSettings}
                disabled={savingSettings || !editDeployPath}
                className="px-4 py-2 bg-blue-500 text-white rounded-lg hover:bg-blue-600 text-sm font-medium disabled:opacity-50"
              >
                {savingSettings ? 'Saving...' : 'Save'}
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Assigned certificates */}
      <div className="mb-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
          <h2 className="text-lg font-semibold text-slate-900 flex items-center gap-2">
            <ShieldCheck className="w-5 h-5" />
            Assigned certificates
          </h2>
          <div className="flex flex-wrap gap-2">
            <Link
              to={`/certificates/new?agent=${id}`}
              className="flex items-center gap-1.5 bg-emerald-500 text-white px-3 py-2 rounded-lg hover:bg-emerald-600 transition-colors text-xs sm:text-sm font-medium"
            >
              <ShieldCheck className="w-4 h-4" />
              New ACME certificate
            </Link>
            <Link
              to={`/self-signed?agent=${id}`}
              className="flex items-center gap-1.5 bg-amber-500 text-white px-3 py-2 rounded-lg hover:bg-amber-600 transition-colors text-xs sm:text-sm font-medium"
            >
              <FileLock2 className="w-4 h-4" />
              New self-signed certificate
            </Link>
            <button
              onClick={() => setShowAssignForm(!showAssignForm)}
              className="flex items-center gap-1.5 bg-blue-500 text-white px-3 py-2 rounded-lg hover:bg-blue-600 transition-colors text-xs sm:text-sm font-medium"
            >
              <Plus className="w-4 h-4" />
              Assign certificate
            </button>
          </div>
        </div>

        {showAssignForm && (
          <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-6 mb-4">
            <form onSubmit={handleAssign} className="space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    Certificate
                  </label>
                  <select
                    value={selectedCertId}
                    onChange={(e) => setSelectedCertId(e.target.value)}
                    className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500 outline-none bg-white"
                    required
                  >
                    <option value="">Select certificate</option>
                    {availableAcmeCerts.length > 0 && (
                      <optgroup label="ACME Certificates">
                        {availableAcmeCerts.map((c) => (
                          <option key={`acme:${c.id}`} value={`acme:${c.id}`}>
                            {c.common_name} ({c.status})
                          </option>
                        ))}
                      </optgroup>
                    )}
                    {availableSsCerts.length > 0 && (
                      <optgroup label="Self-Signed Certificates">
                        {availableSsCerts.map((c) => (
                          <option key={`ss:${c.id}`} value={`ss:${c.id}`}>
                            {c.common_name} {c.is_ca ? '(CA — public cert only)' : '(self-signed)'}
                          </option>
                        ))}
                      </optgroup>
                    )}
                  </select>
                </div>
                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    Format
                  </label>
                  <select
                    value={deployFormat}
                    onChange={(e) => setDeployFormat(e.target.value)}
                    disabled={selectedIsCA}
                    className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500 outline-none bg-white disabled:bg-slate-100 disabled:text-slate-500"
                  >
                    {selectedIsCA ? (
                      <option value="ca-cert">CA cert (public only, no key)</option>
                    ) : (
                      <>
                        <option value="crt">CRT (separate files)</option>
                        <option value="pem-files">PEM (separate files)</option>
                        <option value="pem">PEM (combined)</option>
                        <option value="pfx">PFX (PKCS#12)</option>
                      </>
                    )}
                  </select>
                  {selectedIsCA && (
                    <p className="mt-1 text-xs text-slate-500">
                      CA certificates are deployed as public certificate only — the private key stays in CertDax.
                    </p>
                  )}
                </div>
              </div>
              <div>
                <label className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={autoDeploy}
                    onChange={(e) => setAutoDeploy(e.target.checked)}
                    className="w-4 h-4 rounded border-slate-300 text-blue-500 focus:ring-blue-500"
                  />
                  <span className="text-sm text-slate-700">
                    Auto-deploy on changes
                  </span>
                </label>
              </div>
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setShowAssignForm(false)}
                  className="px-4 py-2 text-slate-600 hover:bg-slate-100 rounded-lg text-sm"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-4 py-2 bg-blue-500 text-white rounded-lg hover:bg-blue-600 text-sm font-medium"
                >
                  Assign
                </button>
              </div>
            </form>
          </div>
        )}

        <div className="bg-white rounded-xl shadow-sm border border-slate-200 overflow-clip">
          {agent.assigned_certificates.length === 0 && (agent.orphaned_removals?.length ?? 0) === 0 ? (
            <div className="px-6 py-8 text-center text-slate-400">
              <ShieldCheck className="w-10 h-10 mx-auto mb-2 text-slate-300" />
              <p>No certificates assigned yet</p>
              <p className="text-sm mt-1">
                Assign certificates so they are automatically deployed to this server
              </p>
            </div>
          ) : (
            <div className="overflow-x-auto">
            <table className="w-full min-w-[600px]">
              <thead className="bg-slate-50">
                <tr>
                  <th className="text-left text-xs font-medium text-slate-500 uppercase px-6 py-3">Certificate</th>
                  <th className="text-left text-xs font-medium text-slate-500 uppercase px-6 py-3">Status</th>
                  <th className="text-left text-xs font-medium text-slate-500 uppercase px-6 py-3">Expires</th>
                  <th className="text-left text-xs font-medium text-slate-500 uppercase px-6 py-3">Auto-deploy</th>
                  <th className="text-left text-xs font-medium text-slate-500 uppercase px-6 py-3">Format</th>
                  <th className="text-right text-xs font-medium text-slate-500 uppercase px-6 py-3">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {/* ACME Certificates */}
                {(() => {
                  const assignedIds = new Set(agent.assigned_certificates.map((ac) => ac.id));
                  const acmeGhosts = [...ghostCerts.entries()]
                    .filter(([key, ac]) => key.startsWith('cert:') && !assignedIds.has(ac.id))
                    .map(([, ac]) => ac);
                  const acmeCerts = [
                    ...agent.assigned_certificates.filter((ac) => ac.certificate_type !== 'self-signed'),
                    ...acmeGhosts,
                  ].sort((a, b) => (a.certificate_name || '').localeCompare(b.certificate_name || ''));
                  if (acmeCerts.length === 0) return null;
                  return (
                    <>
                      <tr>
                        <td colSpan={6} className="px-0 py-0">
                          <div className="flex items-center gap-2 px-6 py-2 bg-emerald-50 border-b border-emerald-200">
                            <ShieldCheck className="w-4 h-4 text-emerald-600" />
                            <span className="text-xs font-semibold text-emerald-700 uppercase tracking-wide">
                              ACME Certificates ({acmeCerts.length})
                            </span>
                          </div>
                        </td>
                      </tr>
                      {acmeCerts.map((ac) => (
                        <tr key={ac.id} className="hover:bg-slate-50">
                          <td className="px-6 py-4">
                            <Link to={`/certificates/${ac.certificate_id}`} className="text-sm font-medium text-blue-600 hover:text-blue-700">
                              {ac.certificate_name || 'Unknown'}
                            </Link>
                          </td>
                          <td className="px-6 py-4">
                            <StatusBadge status={
                              removedKeys.has(`cert:${ac.certificate_id}`)
                                ? 'removed'
                                : deletingKeys.has(`cert:${ac.certificate_id}`) && ac.deployment_status !== 'pending_removal'
                                  ? 'pending_removal'
                                  : ac.deployment_status === 'deployed'
                                    ? (ac.certificate_status || 'valid')
                                    : (ac.deployment_status || 'pending')
                            } />
                          </td>
                          <td className="px-6 py-4 text-sm text-slate-500">{ac.expires_at ? format(new Date(ac.expires_at), 'd MMM yyyy') : '-'}</td>
                          <td className="px-6 py-4 text-sm">{ac.auto_deploy ? <span className="text-emerald-600 font-medium">On</span> : <span className="text-slate-400">Off</span>}</td>
                          <td className="px-6 py-4 text-sm text-slate-500 uppercase">{ac.deploy_format || 'crt'}</td>
                          <td className="px-6 py-4 text-right flex items-center justify-end gap-1">
                            {ac.deployment_status === 'failed' && (
                              <button onClick={() => handleRetry(ac.id)} title="Retry deployment" className="text-amber-500 hover:text-amber-700 p-1"><RefreshCw className="w-4 h-4" /></button>
                            )}
                            <button onClick={() => handleUnassign(ac.id)} disabled={deletingKeys.has(`cert:${ac.certificate_id}`) || ac.deployment_status === 'pending_removal'} className="text-red-500 hover:text-red-700 p-1 disabled:opacity-40 disabled:cursor-not-allowed"><Trash2 className="w-4 h-4" /></button>
                          </td>
                        </tr>
                      ))}
                    </>
                  );
                })()}

                {/* Self-Signed Certificates */}
                {(() => {
                  const assignedIds = new Set(agent.assigned_certificates.map((ac) => ac.id));
                  const ssGhosts = [...ghostCerts.entries()]
                    .filter(([key, ac]) => key.startsWith('ss:') && !assignedIds.has(ac.id))
                    .map(([, ac]) => ac);
                  const ssCerts = [
                    ...agent.assigned_certificates.filter((ac) => ac.certificate_type === 'self-signed'),
                    ...ssGhosts,
                  ].sort((a, b) => (a.certificate_name || '').localeCompare(b.certificate_name || ''));
                  if (ssCerts.length === 0) return null;
                  return (
                    <>
                      <tr>
                        <td colSpan={6} className="px-0 py-0">
                          <div className="flex items-center gap-2 px-6 py-2 bg-amber-50 border-b border-amber-200 border-t border-t-slate-200">
                            <FileLock2 className="w-4 h-4 text-amber-600" />
                            <span className="text-xs font-semibold text-amber-700 uppercase tracking-wide">
                              Self-Signed Certificates ({ssCerts.length})
                            </span>
                          </div>
                        </td>
                      </tr>
                      {ssCerts.map((ac) => (
                        <tr key={ac.id} className="hover:bg-slate-50">
                          <td className="px-6 py-4">
                            <Link to={`/self-signed/${ac.self_signed_certificate_id}`} className="text-sm font-medium text-blue-600 hover:text-blue-700">
                              {ac.certificate_name || 'Unknown'}
                            </Link>
                          </td>
                          <td className="px-6 py-4">
                            <StatusBadge status={
                              removedKeys.has(`ss:${ac.self_signed_certificate_id}`)
                                ? 'removed'
                                : deletingKeys.has(`ss:${ac.self_signed_certificate_id}`) && ac.deployment_status !== 'pending_removal'
                                  ? 'pending_removal'
                                  : ac.deployment_status === 'deployed'
                                    ? (ac.certificate_status || 'valid')
                                    : (ac.deployment_status || 'pending')
                            } />
                          </td>
                          <td className="px-6 py-4 text-sm text-slate-500">{ac.expires_at ? format(new Date(ac.expires_at), 'd MMM yyyy') : '-'}</td>
                          <td className="px-6 py-4 text-sm">{ac.auto_deploy ? <span className="text-emerald-600 font-medium">On</span> : <span className="text-slate-400">Off</span>}</td>
                          <td className="px-6 py-4 text-sm text-slate-500 uppercase">{ac.deploy_format || 'crt'}</td>
                          <td className="px-6 py-4 text-right flex items-center justify-end gap-1">
                            {ac.deployment_status === 'failed' && (
                              <button onClick={() => handleRetry(ac.id)} title="Retry deployment" className="text-amber-500 hover:text-amber-700 p-1"><RefreshCw className="w-4 h-4" /></button>
                            )}
                            <button onClick={() => handleUnassign(ac.id)} disabled={deletingKeys.has(`ss:${ac.self_signed_certificate_id}`) || ac.deployment_status === 'pending_removal'} className="text-red-500 hover:text-red-700 p-1 disabled:opacity-40 disabled:cursor-not-allowed"><Trash2 className="w-4 h-4" /></button>
                          </td>
                        </tr>
                      ))}
                    </>
                  );
                })()}

                {/* Orphaned removals — source certificate was deleted but the
                    agent still has files pending removal. Surfaced so the
                    operator can see what is physically still on the box. */}
                {(agent.orphaned_removals?.length ?? 0) > 0 && (
                  <>
                    <tr>
                      <td colSpan={6} className="px-0 py-0">
                        <div className="flex items-center gap-2 px-6 py-2 bg-rose-50 border-b border-rose-200 border-t border-t-slate-200">
                          <AlertTriangle className="w-4 h-4 text-rose-600" />
                          <span className="text-xs font-semibold text-rose-700 uppercase tracking-wide">
                            Pending removal — source deleted ({agent.orphaned_removals.length})
                          </span>
                        </div>
                      </td>
                    </tr>
                    {agent.orphaned_removals.map((o) => (
                      <tr key={`orphan-${o.id}`} className="hover:bg-slate-50">
                        <td className="px-6 py-4">
                          <div className="text-sm font-medium text-slate-700">{o.common_name || 'Unknown'}</div>
                          <div className="text-xs text-rose-500 mt-0.5">Certificate deleted — awaiting agent removal</div>
                        </td>
                        <td className="px-6 py-4">
                          <StatusBadge status="pending_removal" />
                        </td>
                        <td className="px-6 py-4 text-sm text-slate-400">-</td>
                        <td className="px-6 py-4 text-sm text-slate-400">-</td>
                        <td className="px-6 py-4 text-sm text-slate-500 uppercase">{o.deploy_format || 'crt'}</td>
                        <td className="px-6 py-4 text-right text-xs text-slate-400">
                          {agent.status === 'online' ? 'Removing…' : 'Agent offline'}
                        </td>
                      </tr>
                    ))}
                  </>
                )}
              </tbody>
            </table>
            </div>
          )}
        </div>
      </div>

      {/* Delete confirmation modal */}
      {showDeleteModal && (() => {
        const activeAssignments = (agent.assigned_certificates ?? []).filter((ac) => {
          const status = (ac.deployment_status || '').toLowerCase();
          return status === 'deployed' || status === 'pending' || status === 'pending_removal';
        });
        const isOnline = agent.status === 'online';
        return (
          <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4">
            <div className="bg-white rounded-2xl shadow-2xl w-full max-w-2xl flex flex-col max-h-[90vh]">
              <div className="flex items-center justify-between px-6 py-4 border-b border-slate-200 flex-shrink-0">
                <h2 className="text-lg font-semibold text-slate-900 flex items-center gap-2">
                  <AlertTriangle className="w-5 h-5 text-red-500" />
                  {deleteForce ? 'Force delete agent' : 'Delete agent'}
                </h2>
                <button
                  onClick={() => setShowDeleteModal(false)}
                  disabled={deleting}
                  className="p-1.5 text-slate-400 hover:text-slate-700 hover:bg-slate-100 rounded-lg transition-colors disabled:opacity-50"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              <div className="overflow-auto flex-1 px-6 py-5 space-y-4">
                <p className="text-sm text-slate-600">
                  You are about to delete agent <strong>{agent.name}</strong>{agent.hostname ? <> on <code className="px-1 py-0.5 bg-slate-100 rounded text-xs">{agent.hostname}</code></> : null}.
                </p>

                {activeAssignments.length > 0 && (
                  <div className="bg-amber-50 border border-amber-200 rounded-lg p-3">
                    <p className="text-sm font-medium text-amber-900 mb-1 flex items-center gap-1.5">
                      <AlertTriangle className="w-4 h-4" />
                      {activeAssignments.length} active certificate(s) deployed on this host
                    </p>
                    <p className="text-xs text-amber-800 mb-2">
                      Deleting will stop deploying and renewing these certificates on this host.
                      The certificates themselves remain in CertDax.
                    </p>
                    <ul className="text-xs text-amber-900 font-mono space-y-0.5 max-h-32 overflow-auto">
                      {activeAssignments.slice(0, 10).map((ac) => (
                        <li key={ac.id}>• {ac.certificate_name || `#${ac.id}`}</li>
                      ))}
                      {activeAssignments.length > 10 && (
                        <li>…and {activeAssignments.length - 10} more</li>
                      )}
                    </ul>
                  </div>
                )}

                <div className="bg-slate-50 border border-slate-200 rounded-lg p-3 text-xs text-slate-600 space-y-1">
                  <p className="font-medium text-slate-700">What happens next:</p>
                  {deleteForce ? (
                    <ul className="list-disc list-inside space-y-0.5 ml-1">
                      <li>The CertDax record is removed immediately.</li>
                      <li>The agent is <strong>not</strong> asked to self-uninstall.</li>
                      <li>Use this only when the agent cannot self-uninstall (old version, host unreachable, etc.).</li>
                      <li>Any remaining files / services on the host need to be removed manually.</li>
                    </ul>
                  ) : isOnline ? (
                    <ul className="list-disc list-inside space-y-0.5 ml-1">
                      <li>CertDax asks the agent to uninstall itself from the host (stops the service, removes its files).</li>
                      <li>The agent record stays visible as “Uninstalling…” until the host confirms.</li>
                      <li>Once confirmed, the record is removed automatically.</li>
                    </ul>
                  ) : (
                    <ul className="list-disc list-inside space-y-0.5 ml-1">
                      <li>The agent is currently offline, so the CertDax record is removed immediately.</li>
                      <li>Any leftover files / services on the host need to be cleaned up manually.</li>
                      <li>On Windows, run the uninstaller from <em>Add or remove programs</em>; on Linux/macOS run the agent's <code className="px-1 py-0.5 bg-white border border-slate-200 rounded">uninstall.sh</code>.</li>
                    </ul>
                  )}
                </div>

                {!deleteForce && isOnline && activeAssignments.length > 0 && (
                  <div className={`rounded-lg border p-3 ${deleteFiles ? 'bg-red-50 border-red-300' : 'bg-slate-50 border-slate-200'}`}>
                    <label className="flex items-start gap-2 cursor-pointer select-none">
                      <input
                        type="checkbox"
                        checked={deleteFiles}
                        onChange={(e) => setDeleteFiles(e.target.checked)}
                        disabled={deleting}
                        className="mt-0.5 w-4 h-4 text-red-600 border-slate-300 rounded focus:ring-red-500"
                      />
                      <span className="text-sm text-slate-800">
                        Also delete deployed certificate files from this host
                        <span className="block text-xs text-slate-500 font-normal mt-0.5">
                          The agent will remove the certificate files it has written to <code className="px-1 py-0.5 bg-white border border-slate-200 rounded text-xs">{agent.deploy_path || '/etc/ssl/certs'}</code> before uninstalling itself.
                        </span>
                      </span>
                    </label>
                    {deleteFiles && (
                      <div className="mt-3 flex items-start gap-2 text-xs text-red-800 bg-red-100 border border-red-200 rounded p-2">
                        <AlertTriangle className="w-4 h-4 flex-shrink-0 mt-0.5" />
                        <span>
                          <strong>Warning:</strong> all certificate files assigned to this agent will be permanently deleted from the host. Services that depend on these files (e.g. nginx, Apache, HAProxy) may stop working until the certificates are redeployed elsewhere. This cannot be undone.
                        </span>
                      </div>
                    )}
                  </div>
                )}

                <p className="text-xs text-slate-500">This cannot be undone.</p>
              </div>

              <div className="flex items-center justify-end gap-2 px-6 py-4 border-t border-slate-200 flex-shrink-0">
                <button
                  onClick={() => setShowDeleteModal(false)}
                  disabled={deleting}
                  className="px-4 py-2 text-sm font-medium text-slate-700 bg-slate-100 hover:bg-slate-200 rounded-lg transition-colors disabled:opacity-50"
                >
                  Cancel
                </button>
                <button
                  onClick={handleConfirmDelete}
                  disabled={deleting}
                  className="flex items-center gap-2 px-4 py-2 text-sm font-medium text-white bg-red-600 hover:bg-red-700 rounded-lg transition-colors disabled:opacity-50"
                >
                  <Trash2 className="w-4 h-4" />
                  {deleting ? 'Deleting…' : deleteForce ? 'Force delete' : 'Delete agent'}
                </button>
              </div>
            </div>
          </div>
        );
      })()}

      {/* Live Logs modal */}
      {showLogsModal && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4">
          <div className="bg-slate-900 rounded-2xl shadow-2xl w-full max-w-4xl flex flex-col max-h-[85vh]">
            {/* Modal header */}
            <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 px-5 py-4 border-b border-slate-700 flex-shrink-0">
              <h2 className="text-sm font-semibold text-slate-300 flex items-center gap-2 min-w-0">
                <ScrollText className="w-4 h-4 text-emerald-400 shrink-0" />
                <span className="truncate">Live Logs — {agent.name}</span>
                <span className="text-xs text-slate-500 shrink-0">
                  ({logMode === 'live' ? (agent.recent_logs?.length || 0) : historyLogs.length} lines)
                </span>
              </h2>
              <div className="flex items-center gap-3 sm:gap-4 flex-wrap">
                <div className="flex items-center rounded-lg border border-slate-700 bg-slate-800 p-0.5 shrink-0">
                  <button
                    onClick={() => setLogMode('live')}
                    className={`px-2 py-1 text-[11px] rounded whitespace-nowrap ${logMode === 'live' ? 'bg-emerald-600 text-white' : 'text-slate-300 hover:text-white'}`}
                  >
                    Live
                  </button>
                  <button
                    onClick={() => {
                      setLogMode('history');
                      loadLogHistory();
                    }}
                    className={`px-2 py-1 text-[11px] rounded whitespace-nowrap ${logMode === 'history' ? 'bg-emerald-600 text-white' : 'text-slate-300 hover:text-white'}`}
                  >
                    Last 48h
                  </button>
                </div>
                <label className="flex items-center gap-1.5 text-xs text-slate-400 cursor-pointer shrink-0">
                  <input
                    type="checkbox"
                    checked={autoScroll}
                    onChange={(e) => setAutoScroll(e.target.checked)}
                    disabled={logMode !== 'live'}
                    className="rounded border-slate-600 bg-slate-800 text-emerald-500 focus:ring-emerald-500 focus:ring-offset-0"
                  />
                  Auto-scroll
                </label>
                <button
                  onClick={() => {
                    const text = logMode === 'live'
                      ? (agent.recent_logs || []).join('\n')
                      : historyLogs.map((l) => `${l.timestamp} ${l.line}`).join('\n');
                    copyToClipboard(text, 'logs');
                  }}
                  className="text-xs text-slate-400 hover:text-slate-200 flex items-center gap-1 shrink-0"
                >
                  {copied === 'logs' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                  Copy
                </button>
                <button
                  onClick={() => setShowLogsModal(false)}
                  className="p-1.5 text-slate-400 hover:text-slate-200 hover:bg-slate-800 rounded-lg transition-colors shrink-0"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>
            {/* Log output */}
            <div
              ref={logContainerRef}
              className="overflow-auto flex-1 p-4 font-mono text-xs leading-5"
            >
              {logMode === 'history' ? (
                historyLoading ? (
                  <div className="text-slate-500 text-center py-12">Loading last 48 hours…</div>
                ) : historyLogs.length > 0 ? (
                  historyLogs.map((entry, i) => {
                    const line = `${entry.timestamp} ${entry.line}`;
                    const isError = /\bERROR\b/i.test(line);
                    const isWarn = /\bWARN\b/i.test(line);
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
                    No historical logs for the last 48 hours.
                  </div>
                )
              ) : agent.recent_logs && agent.recent_logs.length > 0 ? (
                agent.recent_logs.map((line, i) => {
                  const isError = /\bERROR\b/i.test(line);
                  const isWarn = /\bWARN\b/i.test(line);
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

      {/* Install modal */}
      {showInstallModal && newToken && (() => {
        const isWindows = agent.os_type === 'windows';
        const closeModal = () => { setShowInstallModal(false); setNewToken(''); setShowToken(false); setModalCaId(''); setModalArch('amd64'); };
        return (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
            <div className="bg-white rounded-2xl shadow-xl max-w-2xl w-full max-h-[90vh] overflow-y-auto">
              <div className="p-6 border-b border-slate-200 flex items-center justify-between">
                <div>
                  <h2 className="text-lg font-bold text-slate-900">Install agent: {agent.name}</h2>
                  <p className="text-sm text-slate-500 mt-1">
                    {isWindows ? 'Windows agent installer' : `Run on ${agent.hostname}`}
                  </p>
                </div>
                <button onClick={closeModal} className="p-2 text-slate-400 hover:text-slate-600 hover:bg-slate-100 rounded-lg">
                  <X className="w-5 h-5" />
                </button>
              </div>

              <div className="p-6 space-y-5">
                {isWindows ? (
                  <>
                    {/* Windows info banner */}
                    <div className="bg-blue-50 border border-blue-200 rounded-lg p-4">
                      <div className="flex items-start gap-2">
                        <Monitor className="w-4 h-4 text-blue-600 mt-0.5 flex-shrink-0" />
                        <p className="text-xs text-blue-700">
                          The installer will trust the CA cert, install the signed agent binary, write the config, and register it as a Windows service.
                        </p>
                      </div>
                    </div>

                    {/* CA selector */}
                    <div>
                      <label className="block text-sm font-semibold text-slate-700 mb-1">
                        <ShieldCheck className="w-4 h-4 inline mr-1" />Signing CA
                      </label>
                      <p className="text-xs text-slate-500 mb-2">Select the CA used to sign the agent binary.</p>
                      {loadingCAs ? (
                        <p className="text-sm text-slate-500">Loading CAs…</p>
                      ) : availableCAs.length === 0 ? (
                        <p className="text-sm text-amber-700 bg-amber-50 border border-amber-200 rounded px-3 py-2">
                          No CA certificates found. Create one under <strong>Self-Signed Certificates</strong>.
                        </p>
                      ) : (
                        <select
                          value={modalCaId}
                          onChange={(e) => setModalCaId(e.target.value === '' ? '' : Number(e.target.value))}
                          className="w-full px-3 py-2 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500 outline-none text-sm"
                        >
                          <option value="">Select a CA…</option>
                          {availableCAs.map((ca) => (
                            <option key={ca.id} value={ca.id}>{ca.common_name}</option>
                          ))}
                        </select>
                      )}
                    </div>

                    {/* Architecture selector */}
                    <div>
                      <label className="block text-sm font-semibold text-slate-700 mb-1">Architecture</label>
                      <p className="text-xs text-slate-500 mb-2">
                        The PowerShell one-liner auto-detects this. Only needed for manual downloads below.
                      </p>
                      <div className="flex gap-2">
                        {(['amd64', 'arm64', '386'] as const).map((a) => (
                          <button
                            key={a}
                            onClick={() => setModalArch(a)}
                            className={`px-3 py-1.5 rounded-lg border text-xs font-medium transition-colors ${
                              modalArch === a
                                ? 'bg-blue-600 border-blue-600 text-white'
                                : 'bg-white border-slate-300 text-slate-600 hover:border-blue-400'
                            }`}
                          >
                            {a === 'amd64' ? 'x64 (AMD64)' : a === 'arm64' ? 'ARM64' : 'x86 (32-bit)'}
                          </button>
                        ))}
                      </div>
                    </div>

                    {/* Primary: PowerShell one-liner — no browser download = no SmartScreen */}
                    <div className="border-2 border-emerald-200 bg-emerald-50 rounded-xl p-5">
                      <div className="flex items-start gap-3 mb-3">
                        <div className="p-2 bg-emerald-100 rounded-lg flex-shrink-0">
                          <Terminal className="w-5 h-5 text-emerald-700" />
                        </div>
                        <div>
                          <p className="text-sm font-semibold text-emerald-900">
                            PowerShell one-liner{' '}
                            <span className="ml-1 text-xs font-normal bg-emerald-200 text-emerald-800 px-1.5 py-0.5 rounded">Recommended</span>
                          </p>
                          <p className="text-xs text-emerald-700 mt-0.5">
                            Run in an elevated PowerShell session. Downloads without the browser — bypasses SmartScreen entirely.
                          </p>
                        </div>
                      </div>
                      {modalCaId ? (
                        <div className="bg-slate-900 rounded-lg p-3 relative">
                          <pre className="text-xs text-emerald-400 font-mono whitespace-pre-wrap break-all pr-8">{`iwr -useb "${installOrigin}/api/agents/${id}/install/windows-script?ca_id=${modalCaId}&token=${localStorage.getItem('token') ?? ''}" | iex`}</pre>
                          <button
                            onClick={() => copyToClipboard(`iwr -useb "${installOrigin}/api/agents/${id}/install/windows-script?ca_id=${modalCaId}&token=${localStorage.getItem('token') ?? ''}" | iex`, 'pscmd')}
                            className="absolute top-2 right-2 p-1.5 bg-slate-800 text-slate-300 rounded hover:bg-slate-700"
                          >
                            {copied === 'pscmd' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                          </button>
                        </div>
                      ) : (
                        <p className="text-xs text-emerald-700 text-center">Select a signing CA above to see the command</p>
                      )}
                    </div>

                    {/* Advanced options */}
                    <details className="group">
                      <summary className="text-xs text-slate-500 cursor-pointer hover:text-slate-700 select-none list-none flex items-center gap-1">
                        <ChevronRight className="w-3.5 h-3.5 transition-transform group-open:rotate-90" />
                        Advanced options
                      </summary>
                      <div className="mt-3 space-y-2">
                        {/* NSIS wizard */}
                        <div className="border border-slate-200 rounded-lg p-4">
                          <p className="text-xs font-semibold text-slate-700 mb-1">Windows Installer wizard (.exe)</p>
                          <p className="text-xs text-slate-500 mb-2">
                            Downloads via browser — SmartScreen may warn. Right-click → Properties → Unblock if needed.
                          </p>
                          <button
                            onClick={downloadWindowsInstaller}
                            disabled={!modalCaId || downloadingInstaller}
                            className="flex items-center gap-2 px-3 py-1.5 bg-emerald-600 text-white rounded-lg hover:bg-emerald-700 text-xs font-medium disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                          >
                            <Download className="w-3.5 h-3.5" />
                            {downloadingInstaller ? 'Building installer…' : 'Download setup.exe'}
                          </button>
                        </div>

                        {/* PowerShell script download */}
                        <div className="border border-slate-200 rounded-lg p-4">
                          <p className="text-xs font-semibold text-slate-700 mb-1">PowerShell script only</p>
                          <button
                            onClick={downloadWindowsScript}
                            disabled={!modalCaId || downloadingScript}
                            className="flex items-center gap-2 px-3 py-1.5 bg-blue-500 text-white rounded-lg hover:bg-blue-600 text-xs font-medium disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                          >
                            <Download className="w-3.5 h-3.5" />
                            {downloadingScript ? 'Generating…' : 'Download installer.ps1'}
                          </button>
                        </div>
                      </div>
                    </details>
                  </>
                ) : (
                  <>
                    {/* Linux install command */}
                    <div>
                      <label className="block text-sm font-semibold text-slate-700 mb-2">
                        <Terminal className="w-4 h-4 inline mr-1" />
                        Installation command
                      </label>
                      <div className="bg-slate-900 rounded-lg p-4 relative">
                        <pre className="text-sm text-emerald-400 font-mono whitespace-pre-wrap break-all">
                          {getCurlCommand()}
                        </pre>
                        <button
                          onClick={() => copyToClipboard(getCurlCommand(), 'curl')}
                          className="absolute top-2 right-2 p-2 bg-slate-800 text-slate-300 rounded-lg hover:bg-slate-700"
                        >
                          {copied === 'curl' ? <Check className="w-4 h-4 text-emerald-400" /> : <Copy className="w-4 h-4" />}
                        </button>
                      </div>
                    </div>

                    {/* Token */}
                    <div>
                      <label className="block text-sm font-semibold text-slate-700 mb-2">Agent Token</label>
                      <div className="flex items-center gap-2">
                        <code className="flex-1 bg-slate-100 border border-slate-200 px-4 py-2 rounded-lg text-sm font-mono text-slate-900 overflow-x-auto">
                          {showToken ? newToken : '••••••••••••••••••••••••••••••••'}
                        </code>
                        <button onClick={() => setShowToken(!showToken)} className="p-2 text-slate-500 hover:bg-slate-100 rounded-lg">
                          {showToken ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                        </button>
                        <button onClick={() => copyToClipboard(newToken, 'token')} className="p-2 text-slate-500 hover:bg-slate-100 rounded-lg">
                          {copied === 'token' ? <Check className="w-4 h-4 text-emerald-500" /> : <Copy className="w-4 h-4" />}
                        </button>
                      </div>
                    </div>
                  </>
                )}
              </div>

              <div className="p-6 border-t border-slate-200 flex justify-end">
                <button onClick={closeModal} className="px-4 py-2 bg-emerald-500 text-white rounded-lg hover:bg-emerald-600 text-sm font-medium">
                  Close
                </button>
              </div>
            </div>
          </div>
        );
      })()}
    </div>
  );
}
