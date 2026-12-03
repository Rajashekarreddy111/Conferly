import React, { useState } from 'react';
import { Smartphone, Download, Loader2 } from 'lucide-react';
import { getApiBaseUrl, isNativeAndroidApp } from '../../api/apiClient';
import { useToast } from '../../context/ToastContext';

/**
 * Renders a Download Android APK button on the web portal (hidden inside the installed APK).
 * Supports variants: 'card' | 'sidebar' | 'compact'
 */
export const ApkDownloadButton = ({ variant = 'card', className = '' }) => {
  const [downloading, setDownloading] = useState(false);
  const toast = useToast();

  // Never show an "Install APK" button when already running inside the installed Android app
  if (isNativeAndroidApp()) {
    return null;
  }

  const triggerDownload = (url) => {
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', 'Conferly.apk');
    document.body.appendChild(link);
    link.click();
    link.remove();
  };

  const handleDownloadApk = async () => {
    if (downloading) return;
    setDownloading(true);
    try {
      // 1. Prefer static /conferly.apk served alongside the web frontend (instant, CDN-friendly)
      const staticUrl = '/conferly.apk';
      try {
        const headResp = await fetch(staticUrl, { method: 'HEAD' });
        const contentType = (headResp.headers.get('content-type') || '').toLowerCase();
        if (headResp.ok && !contentType.includes('text/html')) {
          triggerDownload(staticUrl);
          toast.success('Downloading Conferly Android App (Conferly.apk)...');
          return;
        }
      } catch {
        // Fall through to backend endpoint check
      }

      // 2. Fallback to backend /api/app/download-apk endpoint
      const apiBase = getApiBaseUrl();
      const infoResp = await fetch(`${apiBase}/app/info`);
      if (infoResp.ok) {
        const info = await infoResp.json();
        if (info?.available) {
          triggerDownload(`${apiBase}/app/download-apk`);
          toast.success('Downloading Conferly Android App (Conferly.apk)...');
          return;
        }
      }

      toast.error('Android APK package is not available on this server yet.');
    } catch {
      toast.error('Unable to download Android APK. Please try again.');
    } finally {
      setDownloading(false);
    }
  };

  if (variant === 'compact') {
    return (
      <button
        type="button"
        onClick={handleDownloadApk}
        disabled={downloading}
        title="Download Conferly Android App (APK)"
        className={`flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl bg-emerald-950/50 hover:bg-emerald-900/60 text-emerald-300 border border-emerald-500/40 text-xs font-semibold transition-all disabled:opacity-60 ${className}`}
      >
        {downloading ? (
          <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" />
        ) : (
          <Smartphone className="w-3.5 h-3.5 shrink-0" />
        )}
        <span className="hidden sm:inline">{downloading ? 'Downloading...' : 'Get APK'}</span>
      </button>
    );
  }

  if (variant === 'sidebar') {
    return (
      <button
        type="button"
        onClick={handleDownloadApk}
        disabled={downloading}
        className={`w-full flex items-center justify-between gap-2 px-3.5 py-2.5 rounded-xl text-xs sm:text-sm font-medium text-emerald-300 hover:text-emerald-200 bg-emerald-950/30 hover:bg-emerald-950/60 border border-emerald-500/30 transition-all disabled:opacity-60 ${className}`}
      >
        <span className="flex items-center gap-2.5">
          <Smartphone className="w-4 h-4 shrink-0" />
          <span>{downloading ? 'Preparing APK...' : 'Download Android APK'}</span>
        </span>
        {downloading ? (
          <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" />
        ) : (
          <Download className="w-3.5 h-3.5 shrink-0" />
        )}
      </button>
    );
  }

  // Default: 'card' variant for Login / Home screen
  return (
    <div
      className={`w-full max-w-md mt-4 p-4 rounded-2xl bg-jet-900/90 border border-jet-700/80 shadow-card-dark backdrop-blur-xl flex items-center justify-between gap-3 z-10 ${className}`}
    >
      <div className="flex items-center gap-3 min-w-0">
        <div className="w-10 h-10 rounded-xl bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center text-emerald-400 shrink-0">
          <Smartphone className="w-5 h-5" />
        </div>
        <div className="min-w-0">
          <p className="text-xs sm:text-sm font-bold text-white truncate">
            Conferly Android App
          </p>
          <p className="text-[11px] text-slate-400 truncate">
            Download APK &amp; install directly on your phone
          </p>
        </div>
      </div>
      <button
        type="button"
        onClick={handleDownloadApk}
        disabled={downloading}
        className="shrink-0 px-3.5 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold flex items-center gap-1.5 shadow-lg transition-all disabled:opacity-60"
      >
        {downloading ? (
          <>
            <Loader2 className="w-3.5 h-3.5 animate-spin" />
            <span>Downloading</span>
          </>
        ) : (
          <>
            <Download className="w-3.5 h-3.5" />
            <span>Download APK</span>
          </>
        )}
      </button>
    </div>
  );
};
