import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Lock, User, Mail, ChevronRight, ChevronLeft, Check, Rocket, Globe, RefreshCw, AlertTriangle, KeyRound } from 'lucide-react';
import api from '../services/api';
import { scheduleSessionExpiry } from '../services/session';

type Step = 'welcome' | 'domain' | 'admin' | 'smtp' | 'updates' | 'complete';

type SelfUpdateEnv = { is_docker: boolean; enabled: boolean; reachable: boolean | null };

export default function Setup() {
  const navigate = useNavigate();
  const [step, setStep] = useState<Step>('welcome');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  // One-time setup token (Step 0). The installer prints a link with
  // ?token=...; take it from there and drop it from the address bar.
  const [setupToken, setSetupToken] = useState(() => {
    try { return new URLSearchParams(window.location.search).get('token') || ''; } catch { return ''; }
  });
  const [tokenRequired, setTokenRequired] = useState(true);

  // Public URL (Step 1) — used for agent install scripts and password
  // reset emails. Defaults to the URL the wizard itself was loaded from.
  const [publicUrl, setPublicUrl] = useState(() => {
    try { return window.location.origin; } catch { return ''; }
  });

  // Admin fields
  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [passwordConfirm, setPasswordConfirm] = useState('');

  // SMTP fields
  const [configureSmtp, setConfigureSmtp] = useState(false);
  const [smtpHost, setSmtpHost] = useState('');
  const [smtpPort, setSmtpPort] = useState(587);
  const [smtpUsername, setSmtpUsername] = useState('');
  const [smtpPassword, setSmtpPassword] = useState('');
  const [smtpTls, setSmtpTls] = useState(true);
  const [smtpFromEmail, setSmtpFromEmail] = useState('');
  const [smtpFromName, setSmtpFromName] = useState('CertDax');

  // Certificate settings
  const [defaultCas, setDefaultCas] = useState(true);
  const [acmeEmail, setAcmeEmail] = useState('');

  // General settings
  const [timezone, setTimezone] = useState('UTC');
  const [timezones, setTimezones] = useState<string[]>([]);
  const [tzFilter, setTzFilter] = useState('');
  const [apiBaseUrlFromEnv, setApiBaseUrlFromEnv] = useState(false);

  // One-click self-update environment (detected server-side during setup).
  const [selfUpdate, setSelfUpdate] = useState<SelfUpdateEnv | null>(null);

  useEffect(() => {
    try {
      const url = new URL(window.location.href);
      if (url.searchParams.has('token')) {
        url.searchParams.delete('token');
        window.history.replaceState(null, '', url.pathname + url.search + url.hash);
      }
    } catch {}
    api.get('/setup/status').then(({ data }) => {
      setApiBaseUrlFromEnv(!!data.api_base_url_from_env);
      if (data.setup_token_required === false) setTokenRequired(false);
      if (data.timezones) setTimezones(data.timezones);
      if (data.self_update) setSelfUpdate(data.self_update as SelfUpdateEnv);
    }).catch(() => {});
    // Try to detect browser timezone as default
    try {
      const browserTz = Intl.DateTimeFormat().resolvedOptions().timeZone;
      if (browserTz) setTimezone(browserTz);
    } catch {}
  }, []);

  const steps: Step[] = ['welcome', 'domain', 'admin', 'smtp', 'updates', 'complete'];
  const stepIndex = steps.indexOf(step);

  const errorDetail = (err: unknown, fallback: string) => {
    if (err && typeof err === 'object' && 'response' in err) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      return axiosErr.response?.data?.detail || fallback;
    }
    return fallback;
  };

  const handleCheckToken = async () => {
    setError('');
    if (!tokenRequired) { setStep('domain'); return; }
    setLoading(true);
    try {
      await api.post('/setup/check-token', { setup_token: setupToken.trim() });
      setStep('domain');
    } catch (err: unknown) {
      setError(errorDetail(err, 'The setup token could not be checked'));
    } finally {
      setLoading(false);
    }
  };

  const handleComplete = async () => {
    setError('');
    setLoading(true);

    try {
      const body: Record<string, unknown> = {
        setup_token: setupToken.trim(),
        admin: { username, email, password },
      };

      if (configureSmtp && smtpHost) {
        body.smtp = {
          host: smtpHost,
          port: smtpPort,
          username: smtpUsername || null,
          password: smtpPassword || null,
          use_tls: smtpTls,
          from_email: smtpFromEmail,
          from_name: smtpFromName || null,
        };
      }

      body.default_cas_enabled = defaultCas;
      if (acmeEmail) body.acme_contact_email = acmeEmail;
      body.timezone = timezone;
      if (!apiBaseUrlFromEnv && publicUrl) body.api_base_url = publicUrl;

      const { data } = await api.post('/setup/complete', body);
      localStorage.setItem('token', data.access_token);
      scheduleSessionExpiry();
      setStep('complete');
    } catch (err: unknown) {
      setError(errorDetail(err, 'An error occurred'));
    } finally {
      setLoading(false);
    }
  };

  const canProceedDomain = apiBaseUrlFromEnv || /^https?:\/\/.+/i.test(publicUrl.trim());
  const canProceedAdmin = username.length >= 3 && email.includes('@') && password.length >= 6 && password === passwordConfirm;
  const canProceedSmtp = !configureSmtp || (smtpHost !== '' && smtpFromEmail !== '');

  return (
    <div className="min-h-screen bg-slate-900 flex items-center justify-center p-4">
      <div className="w-full max-w-lg">
        {/* Header */}
        <div className="text-center mb-8">
          <div className="w-16 h-16 bg-emerald-500 rounded-2xl flex items-center justify-center mx-auto mb-4">
            <Lock className="w-8 h-8 text-white" />
          </div>
          <h1 className="text-3xl font-bold text-white">CertDax</h1>
          <p className="text-slate-400 mt-2">Setup Wizard</p>
        </div>

        {/* Progress bar */}
        {step !== 'complete' && (
          <div className="flex items-center justify-center gap-2 mb-8">
            {['Welcome', 'Domain', 'Account', 'Settings', 'Updates', 'Done'].map((label, i) => (
              <div key={label} className="flex items-center gap-2">
                <div className={`w-8 h-8 rounded-full flex items-center justify-center text-sm font-medium ${
                  i < stepIndex ? 'bg-emerald-500 text-white' :
                  i === stepIndex ? 'bg-emerald-500 text-white' :
                  'bg-slate-700 text-slate-400'
                }`}>
                  {i < stepIndex ? <Check className="w-4 h-4" /> : i + 1}
                </div>
                <span className={`text-xs hidden sm:block ${i <= stepIndex ? 'text-emerald-400' : 'text-slate-500'}`}>
                  {label}
                </span>
                {i < 5 && <div className={`w-8 h-0.5 ${i < stepIndex ? 'bg-emerald-500' : 'bg-slate-700'}`} />}
              </div>
            ))}
          </div>
        )}

        {/* Card */}
        <div className="bg-white rounded-2xl shadow-xl p-8">
          {error && (
            <div className="bg-red-50 text-red-700 px-4 py-3 rounded-lg text-sm mb-4">
              {error}
            </div>
          )}

          {/* Step: Welcome */}
          {step === 'welcome' && (
            <div className="text-center">
              <div className="w-20 h-20 bg-emerald-50 rounded-full flex items-center justify-center mx-auto mb-6">
                <Rocket className="w-10 h-10 text-emerald-500" />
              </div>
              <h2 className="text-2xl font-bold text-slate-900 mb-3">
                Welcome to CertDax
              </h2>
              <p className="text-slate-500 mb-6">
                Thank you for installing CertDax! This wizard will help you set up everything
                so you can start managing your SSL certificates right away.
              </p>
              <div className="bg-slate-50 rounded-lg p-4 text-left text-sm text-slate-600 space-y-2">
                <div className="flex items-center gap-3">
                  <Globe className="w-5 h-5 text-emerald-500 shrink-0" />
                  <span>Confirm your public URL</span>
                </div>
                <div className="flex items-center gap-3">
                  <User className="w-5 h-5 text-emerald-500 shrink-0" />
                  <span>Create an administrator account</span>
                </div>
                <div className="flex items-center gap-3">
                  <Mail className="w-5 h-5 text-emerald-500 shrink-0" />
                  <span>Optionally configure your email server</span>
                </div>
              </div>
              {tokenRequired && (
                <div className="mt-6 text-left">
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    <KeyRound className="w-4 h-4 inline mr-1 -mt-0.5" />
                    Setup token
                  </label>
                  <input
                    type="text"
                    value={setupToken}
                    onChange={(e) => setSetupToken(e.target.value)}
                    onKeyDown={(e) => { if (e.key === 'Enter' && setupToken.trim()) handleCheckToken(); }}
                    autoComplete="off"
                    spellCheck={false}
                    placeholder="Paste the setup token"
                    className="w-full px-4 py-2.5 border border-slate-300 rounded-lg font-mono text-sm focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500 outline-none"
                  />
                  <p className="text-xs text-slate-400 mt-1">
                    Only someone with access to the server can create the first admin. The installer printed
                    the token; you also find it as <code className="font-mono">CERTDAX_SETUP_TOKEN</code> in{' '}
                    <code className="font-mono">.env</code>, or with{' '}
                    <code className="font-mono">docker compose logs backend | grep 'Setup token'</code>.
                  </p>
                </div>
              )}
              <button
                onClick={handleCheckToken}
                disabled={loading || (tokenRequired && !setupToken.trim())}
                className="mt-8 w-full flex items-center justify-center gap-2 bg-emerald-500 text-white py-3 rounded-lg hover:bg-emerald-600 transition-colors font-medium disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {loading ? 'Checking...' : 'Get started'}
                {!loading && <ChevronRight className="w-4 h-4" />}
              </button>
            </div>
          )}

          {/* Step: Public URL */}
          {step === 'domain' && (
            <>
              <h2 className="text-xl font-semibold text-slate-900 mb-1">
                Public URL
              </h2>
              <p className="text-sm text-slate-500 mb-6">
                The public URL where users and agents will reach this CertDax
                instance. Used in agent install scripts and password reset emails.
              </p>

              {apiBaseUrlFromEnv ? (
                <div className="bg-slate-50 border border-slate-200 rounded-lg px-4 py-3 text-sm text-slate-600">
                  The public URL is already configured via the <code className="font-mono text-xs">API_BASE_URL</code> environment variable.
                </div>
              ) : (
                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    <Globe className="w-4 h-4 inline mr-1 -mt-0.5" />
                    Public URL
                  </label>
                  <input
                    type="url"
                    value={publicUrl}
                    onChange={(e) => setPublicUrl(e.target.value)}
                    placeholder="https://certdax.example.com"
                    className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500 outline-none"
                  />
                  <p className="text-xs text-slate-400 mt-1">
                    Pre-filled from your browser. Change it if CertDax is behind a different public hostname.
                  </p>
                </div>
              )}

              <div className="flex gap-3 mt-8">
                <button
                  onClick={() => setStep('welcome')}
                  className="flex items-center justify-center gap-1 px-4 py-2.5 border border-slate-300 rounded-lg text-slate-600 hover:bg-slate-50 transition-colors font-medium"
                >
                  <ChevronLeft className="w-4 h-4" />
                  Back
                </button>
                <button
                  onClick={() => { setError(''); setStep('admin'); }}
                  disabled={!canProceedDomain}
                  className="flex-1 flex items-center justify-center gap-2 bg-emerald-500 text-white py-2.5 rounded-lg hover:bg-emerald-600 transition-colors font-medium disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  Next
                  <ChevronRight className="w-4 h-4" />
                </button>
              </div>
            </>
          )}

          {/* Step: Admin Account */}
          {step === 'admin' && (
            <>
              <h2 className="text-xl font-semibold text-slate-900 mb-1">
                Administrator Account
              </h2>
              <p className="text-sm text-slate-500 mb-6">
                Create the first account. This will automatically become an administrator.
              </p>

              <div className="space-y-4">
                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    Username
                  </label>
                  <input
                    type="text"
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    placeholder="admin"
                    className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500 outline-none"
                  />
                  {username.length > 0 && username.length < 3 && (
                    <p className="text-xs text-red-500 mt-1">At least 3 characters</p>
                  )}
                </div>

                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    Email address
                  </label>
                  <input
                    type="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="admin@example.com"
                    className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500 outline-none"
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
                    placeholder="At least 6 characters"
                    className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500 outline-none"
                  />
                </div>

                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    Confirm password
                  </label>
                  <input
                    type="password"
                    value={passwordConfirm}
                    onChange={(e) => setPasswordConfirm(e.target.value)}
                    className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500 outline-none"
                  />
                  {passwordConfirm.length > 0 && password !== passwordConfirm && (
                    <p className="text-xs text-red-500 mt-1">Passwords do not match</p>
                  )}
                </div>
              </div>

              <div className="flex gap-3 mt-8">
                <button
                  onClick={() => setStep('domain')}
                  className="flex items-center justify-center gap-1 px-4 py-2.5 border border-slate-300 rounded-lg text-slate-600 hover:bg-slate-50 transition-colors font-medium"
                >
                  <ChevronLeft className="w-4 h-4" />
                  Back
                </button>
                <button
                  onClick={() => { setError(''); setStep('smtp'); }}
                  disabled={!canProceedAdmin}
                  className="flex-1 flex items-center justify-center gap-2 bg-emerald-500 text-white py-2.5 rounded-lg hover:bg-emerald-600 transition-colors font-medium disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  Next
                  <ChevronRight className="w-4 h-4" />
                </button>
              </div>
            </>
          )}

          {/* Step: SMTP */}
          {step === 'smtp' && (
            <>
              <h2 className="text-xl font-semibold text-slate-900 mb-1">
                Additional Settings
              </h2>
              <p className="text-sm text-slate-500 mb-6">
                Configure your timezone, email server, and certificate authorities.
                You can also change these later in the settings page.
              </p>

              {/* General Settings */}
              <h3 className="text-sm font-semibold text-slate-700 mb-4">General Settings</h3>

              <div className="space-y-4">
                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    <Globe className="w-4 h-4 inline mr-1 -mt-0.5" />
                    Timezone
                  </label>
                  <input
                    type="text"
                    value={tzFilter}
                    onChange={(e) => setTzFilter(e.target.value)}
                    placeholder="Search timezone..."
                    className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500 outline-none mb-1"
                  />
                  <select
                    value={timezone}
                    onChange={(e) => { setTimezone(e.target.value); setTzFilter(''); }}
                    className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500 outline-none"
                  >
                    {timezones
                      .filter((tz) => !tzFilter || tz.toLowerCase().includes(tzFilter.toLowerCase()))
                      .map((tz) => <option key={tz} value={tz}>{tz}</option>)}
                  </select>
                  <p className="text-xs text-slate-400 mt-1">Used for timestamps in notifications. Current: <strong>{timezone}</strong></p>
                </div>
              </div>

              {/* Email Server */}
              <div className="mt-8 pt-6 border-t border-slate-200">
                <h3 className="text-sm font-semibold text-slate-700 mb-4">Email Server</h3>

              <div className="mb-6">
                <label className="flex items-center gap-3 cursor-pointer">
                  <div className={`relative w-11 h-6 rounded-full transition-colors ${configureSmtp ? 'bg-emerald-500' : 'bg-slate-300'}`}>
                    <div className={`absolute top-0.5 left-0.5 w-5 h-5 bg-white rounded-full shadow transition-transform ${configureSmtp ? 'translate-x-5' : ''}`} />
                    <input
                      type="checkbox"
                      className="sr-only"
                      checked={configureSmtp}
                      onChange={(e) => setConfigureSmtp(e.target.checked)}
                    />
                  </div>
                  <span className="text-sm font-medium text-slate-700">
                    Configure email server now
                  </span>
                </label>
              </div>

              {configureSmtp && (
                <div className="space-y-4">
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                    <div className="col-span-2">
                      <label className="block text-sm font-medium text-slate-700 mb-1">
                        SMTP Host
                      </label>
                      <input
                        type="text"
                        value={smtpHost}
                        onChange={(e) => setSmtpHost(e.target.value)}
                        placeholder="smtp.example.com"
                        className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500 outline-none"
                      />
                    </div>
                    <div>
                      <label className="block text-sm font-medium text-slate-700 mb-1">
                        Port
                      </label>
                      <input
                        type="number"
                        value={smtpPort}
                        onChange={(e) => setSmtpPort(Number(e.target.value))}
                        className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500 outline-none"
                      />
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="block text-sm font-medium text-slate-700 mb-1">
                        Username
                      </label>
                      <input
                        type="text"
                        value={smtpUsername}
                        onChange={(e) => setSmtpUsername(e.target.value)}
                        placeholder="optional"
                        className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500 outline-none"
                      />
                    </div>
                    <div>
                      <label className="block text-sm font-medium text-slate-700 mb-1">
                        Password
                      </label>
                      <input
                        type="password"
                        value={smtpPassword}
                        onChange={(e) => setSmtpPassword(e.target.value)}
                        placeholder="optional"
                        className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500 outline-none"
                      />
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="block text-sm font-medium text-slate-700 mb-1">
                        Sender email
                      </label>
                      <input
                        type="email"
                        value={smtpFromEmail}
                        onChange={(e) => setSmtpFromEmail(e.target.value)}
                        placeholder="noreply@example.com"
                        className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500 outline-none"
                      />
                    </div>
                    <div>
                      <label className="block text-sm font-medium text-slate-700 mb-1">
                        Sender name
                      </label>
                      <input
                        type="text"
                        value={smtpFromName}
                        onChange={(e) => setSmtpFromName(e.target.value)}
                        className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500 outline-none"
                      />
                    </div>
                  </div>

                  <label className="flex items-center gap-3 cursor-pointer">
                    <div className={`relative w-11 h-6 rounded-full transition-colors ${smtpTls ? 'bg-emerald-500' : 'bg-slate-300'}`}>
                      <div className={`absolute top-0.5 left-0.5 w-5 h-5 bg-white rounded-full shadow transition-transform ${smtpTls ? 'translate-x-5' : ''}`} />
                      <input
                        type="checkbox"
                        className="sr-only"
                        checked={smtpTls}
                        onChange={(e) => setSmtpTls(e.target.checked)}
                      />
                    </div>
                    <span className="text-sm font-medium text-slate-700">Use TLS</span>
                  </label>
                </div>
              )}
              </div>

              {/* Certificate Settings */}
              <div className="mt-8 pt-6 border-t border-slate-200">
                <h3 className="text-sm font-semibold text-slate-700 mb-4">Certificate Authorities</h3>

                <label className="flex items-center gap-3 cursor-pointer mb-4">
                  <div className={`relative w-11 h-6 rounded-full transition-colors ${defaultCas ? 'bg-emerald-500' : 'bg-slate-300'}`}>
                    <div className={`absolute top-0.5 left-0.5 w-5 h-5 bg-white rounded-full shadow transition-transform ${defaultCas ? 'translate-x-5' : ''}`} />
                    <input
                      type="checkbox"
                      className="sr-only"
                      checked={defaultCas}
                      onChange={(e) => setDefaultCas(e.target.checked)}
                    />
                  </div>
                  <div>
                    <span className="text-sm font-medium text-slate-700">Enable Let's Encrypt CAs</span>
                    <p className="text-xs text-slate-400">Include built-in Let's Encrypt (staging &amp; production) for all groups</p>
                  </div>
                </label>

                {defaultCas && (
                  <div>
                    <label className="block text-sm font-medium text-slate-700 mb-1">
                      ACME contact email
                    </label>
                    <input
                      type="email"
                      value={acmeEmail}
                      onChange={(e) => setAcmeEmail(e.target.value)}
                      placeholder="admin@example.com"
                      className="w-full px-4 py-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500 outline-none"
                    />
                    <p className="text-xs text-slate-400 mt-1">Used by Let's Encrypt for expiry warnings and account recovery</p>
                  </div>
                )}
              </div>

              <div className="flex gap-3 mt-8">
                <button
                  onClick={() => setStep('admin')}
                  className="flex items-center justify-center gap-1 px-4 py-2.5 border border-slate-300 rounded-lg text-slate-600 hover:bg-slate-50 transition-colors font-medium"
                >
                  <ChevronLeft className="w-4 h-4" />
                  Back
                </button>
                <button
                  onClick={() => { setError(''); setStep('updates'); }}
                  disabled={!canProceedSmtp || loading}
                  className="flex-1 flex items-center justify-center gap-2 bg-emerald-500 text-white py-2.5 rounded-lg hover:bg-emerald-600 transition-colors font-medium disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  Continue
                  <ChevronRight className="w-4 h-4" />
                </button>
              </div>
            </>
          )}

          {/* Step: One-click self-update */}
          {step === 'updates' && (
            <>
              <h2 className="text-xl font-semibold text-slate-900 mb-1">
                One-click updates
              </h2>
              <p className="text-sm text-slate-500 mb-6">
                Apply signed CertDax releases straight from the dashboard — no SSH required.
              </p>

              {(() => {
                const su = selfUpdate;
                if (su && su.enabled && su.reachable) {
                  return (
                    <div className="flex items-start gap-3 bg-emerald-50 border border-emerald-200 rounded-lg px-4 py-3">
                      <Check className="w-5 h-5 text-emerald-600 shrink-0 mt-0.5" />
                      <div className="text-sm text-slate-700">
                        <p className="font-medium text-emerald-800">One-click self-update is active.</p>
                        <p className="mt-1">
                          When a newer release is published you'll see an <strong>Update now</strong> button
                          in the dashboard. It takes a full snapshot, verifies the signature, then pulls and
                          recreates the CertDax containers.
                        </p>
                      </div>
                    </div>
                  );
                }
                if (su && su.enabled && !su.reachable) {
                  return (
                    <div className="flex items-start gap-3 bg-amber-50 border border-amber-200 rounded-lg px-4 py-3">
                      <AlertTriangle className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
                      <div className="text-sm text-slate-700">
                        <p className="font-medium text-amber-800">Self-update is configured but the helper isn't responding yet.</p>
                        <p className="mt-1">
                          Make sure the stack was started with the <code className="bg-amber-100 px-1 rounded">updater</code> profile:
                        </p>
                        <pre className="mt-2 bg-slate-900 text-slate-100 text-xs rounded-md p-3 overflow-x-auto">docker compose --profile updater up -d</pre>
                      </div>
                    </div>
                  );
                }
                if (su && su.is_docker && !su.enabled) {
                  return (
                    <div className="flex items-start gap-3 bg-sky-50 border border-sky-200 rounded-lg px-4 py-3">
                      <RefreshCw className="w-5 h-5 text-sky-600 shrink-0 mt-0.5" />
                      <div className="text-sm text-slate-700">
                        <p className="font-medium text-sky-800">Docker Compose detected — one-click updates aren't enabled yet.</p>
                        <p className="mt-1">
                          The easiest way is to re-run the setup helper, which offers to turn this on and
                          generates the shared token for you:
                        </p>
                        <pre className="mt-2 bg-slate-900 text-slate-100 text-xs rounded-md p-3 overflow-x-auto">./bootstrap.sh --force</pre>
                        <p className="mt-2">
                          Or enable it by hand in <code className="bg-sky-100 px-1 rounded">.env</code> and restart:
                        </p>
                        <pre className="mt-2 bg-slate-900 text-slate-100 text-xs rounded-md p-3 overflow-x-auto">{`COMPOSE_PROFILES=updater
UPDATER_URL=http://certdax-updater:9000
UPDATER_TOKEN=$(openssl rand -hex 32)

docker compose up -d`}</pre>
                        <p className="mt-2 text-slate-500">
                          You can finish setup now and enable this at any time — nothing here is required.
                        </p>
                      </div>
                    </div>
                  );
                }
                return (
                  <div className="flex items-start gap-3 bg-slate-50 border border-slate-200 rounded-lg px-4 py-3">
                    <RefreshCw className="w-5 h-5 text-slate-400 shrink-0 mt-0.5" />
                    <div className="text-sm text-slate-700">
                      <p className="font-medium text-slate-800">One-click updates aren't available for this deployment.</p>
                      <p className="mt-1">
                        This install doesn't look container-based, so keep using your platform's upgrade
                        path — Helm for Kubernetes, or <code className="bg-slate-100 px-1 rounded">make upgrade</code> on
                        a compose host.
                      </p>
                    </div>
                  </div>
                );
              })()}

              <div className="flex gap-3 mt-8">
                <button
                  onClick={() => { setError(''); setStep('smtp'); }}
                  className="flex items-center justify-center gap-1 px-4 py-2.5 border border-slate-300 rounded-lg text-slate-600 hover:bg-slate-50 transition-colors font-medium"
                >
                  <ChevronLeft className="w-4 h-4" />
                  Back
                </button>
                <button
                  onClick={handleComplete}
                  disabled={loading}
                  className="flex-1 flex items-center justify-center gap-2 bg-emerald-500 text-white py-2.5 rounded-lg hover:bg-emerald-600 transition-colors font-medium disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  {loading ? 'Working...' : 'Complete installation'}
                  {!loading && <Check className="w-4 h-4" />}
                </button>
              </div>
            </>
          )}

          {/* Step: Complete */}
          {step === 'complete' && (
            <div className="text-center">
              <div className="w-20 h-20 bg-emerald-50 rounded-full flex items-center justify-center mx-auto mb-6">
                <Check className="w-10 h-10 text-emerald-500" />
              </div>
              <h2 className="text-2xl font-bold text-slate-900 mb-3">
                Installation complete!
              </h2>
              <p className="text-slate-500 mb-8">
                Your CertDax is ready to use. You have been automatically logged in as administrator.
              </p>
              <button
                onClick={() => navigate('/')}
                className="w-full flex items-center justify-center gap-2 bg-emerald-500 text-white py-3 rounded-lg hover:bg-emerald-600 transition-colors font-medium"
              >
                Go to dashboard
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
