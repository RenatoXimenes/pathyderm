import React, { useState } from 'react';
import { FolderOpen, Plus, Trash2, Folder } from 'lucide-react';
import AppSidebar from '../layout/AppSidebar';

interface Folder {
    id: string;
    name: string;
}

interface DocumentSidebarProps {
    isOpen: boolean;
    toggleSidebar: () => void;
    folders: Folder[];
    currentFolder: Folder | null;
    setCurrentFolder: (folder: Folder | null) => void;
    handleDeleteFolder: (folder: Folder, e: React.MouseEvent) => void;
    onNewFolder: () => void;
}

const DocumentSidebar: React.FC<DocumentSidebarProps> = ({
    isOpen,
    toggleSidebar,
    folders,
    currentFolder,
    setCurrentFolder,
    handleDeleteFolder,
    onNewFolder
}) => {
    return (
        <AppSidebar isOpen={isOpen} toggleSidebar={toggleSidebar}>
            {/* Header */}
            <div className="p-3 shrink-0 flex items-center h-14">
                <button
                    onClick={onNewFolder}
                    className="w-full flex items-center justify-center gap-2 bg-white border border-slate-200 hover:bg-slate-50 text-slate-700 px-4 py-2 rounded-lg text-sm font-medium transition-colors"
                >
                    <Plus className="w-4 h-4" />
                    <span>New Folder</span>
                </button>
            </div>

            {/* Folder List */}
            <div className="flex-1 overflow-y-auto px-2 pb-3 space-y-0.5">
                {folders.length === 0 ? (
                    <div className="flex flex-col items-center justify-center p-8 text-slate-400 text-center">
                        <FolderOpen className="w-8 h-8 mb-2 opacity-20" />
                        <p className="text-xs font-medium">No folder found.</p>
                        <p className="text-xs mt-1 opacity-70">Create one to begin with.</p>
                    </div>
                ) : (
                    folders.map((folder) => {
                        const isActive = currentFolder?.id === folder.id;
                        return (
                            <div
                                key={folder.id}
                                onClick={() => {
                                    setCurrentFolder(folder);
                                    if (window.innerWidth < 1024) toggleSidebar();
                                }}
                                className={`group flex items-center gap-3 px-3 py-2 rounded-md cursor-pointer text-sm transition-colors
                                  ${isActive
                                    ? 'bg-slate-100 text-slate-900 dark:bg-slate-800 dark:text-slate-100 border border-transparent'
                                    : 'text-slate-500 hover:bg-slate-50 hover:text-slate-900 dark:text-slate-400 dark:hover:bg-slate-800/50 border border-transparent'}
                                `}
                            >
                                <div className={`p-0.5 rounded ${isActive ? 'text-accent-600 dark:text-accent-400' : 'text-slate-400'}`}>
                                    <Folder className="w-4 h-4 shrink-0" />
                                </div>
                                <span className="flex-1 truncate font-medium">
                                    {folder.name}
                                </span>
                                <button
                                    onClick={(e) => handleDeleteFolder(folder, e)}
                                    className="opacity-0 group-hover:opacity-100 p-1 hover:bg-red-100 hover:text-red-600 rounded transition-all dark:hover:bg-red-900/30"
                                    title="Delete Folder"
                                >
                                    <Trash2 className="w-3 h-3" />
                                </button>
                            </div>
                        );
                    })
                )}
            </div>
        </AppSidebar>
    );
};

export default DocumentSidebar;
