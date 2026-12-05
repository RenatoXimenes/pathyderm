import React, { useState, useRef, useEffect } from 'react';
import { usePrompt } from '../../context/PromptContext';
import { FolderOpen, Folder, Plus, Trash2, Search, Edit2, ChevronDown, Check } from 'lucide-react';
import AppSidebar from '../layout/AppSidebar';

interface PromptSidebarProps {
    isOpen: boolean;
    toggleSidebar: () => void;
}

const PromptSidebar: React.FC<PromptSidebarProps> = ({ isOpen, toggleSidebar }) => {
    const {
        groups,
        selectedGroup,
        setSelectedGroup,
        createGroup,
        updateGroup,
        deleteGroup,
        folders
    } = usePrompt();

    const [isCreating, setIsCreating] = useState(false);
    const [newProjectName, setNewProjectName] = useState('');
    const [editingGroupId, setEditingGroupId] = useState<string | null>(null);
    const [editingGroupName, setEditingGroupName] = useState('');
    const [folderPickerGroupId, setFolderPickerGroupId] = useState<string | null>(null);
    const folderPickerRef = useRef<HTMLDivElement>(null);

    // Close folder picker on outside click
    useEffect(() => {
        const handleClickOutside = (e: MouseEvent) => {
            if (folderPickerRef.current && !folderPickerRef.current.contains(e.target as Node)) {
                setFolderPickerGroupId(null);
            }
        };
        if (folderPickerGroupId) {
            document.addEventListener('mousedown', handleClickOutside);
            return () => document.removeEventListener('mousedown', handleClickOutside);
        }
    }, [folderPickerGroupId]);

    const handleCreateProject = async () => {
        if (newProjectName.trim()) {
            await createGroup(newProjectName.trim());
            setIsCreating(false);
            setNewProjectName('');
        }
    };

    const handleRenameProject = async (groupId: string) => {
        if (editingGroupName.trim() && editingGroupName.trim() !== groups.find(g => g.id === groupId)?.name) {
            await updateGroup(groupId, { name: editingGroupName.trim() });
        }
        setEditingGroupId(null);
    };

    const handleSelectFolder = (groupId: string, folderId: string | null) => {
        updateGroup(groupId, { folder_id: folderId });
        setFolderPickerGroupId(null);
    };

    return (
        <>
            <AppSidebar isOpen={isOpen} toggleSidebar={toggleSidebar}>
                {/* Header */}
                <div className="p-3 shrink-0 flex items-center h-14">
                    <button
                        onClick={() => {
                            setNewProjectName('');
                            setIsCreating(true);
                        }}
                        className="w-full flex items-center justify-center gap-2 bg-white border border-slate-200 hover:bg-slate-50 text-slate-700 px-4 py-2 rounded-lg text-sm font-medium transition-colors"
                    >
                        <Plus className="w-4 h-4" />
                        <span>New Project</span>
                    </button>
                </div>

                {/* Project List */}
                <div className="flex-1 overflow-y-auto px-2 pb-3 space-y-0.5">
                    {groups.length === 0 ? (
                        <div className="flex flex-col items-center justify-center p-8 text-slate-400 text-center">
                            <FolderOpen className="w-8 h-8 mb-2 opacity-20" />
                            <p className="text-xs font-medium">No project found.</p>
                            <p className="text-xs mt-1 opacity-70">Create a new project to start.</p>
                        </div>
                    ) : (
                        groups.map((g) => {
                            const isActive = selectedGroup?.id === g.id;
                            const currentFolder = folders.find(f => String(f.value) === String(g.folder_id));
                            return (
                                <div key={g.id} className="relative">
                                    <div
                                        onClick={() => {
                                            setSelectedGroup(g);
                                            if (window.innerWidth < 1024) toggleSidebar();
                                        }}
                                        className={`w-full flex items-center gap-3 px-3 py-2 rounded-md cursor-pointer transition-colors group/item ${isActive
                                            ? 'bg-slate-100 text-slate-900 dark:bg-slate-800 dark:text-slate-100 border border-transparent'
                                            : 'text-slate-500 hover:bg-slate-50 hover:text-slate-900 dark:text-slate-400 dark:hover:bg-slate-800/50 border border-transparent'
                                            }`}
                                    >
                                        <div className={`p-0.5 rounded ${isActive ? 'text-accent-600 dark:text-accent-400' : 'text-slate-400'}`}>
                                            <Folder className="w-4 h-4 shrink-0" />
                                        </div>
                                        {editingGroupId === g.id ? (
                                            <input
                                                type="text"
                                                value={editingGroupName}
                                                onChange={(e) => setEditingGroupName(e.target.value)}
                                                onKeyDown={(e) => {
                                                    if (e.key === 'Enter') handleRenameProject(g.id);
                                                    if (e.key === 'Escape') setEditingGroupId(null);
                                                }}
                                                onBlur={() => handleRenameProject(g.id)}
                                                className="flex-1 min-w-0 px-1 py-0.5 border border-blue-500 rounded bg-white dark:bg-slate-900 text-sm font-medium focus:outline-none focus:ring-1 focus:ring-accent-500/20 focus:border-accent-500 text-slate-800 dark:text-slate-100 placeholder:text-slate-400"
                                                autoFocus
                                                onClick={(e) => e.stopPropagation()}
                                            />
                                        ) : (
                                            <div className="flex flex-col flex-1 min-w-0">
                                                <span className="truncate font-medium text-sm">{g.name}</span>
                                                {currentFolder && (
                                                    <span className="truncate text-[10px] text-slate-400 dark:text-slate-500 flex items-center gap-0.5">
                                                        <Folder className="w-2.5 h-2.5 shrink-0" />
                                                        {currentFolder.label}
                                                    </span>
                                                )}
                                            </div>
                                        )}
                                        <div className={`flex items-center gap-1 opacity-0 group-hover/item:opacity-100 transition-opacity ${editingGroupId ? 'hidden' : ''}`}>
                                            <button
                                                onClick={(e) => {
                                                    e.stopPropagation();
                                                    setFolderPickerGroupId(prev => prev === g.id ? null : g.id);
                                                }}
                                                className={`p-1 rounded transition-all shrink-0 ${folderPickerGroupId === g.id ? 'bg-blue-100 text-blue-600 dark:bg-blue-900/40 dark:text-blue-400' : 'hover:bg-slate-200/80 dark:hover:bg-slate-700 hover:text-blue-600 dark:hover:text-blue-400 text-slate-400'}`}
                                                title="Synchronising folder"
                                            >
                                                <Folder className="w-3 h-3" />
                                            </button>
                                            <button
                                                onClick={(e) => {
                                                    e.stopPropagation();
                                                    setEditingGroupId(g.id);
                                                    setEditingGroupName(g.name);
                                                }}
                                                className="p-1 hover:bg-slate-200/80 dark:hover:bg-slate-700 hover:text-blue-600 dark:hover:text-blue-400 rounded transition-all text-slate-400 shrink-0"
                                                title="Rename Project"
                                            >
                                                <Edit2 className="w-3 h-3" />
                                            </button>
                                            <button
                                                onClick={(e) => {
                                                    e.stopPropagation();
                                                    if (window.confirm('Delete group?')) deleteGroup(g.id);
                                                }}
                                                className="p-1 hover:bg-red-100 hover:text-red-600 rounded transition-all dark:hover:bg-red-900/30 text-slate-400 shrink-0"
                                                title="Delete Project"
                                            >
                                                <Trash2 className="w-3 h-3" />
                                            </button>
                                        </div>
                                    </div>

                                    {/* Folder Picker Dropdown */}
                                    {folderPickerGroupId === g.id && (
                                        <div
                                            ref={folderPickerRef}
                                            className="absolute left-2 right-2 mt-1 z-50 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-lg shadow-xl overflow-hidden animate-in fade-in slide-in-from-top-1 duration-150"
                                            onClick={(e) => e.stopPropagation()}
                                        >
                                            <div className="px-2.5 py-2 border-b border-slate-100 dark:border-slate-700">
                                                <p className="text-[10px] font-semibold text-slate-500 dark:text-slate-400 uppercase tracking-wider">Synchronising folder</p>
                                            </div>
                                            <div className="max-h-40 overflow-y-auto py-1">
                                                <button
                                                    onClick={() => handleSelectFolder(g.id, null)}
                                                    className={`w-full flex items-center gap-2 px-2.5 py-1.5 text-xs transition-colors ${!g.folder_id ? 'bg-blue-50 dark:bg-blue-900/20 text-blue-600 dark:text-blue-400 font-semibold' : 'text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-700/50'}`}
                                                >
                                                    <FolderOpen className="w-3.5 h-3.5 shrink-0" />
                                                    <span className="truncate flex-1 text-left">Root Folder</span>
                                                    {!g.folder_id && <Check className="w-3 h-3 shrink-0 text-blue-500" />}
                                                </button>
                                                {folders.map(f => (
                                                    <button
                                                        key={f.value}
                                                        onClick={() => handleSelectFolder(g.id, f.value)}
                                                        className={`w-full flex items-center gap-2 px-2.5 py-1.5 text-xs transition-colors ${String(g.folder_id) === String(f.value) ? 'bg-blue-50 dark:bg-blue-900/20 text-blue-600 dark:text-blue-400 font-semibold' : 'text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-700/50'}`}
                                                    >
                                                        <Folder className="w-3.5 h-3.5 shrink-0" />
                                                        <span className="truncate flex-1 text-left">{f.label}</span>
                                                        {String(g.folder_id) === String(f.value) && <Check className="w-3 h-3 shrink-0 text-blue-500" />}
                                                    </button>
                                                ))}
                                            </div>
                                        </div>
                                    )}
                                </div>
                            );
                        })
                    )}
                </div>
            </AppSidebar>

            {/* New Project Modal */}
            {isCreating && (
                <div className="fixed inset-0 z-[100] bg-slate-900/30 flex items-center justify-center p-4 animate-in fade-in duration-200">
                    <div className="bg-white dark:bg-slate-900 rounded-2xl p-6 w-full max-w-sm shadow-2xl border border-slate-200 dark:border-slate-700">
                        <h3 className="text-lg font-semibold text-slate-900 dark:text-white mb-4">New Project</h3>
                        <input
                            type="text"
                            value={newProjectName}
                            onChange={(e) => setNewProjectName(e.target.value)}
                            onKeyDown={(e) => {
                                if (e.key === 'Enter') handleCreateProject();
                                if (e.key === 'Escape') setIsCreating(false);
                            }}
                            placeholder="Project name..."
                            className="w-full px-3 py-2 border border-slate-200 dark:border-slate-600 rounded-lg bg-transparent mb-6 focus:ring-2 focus:ring-accent-500/20 focus:border-accent-500 font-medium text-slate-900 dark:text-slate-100 placeholder:text-slate-400"
                            autoFocus
                        />
                        <div className="flex justify-end gap-2">
                            <button
                                onClick={() => setIsCreating(false)}
                                className="px-4 py-2 text-sm font-medium text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-lg transition-colors"
                            >
                                Cancel
                            </button>
                            <button
                                onClick={handleCreateProject}
                                disabled={!newProjectName.trim()}
                                className="px-4 py-2 text-sm font-medium bg-blue-600 hover:bg-blue-700 text-white rounded-lg transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                            >
                                Create Project
                            </button>
                        </div>
                    </div>
                </div>
            )}
        </>
    );
};

export default PromptSidebar;
