import React from 'react';
import { Target, BarChart, Zap, Award } from 'lucide-react';
import { BenchmarkReportSummary } from '../types';
import InfoTip from './InfoTip';

interface MetricCardsProps {
  summary?: BenchmarkReportSummary;
  loading?: boolean;
}

const MetricCards: React.FC<MetricCardsProps> = ({ summary, loading = false }) => {
  const metrics = [
    {
      key: 'ndcg',
      label: 'NDCG@10',
      value: summary?.ndcg_at_10,
      icon: Target,
      desc: 'Normalized Discounted Cumulative Gain measures ranking quality.',
      color: 'text-blue-600 dark:text-blue-400',
      bg: 'bg-blue-50 dark:bg-blue-900/20'
    },
    {
      key: 'recall',
      label: 'Recall@10',
      value: summary?.recall_at_10,
      icon: Zap,
      desc: 'Recall measures the proportion of relevant items found in the top 10.',
      color: 'text-emerald-600 dark:text-emerald-400',
      bg: 'bg-emerald-50 dark:bg-emerald-900/20'
    },
    {
      key: 'map',
      label: 'MAP@10',
      value: summary?.map_at_10,
      icon: Award,
      desc: 'Mean Average Precision averages the precision scores across queries.',
      color: 'text-amber-600 dark:text-amber-400',
      bg: 'bg-amber-50 dark:bg-amber-900/20'
    },
    {
      key: 'mrr',
      label: 'MRR@10',
      value: summary?.mrr_at_10,
      icon: BarChart,
      desc: 'Mean Reciprocal Rank is the average of the reciprocal ranks of the first relevant document.',
      color: 'text-purple-600 dark:text-purple-400',
      bg: 'bg-purple-50 dark:bg-purple-900/20'
    }
  ];

  if (loading) {
    return (
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
        {[...Array(4)].map((_, i) => (
          <div key={i} className="h-28 rounded-lg bg-slate-100 dark:bg-slate-800 animate-pulse" />
        ))}
      </div>
    );
  }

  return (
    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
      {metrics.map((m) => (
        <div 
          key={m.key} 
          className="p-4 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 shadow-sm hover:shadow-md transition-shadow"
        >
          <div className="flex items-start justify-between mb-2">
            <div className={`p-2 rounded-lg ${m.bg}`}>
              <m.icon className={`w-5 h-5 ${m.color}`} />
            </div>
            <InfoTip content={m.desc} />
          </div>
          <div>
            <div className="text-sm text-slate-500 dark:text-slate-400 font-medium mb-1">
              {m.label}
            </div>
            <div className="text-2xl font-semibold text-slate-900 dark:text-slate-100">
              {m.value !== undefined ? m.value.toFixed(4) : '-'}
            </div>
          </div>
        </div>
      ))}
    </div>
  );
};

export default MetricCards;
