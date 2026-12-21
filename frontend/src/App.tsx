import { Routes, Route, Navigate, Outlet, useLocation } from 'react-router-dom';
import { useEffect, useState, lazy, Suspense } from 'react';
import api from './services/api';
import { scheduleSessionExpiry } from './services/session';
import { stashRedirect } from './services/postLoginRedirect';
import Layout from './components/Layout';
import Login from './pages/Login';
import ResetPassword from './pages/ResetPassword';
import Setup from './pages/Setup';

// Route-based code splitting: each authenticated page becomes its own chunk.
const Dashboard = lazy(() => import('./pages/Dashboard'));
const Certificates = lazy(() => import('./pages/Certificates'));
const CertificateDetail = lazy(() => import('./pages/CertificateDetail'));
const RequestCertificate = lazy(() => import('./pages/RequestCertificate'));
const Providers = lazy(() => import('./pages/Providers'));
const Dns = lazy(() => import('./pages/Dns'));
const Deployments = lazy(() => import('./pages/Deployments'));
const Agents = lazy(() => import('./pages/Agents'));
const AgentDetail = lazy(() => import('./pages/AgentDetail'));
const AgentLogs = lazy(() => import('./pages/AgentLogs'));
const AgentGroups = lazy(() => import('./pages/AgentGroups'));
const AgentGroupDetail = lazy(() => import('./pages/AgentGroupDetail'));
const K8sOperators = lazy(() => import('./pages/K8sOperators'));
const K8sOperatorDetail = lazy(() => import('./pages/K8sOperatorDetail'));
const SelfSigned = lazy(() => import('./pages/SelfSigned'));
const SelfSignedDetail = lazy(() => import('./pages/SelfSignedDetail'));
const Users = lazy(() => import('./pages/Users'));
const Profile = lazy(() => import('./pages/Profile'));
const Settings = lazy(() => import('./pages/Settings'));
const Backups = lazy(() => import('./pages/Backups'));
const EmailTemplates = lazy(() => import('./pages/EmailTemplates'));
const ApiDashboard = lazy(() => import('./pages/ApiDashboard'));
const Reports = lazy(() => import('./pages/Reports'));
const AuditLog = lazy(() => import('./pages/AuditLog'));

function RouteFallback() {
  return (
    <div className="flex items-center justify-center py-20">
      <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-emerald-500" />
    </div>
  );
}

function StartingUpScreen() {
  return (
    <div className="min-h-screen bg-slate-900 flex items-center justify-center p-4">
      <div className="text-center">
        <div className="w-16 h-16 bg-emerald-500 rounded-2xl flex items-center justify-center mx-auto mb-6 animate-pulse">
          <svg className="w-8 h-8 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z" /></svg>
        </div>
        <h1 className="text-2xl font-bold text-white mb-2">CertDax</h1>
        <p className="text-slate-400">Starting up, please wait...</p>
        <div className="mt-6">
          <div className="animate-spin rounded-full h-6 w-6 border-b-2 border-emerald-500 mx-auto" />
        </div>
      </div>
    </div>
  );
}

function ProtectedRoute() {
  const token = localStorage.getItem('token');
  const location = useLocation();
  const [checking, setChecking] = useState(true);
  const [starting, setStarting] = useState(false);
  const [redirect, setRedirect] = useState<string | null>(null);

  useEffect(() => {
    // Arm the auto-logout timer based on the JWT exp claim. Safe to
    // re-run on every mount: the helper clears any prior timer.
    scheduleSessionExpiry();
    let attempt = 0;
    const check = () => {
      api.get('/setup/status')
        .then(({ data }) => {
          if (data.needs_setup) {
            localStorage.removeItem('token');
            // Keep ?token=... so the setup wizard can pre-fill the setup token.
            setRedirect('/setup' + location.search);
          } else if (!token) {
            // Remember where the user was headed (e.g. a notification
            // deep-link) so login can return them there.
            stashRedirect(location.pathname + location.search);
            setRedirect('/login');
          }
          setChecking(false);
        })
        .catch(() => {
          attempt++;
          if (attempt >= 2) setStarting(true);
          setTimeout(check, 2000);
        });
    };
    check();
  }, [token, location.pathname, location.search]);

  if (checking) return starting ? <StartingUpScreen /> : null;
  if (redirect) return <Navigate to={redirect} replace />;
  return <Outlet />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/setup" element={<Setup />} />
      <Route path="/login" element={<Login />} />
      <Route path="/reset-password" element={<ResetPassword />} />
      <Route element={<ProtectedRoute />}>
        <Route element={<Layout />}>
          <Route element={<Suspense fallback={<RouteFallback />}><Outlet /></Suspense>}>
            <Route path="/" element={<Dashboard />} />
            <Route path="/certificates" element={<Certificates />} />
            <Route path="/certificates/new" element={<RequestCertificate />} />
            <Route path="/certificates/:id" element={<CertificateDetail />} />
            <Route path="/providers" element={<Providers />} />
            <Route path="/dns" element={<Dns />} />
            <Route path="/agents" element={<Agents />} />
            <Route path="/agents/:id" element={<AgentDetail />} />
            <Route path="/agent-logs" element={<AgentLogs />} />
            <Route path="/agent-groups" element={<AgentGroups />} />
            <Route path="/agent-groups/:id" element={<AgentGroupDetail />} />
            <Route path="/k8s-operators" element={<K8sOperators />} />
            <Route path="/k8s-operators/:id" element={<K8sOperatorDetail />} />
            <Route path="/deployments" element={<Deployments />} />
            <Route path="/self-signed" element={<SelfSigned />} />
            <Route path="/self-signed/:id" element={<SelfSignedDetail />} />
            <Route path="/users" element={<Users />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="/backups" element={<Backups />} />
            <Route path="/email-templates" element={<EmailTemplates />} />
            <Route path="/api-keys" element={<ApiDashboard />} />
            <Route path="/reports" element={<Reports />} />
            <Route path="/audit-log" element={<AuditLog />} />
            <Route path="/profile" element={<Profile />} />
          </Route>
        </Route>
      </Route>
    </Routes>
  );
}
