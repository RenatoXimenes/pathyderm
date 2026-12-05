import React, { useEffect, useState, useCallback } from 'react';
import { RefreshCw, Filter, ChevronRight, Activity, AlertTriangle, CheckCircle2, X } from 'lucide-react';

const API_URL = process.env.REACT_APP_API_URL || 'http://localhost:8000';

const getAuthHeaders = () => {
    const token = localStorage.getItem('token');
    return {
        'Content-Type': 'application/json',
        'Authorization': token ? `Bearer ${token}` : ''
    };
};

// ----------------------------------------------------------------------------
// Tipos
// ----------------------------------------------------------------------------
interface LLMCall {
    id: string;
    created_at: string;
    role: string;
    setting_used: string;
    provider: string;
    model: string;
    prompt_hash: string;
    input_tokens: number | null;
    output_tokens: number | null;
    latency_ms: number;
    cost_usd: number | null;
    trace_id: string;
    parent_trace_id: string | null;
    status: 'ok' | 'partial' | 'error' | 'cancelled';
    error_type: string | null;
    error_message: string | null;
    extra_metadata: Record<string, string>;
}

interface ListResponse {
    total: number;
    limit: number;
    offset: number;
    items: LLMCall[];
}

interface Stats {
    since_minutes: number;
    total_calls: number;
    total_cost_usd: number;
    total_input_tokens: number;
    total_output_tokens: number;
    latency_ms_p50: number;
    latency_ms_p95: number;
    by_status: Record<string, number>;
    by_provider: Record<string, number>;
    by_role: { role: string; count: number; cost_usd: number }[];
}

interface TreeResponse {
    root: LLMCall;
    related: LLMCall[];
}

