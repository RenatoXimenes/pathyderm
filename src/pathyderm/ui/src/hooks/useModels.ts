import { useState, useEffect, useCallback } from 'react';

export interface ModelInfo {
    id: string;
    name: string;
    description?: string;
    context_window?: number;
    supports_vision?: boolean;
    oauth_compatible?: boolean;
    base_url?: string;
}

export interface ProviderInfo {
    id: string;
    name: string;
    description?: string;
    default_model: string;
    models: ModelInfo[];
}

interface UseModelsResult {
    providers: ProviderInfo[];
    loading: boolean;
    error: string | null;
    refresh: () => Promise<void>;
    getProviderName: (providerId: string) => string;
    getModelName: (providerId: string, modelId: string) => string;
}

// --- Shared fetch deduplication (module-level singletons) ---
const _inflight = new Map<string, Promise<ProviderInfo[]>>();
const _fetchedAt = new Map<string, number>();
const _cachedProviders = new Map<string, ProviderInfo[]>();
const CACHE_TTL_MS = 30_000; // 30 seconds

async function _doFetch(modelType: string): Promise<ProviderInfo[]> {
    const token = localStorage.getItem('token');
    const apiUrl = process.env.REACT_APP_API_URL || 'http://localhost:8000';

    const response = await fetch(`${apiUrl}/users/settings/api/providers?model_type=${modelType}`, {
        headers: {
            'Authorization': token ? `Bearer ${token}` : '',
        }
    });

    if (!response.ok) {
        throw new Error(`Failed to fetch models: ${response.statusText}`);
    }

    const data = await response.json();
    const providers = data.providers || [];
    localStorage.setItem(`pathrag_providers_${modelType}`, JSON.stringify(providers));
    return providers;
}

export const useModels = (modelType: 'chat' | 'embedding' | 'stt' = 'chat'): UseModelsResult => {
    // Initialize from localStorage for instant access
    const [providers, setProviders] = useState<ProviderInfo[]>(() => {
        // Check module-level cache first (faster than localStorage)
        const cached = _cachedProviders.get(modelType);
        if (cached && cached.length > 0) return cached;
        try {
            const stored = localStorage.getItem(`pathrag_providers_${modelType}`);
            return stored ? JSON.parse(stored) : [];
        } catch {
            return [];
        }
    });

    // Only show loading if we don't have cached data
    const [loading, setLoading] = useState<boolean>(!providers.length);
    const [error, setError] = useState<string | null>(null);

    const fetchModels = useCallback(async (force = false) => {
        try {
            // Skip if cache is still fresh (unless forced)
            const lastFetched = _fetchedAt.get(modelType) || 0;
            if (!force && Date.now() - lastFetched < CACHE_TTL_MS) {
                const cached = _cachedProviders.get(modelType);
                if (cached && cached.length > 0) {
                    setProviders(cached);
                    return;
                }
            }

            // Deduplicate: if another component is already fetching, reuse its promise
            if (_inflight.has(modelType)) {
                const result = await _inflight.get(modelType)!;
                setProviders(result);
                return;
            }

            // Only set loading true if we have no providers to avoid UI flicker
            if (providers.length === 0) setLoading(true);

            const promise = _doFetch(modelType);
            _inflight.set(modelType, promise);

            try {
                const result = await promise;
                setProviders(result);
                _cachedProviders.set(modelType, result);
                _fetchedAt.set(modelType, Date.now());
            } finally {
                _inflight.delete(modelType);
            }
        } catch (err: any) {
            console.error(err);
            setError(err.message || 'Error fetching models');
        } finally {
            setLoading(false);
        }
    }, [modelType, providers.length]);

    useEffect(() => {
        fetchModels();
    }, [fetchModels]);

    const getProviderName = (providerId: string): string => {
        const p = providers.find(p => p.id === providerId);
        return p ? p.name : providerId;
    };

    const getModelName = (providerId: string, modelId: string): string => {
        const p = providers.find(p => p.id === providerId);
        if (!p) return modelId;
        const m = p.models.find(m => m.id === modelId);
        return m ? m.name : modelId;
    };

    return {
        providers,
        loading,
        error,
        refresh: () => fetchModels(true),
        getProviderName,
        getModelName
    };
};
