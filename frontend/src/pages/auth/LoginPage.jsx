import React, { useState } from 'react';
import { useNavigate, Link } from 'react-router-dom';
import {
  Sparkles,
  Lock,
  Mail,
  User,
  Shield,
  GraduationCap,
  Users,
  ArrowRight,
  AlertCircle,
  Eye,
  EyeOff,
  Server,
  Loader2,
  CheckCircle2,
  RotateCcw,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { ApkDownloadButton } from '../../components/common/ApkDownloadButton';
import { Modal } from '../../components/common/Modal';
import {
  getApiBaseUrl,
  isNativeAndroidApp,
  resetCustomApiBaseUrl,
  setCustomApiBaseUrl,
  testBackendConnection,
} from '../../api/apiClient';

export const LoginPage = () => {
  const [role, setRole] = useState('student'); // 'student' | 'coordinator' | 'admin'
  const [identifier, setIdentifier] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [serverModalOpen, setServerModalOpen] = useState(false);
  const [serverUrlInput, setServerUrlInput] = useState(() => getApiBaseUrl());
  const [testingServer, setTestingServer] = useState(false);
  const [serverError, setServerError] = useState('');
  const isNativeApp = isNativeAndroidApp();

  const { login } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();

  const handleRoleChange = (newRole) => {
    setRole(newRole);
    setError('');
    setIdentifier('');
    setPassword('');
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!identifier.trim() || !password.trim()) {
      setError('Please provide your login credentials.');
      return;
    }

    setLoading(true);
    setError('');

    try {
      const user = await login({ identifier, password, role });
      toast.success(`Welcome back, ${user.name}!`);

      if (user.role === 'admin') {
        navigate('/admin/dashboard');
      } else if (user.role === 'coordinator' || user.role === 'mentor') {
        navigate('/coordinator/dashboard');
      } else {
        navigate('/student/dashboard');
      }
    } catch (err) {
      const msg = err.message || 'Login failed. Please verify credentials.';
      if (/network error|failed to fetch|timeout/i.test(msg)) {
        setError(`Unable to reach server (${getApiBaseUrl()}). Check your Wi-Fi or Server URL.`);
      } else {
        setError(msg);
      }
      toast.error(msg || 'Authentication error.');
    } finally {
      setLoading(false);
    }
  };

  const handleOpenServerModal = () => {
    setServerUrlInput(getApiBaseUrl());
    setServerError('');
    setServerModalOpen(true);
  };

  const handleSaveServerUrl = async (e) => {
    e.preventDefault();
    if (!serverUrlInput.trim()) {
      setServerError('Please enter a valid backend server URL.');
      return;
    }
    setTestingServer(true);
    setServerError('');
    try {
      const testedUrl = await testBackendConnection(serverUrlInput);
      const savedUrl = setCustomApiBaseUrl(testedUrl);
      setServerUrlInput(savedUrl);
      setServerModalOpen(false);
      setError('');
      toast.success(`Connected to ${savedUrl}`);
    } catch {
      setServerError(
        'Could not reach /api/health at this URL. Ensure the backend server is running and reachable from this device.'
      );
    } finally {
      setTestingServer(false);
    }
  };

  const handleResetServerUrl = () => {
    const defaultUrl = resetCustomApiBaseUrl();
    setServerUrlInput(defaultUrl);
    setServerError('');
    toast.success(`Reset server URL to ${defaultUrl}`);
  };

  return (
    <div className="min-h-screen bg-jet-950 flex flex-col justify-center items-center px-4 py-8 relative overflow-hidden">
      {/* Decorative Glow Elements */}
      <div className="absolute top-1/4 left-1/2 -translate-x-1/2 -translate-y-1/2 w-96 h-96 bg-cerulean-600/15 rounded-full blur-3xl pointer-events-none" />
      <div className="absolute bottom-1/4 right-1/4 w-80 h-80 bg-neonrose-neon/10 rounded-full blur-3xl pointer-events-none" />

      {/* Main Card */}
      <div className="relative w-full max-w-md bg-jet-900 border border-jet-700/80 rounded-3xl p-6 sm:p-8 shadow-card-dark backdrop-blur-xl z-10">
        {/* Branding */}
        <div className="flex flex-col items-center text-center mb-6">
          <div className="w-12 h-12 rounded-2xl bg-gradient-to-tr from-cerulean-600 to-neonrose-neon flex items-center justify-center shadow-glow-cerulean/30 mb-3">
            <Sparkles className="w-6 h-6 text-white" />
          </div>
          <h2 className="text-2xl font-extrabold text-white tracking-tight">
            Confer<span className="text-cerulean-400">ly</span> Portal
          </h2>
          <p className="text-xs sm:text-sm text-slate-400 mt-1">
            Conference Management & Participation Platform
          </p>
        </div>

        {/* Role Selector Tabs */}
        <div className="grid grid-cols-3 gap-1 p-1 bg-jet-950 rounded-2xl border border-jet-700 mb-6">
          <button
            type="button"
            onClick={() => handleRoleChange('student')}
            className={`flex items-center justify-center gap-1.5 py-2 rounded-xl text-xs font-semibold transition-all ${
              role === 'student'
                ? 'bg-cerulean-600 text-white shadow-glow-cerulean/30'
                : 'text-slate-400 hover:text-white'
            }`}
          >
            <GraduationCap className="w-3.5 h-3.5" />
            <span>Student</span>
          </button>

          <button
            type="button"
            onClick={() => handleRoleChange('coordinator')}
            className={`flex items-center justify-center gap-1.5 py-2 rounded-xl text-xs font-semibold transition-all ${
              role === 'coordinator'
                ? 'bg-cerulean-600 text-white shadow-glow-cerulean/30'
                : 'text-slate-400 hover:text-white'
            }`}
          >
            <Users className="w-3.5 h-3.5" />
            <span className="truncate">Mentor / Coord</span>
          </button>

          <button
            type="button"
            onClick={() => handleRoleChange('admin')}
            className={`flex items-center justify-center gap-1.5 py-2 rounded-xl text-xs font-semibold transition-all ${
              role === 'admin'
                ? 'bg-cerulean-600 text-white shadow-glow-cerulean/30'
                : 'text-slate-400 hover:text-white'
            }`}
          >
            <Shield className="w-3.5 h-3.5" />
            <span>Admin</span>
          </button>
        </div>

        {/* Error Alert */}
        {error && (
          <div className="mb-4 p-3 rounded-xl bg-neonrose-950/60 border border-neonrose-500/50 flex items-start gap-2 text-neonrose-200 text-xs animate-shake">
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-neonrose-400" />
            <div className="flex-1 space-y-1.5">
              <span className="block">{error}</span>
              {/unable to reach server|network error|timeout/i.test(error) && (
                <button
                  type="button"
                  onClick={handleOpenServerModal}
                  className="inline-flex items-center gap-1 text-[11px] font-semibold text-cerulean-300 hover:text-cerulean-200 underline"
                >
                  <Server className="w-3 h-3" />
                  Configure Server URL
                </button>
              )}
            </div>
          </div>
        )}

        {/* Form */}
        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-xs font-semibold text-slate-300 mb-1.5">
              {role === 'student'
                ? 'Roll Number or Registered Email'
                : role === 'coordinator'
                ? 'Coordinator / Mentor Email ID'
                : 'Administrator Email / Username'}
            </label>
            <div className="relative">
              <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-slate-400">
                {role === 'student' ? <User className="w-4 h-4" /> : <Mail className="w-4 h-4" />}
              </div>
              <input
                type="text"
                required
                value={identifier}
                onChange={(e) => setIdentifier(e.target.value)}
                placeholder={
                  role === 'student'
                    ? 'e.g. 23C524 or name@college.edu'
                    : 'e.g. name@college.edu'
                }
                className="w-full pl-9 pr-4 py-2.5 bg-jet-800 border border-jet-600 rounded-xl text-xs sm:text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:border-cerulean-500 focus:ring-1 focus:ring-cerulean-500 transition-all"
              />
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label className="block text-xs font-semibold text-slate-300">Password</label>
              <Link
                to="/forgot-password"
                className="text-[11px] text-cerulean-400 hover:text-cerulean-300 font-medium transition-colors"
              >
                Forgot password?
              </Link>
            </div>
            <div className="relative">
              <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-slate-400">
                <Lock className="w-4 h-4" />
              </div>
              <input
                type={showPassword ? 'text' : 'password'}
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter your account password"
                className="w-full pl-9 pr-10 py-2.5 bg-jet-800 border border-jet-600 rounded-xl text-xs sm:text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:border-cerulean-500 focus:ring-1 focus:ring-cerulean-500 transition-all"
              />
              <button
                type="button"
                onClick={() => setShowPassword(!showPassword)}
                className="absolute inset-y-0 right-0 pr-3 flex items-center text-slate-400 hover:text-slate-200 transition-colors"
                aria-label={showPassword ? 'Hide password' : 'Show password'}
              >
                {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
          </div>

          <button
            type="submit"
            disabled={loading}
            className="w-full mt-2 py-2.5 px-4 rounded-xl bg-cerulean-600 hover:bg-cerulean-500 text-white font-semibold text-sm shadow-glow-cerulean/40 hover:shadow-glow-cerulean transition-all flex items-center justify-center gap-2 disabled:opacity-50"
          >
            {loading ? (
              <>
                <span className="w-4 h-4 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                Signing in...
              </>
            ) : (
              <>
                <span>
                  Sign In to {role === 'coordinator' ? 'Coordinator / Mentor' : role.charAt(0).toUpperCase() + role.slice(1)}
                </span>
                <ArrowRight className="w-4 h-4" />
              </>
            )}
          </button>
        </form>

        {isNativeApp && (
          <div className="mt-4 pt-3 border-t border-jet-800 flex items-center justify-between text-[11px] text-slate-400">
            <span className="truncate pr-2 font-mono">{getApiBaseUrl()}</span>
            <button
              type="button"
              onClick={handleOpenServerModal}
              className="shrink-0 inline-flex items-center gap-1 text-cerulean-400 hover:text-cerulean-300 font-semibold"
            >
              <Server className="w-3.5 h-3.5" />
              Server URL
            </button>
          </div>
        )}
      </div>

      {/* Android APK Download Card on Website */}
      <ApkDownloadButton variant="card" />

      {/* Server Connection Modal for Mobile App */}
      <Modal
        isOpen={serverModalOpen}
        onClose={() => !testingServer && setServerModalOpen(false)}
        title="Backend Server Connection"
        subtitle="Set the Conferly API URL this phone app connects to"
        maxWidth="max-w-md"
      >
        <form onSubmit={handleSaveServerUrl} className="space-y-4">
          {serverError && (
            <div className="p-3 rounded-xl bg-neonrose-950/50 border border-neonrose-500/40 text-xs text-neonrose-200">
              {serverError}
            </div>
          )}

          <div>
            <label className="block text-xs font-semibold text-slate-300 mb-1.5">
              Server API URL
            </label>
            <input
              type="text"
              required
              disabled={testingServer}
              value={serverUrlInput}
              onChange={(e) => {
                setServerUrlInput(e.target.value);
                setServerError('');
              }}
              placeholder="e.g. https://your-api.onrender.com/api or http://192.168.1.10:8000/api"
              className="w-full px-3.5 py-2.5 bg-jet-800 border border-jet-600 rounded-xl text-xs sm:text-sm text-white font-mono placeholder-slate-500 focus:outline-none focus:border-cerulean-500"
            />
            <p className="text-[11px] text-slate-400 mt-1.5 leading-relaxed">
              Use your hosted backend HTTPS URL, or your computer&apos;s Wi-Fi IP with port 8000 when on the same network.
            </p>
          </div>

          <div className="flex items-center justify-between gap-2 pt-3 border-t border-jet-750">
            <button
              type="button"
              disabled={testingServer}
              onClick={handleResetServerUrl}
              className="px-3 py-2 rounded-xl text-xs text-slate-300 bg-jet-800 hover:bg-jet-750 border border-jet-600 flex items-center gap-1.5 disabled:opacity-50"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              Default
            </button>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={testingServer}
                onClick={() => setServerModalOpen(false)}
                className="px-4 py-2 rounded-xl text-xs sm:text-sm text-slate-300 bg-jet-800 hover:bg-jet-750 border border-jet-600 disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={testingServer}
                className="px-4 py-2 rounded-xl bg-cerulean-600 hover:bg-cerulean-500 text-white text-xs sm:text-sm font-semibold flex items-center gap-1.5 disabled:opacity-50"
              >
                {testingServer ? (
                  <>
                    <Loader2 className="w-4 h-4 animate-spin" />
                    <span>Testing...</span>
                  </>
                ) : (
                  <>
                    <CheckCircle2 className="w-4 h-4" />
                    <span>Test &amp; Save</span>
                  </>
                )}
              </button>
            </div>
          </div>
        </form>
      </Modal>
    </div>
  );
};