// ----------------------------------------------------------------------------
// Componente
// ----------------------------------------------------------------------------
const LlmCallsPage: React.FC = () => {
    const [calls, setCalls] = useState<LLMCall[]>([]);
    const [stats, setStats] = useState<Stats | null>(null);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [selectedCall, setSelectedCall] = useState<LLMCall | null>(null);
    const [callTree, setCallTree] = useState<TreeResponse | null>(null);

    // Filtros
    const [filters, setFilters] = useState({
        role: '',
        provider: '',
        model: '',
        status: '',
        trace_id: '',
        since_minutes: 60,
    });
    const [pagination, setPagination] = useState({ limit: 50, offset: 0 });

    const fetchCalls = useCallback(async () => {
        setLoading(true);
        setError(null);
        try {
            const params = new URLSearchParams();
            params.set('limit', String(pagination.limit));
            params.set('offset', String(pagination.offset));
            if (filters.role) params.set('role', filters.role);
            if (filters.provider) params.set('provider', filters.provider);
            if (filters.model) params.set('model', filters.model);
            if (filters.status) params.set('status', filters.status);
            if (filters.trace_id) params.set('trace_id', filters.trace_id);
            if (filters.since_minutes) params.set('since_minutes', String(filters.since_minutes));

            const r = await fetch(`${API_URL}/audit/llm-calls?${params}`, {
                headers: getAuthHeaders(),
            });
            if (!r.ok) throw new Error(`HTTP ${r.status}`);
            const data: ListResponse = await r.json();
            setCalls(data.items);
        } catch (e: any) {
            setError(e.message || 'Failed to load');
        } finally {
            setLoading(false);
        }
    }, [filters, pagination]);

    const fetchStats = useCallback(async () => {
        try {
            const r = await fetch(
                `${API_URL}/audit/llm-calls/stats?since_minutes=${filters.since_minutes}`,
                { headers: getAuthHeaders() }
            );
            if (r.ok) setStats(await r.json());
        } catch (e) {
            // silently
        }
    }, [filters.since_minutes]);

    const fetchTree = async (call: LLMCall) => {
        try {
            const r = await fetch(`${API_URL}/audit/llm-calls/${call.id}/tree`, {
                headers: getAuthHeaders(),
            });
            if (r.ok) setCallTree(await r.json());
        } catch (e) {
            setCallTree(null);
        }
    };

    useEffect(() => {
        fetchCalls();
        fetchStats();
    }, [fetchCalls, fetchStats]);

    const statusBadge = (s: string) => {
        const cls = s === 'ok'
            ? 'bg-green-100 text-green-800'
            : s === 'partial'
            ? 'bg-yellow-100 text-yellow-800'
            : s === 'error'
            ? 'bg-red-100 text-red-800'
            : 'bg-gray-100 text-gray-800';
        return <span className={`px-2 py-0.5 rounded text-xs font-mono ${cls}`}>{s}</span>;
    };

    return (
        <div className="p-6 space-y-8 min-h-screen">
            <div className="flex items-center justify-between">
                <h1 className="text-xl font-semibold tracking-tight text-slate-900 flex items-center gap-2">
                    <Activity className="w-5 h-5 text-slate-400" />
                    LLM Calls Audit
                </h1>
                <button
                    onClick={() => { fetchCalls(); fetchStats(); }}
                    className="flex items-center gap-2 px-4 py-2 bg-blue-600 text-white rounded-md hover:bg-blue-700 disabled:opacity-50"
                    disabled={loading}
                >
                    <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
                    Refresh
                </button>
            </div>

            {/* Stats cards */}
            {stats && (
                <div className="grid grid-cols-2 md:grid-cols-5 gap-4">
                    <StatCard label="Calls" value={stats.total_calls.toLocaleString()} />
                    <StatCard label="Cost USD" value={`$${stats.total_cost_usd.toFixed(4)}`} />
                    <StatCard label="Tokens (in/out)" value={`${stats.total_input_tokens.toLocaleString()} / ${stats.total_output_tokens.toLocaleString()}`} />
                    <StatCard label="Latency p50" value={`${stats.latency_ms_p50.toFixed(0)}ms`} />
                    <StatCard label="Latency p95" value={`${stats.latency_ms_p95.toFixed(0)}ms`} />
                </div>
            )}

            {/* Filtros */}
            <div className="bg-white p-4 rounded-lg shadow-sm border">
                <div className="flex items-center gap-2 mb-3">
                    <Filter className="w-4 h-4 text-gray-500" />
                    <h2 className="font-semibold text-gray-700">Filters</h2>
                </div>
                <div className="grid grid-cols-2 md:grid-cols-6 gap-3">
                    <input
                        type="text"
                        placeholder="role (e.g. synthesis)"
                        value={filters.role}
                        onChange={(e) => setFilters({ ...filters, role: e.target.value })}
                        className="px-3 py-2 border rounded text-sm"
                    />
                    <input
                        type="text"
                        placeholder="provider"
                        value={filters.provider}
                        onChange={(e) => setFilters({ ...filters, provider: e.target.value })}
                        className="px-3 py-2 border rounded text-sm"
                    />
                    <input
                        type="text"
                        placeholder="model"
                        value={filters.model}
                        onChange={(e) => setFilters({ ...filters, model: e.target.value })}
                        className="px-3 py-2 border rounded text-sm"
                    />
                    <select
                        value={filters.status}
                        onChange={(e) => setFilters({ ...filters, status: e.target.value })}
                        className="px-3 py-2 border rounded text-sm"
                    >
                        <option value="">any status</option>
                        <option value="ok">ok</option>
                        <option value="partial">partial</option>
                        <option value="error">error</option>
                        <option value="cancelled">cancelled</option>
                    </select>
                    <input
                        type="text"
                        placeholder="trace_id"
                        value={filters.trace_id}
                        onChange={(e) => setFilters({ ...filters, trace_id: e.target.value })}
                        className="px-3 py-2 border rounded text-sm font-mono"
                    />
                    <select
                        value={filters.since_minutes}
                        onChange={(e) => setFilters({ ...filters, since_minutes: Number(e.target.value) })}
                        className="px-3 py-2 border rounded text-sm"
                    >
                        <option value={5}>last 5min</option>
                        <option value={60}>Last 1 hour</option>
                        <option value={1440}>Last 24h</option>
                        <option value={10080}>last 7d</option>
                    </select>
                </div>
            </div>

            {/* Tabela */}
            <div className="bg-white rounded-lg shadow-sm border overflow-hidden">
                {error && (
                    <div className="p-4 bg-red-50 text-red-800 flex items-center gap-2">
                        <AlertTriangle className="w-4 h-4" />
                        {error}
                    </div>
                )}
                <div className="overflow-x-auto">
                    <table className="w-full text-sm">
                        <thead className="bg-gray-50 text-gray-700 text-xs uppercase">
                            <tr>
                                <th className="px-3 py-2 text-left">When</th>
                                <th className="px-3 py-2 text-left">Status</th>
                                <th className="px-3 py-2 text-left">Role</th>
                                <th className="px-3 py-2 text-left">Provider/Model</th>
                                <th className="px-3 py-2 text-right">Tokens (in/out)</th>
                                <th className="px-3 py-2 text-right">Latency</th>
                                <th className="px-3 py-2 text-right">Cost</th>
                                <th className="px-3 py-2 text-left">Trace</th>
                                <th className="px-3 py-2"></th>
                            </tr>
                        </thead>
                        <tbody>
                            {calls.map((call) => (
                                <tr
                                    key={call.id}
                                    className="border-t hover:bg-gray-50 cursor-pointer"
                                    onClick={() => { setSelectedCall(call); fetchTree(call); }}
                                >
                                    <td className="px-3 py-2 text-gray-600 font-mono text-xs">
                                        {new Date(call.created_at).toLocaleTimeString()}
                                    </td>
                                    <td className="px-3 py-2">{statusBadge(call.status)}</td>
                                    <td className="px-3 py-2 text-gray-800">{call.role}</td>
                                    <td className="px-3 py-2 font-mono text-xs">
                                        {call.provider}:{call.model}
                                    </td>
                                    <td className="px-3 py-2 text-right text-gray-700">
                                        {call.input_tokens ?? '?'} / {call.output_tokens ?? '?'}
                                    </td>
                                    <td className="px-3 py-2 text-right text-gray-700">{call.latency_ms}ms</td>
                                    <td className="px-3 py-2 text-right text-gray-700">
                                        {call.cost_usd ? `$${call.cost_usd.toFixed(6)}` : '?'}
                                    </td>
                                    <td className="px-3 py-2 font-mono text-xs text-gray-500">
                                        {call.trace_id.slice(0, 8)}…
                                        {call.parent_trace_id && (
                                            <span className="ml-1 text-blue-600">(nested)</span>
                                        )}
                                    </td>
                                    <td className="px-3 py-2">
                                        <ChevronRight className="w-4 h-4 text-gray-400" />
                                    </td>
                                </tr>
                            ))}
                            {!loading && calls.length === 0 && (
                                <tr>
                                    <td colSpan={9} className="px-3 py-8 text-center text-gray-500">
                                        No call found with these filters.
                                    </td>
                                </tr>
                            )}
                        </tbody>
                    </table>
                </div>
            </div>

            {/* Drawer detalhe */}
            {selectedCall && (
                <div
                    className="fixed inset-0 bg-slate-900/30 z-40 flex justify-end"
                    onClick={() => { setSelectedCall(null); setCallTree(null); }}
                >
                    <div
                        className="bg-white w-full max-w-2xl h-full overflow-y-auto p-6 shadow-xl"
                        onClick={(e) => e.stopPropagation()}
                    >
                        <div className="flex items-center justify-between mb-4">
                            <h2 className="text-xl font-semibold text-gray-800">Call Detail</h2>
                            <button onClick={() => { setSelectedCall(null); setCallTree(null); }}>
                                <X className="w-5 h-5 text-gray-500" />
                            </button>
                        </div>

                        <DetailRow label="ID" value={selectedCall.id} mono />
                        <DetailRow label="Created" value={selectedCall.created_at} />
                        <DetailRow label="Role" value={selectedCall.role} />
                        <DetailRow label="Setting" value={selectedCall.setting_used} mono />
                        <DetailRow label="Provider" value={selectedCall.provider} />
                        <DetailRow label="Model" value={selectedCall.model} mono />
                        <DetailRow label="Prompt hash" value={selectedCall.prompt_hash} mono />
                        <DetailRow label="Status" value={selectedCall.status} />
                        <DetailRow label="Tokens" value={`in=${selectedCall.input_tokens ?? '?'} out=${selectedCall.output_tokens ?? '?'}`} />
                        <DetailRow label="Latency" value={`${selectedCall.latency_ms}ms`} />
                        <DetailRow label="Cost" value={selectedCall.cost_usd ? `$${selectedCall.cost_usd.toFixed(6)} USD` : '?'} />
                        <DetailRow label="trace_id" value={selectedCall.trace_id} mono />
                        {selectedCall.parent_trace_id && (
                            <DetailRow label="parent_trace_id" value={selectedCall.parent_trace_id} mono />
                        )}
                        {selectedCall.error_type && (
                            <DetailRow label="Error" value={`${selectedCall.error_type}: ${selectedCall.error_message ?? ''}`} />
                        )}

                        {/* Related call tree */}
                        {callTree && callTree.related.length > 0 && (
                            <div className="mt-6">
                                <h3 className="font-semibold text-gray-800 mb-2">Related calls (even trace)</h3>
                                <div className="space-y-1 text-sm">
                                    {callTree.related.map((c) => (
                                        <div
                                            key={c.id}
                                            className={`p-2 rounded border ${c.id === selectedCall.id ? 'bg-blue-50 border-blue-300' : 'bg-gray-50'}`}
                                        >
                                            <div className="flex items-center gap-2">
                                                {statusBadge(c.status)}
                                                <span className="font-mono text-xs text-gray-600">{c.role}</span>
                                                <span className="text-xs text-gray-500">{c.provider}:{c.model}</span>
                                                <span className="ml-auto text-xs text-gray-500">{c.latency_ms}ms</span>
                                            </div>
                                            {c.parent_trace_id && (
                                                <div className="text-xs text-blue-600 mt-1">↳ child de {c.parent_trace_id.slice(0, 8)}…</div>
                                            )}
                                        </div>
                                    ))}
                                </div>
                            </div>
                        )}

                        {/* Metadata extra */}
                        {Object.keys(selectedCall.extra_metadata || {}).length > 0 && (
                            <div className="mt-6">
                                <h3 className="font-semibold text-gray-800 mb-2">Metadata</h3>
                                <pre className="bg-gray-100 p-3 rounded text-xs overflow-x-auto">
                                    {JSON.stringify(selectedCall.extra_metadata, null, 2)}
                                </pre>
                            </div>
                        )}
                    </div>
                </div>
            )}
        </div>
    );
};

// ----------------------------------------------------------------------------
// Helpers
// ----------------------------------------------------------------------------
const StatCard: React.FC<{ label: string; value: string }> = ({ label, value }) => (
    <div className="bg-white p-4 rounded-lg shadow-sm border">
        <div className="text-xs text-gray-500 uppercase">{label}</div>
        <div className="text-2xl font-semibold text-gray-800 mt-1">{value}</div>
    </div>
);

const DetailRow: React.FC<{ label: string; value: string; mono?: boolean }> = ({ label, value, mono }) => (
    <div className="flex border-b py-2">
        <div className="w-40 text-sm text-gray-500">{label}</div>
        <div className={`flex-1 text-sm text-gray-800 break-all ${mono ? 'font-mono text-xs' : ''}`}>{value}</div>
    </div>
);

export default LlmCallsPage;
