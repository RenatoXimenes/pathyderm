import React, { useState, useEffect } from 'react';
import { X, Save, HardDrive, FileText } from 'lucide-react';
import { toast } from 'sonner';

interface DocumentSettingsModalProps {
    isOpen: boolean;
    onClose: () => void;
}

const DocumentSettingsModal: React.FC<DocumentSettingsModalProps> = ({ isOpen, onClose }) => {
    const [maxSize, setMaxSize] = useState<number>(1);
    const [maxPages, setMaxPages] = useState<number>(10);

    useEffect(() => {
        if (isOpen) {
            const savedSize = localStorage.getItem('pathrag_doc_max_size_mb');
            const savedPages = localStorage.getItem('pathrag_doc_max_pages');
            
            if (savedSize !== null) {
                const parsedSize = parseInt(savedSize);
                setMaxSize(isNaN(parsedSize) ? 1 : parsedSize);
            } else {
                setMaxSize(1);
            }
            
            if (savedPages !== null) {
                const parsedPages = parseInt(savedPages);
                setMaxPages(isNaN(parsedPages) ? 10 : parsedPages);
            } else {
                setMaxPages(10);
            }
        }
    }, [isOpen]);

    const handleSave = () => {
        // Enforce basic minimums
        const finalSize = Math.max(1, maxSize);
        const finalPages = Math.max(1, maxPages);

        localStorage.setItem('pathrag_doc_max_size_mb', finalSize.toString());
        localStorage.setItem('pathrag_doc_max_pages', finalPages.toString());
        
        toast.success("Successfully saved settings!");
        onClose();
    };

    if (!isOpen) return null;

    return (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/30">
            <div className="bg-white dark:bg-slate-900 rounded-lg shadow-xl w-full max-w-md border border-slate-200 dark:border-slate-700 flex flex-col max-h-[90vh]">
                
                {/* Header */}
                <div className="flex items-center justify-between p-4 border-b border-slate-200 dark:border-slate-800">
                    <h2 className="text-lg font-semibold text-slate-800 dark:text-slate-100 flex items-center gap-2">
                        Document Settings
                    </h2>
                    <button
                        onClick={onClose}
                        className="p-1 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 rounded-full hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
                    >
                        <X className="w-5 h-5" />
                    </button>
                </div>

                {/* Content */}
                <div className="p-6 space-y-6 overflow-y-auto">
                    <p className="text-sm text-slate-500 dark:text-slate-400">
                        Set the limits for the processing of new documents. Those who cross the limits will only upload without generating OCR or embeddings.
                    </p>

                    <div className="space-y-5">
                        {/* Max Upload Size */}
                        <div className="flex flex-col gap-2">
                            <label className="text-sm font-medium text-slate-700 dark:text-slate-300 flex items-center gap-2">
                                <HardDrive className="w-4 h-4 text-slate-400" /> Maximum Processing Size (MB)
                            </label>
                            <input
                                type="number"
                                min="1"
                                value={maxSize}
                                onChange={(e) => {
                                    const val = e.target.value;
                                    setMaxSize(val === '' ? ('' as any) : parseInt(val));
                                }}
                                onBlur={() => {
                                    const parsed = parseInt(String(maxSize));
                                    if (isNaN(parsed) || parsed < 1) setMaxSize(1);
                                }}
                                className="w-full p-2.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm focus:ring-2 focus:ring-accent-500/20 focus:border-accent-500 outline-none transition-all"
                            />
                        </div>

                        {/* Max Pages */}
                        <div className="flex flex-col gap-2">
                            <label className="text-sm font-medium text-slate-700 dark:text-slate-300 flex items-center gap-2">
                                <FileText className="w-4 h-4 text-slate-400" /> Document Pages Limit
                            </label>
                            <input
                                type="number"
                                min="1"
                                value={maxPages}
                                onChange={(e) => {
                                    const val = e.target.value;
                                    setMaxPages(val === '' ? ('' as any) : parseInt(val));
                                }}
                                onBlur={() => {
                                    const parsed = parseInt(String(maxPages));
                                    if (isNaN(parsed) || parsed < 1) setMaxPages(10); // default to 10
                                }}
                                className="w-full p-2.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm focus:ring-2 focus:ring-accent-500/20 focus:border-accent-500 outline-none transition-all"
                            />
                        </div>
                    </div>
                </div>

                {/* Footer */}
                <div className="p-4 border-t border-slate-200 dark:border-slate-800 flex justify-end gap-3 rounded-b-lg bg-slate-50 dark:bg-slate-900/50">
                    <button
                        onClick={onClose}
                        className="px-4 py-2 text-sm font-medium text-slate-700 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-800 rounded-lg transition-colors"
                    >
                        Cancel
                    </button>
                    <button
                        onClick={handleSave}
                        className="flex items-center gap-2 px-4 py-2 text-sm font-medium text-white bg-blue-600 hover:bg-blue-700 rounded-lg transition-colors shadow-sm"
                    >
                        <Save className="w-4 h-4" />
                        Save
                    </button>
                </div>
            </div>
        </div>
    );
};

export default DocumentSettingsModal;
