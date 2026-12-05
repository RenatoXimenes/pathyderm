import React, { useState } from 'react';
import { Play, Settings2 } from 'lucide-react';
import { BenchmarkDataset } from '../types';

export interface BeirSuiteFormData {
  dataset: string;
  split: string;
  top_k: number;
}

interface BeirSuiteFormProps {
  datasets: BenchmarkDataset[];
  onSubmit: (data: BeirSuiteFormData) => void;
  isLoading?: boolean;
}

export const BeirSuiteForm: React.FC<BeirSuiteFormProps> = ({ datasets, onSubmit, isLoading = false }) => {
  const [formData, setFormData] = useState<BeirSuiteFormData>({
    dataset: '',
    split: 'test',
    top_k: 10,
  });

  const handleChange = (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => {
    const { name, value } = e.target;
    setFormData(prev => ({
      ...prev,
      [name]: name === 'top_k' ? (value === '' ? '' as any : parseInt(value)) : value
    }));
  };

  const handleBlurTopK = (e: React.FocusEvent<HTMLInputElement>) => {
    const val = parseInt(e.target.value);
    if (isNaN(val) || val < 1) {
      setFormData(prev => ({ ...prev, top_k: 10 }));
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (formData.dataset) {
      onSubmit(formData);
    }
  };

  const validDatasets = datasets.filter(d => d.valid);

  return (
    <form onSubmit={handleSubmit} className="bg-white p-6 rounded-lg shadow-sm border border-gray-200">
      <div className="flex items-center gap-2 mb-6">
        <Settings2 className="w-5 h-5 text-blue-600" />
        <h3 className="text-lg font-semibold text-gray-800">Suite Settings</h3>
      </div>

      <div className="space-y-4">
        <div>
          <label htmlFor="dataset" className="block text-sm font-medium text-gray-700 mb-1">
            Dataset
          </label>
          <select
            id="dataset"
            name="dataset"
            value={formData.dataset}
            onChange={handleChange}
            required
            className="w-full rounded-md border-gray-300 shadow-sm focus:ring-accent-500/20 focus:border-accent-500 border p-2"
          >
            <option value="">Select a dataset...</option>
            {validDatasets.map((ds) => (
              <option key={ds.name} value={ds.name}>
                {ds.name} ({ds.source})
              </option>
            ))}
          </select>
          {datasets.length > 0 && validDatasets.length === 0 && (
            <p className="text-xs text-red-500 mt-1">No valid dataset found.</p>
          )}
        </div>

        <div className="grid grid-cols-2 gap-4">
          <div>
            <label htmlFor="split" className="block text-sm font-medium text-gray-700 mb-1">
              Split
            </label>
            <input
              type="text"
              id="split"
              name="split"
              value={formData.split}
              onChange={handleChange}
              className="w-full rounded-md border-gray-300 shadow-sm focus:ring-accent-500/20 focus:border-accent-500 border p-2"
              placeholder="e.g. test, dev"
            />
          </div>

          <div>
            <label htmlFor="top_k" className="block text-sm font-medium text-gray-700 mb-1">
              Top K
            </label>
            <input
              type="number"
              id="top_k"
              name="top_k"
              value={formData.top_k}
              onChange={handleChange}
              onBlur={handleBlurTopK}
              min="1"
              max="1000"
              className="w-full rounded-md border-gray-300 shadow-sm focus:ring-accent-500/20 focus:border-accent-500 border p-2"
            />
          </div>
        </div>
      </div>

      <div className="mt-6">
        <button
          type="submit"
          disabled={isLoading || !formData.dataset}
          className={`w-full flex items-center justify-center gap-2 py-2 px-4 rounded-md text-white font-medium transition-colors
            ${isLoading || !formData.dataset
              ? 'bg-blue-400 cursor-not-allowed'
              : 'bg-blue-600 hover:bg-blue-700'
            }`}
        >
          {isLoading ? (
            <>
              <div className="animate-spin rounded-full h-4 w-4 border-2 border-white border-t-transparent" />
              Running...
            </>
          ) : (
            <>
              <Play className="w-4 h-4" />
              Start Benchmark
            </>
          )}
        </button>
      </div>
    </form>
  );
};
