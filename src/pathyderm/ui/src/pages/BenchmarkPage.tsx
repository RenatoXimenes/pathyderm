import React, { useEffect, useMemo, useState } from 'react';
import { SectionHeader, Button } from '../components/UI/UI';
import { adminAPI, evalAPI } from '../services/api';
import {
  BarChart3,
  Activity,
  RefreshCw,
} from 'lucide-react';

// Feature Imports
import {
  BenchmarkReportSummary,
  BenchmarkDataset,
  PublicSource,
  BenchmarkAdapter,
  RagasReportSummary,
} from '../features/benchmark/types';

import MetricCards from '../features/benchmark/components/MetricCards';
import { BenchmarkCharts } from '../features/benchmark/components/BenchmarkCharts';
import SystemSelector from '../features/benchmark/components/SystemSelector';
import SuiteResultsTable from '../features/benchmark/components/SuiteResultsTable';
import { BeirSuiteForm, BeirSuiteFormData } from '../features/benchmark/components/BeirSuiteForm';
import { DatasetUpload } from '../features/benchmark/components/DatasetUpload';
import RagasSection from '../features/benchmark/components/RagasSection';
import { SuiteLogs } from '../features/benchmark/components/SuiteLogs';

const BenchmarkPage: React.FC = () => {
  const SUITE_CACHE_KEY = 'benchmark_last_suite_summary_v1';
  const [activeTab, setActiveTab] = useState<'beir' | 'ragas' | 'comprehensive'>('beir');
  const [loading, setLoading] = useState(true);

  // State from original file
  const [runningSuite, setRunningSuite] = useState(false);
  const [uploadingDataset, setUploadingDataset] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [stdoutTail, setStdoutTail] = useState('');
  const [reports, setReports] = useState<BenchmarkReportSummary[]>([]);
  const [leaderboard, setLeaderboard] = useState<BenchmarkReportSummary[]>([]);

  // Data State
  const [datasets, setDatasets] = useState<BenchmarkDataset[]>([
    { name: 'scifact', path: 'scifact', source: 'built_in', valid: true },
  ]);
  const [publicSources, setPublicSources] = useState<PublicSource[]>([]);
  const [adapters, setAdapters] = useState<BenchmarkAdapter[]>([]);
  const [suiteSummary, setSuiteSummary] = useState<any | null>(null);
  const [ragasSummary, setRagasSummary] = useState<any | null>(null);
  const [ragasReports, setRagasReports] = useState<RagasReportSummary[]>([]);
  const [runningRagas, setRunningRagas] = useState(false);
  const [suiteLogs, setSuiteLogs] = useState<string[]>([]);

  // Forms State
  const [suiteForm, setSuiteForm] = useState({
    dataset_name: 'scifact',
    split: 'test',
    systems: ['pathrag_current'],
    namespace_prefix: 'suite_eval',
    top_k: 100,
    k_values: '1,3,5,10,20,50,100',
    reset_namespace: true,
    embedding_model: '',
    extraction_model: '',
    embedding_price_per_1m: '0.02',
    extraction_price_per_1m: '0.15',
    include_extraction_estimate: false,
    strict_fairness: true,
    max_corpus: '',
    max_queries: '',
  });

  const [ragasForm, setRagasForm] = useState({
    dataset_name: 'scifact',
    split: 'test',
    max_queries: 50,
    top_k: 5,
    llm_model: '',
    embedding_model: '',
    metrics: 'faithfulness,answer_relevancy,context_precision,context_recall',
    judge_temperature: 0,
  });

  // Loaders
  const loadReports = async () => {
    try {
      setLoading(true);
      const response = await adminAPI.listBenchmarkReports(50);
      setReports(response.data.reports || []);
      setLeaderboard(response.data.leaderboard || []);
    } catch (e: any) {
      setError(e?.response?.data?.detail || 'Failed to load benchmark reports.');
    } finally {
      setLoading(false);
    }
  };

  const loadDatasets = async () => {
    try {
      const response = await adminAPI.listBenchmarkDatasets();
      const ds = response.data.datasets || [];
      if (ds.length > 0) {
        setDatasets(ds);
      }
      if (ds.length > 0 && !ds.find((d: BenchmarkDataset) => d.name === suiteForm.dataset_name)) {
        setSuiteForm((prev) => ({ ...prev, dataset_name: ds[0].name }));
      }
    } catch {
      setError((prev) => prev || 'Could not load datasets from the backend; using local fallback (scifact).');
    }
  };

  const loadPublicSources = async () => {
    try {
      const response = await adminAPI.getBenchmarkPublicSources();
      setPublicSources(response.data.sources || []);
    } catch {
      // noop
    }
  };

  const loadAdapters = async () => {
    try {
      const response = await adminAPI.listBenchmarkAdapters();
      const list: BenchmarkAdapter[] = response.data.adapters || [];
      setAdapters(list);
      setSuiteForm((prev) => {
        const valid = prev.systems.filter((s) => list.some((a) => a.id === s));
        if (valid.length > 0) return { ...prev, systems: valid };
        const defaultId = list[0]?.id;
        return defaultId ? { ...prev, systems: [defaultId] } : prev;
      });
    } catch (e: any) {
      console.error("Failed to load adapters:", e);
      setError("Failed to load adapters: " + (e?.response?.data?.detail || e.message));
    }
  };

  const loadLatestSuite = async () => {
    try {
      const response = await adminAPI.getLatestBenchmarkSuite();
      if (response?.data?.suite) {
        setSuiteSummary(response.data.suite);
      }
    } catch {
      // noop
    }
  };

  const loadLatestRagas = async () => {
    try {
      const response = await adminAPI.getLatestBenchmarkRagas();
      if (response?.data?.summary) {
        setRagasSummary(response.data.summary);
      }
    } catch {
      // noop
    }
  };

  const loadRagasReports = async () => {
    try {
      const response = await adminAPI.listBenchmarkRagasReports(30);
      setRagasReports(response?.data?.reports || []);
    } catch {
      // noop
    }
  };

  // Effects
  useEffect(() => {
    try {
      const raw = localStorage.getItem(SUITE_CACHE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed && typeof parsed === 'object') {
          setSuiteSummary(parsed);
        }
      }
    } catch {
      // ignore invalid cache
    }

    loadReports();
    loadDatasets();
    loadPublicSources();
    loadAdapters();
    loadLatestSuite();
    loadLatestRagas();
    loadRagasReports();
  }, []);

  useEffect(() => {
    try {
      if (suiteSummary) {
        localStorage.setItem(SUITE_CACHE_KEY, JSON.stringify(suiteSummary));
      }
    } catch {
      // ignore storage errors
    }
  }, [suiteSummary]);

  // Derived State for MetricCards
  const fullComparableReports = useMemo(
    () => reports.filter((r) => !r.max_corpus && !r.max_queries),
    [reports]
  );
  const latest = fullComparableReports.length > 0 ? fullComparableReports[0] : reports[0] || null;

  const latestFromSuite = useMemo(() => {
    if (!suiteSummary) return null;
    const rows = Array.isArray(suiteSummary.systems) ? suiteSummary.systems : [];
    const pathrag = rows.find((r: any) => r?.id === 'pathrag_current' && r?.status === 'ok');
    if (pathrag) {
      return {
        ndcg_at_10: pathrag.ndcg_at_10,
        recall_at_10: pathrag.recall_at_10,
        map_at_10: pathrag.map_at_10,
        mrr_at_10: pathrag.mrr_at_10,
        embedding_model: suiteForm.embedding_model,
      } as BenchmarkReportSummary;
    }
    return null;
  }, [suiteSummary, suiteForm.embedding_model]);

  const currentCards = latestFromSuite || latest;

  // Actions
  const runSuiteBenchmark = async (overrideData?: Partial<typeof suiteForm>) => {
    setError(null);
    setRunningSuite(true);
    setStdoutTail('');
    const startedAt = new Date();

    // Merge overrides
    const currentConfig = { ...suiteForm, ...overrideData };
    setSuiteForm(currentConfig); // Update state to match run

    const systemsPlanned = currentConfig.systems.length > 0 ? currentConfig.systems.join(', ') : 'no systems';
    setSuiteLogs([
      `[${startedAt.toLocaleTimeString()}] Suite started`,
      `[${startedAt.toLocaleTimeString()}] Dataset: ${currentConfig.dataset_name} | Split: ${currentConfig.split}`,
      `[${startedAt.toLocaleTimeString()}] Selected systems: ${systemsPlanned}`,
      `[${startedAt.toLocaleTimeString()}] Preparing run on the backend...`,
    ]);

    let heartbeat = 0;
    const heartbeatTimer = window.setInterval(() => {
      heartbeat += 1;
      const now = new Date();
      setSuiteLogs((prev) => [
        ...prev,
        `[${now.toLocaleTimeString()}] Suite running... (${heartbeat * 2}s)`,
      ]);
    }, 2000);

    try {
      const payload: any = {
        dataset_name: currentConfig.dataset_name,
        split: currentConfig.split,
        systems: currentConfig.systems,
        namespace_prefix: currentConfig.namespace_prefix,
        top_k: Number(currentConfig.top_k),
        k_values: currentConfig.k_values,
        reset_namespace: currentConfig.reset_namespace,
        strict_fairness: currentConfig.strict_fairness,
        embedding_model: currentConfig.embedding_model || undefined,
        extraction_model: currentConfig.extraction_model || undefined,
      };
      if (currentConfig.max_corpus) payload.max_corpus = Number(currentConfig.max_corpus);
      if (currentConfig.max_queries) payload.max_queries = Number(currentConfig.max_queries);

      const response = await adminAPI.runBenchmarkSuite(payload);
      setSuiteSummary(response.data.suite || null);
      setStdoutTail(response.data.stdout_tail || 'Suite finished.');
      await loadReports();

      const doneAt = new Date();
      setSuiteLogs((prev) => [
        ...prev,
        `[${doneAt.toLocaleTimeString()}] Backend completed the suite successfully`,
      ]);

      // Log results briefly
      const systems = response?.data?.suite?.systems || [];
      if (Array.isArray(systems) && systems.length > 0) {
        setSuiteLogs((prev) => [
          ...prev,
          `[${new Date().toLocaleTimeString()}] Results by system:`,
          ...systems.map((s: any) => {
            const name = s?.name || s?.id || 'system';
            const status = s?.status || 'unknown';
            const ndcg = typeof s?.ndcg_at_10 === 'number' ? s.ndcg_at_10.toFixed(4) : '-';
            return `[${new Date().toLocaleTimeString()}] - ${name}: status=${status} | NDCG@10=${ndcg}`;
          }),
        ]);
      }

    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      const errorMsg = typeof detail === 'object' ? (detail.message || 'Failed to run benchmark suite.') : (detail || 'Failed to run benchmark suite.');
      setError(errorMsg);
      const errAt = new Date();
      setSuiteLogs((prev) => [
        ...prev,
        `[${errAt.toLocaleTimeString()}] ERROR: ${errorMsg}`,
      ]);
    } finally {
      window.clearInterval(heartbeatTimer);
      setRunningSuite(false);
    }
  };

  const handleBeirSubmit = (data: BeirSuiteFormData) => {
    runSuiteBenchmark({
      dataset_name: data.dataset,
      split: data.split,
      top_k: data.top_k
    });
  };

  const toggleSuiteSystem = (systemId: string) => {
    setSuiteForm((prev) => {
      const has = prev.systems.includes(systemId);
      const nextSystems = has
        ? prev.systems.filter((s) => s !== systemId)
        : [...prev.systems, systemId];
      return { ...prev, systems: nextSystems };
    });
  };

  const runRagasBenchmark = async (datasetName?: string) => {
    setError(null);
    setRunningRagas(true);
    setStdoutTail('');

    // Update local form state if argument provided
    const effectiveDataset = datasetName || ragasForm.dataset_name;
    if (datasetName) {
      setRagasForm(prev => ({ ...prev, dataset_name: datasetName }));
    }

    try {
      const payload = {
        dataset_name: effectiveDataset,
        split: ragasForm.split,
        max_queries: Number(ragasForm.max_queries),
        top_k: Number(ragasForm.top_k),
        llm_model: ragasForm.llm_model || null,
        embedding_model: ragasForm.embedding_model || null,
        metrics: ragasForm.metrics,
        judge_temperature: Number(ragasForm.judge_temperature),
      };

      const response = await adminAPI.runBenchmarkRagas(payload);
      setStdoutTail(response.data.stdout_tail || 'RAGAS finished.');
      if (response?.data?.summary) {
        setRagasSummary(response.data.summary);
      }
      await loadRagasReports();
    } catch (e: any) {
      setError(e?.response?.data?.detail || 'Failed to run RAGAS.');
    } finally {
      setRunningRagas(false);
    }
  };

  const uploadDataset = async (file: File) => {
    // Uses DatasetUpload component callback
    // Assuming filename is derived from file or asked.
    // The previous UI asked for a name. The new component just passes the file.
    // We can use the file name without extension as default dataset name.
    const name = file.name.replace(/\.zip$/i, '').toLowerCase().replace(/[^a-z0-9_]/g, '_');

    setUploadingDataset(true);
    try {
      await adminAPI.uploadBenchmarkDataset(name, file);
      await loadDatasets();
    } catch (e: any) {
      setError(e?.response?.data?.detail || 'Failed to upload dataset.');
      throw e; // Rethrow for component to handle error state
    } finally {
      setUploadingDataset(false);
    }
  };

  // State for parsed comprehensive results
  const [comprehensiveResults, setComprehensiveResults] = useState<any[]>([]);
  // State for selected systems in Comprehensive Benchmark
  const [selectedCompSystems, setSelectedCompSystems] = useState<string[]>(['pathrag_current']);

  // Helper to toggle system
  const toggleCompSystem = (sysId: string) => {
    setSelectedCompSystems(prev => {
      if (prev.includes(sysId)) return prev.filter(s => s !== sysId);
      return [...prev, sysId];
    });
  };

  const runComprehensiveBenchmark = async () => {
    if (selectedCompSystems.length === 0) {
      setError("Select at least one system.");
      return;
    }

    setError(null);
    setRunningSuite(true); // Reuse suite loading state
    setStdoutTail(`Starting full benchmark for: ${selectedCompSystems.join(', ')}...\nThis may take a few minutes. Please wait...`);
    setComprehensiveResults([]); // Clear previous results

    try {
      const response = await evalAPI.runComprehensive(selectedCompSystems, 5);
      if (response.data.status === 'success') {
        const output = response.data.output;
        setStdoutTail(output);

        // Try to parse JSON from output
        try {
          const jsonStart = output.indexOf('__JSON_START__');
          const jsonEnd = output.indexOf('__JSON_END__');
          if (jsonStart !== -1 && jsonEnd !== -1) {
            const jsonStr = output.substring(jsonStart + '__JSON_START__'.length, jsonEnd).trim();
            const parsed = JSON.parse(jsonStr);
            setComprehensiveResults(parsed);
          }
        } catch (e) {
          console.error("Failed to parse benchmark JSON output", e);
        }
      } else {
        setError("Execution error: " + JSON.stringify(response.data));
      }
    } catch (e: any) {
      setStdoutTail((prev) => prev + "\n\nCRITICAL ERROR: " + (e?.response?.data?.detail || e.message));
      setError(e?.response?.data?.detail || 'Failed to run comprehensive benchmark.');
    } finally {
      setRunningSuite(false);
    }
  };

  return (
    <div className="p-4 sm:p-6 lg:p-8 max-w-7xl mx-auto space-y-8">
      <SectionHeader
        title={activeTab === 'beir' ? 'Benchmark Retrieval (BEIR)' : activeTab === 'ragas' ? 'Benchmark RAGAS' : 'Global Benchmark'}
        icon={<Activity className="w-6 h-6" />}
      />

      {/* Tabs */}
      <div className="bg-white p-3 rounded-lg shadow-sm border border-slate-200 dark:bg-slate-800 dark:border-slate-700">
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
          <button
            type="button"
            onClick={() => setActiveTab('beir')}
            className={`px-4 py-2 rounded-md border text-sm font-medium transition-colors ${activeTab === 'beir' ? 'bg-white text-slate-900 border-slate-200' : 'bg-transparent text-slate-500 border-transparent hover:text-slate-900'}`}
          >
            BEIR Benchmark
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('ragas')}
            className={`px-4 py-2 rounded-md border text-sm font-medium transition-colors ${activeTab === 'ragas' ? 'bg-white text-slate-900 border-slate-200' : 'bg-transparent text-slate-500 border-transparent hover:text-slate-900'}`}
          >
            RAGAS Benchmark
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('comprehensive')}
            className={`px-4 py-2 rounded-md border text-sm font-medium transition-colors ${activeTab === 'comprehensive' ? 'bg-white text-slate-900 border-slate-200' : 'bg-transparent text-slate-500 border-transparent hover:text-slate-900'}`}
          >
            Global Benchmark
          </button>
        </div>
      </div>

      {activeTab === 'beir' && (
        <div className="space-y-6">
          {/* Top Metrics & Charts */}
          <div className="grid grid-cols-1 gap-6">
            <MetricCards summary={currentCards || undefined} loading={loading} />
            <BenchmarkCharts history={reports} />
          </div>

          {/* Configuration & Controls */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <div className="lg:col-span-1 space-y-6">
              <BeirSuiteForm
                datasets={datasets}
                onSubmit={handleBeirSubmit}
                isLoading={runningSuite}
              />

              {/* System Selection Section */}
              <div className="bg-white p-4 rounded-lg shadow-sm border border-gray-200">
                <h3 className="text-sm font-semibold text-gray-800 mb-3">Systems to Compare</h3>
                <div className="mb-3">
                  <SystemSelector
                    systems={adapters}
                    selectedSystemId=""
                    onSelect={(id) => toggleSuiteSystem(id)}
                  />
                </div>
                <div className="flex flex-wrap gap-2">
                  {suiteForm.systems.map(sysId => (
                    <span key={sysId} className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-blue-100 text-blue-800 cursor-pointer hover:bg-blue-200" onClick={() => toggleSuiteSystem(sysId)}>
                      {sysId} <span className="ml-1 text-blue-500">×</span>
                    </span>
                  ))}
                  {suiteForm.systems.length === 0 && (
                    <span className="text-xs text-gray-500 italic">No system selected</span>
                  )}
                </div>
              </div>

              <div className="flex justify-end">
                <Button variant="secondary" onClick={loadReports} disabled={loading} className="w-full">
                  <RefreshCw className="w-4 h-4 mr-2" /> Update Data
                </Button>
              </div>
            </div>

            <div className="lg:col-span-2 space-y-6">
              {/* Suite Logs */}
              <div className="h-64">
                <SuiteLogs logs={suiteLogs} title="Run Logs" onClear={() => setSuiteLogs([])} />
              </div>

              {/* Dataset Upload */}
              <DatasetUpload onUpload={uploadDataset} />
            </div>
          </div>

          {/* Results Table */}
          <div className="mt-8">
            <h3 className="text-lg font-semibold mb-4">Suite Results</h3>
            <SuiteResultsTable
              results={suiteSummary?.systems || []}
              loading={runningSuite}
            />
          </div>

          {error && (
            <div className="p-4 bg-red-50 text-red-700 rounded-lg border border-red-200">
              {error}
            </div>
          )}
        </div>
      )}

      {activeTab === 'ragas' && (
        <RagasSection
          datasets={datasets}
          results={ragasReports}
          loading={runningRagas}
          onRun={runRagasBenchmark}
        />
      )}

      {activeTab === 'comprehensive' && (
        <div className="space-y-6">
          {/* Results Table (Top Priority) */}
          {comprehensiveResults.length > 0 && (
            <div className="bg-white p-6 rounded-lg shadow-sm border border-gray-200 overflow-x-auto">
              <h3 className="text-lg font-semibold mb-4">Consolidated Results</h3>
              <table className="w-full text-sm text-center border-collapse border border-gray-200">
                <thead>
                  <tr className="bg-gray-100 border-b-2 border-gray-600">
                    <th rowSpan={2} className="border border-gray-300 p-2 font-semibold text-left">Method</th>
                    <th colSpan={2} className="border border-gray-300 p-2 font-semibold">2Wiki.</th>
                    <th colSpan={2} className="border border-gray-300 p-2 font-semibold">HotpotQA</th>
                    <th colSpan={2} className="border border-gray-300 p-2 font-semibold">Musique</th>
                    <th colSpan={2} className="border border-gray-300 p-2 font-semibold">NQ</th>
                    <th colSpan={2} className="border border-gray-300 p-2 font-semibold">PopQA</th>
                    <th colSpan={2} className="border border-gray-300 p-2 font-semibold">TriviaQA</th>
                    <th colSpan={4} className="border border-gray-300 p-2 font-semibold bg-gray-200">Avg.</th>
                  </tr>
                  <tr className="bg-gray-50 border-b border-gray-300">
                    {/* 2Wiki */}
                    <th className="border border-gray-300 p-2">F1</th><th className="border border-gray-300 p-2">G-E</th>
                    {/* HotpotQA */}
                    <th className="border border-gray-300 p-2">F1</th><th className="border border-gray-300 p-2">G-E</th>
                    {/* Musique */}
                    <th className="border border-gray-300 p-2">F1</th><th className="border border-gray-300 p-2">G-E</th>
                    {/* NQ */}
                    <th className="border border-gray-300 p-2">F1</th><th className="border border-gray-300 p-2">G-E</th>
                    {/* PopQA */}
                    <th className="border border-gray-300 p-2">F1</th><th className="border border-gray-300 p-2">G-E</th>
                    {/* TriviaQA */}
                    <th className="border border-gray-300 p-2">F1</th><th className="border border-gray-300 p-2">G-E</th>
                    {/* Avg */}
                    <th className="border border-gray-300 p-2 bg-gray-100">EM</th>
                    <th className="border border-gray-300 p-2 bg-gray-100">F1</th>
                    <th className="border border-gray-300 p-2 bg-gray-100">R-S</th>
                    <th className="border border-gray-300 p-2 bg-gray-100">G-E</th>
                  </tr>
                </thead>
                <tbody>
                  {comprehensiveResults.map((row, idx) => (
                    <tr key={idx} className={idx % 2 === 0 ? 'bg-white' : 'bg-gray-50 hover:bg-gray-100'}>
                      <td className="border border-gray-300 p-2 text-left font-medium">{row.Model}</td>

                      {/* 2Wiki */}
                      <td className="border border-gray-300 p-2">{row['2wikimultihopqa F1'] || '-'}</td>
                      <td className="border border-gray-300 p-2">{row['2wikimultihopqa G-E'] || '-'}</td>

                      {/* HotpotQA */}
                      <td className="border border-gray-300 p-2">{row['hotpot_qa F1'] || '-'}</td>
                      <td className="border border-gray-300 p-2">{row['hotpot_qa G-E'] || '-'}</td>

                      {/* Musique */}
                      <td className="border border-gray-300 p-2">{row['musique F1'] || '-'}</td>
                      <td className="border border-gray-300 p-2">{row['musique G-E'] || '-'}</td>

                      {/* NQ */}
                      <td className="border border-gray-300 p-2">{row['natural_questions F1'] || '-'}</td>
                      <td className="border border-gray-300 p-2">{row['natural_questions G-E'] || '-'}</td>

                      {/* PopQA */}
                      <td className="border border-gray-300 p-2">{row['popqa F1'] || '-'}</td>
                      <td className="border border-gray-300 p-2">{row['popqa G-E'] || '-'}</td>

                      {/* TriviaQA */}
                      <td className="border border-gray-300 p-2">{row['trivia_qa F1'] || '-'}</td>
                      <td className="border border-gray-300 p-2">{row['trivia_qa G-E'] || '-'}</td>

                      {/* Avg */}
                      <td className="border border-gray-300 p-2 font-semibold">{row['Avg EM']}</td>
                      <td className="border border-gray-300 p-2 font-semibold">{row['Avg F1']}</td>
                      <td className="border border-gray-300 p-2 font-semibold">{row['Avg R-S']}</td>
                      <td className="border border-gray-300 p-2 font-semibold">{row['Avg G-E']}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <div className="bg-white p-6 rounded-lg shadow-sm border border-gray-200">
            <h3 className="text-lg font-semibold mb-4">Run Control</h3>
            <p className="text-sm text-gray-600 mb-4">
              Run the evaluation script on multiple datasets (2Wiki, HotpotQA, NQ, etc.).
              Choose the systems you want to compare.
            </p>

            {/* System Selection UI */}
            <div className="mb-6 p-4 bg-gray-50 rounded-md border border-gray-200">
              <h4 className="text-sm font-semibold mb-3">Available Systems:</h4>
              <div className="flex flex-wrap gap-3">
                {adapters.map(sys => (
                  <button
                    key={sys.id}
                    onClick={() => toggleCompSystem(sys.id)}
                    className={`px-3 py-1.5 rounded-full text-xs font-medium border transition-colors ${selectedCompSystems.includes(sys.id)
                      ? 'bg-blue-600 text-white border-blue-600'
                      : 'bg-white text-gray-600 border-gray-300 hover:border-gray-400'
                      }`}
                  >
                    {sys.name}
                  </button>
                ))}
              </div>
            </div>

            <div className="flex gap-4 items-center">
              <Button
                onClick={() => runComprehensiveBenchmark()}
                disabled={runningSuite}
                className="bg-purple-600 hover:bg-purple-700 text-white"
              >
                {runningSuite ? <RefreshCw className="w-4 h-4 mr-2 animate-spin" /> : null}
                {runningSuite ? "Running..." : "Run Full Benchmark"}
              </Button>
              <span className="text-xs text-gray-500">Limit: 5 samples | Backend: {selectedCompSystems.length} systems selected</span>
            </div>

            {stdoutTail && (
              <div className="mt-6">
                <h4 className="text-sm font-semibold mb-2">Run Logs:</h4>
                <pre className="bg-slate-900 text-slate-50 p-4 rounded-md text-xs font-mono overflow-auto max-h-64 whitespace-pre-wrap">
                  {stdoutTail}
                </pre>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};

export default BenchmarkPage;
