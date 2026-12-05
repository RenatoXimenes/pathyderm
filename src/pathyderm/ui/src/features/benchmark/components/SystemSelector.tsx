import React from 'react';
import { BenchmarkAdapter } from '../types';
import { Database, ChevronDown } from 'lucide-react';

interface SystemSelectorProps {
  systems: BenchmarkAdapter[];
  selectedSystemId?: string;
  onSelect: (systemId: string) => void;
  disabled?: boolean;
}

const SystemSelector: React.FC<SystemSelectorProps> = ({ 
  systems, 
  selectedSystemId, 
  onSelect, 
  disabled = false 
}) => {
  return (
    <div className="flex items-center gap-3 bg-white dark:bg-slate-800 p-1.5 rounded-lg border border-slate-200 dark:border-slate-700 shadow-sm max-w-md w-full">
      <div className="pl-2">
        <Database className="w-4 h-4 text-slate-500" />
      </div>
      <div className="relative flex-1">
        <select
          value={selectedSystemId || ''}
          onChange={(e) => onSelect(e.target.value)}
          disabled={disabled}
          className="w-full appearance-none bg-transparent py-1.5 pr-8 pl-1 text-sm font-medium text-slate-700 dark:text-slate-200 focus:outline-none disabled:opacity-50 cursor-pointer"
        >
          <option value="" disabled>Select a system...</option>
          {systems.map((sys) => (
            <option key={sys.id} value={sys.id}>
              {sys.name} {sys.kind ? `(${sys.kind})` : ''}
            </option>
          ))}
        </select>
        <div className="absolute right-0 top-1/2 -translate-y-1/2 pointer-events-none text-slate-500">
          <ChevronDown className="w-4 h-4" />
        </div>
      </div>
    </div>
  );
};

export default SystemSelector;
