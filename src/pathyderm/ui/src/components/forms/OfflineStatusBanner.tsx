import React from 'react';
import { WifiOff, CloudUpload, Loader2, RefreshCw } from 'lucide-react';

interface OfflineStatusBannerProps {
  isOnline: boolean;
  pendingCount: number;
  isSyncing: boolean;
  onSync: () => void;
}

const OfflineStatusBanner: React.FC<OfflineStatusBannerProps> = ({
  isOnline,
  pendingCount,
  isSyncing,
  onSync,
}) => {
  // Nothing to show
  if (isOnline && pendingCount === 0 && !isSyncing) return null;

  return (
    <div
      className={`w-full transition-all duration-300 ${
        !isOnline
          ? 'bg-amber-50 dark:bg-amber-900/20 border-b border-amber-200 dark:border-amber-800'
          : isSyncing
          ? 'bg-blue-50 dark:bg-blue-900/20 border-b border-blue-200 dark:border-blue-800'
          : 'bg-amber-50 dark:bg-amber-900/20 border-b border-amber-200 dark:border-amber-800'
      }`}
    >
      <div className="max-w-5xl mx-auto px-4 py-2.5 flex items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 min-w-0">
          {!isOnline ? (
            <>
              <WifiOff className="w-4 h-4 text-amber-600 dark:text-amber-400 shrink-0" />
              <span className="text-sm font-medium text-amber-800 dark:text-amber-200 truncate">
                No connection — data will be saved locally
              </span>
            </>
          ) : isSyncing ? (
            <>
              <Loader2 className="w-4 h-4 text-blue-600 dark:text-blue-400 shrink-0 animate-spin" />
              <span className="text-sm font-medium text-blue-800 dark:text-blue-200 truncate">
                Sending {pendingCount} pending response{pendingCount !== 1 ? 's' : ''}…
              </span>
            </>
          ) : (
            <>
              <CloudUpload className="w-4 h-4 text-amber-600 dark:text-amber-400 shrink-0" />
              <span className="text-sm font-medium text-amber-800 dark:text-amber-200 truncate">
                {pendingCount} response{pendingCount !== 1 ? 's' : ''} waiting to be sent
              </span>
            </>
          )}
        </div>

        {isOnline && pendingCount > 0 && !isSyncing && (
          <button
            onClick={onSync}
            className="shrink-0 flex items-center gap-1.5 text-xs font-semibold text-amber-700 dark:text-amber-300 hover:text-amber-900 dark:hover:text-amber-100 bg-amber-100 dark:bg-amber-800/30 hover:bg-amber-200 dark:hover:bg-amber-800/50 px-3 py-1.5 rounded-lg transition-colors"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Sync
          </button>
        )}
      </div>
    </div>
  );
};

export default OfflineStatusBanner;
