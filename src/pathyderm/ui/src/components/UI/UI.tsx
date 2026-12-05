
import React, { InputHTMLAttributes, TextareaHTMLAttributes } from 'react';
import ReactDOM from 'react-dom';
import { X, Check, Loader2 } from 'lucide-react';

interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  label?: string;
  fullWidth?: boolean;
}

export const Input: React.FC<InputProps> = ({ label, fullWidth = false, className, ...props }) => (
  <div className={`flex flex-col mb-4 ${fullWidth ? 'w-full' : ''}`}>
    {label && (
      <label className="mb-1.5 text-sm font-medium text-slate-700 dark:text-slate-300">
        {label}
      </label>
    )}
    <input
      className={`border border-slate-200 rounded-md px-3 py-2 bg-white text-slate-900 placeholder:text-slate-400 focus:outline-none focus:border-accent-500 focus:ring-2 focus:ring-accent-500/15 transition-colors dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100 dark:focus:border-accent-400 ${className}`}
      {...props}
    />
  </div>
);

interface TextAreaProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  label?: string;
}

export const TextArea: React.FC<TextAreaProps> = ({ label, className, ...props }) => (
  <div className="flex flex-col mb-4 w-full">
    {label && (
      <label className="mb-1.5 text-sm font-medium text-slate-700 dark:text-slate-300">
        {label}
      </label>
    )}
    <textarea
      className={`border border-slate-200 rounded-md px-3 py-2 bg-white text-slate-900 placeholder:text-slate-400 focus:outline-none focus:border-accent-500 focus:ring-2 focus:ring-accent-500/15 transition-colors min-h-[100px] resize-y dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100 dark:focus:border-accent-400 ${className}`}
      {...props}
    />
  </div>
);

export const SectionHeader: React.FC<{ title: string; icon?: React.ReactNode; className?: string }> = ({ title, icon, className }) => (
  <div className={`flex items-center gap-2 border-b border-slate-200 pb-3 mb-6 mt-12 print:mt-6 print:mb-4 dark:border-slate-800 ${className || ''}`}>
    {icon && <span className="text-slate-400 dark:text-slate-500">{icon}</span>}
    <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
      {title}
    </h2>
  </div>
);

export const Button: React.FC<React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: 'primary' | 'secondary' | 'danger';
  size?: 'sm' | 'md' | 'lg';
  fullWidth?: boolean;
  loading?: boolean;
}> = ({
  children,
  variant = 'primary',
  size = 'md',
  fullWidth = false,
  loading = false,
  className,
  disabled,
  ...props
}) => {
    const baseStyle = "px-4 py-2 rounded-md font-medium text-sm transition-colors flex items-center gap-2 justify-center disabled:opacity-50 disabled:cursor-not-allowed";
    const variants = {
      primary: "bg-accent-600 text-white hover:bg-accent-700 dark:bg-accent-500 dark:hover:bg-accent-400",
      secondary: "bg-white border border-slate-200 text-slate-700 hover:bg-slate-50 dark:bg-transparent dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800",
      danger: "bg-white border border-red-200 text-red-600 hover:bg-red-50 dark:bg-transparent dark:border-red-900 dark:text-red-400 dark:hover:bg-red-950/40"
    };

    return (
      <button
        type="button"
        className={`${baseStyle} ${variants[variant]} ${size === 'sm' ? 'text-xs px-3 py-1.5' : size === 'lg' ? 'text-base px-6 py-3' : ''} ${fullWidth ? 'w-full' : ''} ${className}`}
        disabled={disabled || loading}
        {...props}
      >
        {loading && <Loader2 className="w-4 h-4 animate-spin" />}
        {children}
      </button>
    );
  };

export const Modal: React.FC<{
  isOpen: boolean;
  onClose: () => void;
  title: string;
  children: React.ReactNode;
  className?: string;
  contentClassName?: string;
}> = ({ isOpen, onClose, title, children, className, contentClassName }) => {
  if (!isOpen) return null;

  return ReactDOM.createPortal(
    <div className="fixed inset-0 z-[100] flex items-center justify-center p-2 sm:p-4 bg-slate-900/30 dark:bg-black/60">
      <div className={`bg-white rounded-xl border border-slate-200 shadow-2xl w-full animate-in fade-in duration-150 dark:bg-slate-900 dark:border-slate-800 flex flex-col ${className || 'max-w-lg max-h-[90vh] overflow-hidden'}`}>
        <div className="flex justify-between items-center px-6 py-4 border-b border-slate-100 dark:border-slate-800 shrink-0">
          <h3 className="font-semibold text-base text-slate-900 dark:text-slate-100">{title}</h3>
          <button
            onClick={onClose}
            className="text-slate-400 hover:text-slate-700 hover:bg-slate-100 rounded-md p-1 transition-colors dark:hover:text-slate-200 dark:hover:bg-slate-800"
          >
            <X className="w-5 h-5" />
          </button>
        </div>
        <div className={`p-6 ${contentClassName || 'overflow-y-auto'}`}>
          {children}
        </div>
      </div>
    </div>,
    document.body
  );
};

