import { useEffect, useState, useMemo } from 'react';
import { Link } from 'react-router-dom';
import { Plus, Trash2, Globe2, Server, ArrowLeft, Power } from 'lucide-react';
import api from '../services/api';

// CertDax v2.14 — operator-managed authoritative DNS for the bundled
// resolver (certdax-acme-server). The resolver ships with built-in
// authoritative answering for `_acme-challenge.*` TXT; this page lets
// admins layer regular A/AAAA/CNAME/TXT records on top, plus configure
// up to two upstream forwarders for "everything else".

interface Zone {
  id: number;
  name: string;
  description: string | null;
  record_count: number;
}

interface Record {
  id: number;
  zone_id: number;
  name: string;
  type: 'A' | 'AAAA' | 'CNAME' | 'TXT' | 'SOA' | 'NS';
  value: string;
  ttl: number;
}

const TYPES: ('A' | 'AAAA' | 'CNAME' | 'TXT')[] = ['A', 'AAAA', 'CNAME', 'TXT'];

export default function Dns() {
  const [zones, setZones] = useState<Zone[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [records, setRecords] = useState<Record[]>([]);
  const [loading, setLoading] = useState(true);

  // Forwarder slots
  const [fw1, setFw1] = useState('');
  const [fw2, setFw2] = useState('');
  const [fwSaved, setFwSaved] = useState(false);

  // Master server enable/disable. Default-enabled to match the
  // backend column default; we still re-read on mount so a fresh
  // mount never flashes the zones UI for a disabled deployment.
  const [serverEnabled, setServerEnabled] = useState(true);
  const [serverToggling, setServerToggling] = useState(false);
  // False when the ACME-DNS server (certdax-acme-server) is not part
  // of this deployment: then nothing answers the zones below.
  const [serverInstalled, setServerInstalled] = useState(true);

  // Zone form
  const [showZoneForm, setShowZoneForm] = useState(false);
  const [zoneName, setZoneName] = useState('');
  const [zoneDesc, setZoneDesc] = useState('');

  // Record form
  const [showRecForm, setShowRecForm] = useState(false);
  const [recName, setRecName] = useState('@');
  const [recType, setRecType] = useState<Record['type']>('A');
  const [recValue, setRecValue] = useState('');
  const [recTtl, setRecTtl] = useState(300);

  const [error, setError] = useState<string | null>(null);

  const selectedZone = useMemo(
    () => zones.find((z) => z.id === selectedId) ?? null,
    [zones, selectedId]
  );

  const loadZones = () => {
    api.get<Zone[]>('/internal-dns/zones').then(({ data }) => {
      setZones(data);
      if (data.length && selectedId == null) setSelectedId(data[0].id);
      setLoading(false);
    });
  };

  const loadRecords = (zoneId: number) => {
    api
      .get<Record[]>(`/internal-dns/zones/${zoneId}/records`)
      .then(({ data }) => setRecords(data));
  };

  const loadForwarders = () => {
    api
      .get<{ forwarders: string[] }>('/internal-dns/forwarders')
      .then(({ data }) => {
        setFw1(data.forwarders[0] ?? '');
        setFw2(data.forwarders[1] ?? '');
      });
  };

  useEffect(() => {
    loadZones();
    loadForwarders();
    api
      .get<{ enabled: boolean; installed?: boolean }>('/internal-dns/server')
      .then(({ data }) => {
        setServerEnabled(!!data.enabled);
        setServerInstalled(data.installed !== false);
      })
      .catch(() => {
        /* admin-only endpoint; ignore */
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (selectedId != null) loadRecords(selectedId);
    else setRecords([]);
  }, [selectedId]);

  const saveForwarders = async () => {
    setError(null);
    setFwSaved(false);
    try {
      const payload = [fw1.trim(), fw2.trim()].filter(Boolean);
      await api.put('/internal-dns/forwarders', { forwarders: payload });
      setFwSaved(true);
      setTimeout(() => setFwSaved(false), 2000);
    } catch (e: any) {
      setError(e?.response?.data?.detail ?? 'Could not save forwarders.');
    }
  };

  const createZone = async () => {
    setError(null);
    try {
      const { data } = await api.post<Zone>('/internal-dns/zones', {
        name: zoneName.trim(),
        description: zoneDesc.trim() || null,
      });
      setShowZoneForm(false);
      setZoneName('');
      setZoneDesc('');
      setSelectedId(data.id);
      loadZones();
    } catch (e: any) {
      setError(e?.response?.data?.detail ?? 'Could not create zone.');
    }
  };

  const deleteZone = async (id: number) => {
    if (!confirm('Delete this zone and all its records?')) return;
    await api.delete(`/internal-dns/zones/${id}`);
    if (selectedId === id) setSelectedId(null);
    loadZones();
  };

  const createRecord = async () => {
    if (!selectedId) return;
    setError(null);
    try {
      await api.post(`/internal-dns/zones/${selectedId}/records`, {
        name: recName.trim() || '@',
        type: recType,
        value: recValue.trim(),
        ttl: recTtl,
      });
      setShowRecForm(false);
      setRecName('@');
      setRecValue('');
      setRecTtl(300);
      loadRecords(selectedId);
      loadZones();
    } catch (e: any) {
      setError(e?.response?.data?.detail ?? 'Could not create record.');
    }
  };

  const deleteRecord = async (id: number) => {
    if (!confirm('Delete this record?')) return;
    await api.delete(`/internal-dns/records/${id}`);
    if (selectedId) loadRecords(selectedId);
    loadZones();
  };

  const toggleServer = async (next: boolean) => {
    setError(null);
    setServerToggling(true);
    // Optimistic flip so the UI feels instant; revert on failure.
    setServerEnabled(next);
    try {
      const { data } = await api.put<{ enabled: boolean }>('/internal-dns/server', {
        enabled: next,
      });
      setServerEnabled(!!data.enabled);
    } catch (e: any) {
      setServerEnabled(!next);
      setError(e?.response?.data?.detail ?? 'Could not update DNS server state.');
    } finally {
      setServerToggling(false);
    }
  };

  if (loading) {
    return <div className="p-8 text-slate-500">Loading DNS configuration…</div>;
  }

  return (
    <div className="space-y-6">
      <div>
        <Link
          to="/settings"
          className="mb-3 inline-flex items-center gap-1.5 text-sm text-slate-500 hover:text-slate-700 transition-colors"
        >
          <ArrowLeft className="w-4 h-4" />
          Back to settings
        </Link>
        <h1 className="text-2xl font-bold text-slate-900">DNS</h1>
        <p className="text-slate-500 text-sm">
          Authoritative zones served by the built-in CertDax resolver, plus
          upstream forwarders for queries outside those zones.
        </p>
      </div>

      {error && (
        <div className="bg-red-50 border border-red-200 text-red-800 rounded-lg px-4 py-2 text-sm">
          {error}
        </div>
      )}

      {!serverInstalled ? (
        <div className="bg-amber-50 border border-amber-200 rounded-xl p-5 text-sm text-amber-900 space-y-2">
          <div className="flex items-start gap-3">
            <Power className="w-5 h-5 mt-0.5 shrink-0 text-amber-500" />
            <div className="space-y-2">
              <h2 className="text-lg font-semibold text-slate-900">Self-hosted DNS server not installed</h2>
              <p>
                Internal DNS is answered by CertDax's self-hosted DNS server (ACME-DNS,{' '}
                <code>certdax-acme-server</code>), which is not part of this installation.
                Certificates through DNS providers are not affected. To turn it on, set{' '}
                <code>ACME_DNS_SERVER=1</code> in <code>.env</code> and run{' '}
                <code>docker compose up -d</code>.
              </p>
              <p>
                It listens on host port <code>ACME_RESOLVER_DNS_PORT</code> (5353 by default).
                Clients on your network always ask on port 53, so set that port to 53 or forward
                port 53 to it with a stream proxy.
              </p>
            </div>
          </div>
        </div>
      ) : (
        <>
      {/* Master enable/disable */}
      <div className="bg-white border border-slate-200 shadow-sm rounded-xl p-5">
        <div className="flex items-center justify-between gap-4">
          <div className="flex items-start gap-3">
            <Power
              className={`w-5 h-5 mt-0.5 shrink-0 ${serverEnabled ? 'text-emerald-500' : 'text-slate-400'}`}
            />
            <div>
              <h2 className="text-lg font-semibold text-slate-900">DNS server</h2>
              <p className="text-slate-500 text-sm mt-0.5">
                {serverEnabled
                  ? 'Active — the bundled resolver answers authoritatively for the zones below.'
                  : 'Disabled — the resolver returns NXDOMAIN for all queries. Zones and records are hidden.'}
              </p>
            </div>
          </div>
          <label className="relative inline-flex items-center cursor-pointer flex-shrink-0">
            <input
              type="checkbox"
              checked={serverEnabled}
              disabled={serverToggling}
              onChange={(e) => toggleServer(e.target.checked)}
              className="sr-only peer"
            />
            <div className="w-11 h-6 bg-slate-200 peer-focus:outline-none peer-focus:ring-2 peer-focus:ring-emerald-300 rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-slate-300 after:border after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-emerald-500" />
          </label>
        </div>
      </div>

      {!serverEnabled ? (
        <div className="bg-slate-50 border border-slate-200 rounded-xl p-6 text-sm text-slate-500">
          Enable the DNS server above to manage authoritative zones, records,
          and upstream forwarders.
        </div>
      ) : (
        <>
      {/* Forwarders */}
      <div className="bg-white border border-slate-200 shadow-sm rounded-xl p-5">
        <div className="flex items-center gap-2 mb-3">
          <Server className="w-5 h-5 text-emerald-500" />
          <h2 className="text-lg font-semibold text-slate-900">Forwarders</h2>
        </div>
        <p className="text-slate-500 text-sm mb-4">
          The resolver answers authoritatively for the zones below and the
          built-in <code>_acme-challenge.*</code> TXT records. For everything
          else it forwards to these upstreams (max 2). Leave both empty for
          authoritative-only mode (NXDOMAIN for unknown names).
        </p>
        <p className="text-slate-500 text-sm mb-4">
          Only clients in <code>CERTDAX_DNS_RECURSION_ALLOW</code> (default:
          private ranges) may use the forwarders; others get REFUSED. Behind a
          stream proxy every query comes from the proxy, so a proxy on a
          private address lets everyone through. Then list only your LAN
          clients, or set <code>none</code>.
        </p>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <div>
            <label className="block text-sm text-slate-600 mb-1">Primary</label>
            <input
              value={fw1}
              onChange={(e) => setFw1(e.target.value)}
              placeholder="1.1.1.1 or 1.1.1.1:53"
              className="w-full bg-white border border-slate-300 rounded-lg px-3 py-2 text-slate-900 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500"
            />
          </div>
          <div>
            <label className="block text-sm text-slate-600 mb-1">Secondary</label>
            <input
              value={fw2}
              onChange={(e) => setFw2(e.target.value)}
              placeholder="9.9.9.9"
              className="w-full bg-white border border-slate-300 rounded-lg px-3 py-2 text-slate-900 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500"
            />
          </div>
        </div>
        <div className="mt-3 flex items-center gap-3">
          <button
            onClick={saveForwarders}
            className="bg-emerald-500 hover:bg-emerald-600 text-white px-4 py-2 rounded-lg text-sm font-medium"
          >
            Save forwarders
          </button>
          {fwSaved && (
            <span className="text-emerald-600 text-sm">Saved.</span>
          )}
        </div>
      </div>

      {/* Zones + records */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Zones */}
        <div className="bg-white border border-slate-200 shadow-sm rounded-xl p-5">
          <div className="flex items-center justify-between mb-3">
            <div className="flex items-center gap-2">
              <Globe2 className="w-5 h-5 text-emerald-500" />
              <h2 className="text-lg font-semibold text-slate-900">Zones</h2>
            </div>
            <button
              onClick={() => setShowZoneForm(true)}
              className="text-emerald-600 hover:text-emerald-700 text-sm flex items-center gap-1"
            >
              <Plus className="w-4 h-4" /> Add
            </button>
          </div>

          {showZoneForm && (
            <div className="bg-slate-50 border border-slate-200 rounded-lg p-3 mb-3 space-y-2">
              <input
                value={zoneName}
                onChange={(e) => setZoneName(e.target.value)}
                placeholder="example.home"
                className="w-full bg-white border border-slate-300 rounded px-2 py-1.5 text-slate-900 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500"
              />
              <input
                value={zoneDesc}
                onChange={(e) => setZoneDesc(e.target.value)}
                placeholder="Description (optional)"
                className="w-full bg-white border border-slate-300 rounded px-2 py-1.5 text-slate-900 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500"
              />
              <div className="flex gap-2">
                <button
                  onClick={createZone}
                  className="bg-emerald-500 hover:bg-emerald-600 text-white px-3 py-1 rounded text-sm"
                >
                  Create
                </button>
                <button
                  onClick={() => {
                    setShowZoneForm(false);
                    setZoneName('');
                    setZoneDesc('');
                  }}
                  className="text-slate-500 hover:text-slate-700 text-sm px-3 py-1"
                >
                  Cancel
                </button>
              </div>
            </div>
          )}

          {zones.length === 0 ? (
            <p className="text-slate-500 text-sm">No zones yet.</p>
          ) : (
            <ul className="space-y-1">
              {zones.map((z) => (
                <li key={z.id}>
                  <button
                    onClick={() => setSelectedId(z.id)}
                    className={`w-full text-left rounded-lg px-3 py-2 flex items-center justify-between ${
                      selectedId === z.id
                        ? 'bg-emerald-50 border border-emerald-200'
                        : 'hover:bg-slate-50'
                    }`}
                  >
                    <div>
                      <div className="text-slate-900 text-sm font-mono">
                        {z.name}
                      </div>
                      <div className="text-slate-500 text-xs">
                        {z.record_count} record{z.record_count === 1 ? '' : 's'}
                      </div>
                    </div>
                    <Trash2
                      className="w-4 h-4 text-slate-400 hover:text-red-600"
                      onClick={(e) => {
                        e.stopPropagation();
                        deleteZone(z.id);
                      }}
                    />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>

        {/* Records */}
        <div className="lg:col-span-2 bg-white border border-slate-200 shadow-sm rounded-xl p-5">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-lg font-semibold text-slate-900">
              Records{' '}
              {selectedZone && (
                <span className="text-slate-500 text-sm font-normal font-mono">
                  · {selectedZone.name}
                </span>
              )}
            </h2>
            {selectedZone && (
              <button
                onClick={() => setShowRecForm(true)}
                className="text-emerald-600 hover:text-emerald-700 text-sm flex items-center gap-1"
              >
                <Plus className="w-4 h-4" /> Add record
              </button>
            )}
          </div>

          {!selectedZone ? (
            <p className="text-slate-500 text-sm">
              Select or create a zone on the left.
            </p>
          ) : (
            <>
              {showRecForm && (
                <div className="bg-slate-50 border border-slate-200 rounded-lg p-3 mb-3 grid grid-cols-1 md:grid-cols-5 gap-2">
                  <input
                    value={recName}
                    onChange={(e) => setRecName(e.target.value)}
                    placeholder="@ or sub"
                    className="bg-white border border-slate-300 rounded px-2 py-1.5 text-slate-900 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-emerald-500"
                  />
                  <select
                    value={recType}
                    onChange={(e) => setRecType(e.target.value as Record['type'])}
                    className="bg-white border border-slate-300 rounded px-2 py-1.5 text-slate-900 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500"
                  >
                    {TYPES.map((t) => (
                      <option key={t} value={t}>
                        {t}
                      </option>
                    ))}
                  </select>
                  <input
                    value={recValue}
                    onChange={(e) => setRecValue(e.target.value)}
                    placeholder="value"
                    className="md:col-span-2 bg-white border border-slate-300 rounded px-2 py-1.5 text-slate-900 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-emerald-500"
                  />
                  <input
                    type="number"
                    value={recTtl}
                    min={30}
                    max={3600}
                    onChange={(e) => setRecTtl(parseInt(e.target.value) || 300)}
                    className="bg-white border border-slate-300 rounded px-2 py-1.5 text-slate-900 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500"
                  />
                  <div className="md:col-span-5 flex gap-2">
                    <button
                      onClick={createRecord}
                      className="bg-emerald-500 hover:bg-emerald-600 text-white px-3 py-1 rounded text-sm"
                    >
                      Create
                    </button>
                    <button
                      onClick={() => setShowRecForm(false)}
                      className="text-slate-500 hover:text-slate-700 text-sm px-3 py-1"
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              )}

              {records.length === 0 ? (
                <p className="text-slate-500 text-sm">No records yet.</p>
              ) : (
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-slate-500 text-left">
                      <th className="py-2 pr-2">Name</th>
                      <th className="py-2 pr-2">Type</th>
                      <th className="py-2 pr-2">Value</th>
                      <th className="py-2 pr-2">TTL</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {records.map((r) => {
                      const isSystem = r.id < 0;
                      return (
                        <tr
                          key={r.id}
                          className={`border-t border-slate-100 ${
                            isSystem ? 'text-slate-400 italic' : 'text-slate-800'
                          }`}
                        >
                          <td className="py-2 pr-2 font-mono">{r.name}</td>
                          <td className="py-2 pr-2">
                            {r.type}
                            {isSystem && (
                              <span className="ml-2 inline-block text-[10px] uppercase tracking-wide bg-slate-100 text-slate-500 border border-slate-200 px-1.5 py-0.5 rounded not-italic">
                                auto
                              </span>
                            )}
                          </td>
                          <td className="py-2 pr-2 font-mono break-all">
                            {r.value}
                          </td>
                          <td className="py-2 pr-2">{r.ttl}</td>
                          <td className="py-2 pr-2 text-right">
                            {!isSystem && (
                              <button
                                onClick={() => deleteRecord(r.id)}
                                className="text-slate-400 hover:text-red-600"
                              >
                                <Trash2 className="w-4 h-4" />
                              </button>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              )}
            </>
          )}
        </div>
      </div>
        </>
      )}
        </>
      )}
    </div>
  );
}
