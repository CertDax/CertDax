import { useState } from 'react';
import { Upload, X } from 'lucide-react';
import api from '../services/api';

/**
 * Import an existing self-signed root CA (certificate + private key). CertDax keeps the same key,
 * so clients that already trust this CA keep trusting the certificates CertDax signs with it.
 * The key goes to the API once and is never shown again.
 */
export default function ImportCaForm({ onDone, onCancel }: { onDone: (id: number) => void; onCancel: () => void }) {
  const [certPem, setCertPem] = useState('');
  const [keyPem, setKeyPem] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const readFile = (file: File | undefined, set: (v: string) => void) => {
    if (!file) return;
    if (file.size > 64 * 1024) {
      setError('That file is too large for a PEM certificate or key');
      return;
    }
    file.text().then(set, () => setError('The file cannot be read'));
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      const res = await api.post('/self-signed/import', {
        certificate_pem: certPem,
        private_key_pem: keyPem,
        private_key_password: password || null,
      });
      // Do not keep the key in the page any longer than needed
      setKeyPem('');
      setPassword('');
      onDone(res.data.id);
    } catch (err: any) {
      const d = err.response?.data?.detail;
      setError(typeof d === 'string' ? d : d?.message ? `${d.message}${d.common_name ? `: ${d.common_name}` : ''}` : 'Import failed');
    } finally {
      setBusy(false);
    }
  };

  const area =
    'w-full px-3 py-2 border border-slate-300 rounded-lg text-xs font-mono focus:ring-2 focus:ring-purple-500 focus:border-purple-500 outline-none';

  return (
    <form onSubmit={submit} className="bg-white rounded-xl shadow-sm border border-slate-200 p-6 mb-6 space-y-4">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Import existing CA</h2>
          <p className="text-sm text-slate-500 mt-1">
            Move a root CA that your machines already trust into CertDax. CertDax signs with the same key, so nothing
            new has to be trusted. Only self-signed root CAs (RSA or EC P-256/P-384). CertDax never renews an imported
            CA: renewal would create a new key.
          </p>
        </div>
        <button type="button" onClick={onCancel} className="p-1.5 rounded-lg hover:bg-slate-100" aria-label="Cancel">
          <X className="w-4 h-4 text-slate-500" />
        </button>
      </div>

      {error && <div className="p-3 bg-red-50 border border-red-200 rounded-lg text-sm text-red-700">{error}</div>}

      <div>
        <div className="flex items-center justify-between mb-1">
          <label htmlFor="import-cert" className="text-sm font-medium text-slate-700">
            CA certificate (PEM)
          </label>
          <label className="text-xs text-purple-600 hover:text-purple-700 cursor-pointer font-medium">
            Choose file
            <input type="file" accept=".pem,.crt,.cer" className="hidden" onChange={(e) => readFile(e.target.files?.[0], setCertPem)} />
          </label>
        </div>
        <textarea
          id="import-cert"
          rows={6}
          value={certPem}
          onChange={(e) => setCertPem(e.target.value)}
          placeholder="-----BEGIN CERTIFICATE-----"
          className={area}
          required
        />
      </div>

      <div>
        <div className="flex items-center justify-between mb-1">
          <label htmlFor="import-key" className="text-sm font-medium text-slate-700">
            Private key (PEM)
          </label>
          <label className="text-xs text-purple-600 hover:text-purple-700 cursor-pointer font-medium">
            Choose file
            <input type="file" accept=".pem,.key" className="hidden" onChange={(e) => readFile(e.target.files?.[0], setKeyPem)} />
          </label>
        </div>
        <textarea
          id="import-key"
          rows={6}
          value={keyPem}
          onChange={(e) => setKeyPem(e.target.value)}
          placeholder="-----BEGIN PRIVATE KEY-----"
          className={area}
          autoComplete="off"
          spellCheck={false}
          required
        />
        <p className="text-xs text-slate-400 mt-1">Stored encrypted like every CertDax key, and never shown again.</p>
      </div>

      <div className="max-w-sm">
        <label htmlFor="import-pass" className="block text-sm font-medium text-slate-700 mb-1">
          Key password <span className="text-slate-400 font-normal">(only for an encrypted key)</span>
        </label>
        <input
          id="import-pass"
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          autoComplete="new-password"
          className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm focus:ring-2 focus:ring-purple-500 focus:border-purple-500 outline-none"
        />
      </div>

      <button
        type="submit"
        disabled={busy || !certPem.trim() || !keyPem.trim()}
        className="flex items-center gap-2 px-4 py-2.5 bg-purple-600 text-white rounded-lg hover:bg-purple-700 transition-colors text-sm font-medium disabled:opacity-50"
      >
        <Upload className="w-4 h-4" />
        {busy ? 'Importing…' : 'Import CA'}
      </button>
    </form>
  );
}
