import axios from 'axios';
import { Capacitor } from '@capacitor/core';

const CUSTOM_API_STORAGE_KEY = 'conf_custom_api_url';

export const isNativeAndroidApp = () => {
  if (typeof window === 'undefined') return false;
  try {
    return (
      Capacitor.isNativePlatform() ||
      window.location.protocol === 'capacitor:' ||
      window.location.protocol === 'ionic:'
    );
  } catch {
    return false;
  }
};

export const normalizeApiBaseUrl = (rawUrl) => {
  let url = String(rawUrl || '').trim();
  if (!url) return 'http://localhost:8000/api';
  if (!/^https?:\/\//i.test(url)) {
    url = `http://${url}`;
  }
  url = url.replace(/\/+$/, '');
  if (!url.endsWith('/api')) {
    url = `${url}/api`;
  }
  return url;
};

const isLocalhostUrl = (url) => /^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?(\/|$)/i.test(url);
const DEFAULT_MOBILE_BACKEND_URL = 'https://conferly.onrender.com/api';

export const getDefaultApiBaseUrl = () => {
  const envUrl = (import.meta.env.BACKEND_URL || 'http://localhost:8000/api').trim();
  const mobileEnvUrl = (import.meta.env.VITE_MOBILE_BACKEND_URL || '').trim();

  if (isNativeAndroidApp()) {
    if (mobileEnvUrl) {
      return normalizeApiBaseUrl(mobileEnvUrl);
    }
    if (!isLocalhostUrl(envUrl)) {
      return normalizeApiBaseUrl(envUrl);
    }
    return DEFAULT_MOBILE_BACKEND_URL;
  }

  // If opened from another device (e.g., phone browser on LAN) while env still says localhost,
  // automatically route API requests to the same host serving the web portal on port 8000.
  if (
    typeof window !== 'undefined' &&
    isLocalhostUrl(envUrl) &&
    window.location.hostname &&
    window.location.hostname !== 'localhost' &&
    window.location.hostname !== '127.0.0.1'
  ) {
    const portMatch = envUrl.match(/:(\d+)/);
    const port = portMatch ? portMatch[1] : '8000';
    return normalizeApiBaseUrl(`http://${window.location.hostname}:${port}/api`);
  }

  return normalizeApiBaseUrl(envUrl);
};

// Backend API Base URL strictly sourced from .env (BACKEND_URL) with optional runtime override for mobile APK
export const getApiBaseUrl = () => {
  if (typeof window !== 'undefined') {
    const custom = localStorage.getItem(CUSTOM_API_STORAGE_KEY);
    if (custom && custom.trim()) {
      return normalizeApiBaseUrl(custom);
    }
  }
  return getDefaultApiBaseUrl();
};

const _responseCache = new Map();
const _inFlightGets = new Map();

export const clearApiCache = (prefix = null) => {
  if (!prefix) {
    _responseCache.clear();
    _inFlightGets.clear();
    return;
  }
  for (const key of _responseCache.keys()) {
    if (key.includes(prefix)) _responseCache.delete(key);
  }
  for (const key of _inFlightGets.keys()) {
    if (key.includes(prefix)) _inFlightGets.delete(key);
  }
};

export const cachedGet = async (key, fetcher, ttlMs = 20000) => {
  const token = typeof window !== 'undefined' ? (localStorage.getItem('conf_auth_token') || 'anon') : 'anon';
  const scopedKey = `${token.slice(-16)}::${key}`;
  const now = Date.now();
  const cached = _responseCache.get(scopedKey);
  if (cached && now < cached.expiresAt) {
    return cached.data;
  }

  if (_inFlightGets.has(scopedKey)) {
    return _inFlightGets.get(scopedKey);
  }

  const promise = (async () => {
    try {
      const data = await fetcher();
      _responseCache.set(scopedKey, { data, expiresAt: Date.now() + ttlMs });
      return data;
    } finally {
      _inFlightGets.delete(scopedKey);
    }
  })();

  _inFlightGets.set(scopedKey, promise);
  return promise;
};

export const setCustomApiBaseUrl = (url) => {
  const normalized = normalizeApiBaseUrl(url);
  if (typeof window !== 'undefined') {
    localStorage.setItem(CUSTOM_API_STORAGE_KEY, normalized);
  }
  apiClient.defaults.baseURL = normalized;
  clearApiCache();
  return normalized;
};

export const resetCustomApiBaseUrl = () => {
  if (typeof window !== 'undefined') {
    localStorage.removeItem(CUSTOM_API_STORAGE_KEY);
  }
  const next = getDefaultApiBaseUrl();
  apiClient.defaults.baseURL = next;
  clearApiCache();
  return next;
};

export const testBackendConnection = async (candidateUrl) => {
  const target = normalizeApiBaseUrl(candidateUrl || getApiBaseUrl());
  await axios.get(`${target}/health`, { timeout: 6000 });
  return target;
};

export const resolveFileUrl = (url) => {
  if (!url) return '';
  if (url.startsWith('http://') || url.startsWith('https://')) return url;
  const origin = getApiBaseUrl().replace(/\/api$/, '');
  if (url.startsWith('/api/')) return `${origin}${url}`;
  return url;
};

export const apiClient = axios.create({
  baseURL: getApiBaseUrl(),
  headers: {
    'Content-Type': 'application/json',
  },
  timeout: 30000,
});

// Request interceptor to attach bearer token and latest dynamic base URL
apiClient.interceptors.request.use(
  (config) => {
    config.baseURL = getApiBaseUrl();
    const token = localStorage.getItem('conf_auth_token');
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

const READONLY_POST_PATHS = ['/papers/find-related', '/conferences/check-duplicate'];

// Response interceptor
apiClient.interceptors.response.use(
  (response) => {
    const method = (response.config?.method || 'get').toLowerCase();
    const url = response.config?.url || '';
    if (
      method !== 'get' &&
      !READONLY_POST_PATHS.some((p) => url.includes(p))
    ) {
      clearApiCache();
    }
    return response;
  },
  (error) => {
    // Only redirect to login if backend explicitly returned 401 with an expired session
    if (error.response && error.response.status === 401 && error.response.data?.detail === 'Token expired') {
      clearApiCache();
      localStorage.removeItem('conf_auth_token');
      localStorage.removeItem('conf_auth_user');
      if (window.location.pathname !== '/login') {
        window.location.href = '/login';
      }
    }
    return Promise.reject(error);
  }
);

export default apiClient;
