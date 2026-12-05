import React from 'react';
import { ExternalLink, File } from 'lucide-react';

interface DocumentPreviewProps {
    docUrl: string | null;
}

export const DocumentPreview: React.FC<DocumentPreviewProps> = ({ docUrl }) => {
    return (
        <div className="w-1/2 bg-slate-100 dark:bg-slate-950 flex flex-col h-full border-l border-slate-200 dark:border-slate-700">
            {docUrl ? (
                <div className="w-full h-full flex flex-col bg-white dark:bg-slate-900">
                    <div className="bg-slate-50 dark:bg-slate-800 border-b border-slate-200 dark:border-slate-700 p-2 flex justify-between items-center text-xs text-slate-500 dark:text-slate-400 shrink-0">
                        <span className="font-semibold">Document View</span>
                        <a href={docUrl} target="_blank" rel="noopener noreferrer" className="flex items-center hover:text-blue-600 dark:hover:text-blue-400">
                            New Tab <ExternalLink className="w-3 h-3 ml-1" />
                        </a>
                    </div>
                    <iframe src={docUrl} className="flex-1 w-full border-none bg-white" title="Document Preview" />
                </div>
            ) : (
                <div className="flex flex-col items-center justify-center h-full text-center text-slate-400 max-w-xs mx-auto">
                    <File className="w-16 h-16 mb-4 opacity-30" />
                    <h3 className="text-lg font-medium text-slate-500 mb-2">No document</h3>
                    <p className="text-sm">Select and manage a document to preview the preview here.</p>
                </div>
            )}
        </div>
    );
};
