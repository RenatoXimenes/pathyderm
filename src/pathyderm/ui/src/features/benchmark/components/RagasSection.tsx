import React, { useState } from 'react';
import { Play, BarChart2, Clock, FileText, Activity } from 'lucide-react';
import { format } from 'date-fns';
import { RagasReportSummary, BenchmarkDataset } from '../types';

interface RagasSectionProps {
  datasets: BenchmarkDataset[];
  results: RagasReportSummary[];
  loading: boolean;
  onRun: (datasetName: string) => void;
}

const RagasSection: React.FC<RagasSectionProps> = ({ 
  datasets, 
  results, 
  loading, 
  onRun 
}) => {
  const [selectedDataset, setSelectedDataset] = useState<string>('');

  const handleRun = () => {
    if (selectedDataset) {
      onRun(selectedDataset);
    }
  };

  const hasResults = results && results.length > 0;

  return (
    <div className="space-y-6">
      {/* Header & Controls */}
      <div className="bg-white dark:bg-slate-800 p-4 rounded-lg border border-slate-200 dark:border-slate-700 shadow-sm">
        <div className="flex items-center justify-between mb-4">
          <div className="flex items-center gap-2">
            <Activity className="w-5 h-5 text-purple-600 dark:text-purple-400" />
            <h2 className="text-lg font-medium text-slate-900 dark:text-slate-100">RAGAS Assessment</h2>
          </div>
        </div>

        <div className="flex flex-wrap items-end gap-4">
          <div className="flex-1 min-w-[200px]">
            <label className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-1">
              Evaluation Dataset
            </label>
            <select
              value={selectedDataset}
              onChange={(e) => setSelectedDataset(e.target.value)}
              disabled={loading}
              className="w-full h-10 px-3 py-2 text-sm rounded-md border border-slate-200 dark:border-slate-600 bg-white dark:bg-slate-700 text-slate-900 dark:text-slate-100 focus:ring-2 focus:ring-accent-500/20 focus:border-accent-500 focus:border-transparent outline-none disabled:opacity-50"
            >
              <option value="">Select a dataset...</option>
              {datasets.map((ds) => (
                <option key={ds.path || ds.name} value={ds.name}>
                  {ds.name} {ds.valid ? '' : '(Invalid)'}
                </option>
              ))}
            </select>
          </div>

          <button
            onClick={handleRun}
            disabled={!selectedDataset || loading}
            className="h-10 px-4 py-2 bg-purple-600 hover:bg-purple-700 text-white text-sm font-medium rounded-md shadow-sm transition-colors flex items-center gap-2 disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {loading ? (
              <>
                <div className="w-4 h-4 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                <span>Running...</span>
              </>
            ) : (
              <>
                <Play className="w-4 h-4" />
                <span>Start Evaluation</span>
              </>
            )}
          </button>
        </div>
      </div>

      {/* Results Table */}
      <div className="overflow-hidden rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 shadow-sm">
        <div className="px-4 py-3 border-b border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800/50">
          <h3 className="text-sm font-medium text-slate-900 dark:text-slate-100 flex items-center gap-2">
            <FileText className="w-4 h-4 text-slate-500" />
            Review History
          </h3>
        </div>
        
        {!hasResults ? (
          <div className="p-12 text-center">
            <BarChart2 className="w-12 h-12 mx-auto text-slate-300 mb-2" />
            <p className="text-slate-500 dark:text-slate-400">No RAGAS results available.</p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="text-xs text-slate-500 uppercase bg-slate-50 dark:bg-slate-700/50 dark:text-slate-400">
                <tr>
                  <th className="px-6 py-3 font-medium">Dataset / Config</th>
                  <th className="px-6 py-3 font-medium text-right text-blue-600 dark:text-blue-400">Faithfulness</th>
                  <th className="px-6 py-3 font-medium text-right text-emerald-600 dark:text-emerald-400">Relevancy</th>
                  <th className="px-6 py-3 font-medium text-right text-amber-600 dark:text-amber-400">Precision</th>
                  <th className="px-6 py-3 font-medium text-right text-indigo-600 dark:text-indigo-400">Recall</th>
                  <th className="px-6 py-3 font-medium text-right">Queries</th>
                  <th className="px-6 py-3 font-medium text-right">Date</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-700">
                {results.map((row, idx) => (
                  <tr key={`${row.name}-${idx}`} className="hover:bg-slate-50 dark:hover:bg-slate-700/30 transition-colors">
                    <td className="px-6 py-4">
                      <div className="flex flex-col">
                        <span className="font-medium text-slate-900 dark:text-slate-100">{row.dataset_name || 'Unknown'}</span>
                        <div className="text-xs text-slate-500 mt-1 flex flex-col gap-0.5">
                          {row.llm_model && <span>LLM: {row.llm_model}</span>}
                          {row.embedding_model && <span>Emb: {row.embedding_model}</span>}
                        </div>
                      </div>
                    </td>
                    <td className="px-6 py-4 text-right font-mono font-medium text-slate-900 dark:text-slate-100">
                      {row.faithfulness?.toFixed(4) || '-'}
                    </td>
                    <td className="px-6 py-4 text-right font-mono text-slate-600 dark:text-slate-300">
                      {row.answer_relevancy?.toFixed(4) || '-'}
                    </td>
                    <td className="px-6 py-4 text-right font-mono text-slate-500 dark:text-slate-400">
                      {row.context_precision?.toFixed(4) || '-'}
                    </td>
                    <td className="px-6 py-4 text-right font-mono text-slate-500 dark:text-slate-400">
                      {row.context_recall?.toFixed(4) || '-'}
                    </td>
                    <td className="px-6 py-4 text-right text-slate-500 dark:text-slate-400">
                      {row.queries_evaluated || '-'}
                    </td>
                    <td className="px-6 py-4 text-right text-slate-500 dark:text-slate-400 whitespace-nowrap text-xs">
                      <div className="flex items-center justify-end gap-1.5" title={row.timestamp_utc}>
                        <Clock className="w-3 h-3" />
                        {row.timestamp_utc ? format(new Date(row.timestamp_utc), 'dd/MM/yy HH:mm') : '-'}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};

export default RagasSection;
