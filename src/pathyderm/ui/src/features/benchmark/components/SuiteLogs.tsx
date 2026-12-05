import React, { useEffect, useRef } from 'react';
import { Terminal, Download, Trash2 } from 'lucide-react';

interface SuiteLogsProps {
  logs: string[];
  title?: string;
  onClear?: () => void;
  autoScroll?: boolean;
}

export const SuiteLogs: React.FC<SuiteLogsProps> = ({ 
  logs, 
  title = "Run Logs",
  onClear,
  autoScroll = true 
}) => {
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (autoScroll && scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [logs, autoScroll]);

  const handleDownload = () => {
    const content = logs.join('\n');
    const blob = new Blob([content], { type: 'text/plain' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `benchmark-logs-${new Date().toISOString()}.txt`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  return (
    <div className="bg-gray-900 rounded-lg shadow-sm border border-gray-800 flex flex-col h-full overflow-hidden">
      <div className="flex items-center justify-between px-4 py-3 bg-gray-800 border-b border-gray-700">
        <div className="flex items-center gap-2 text-gray-200">
          <Terminal className="w-4 h-4" />
          <h3 className="text-sm font-medium">{title}</h3>
        </div>
        <div className="flex items-center gap-2">
          {onClear && (
            <button
              onClick={onClear}
              className="p-1.5 text-gray-400 hover:text-white hover:bg-gray-700 rounded transition-colors"
              title="Clear logs"
            >
              <Trash2 className="w-4 h-4" />
            </button>
          )}
          <button
            onClick={handleDownload}
            disabled={logs.length === 0}
            className="p-1.5 text-gray-400 hover:text-white hover:bg-gray-700 rounded transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
            title="Download logs"
          >
            <Download className="w-4 h-4" />
          </button>
        </div>
      </div>
      
      <div 
        ref={scrollRef}
        className="flex-1 overflow-y-auto p-4 font-mono text-xs md:text-sm text-gray-300 bg-gray-950 space-y-1 min-h-[200px] max-h-[500px]"
      >
        {logs.length === 0 ? (
          <div className="text-gray-600 italic select-none">
            Waiting to start execution...
          </div>
        ) : (
          logs.map((log, index) => (
            <div key={index} className="whitespace-pre-wrap break-all border-l-2 border-transparent hover:border-blue-500 hover:bg-gray-900 pl-2">
              <span className="text-gray-500 mr-2 select-none">
                {(index + 1).toString().padStart(3, '0')}
              </span>
              {log}
            </div>
          ))
        )}
      </div>
    </div>
  );
};
