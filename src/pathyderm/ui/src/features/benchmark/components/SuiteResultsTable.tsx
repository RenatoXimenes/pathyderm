import React from 'react';
import { BenchmarkReportSummary } from '../types';
import { Clock, BarChart2 } from 'lucide-react';
import { format } from 'date-fns';

interface SuiteResultsTableProps {
  results: BenchmarkReportSummary[];
  loading?: boolean;
}

const SuiteResultsTable: React.FC<SuiteResultsTableProps> = ({ results, loading = false }) => {
  if (loading) {
    return (
      <div className="w-full p-8 text-center text-slate-500 animate-pulse bg-slate-50 dark:bg-slate-800/50 rounded-lg">
        Loading results...
      </div>
    );
  }

  if (!results || results.length === 0) {
    return (
      <div className="w-full p-12 text-center border-2 border-dashed border-slate-200 rounded-lg dark:border-slate-700">
        <BarChart2 className="w-12 h-12 mx-auto text-slate-300 mb-2" />
        <p className="text-slate-500 dark:text-slate-400">No benchmark results available.</p>
      </div>
    );
  }

  return (
    <div className="overflow-hidden rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 shadow-sm">
      <div className="overflow-x-auto">
        <table className="w-full text-sm text-left">
          <thead className="text-xs text-slate-500 uppercase bg-slate-50 dark:bg-slate-700/50 dark:text-slate-400">
            <tr>
              <th className="px-6 py-3 font-medium">Dataset / Split</th>
              <th className="px-6 py-3 font-medium">Models</th>
              <th className="px-6 py-3 font-medium text-right text-blue-600 dark:text-blue-400">NDCG@10</th>
              <th className="px-6 py-3 font-medium text-right text-emerald-600 dark:text-emerald-400">Recall@10</th>
              <th className="px-6 py-3 font-medium text-right">MAP@10</th>
              <th className="px-6 py-3 font-medium text-right">MRR@10</th>
              <th className="px-6 py-3 font-medium text-right">Date</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-700">
            {results.map((row, idx) => (
              <tr key={`${row.name}-${idx}`} className="hover:bg-slate-50 dark:hover:bg-slate-700/30 transition-colors">
                <td className="px-6 py-4 font-medium text-slate-900 dark:text-slate-100">
                  <div className="flex flex-col">
                    <span>{row.dataset_name || 'Unknown'}</span>
                    <span className="text-xs text-slate-500 font-normal">{row.split}</span>
                  </div>
                </td>
                <td className="px-6 py-4 text-slate-500 dark:text-slate-400">
                   <div className="text-xs flex flex-col gap-1">
                      <span className="bg-slate-100 px-2 py-0.5 rounded border border-slate-200 dark:bg-slate-800 dark:border-slate-600">
                        Emb: {row.embedding_model}
                      </span>
                   </div>
                </td>
                <td className="px-6 py-4 text-right font-mono font-medium text-slate-900 dark:text-slate-100">
                  {row.ndcg_at_10?.toFixed(4) || '-'}
                </td>
                <td className="px-6 py-4 text-right font-mono text-slate-600 dark:text-slate-300">
                  {row.recall_at_10?.toFixed(4) || '-'}
                </td>
                <td className="px-6 py-4 text-right font-mono text-slate-500 dark:text-slate-400">
                  {row.map_at_10?.toFixed(4) || '-'}
                </td>
                <td className="px-6 py-4 text-right font-mono text-slate-500 dark:text-slate-400">
                  {row.mrr_at_10?.toFixed(4) || '-'}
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
    </div>
  );
};

export default SuiteResultsTable;
