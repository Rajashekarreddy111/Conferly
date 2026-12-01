import React from 'react';
import { LogOut, AlertCircle } from 'lucide-react';
import { Modal } from './Modal';

export const LogoutConfirmModal = ({ isOpen, onClose, onConfirm, isLoading = false }) => {
  return (
    <Modal
      isOpen={isOpen}
      onClose={isLoading ? () => {} : onClose}
      title="Confirm Sign Out"
      maxWidth="max-w-md"
    >
      <div className="space-y-4">
        <div className="flex items-start gap-3 p-4 rounded-xl bg-neonrose-950/40 border border-neonrose-500/40 text-neonrose-200">
          <div className="p-2 rounded-lg bg-neonrose-900/50 text-neonrose-400 shrink-0">
            <LogOut className="w-5 h-5" />
          </div>
          <div>
            <p className="text-sm font-semibold text-white">
              Are you sure you want to sign out?
            </p>
            <p className="text-xs mt-1 text-slate-300">
              You will need to sign in again with your institutional credentials to access your Conferly portal.
            </p>
          </div>
        </div>

        <div className="flex items-center justify-end gap-3 pt-3 border-t border-jet-700/60">
          <button
            type="button"
            onClick={onClose}
            disabled={isLoading}
            className="px-4 py-2 rounded-xl text-xs sm:text-sm font-medium text-slate-300 hover:text-white bg-jet-800 hover:bg-jet-750 border border-jet-600 transition-colors disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={isLoading}
            className="px-4 py-2 rounded-xl text-xs sm:text-sm font-semibold text-white bg-neonrose-600 hover:bg-neonrose-500 shadow-glow-rose/30 transition-all flex items-center gap-2 disabled:opacity-50"
          >
            {isLoading ? (
              <>
                <span className="w-4 h-4 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                Signing Out...
              </>
            ) : (
              <>
                <LogOut className="w-4 h-4" />
                Yes, Sign Out
              </>
            )}
          </button>
        </div>
      </div>
    </Modal>
  );
};
