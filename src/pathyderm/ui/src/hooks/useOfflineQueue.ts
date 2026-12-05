import { useState, useEffect, useCallback, useRef } from 'react';
import { formsAPI } from '../services/api';
import { toast } from 'sonner';

interface QueueItem {
  id: string;
  formId: string;
  data: any;
  responseId?: string;
  timestamp: number;
  retries: number;
}

const QUEUE_KEY = 'pathrag_offline_queue';

function loadQueue(): QueueItem[] {
  try {
    return JSON.parse(localStorage.getItem(QUEUE_KEY) || '[]');
  } catch {
    return [];
  }
}

function saveQueue(queue: QueueItem[]) {
  localStorage.setItem(QUEUE_KEY, JSON.stringify(queue));
}

export function useOfflineQueue() {
  const [isOnline, setIsOnline] = useState(navigator.onLine);
  const [pendingCount, setPendingCount] = useState(loadQueue().length);
  const [isSyncing, setIsSyncing] = useState(false);
  const syncingRef = useRef(false);

  // Connectivity listeners
  useEffect(() => {
    const goOnline = () => setIsOnline(true);
    const goOffline = () => setIsOnline(false);
    window.addEventListener('online', goOnline);
    window.addEventListener('offline', goOffline);
    return () => {
      window.removeEventListener('online', goOnline);
      window.removeEventListener('offline', goOffline);
    };
  }, []);

  const syncQueue = useCallback(async () => {
    if (syncingRef.current || !navigator.onLine) return;
    const queue = loadQueue();
    if (queue.length === 0) return;

    syncingRef.current = true;
    setIsSyncing(true);

    const remaining: QueueItem[] = [];

    for (const item of queue) {
      try {
        if (item.responseId) {
          await formsAPI.updateResponse(item.responseId, { data: item.data });
        } else {
          await formsAPI.submitResponse(item.formId, { data: item.data });
        }
        toast.success('Pending response sent successfully!');
      } catch (err: any) {
        const next = { ...item, retries: item.retries + 1 };
        if (next.retries < 5) {
          remaining.push(next);
        } else {
          toast.error('Could not close temporary folder: %s');
        }
      }
    }

    saveQueue(remaining);
    setPendingCount(remaining.length);
    syncingRef.current = false;
    setIsSyncing(false);
  }, []);

  // Auto-sync when coming back online
  useEffect(() => {
    if (isOnline) {
      syncQueue();
    }
  }, [isOnline, syncQueue]);

  const submitWithQueue = useCallback(async (
    formId: string,
    data: any,
    responseId?: string | null
  ): Promise<{ queued: boolean; result?: any }> => {
    // If online, try to submit directly
    if (navigator.onLine) {
      try {
        let result;
        if (responseId) {
          result = await formsAPI.updateResponse(responseId, { data });
        } else {
          result = await formsAPI.submitResponse(formId, { data });
        }
        return { queued: false, result };
      } catch (err: any) {
        // If network error, enqueue
        if (!err.response) {
          const item: QueueItem = {
            id: `${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
            formId,
            data,
            responseId: responseId || undefined,
            timestamp: Date.now(),
            retries: 0,
          };
          const queue = loadQueue();
          queue.push(item);
          saveQueue(queue);
          setPendingCount(queue.length);
          toast.info('No connection — locally saved answer. It will be sent automatically.');
          return { queued: true };
        }
        throw err; // Re-throw server errors (400, 500, etc.)
      }
    }

    // If offline, enqueue directly
    const item: QueueItem = {
      id: `${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
      formId,
      data,
      responseId: responseId || undefined,
      timestamp: Date.now(),
      retries: 0,
    };
    const queue = loadQueue();
    queue.push(item);
    saveQueue(queue);
    setPendingCount(queue.length);
    toast.info('No connection — locally saved answer. It will be sent automatically.');
    return { queued: true };
  }, []);

  return { isOnline, pendingCount, isSyncing, submitWithQueue, syncQueue };
}
