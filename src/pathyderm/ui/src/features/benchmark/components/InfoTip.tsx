import React from 'react';
import { Info } from 'lucide-react';

interface InfoTipProps {
  content: string;
  className?: string;
  size?: number;
}

const InfoTip: React.FC<InfoTipProps> = ({ content, className = '', size = 16 }) => {
  return (
    <div className={`relative group inline-flex items-center ${className}`}>
      <Info 
        size={size} 
        className="text-slate-400 hover:text-slate-600 dark:text-slate-500 dark:hover:text-slate-300 cursor-help transition-colors" 
      />
      
      <div className="absolute bottom-full left-1/2 -translate-x-1/2 mb-2 w-max max-w-xs px-3 py-2 bg-slate-800 text-white text-xs rounded shadow-lg opacity-0 invisible group-hover:opacity-100 group-hover:visible transition-all duration-200 z-50 text-center pointer-events-none transform translate-y-2 group-hover:translate-y-0">
        {content}
        {/* Arrow */}
        <div className="absolute top-full left-1/2 -translate-x-1/2 border-4 border-transparent border-t-slate-800" />
      </div>
    </div>
  );
};

export default InfoTip;
