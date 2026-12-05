import React from 'react';
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer
} from 'recharts';
import { BenchmarkReportSummary } from '../types';

interface BenchmarkChartsProps {
  history: BenchmarkReportSummary[];
}

export const BenchmarkCharts: React.FC<BenchmarkChartsProps> = ({ history }) => {
  // Sort history by date (old-> recent)
  const sortedData = [...history].sort((a, b) => 
    new Date(a.timestamp_utc).getTime() - new Date(b.timestamp_utc).getTime()
  );

  const formatDate = (dateStr: string) => {
    return new Date(dateStr).toLocaleDateString(undefined, {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit'
    });
  };

  if (history.length === 0) {
    return (
      <div className="flex items-center justify-center h-64 bg-gray-50 border border-gray-200 rounded-lg">
        <p className="text-gray-500">No historical data available for viewing.</p>
      </div>
    );
  }

  return (
    <div className="bg-white p-4 rounded-lg shadow-sm border border-gray-200">
      <h3 className="text-lg font-semibold mb-4 text-gray-800">Performance History</h3>
      <div className="h-80 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart
            data={sortedData}
            margin={{ top: 5, right: 30, left: 20, bottom: 5 }}
          >
            <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
            <XAxis 
              dataKey="timestamp_utc" 
              tickFormatter={formatDate}
              stroke="#6b7280"
              fontSize={12}
            />
            <YAxis 
              domain={[0, 1]} 
              stroke="#6b7280"
              fontSize={12}
            />
            <Tooltip 
              contentStyle={{ backgroundColor: '#fff', borderRadius: '0.375rem', border: '1px solid #e5e7eb' }}
              labelFormatter={(label: any) => formatDate(label as string)}
            />
            <Legend />
            <Line 
              type="monotone" 
              dataKey="ndcg_at_10" 
              name="NDCG@10" 
              stroke="#2563eb" 
              strokeWidth={2}
              activeDot={{ r: 6 }} 
            />
            <Line 
              type="monotone" 
              dataKey="recall_at_10" 
              name="Recall@10" 
              stroke="#16a34a" 
              strokeWidth={2} 
            />
            <Line 
              type="monotone" 
              dataKey="map_at_10" 
              name="MAP@10" 
              stroke="#d97706" 
              strokeWidth={2} 
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
};
