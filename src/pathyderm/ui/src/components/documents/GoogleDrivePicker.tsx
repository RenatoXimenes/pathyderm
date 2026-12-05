
import React, { useState, useEffect } from 'react';
import { folderAPI, driveAPI } from '../../services/api';
import { Button, Modal } from '../UI/UI';
import { Loader2, Folder, File, ChevronRight, ArrowLeft, FolderPlus } from 'lucide-react';
import { toast } from 'sonner';

interface GoogleDriveItem {
    id: string;
    name: string;
    mimeType: string;
    modifiedTime?: string;
    iconLink?: string;
}

interface GoogleDrivePickerProps {
    isOpen: boolean;
    onClose: () => void;
    onSelect: (items: GoogleDriveItem[]) => void;
    mode?: 'file' | 'folder';
}

export const GoogleDrivePicker: React.FC<GoogleDrivePickerProps> = ({ isOpen, onClose, onSelect, mode = 'file' }) => {
    const [items, setItems] = useState<GoogleDriveItem[]>([]);
    const [loading, setLoading] = useState(false);
    const [currentFolderId, setCurrentFolderId] = useState<string | null>(null);
    const [folderHistory, setFolderHistory] = useState<{ id: string | null, name: string }[]>([]);
    const [selectedItems, setSelectedItems] = useState<Set<string>>(new Set());
    const [isCreatingFolder, setIsCreatingFolder] = useState(false);

    const fetchDriveItems = async (folderId: string | null) => {
        setLoading(true);
        try {
            const response = await driveAPI.list(folderId);
            setItems(response.data.files || []);
        } catch (error) {
            console.error('Failed to fetch Drive items:', error);
            toast.error('Connect Google Drive before http://localhost:3000/forms');
            onClose();
        } finally {
            setLoading(false);
        }
    };

    const handleCreateFolder = async (name: string) => {
        setIsCreatingFolder(true);
        try {
            await driveAPI.createFolder(name, currentFolderId);
            toast.success('Paste successfully created!');
            fetchDriveItems(currentFolderId);
        } catch (error) {
            console.error('Failed to create folder:', error);
            toast.error('Synchronising folder');
        } finally {
            setIsCreatingFolder(false);
        }
    };

    useEffect(() => {
        if (isOpen) {
            fetchDriveItems(currentFolderId);
        }
    }, [isOpen, currentFolderId]);

    const handleFolderClick = (folder: GoogleDriveItem) => {
        if (mode === 'folder') {
            // Keep normal navigation active but we might also want to select it
            setFolderHistory([...folderHistory, { id: currentFolderId, name: folder.name }]);
            setCurrentFolderId(folder.id);
        } else {
            setFolderHistory([...folderHistory, { id: currentFolderId, name: folder.name }]);
            setCurrentFolderId(folder.id);
        }
    };

    const handleBackClick = () => {
        if (folderHistory.length > 0) {
            const newHistory = [...folderHistory];
            const previousFolder = newHistory.pop();
            setFolderHistory(newHistory);
            setCurrentFolderId(previousFolder?.id || null);
        }
    };

    const toggleSelection = (item: GoogleDriveItem) => {
        const newSelected = new Set(mode === 'folder' ? [] : selectedItems); // Single selection for folders
        if (selectedItems.has(item.id)) {
            newSelected.delete(item.id);
        } else {
            newSelected.add(item.id);
        }
        setSelectedItems(newSelected);
    };

    const handleConfirmSelection = () => {
        if (mode === 'folder' && selectedItems.size === 0) {
            // If no specific folder has been ticked, select the current folder on which it has sailed
            const currentFolderName = folderHistory.length > 0 ? folderHistory[folderHistory.length - 1].name : 'Root (My Drive)';
            onSelect([{ id: currentFolderId || '', name: currentFolderName, mimeType: 'application/vnd.google-apps.folder' }]);
        } else {
            const selectedFiles = items.filter(item => selectedItems.has(item.id));
            onSelect(selectedFiles);
        }
        onClose();
    };

    const isFolder = (mimeType: string) => mimeType === 'application/vnd.google-apps.folder';

    return (
        <Modal isOpen={isOpen} onClose={onClose} title="Select from Google Drive">
            <div className="sm:max-w-[600px] h-[60vh] flex flex-col p-0 overflow-hidden">
                {/* Navigation Breadcrumb */}
                <div className="flex items-center gap-2 px-6 py-2 bg-slate-50 dark:bg-slate-900 border-b justify-between">
                    <div className="flex items-center gap-2 overflow-hidden">
                        <Button variant="secondary" onClick={handleBackClick} disabled={folderHistory.length === 0}>
                            <ArrowLeft className="w-4 h-4" />
                        </Button>
                        <div className="flex items-center gap-1 text-sm font-medium overflow-x-auto whitespace-nowrap scrollbar-hide">
                            <span className="text-slate-500">My Drive</span>
                            {folderHistory.map((folder, idx) => (
                                <React.Fragment key={idx}>
                                    <ChevronRight className="w-4 h-4 text-slate-400" />
                                    <span className="text-slate-700 dark:text-slate-200">{folder.name}</span>
                                </React.Fragment>
                            ))}
                        </div>
                    </div>
                    <div className="flex shrink-0 ml-2">
                        <Button
                            variant="secondary"
                            style={{ padding: '0.25rem 0.5rem', fontSize: '0.75rem', height: 'auto' }}
                            onClick={() => {
                                const name = window.prompt("New folder name:");
                                if (name && name.trim()) handleCreateFolder(name.trim());
                            }}
                            disabled={isCreatingFolder}
                        >
                            {isCreatingFolder ? <Loader2 className="w-3 h-3 mr-1 animate-spin" /> : <FolderPlus className="w-3 h-3 mr-1" />}
                            New Folder
                        </Button>
                    </div>
                </div>

                {/* Content Area */}
                <div className="flex-1 overflow-y-auto p-4 bg-white dark:bg-slate-950">
                    {loading ? (
                        <div className="flex items-center justify-center h-full">
                            <Loader2 className="w-8 h-8 animate-spin text-primary" />
                        </div>
                    ) : items.length === 0 ? (
                        <div className="flex flex-col items-center justify-center h-full text-slate-500">
                            <Folder className="w-12 h-12 mb-2 opacity-50" />
                            <p>This folder is empty</p>
                        </div>
                    ) : (
                        <ul className="space-y-1">
                            {items.map((item) => (
                                <li
                                    key={item.id}
                                    className={`flex items-center p-2 rounded-lg cursor-pointer transition-colors ${selectedItems.has(item.id) ? 'bg-primary/10 border-primary cursor-default' : 'hover:bg-slate-100 dark:hover:bg-slate-900 border-transparent hover:border-slate-200 dark:hover:border-slate-800'}`}
                                    onClick={(e) => {
                                        if (mode === 'folder') {
                                            if (isFolder(item.mimeType)) {
                                                // Prevent toggle action when clicking the folder itself to navigate, unless checking the checkbox specifically
                                                // Wait, for folder mode let's make the entire row navigate, and a checkbox to select
                                                handleFolderClick(item);
                                            }
                                        } else {
                                            isFolder(item.mimeType) ? handleFolderClick(item) : toggleSelection(item);
                                        }
                                    }}
                                >
                                    {/* Checkbox */}
                                    {((mode === 'file' && !isFolder(item.mimeType)) || (mode === 'folder' && isFolder(item.mimeType))) && (
                                        <div className="mr-3" onClick={(e) => e.stopPropagation()}>
                                            <input
                                                type="checkbox"
                                                checked={selectedItems.has(item.id)}
                                                onChange={() => toggleSelection(item)}
                                                className="w-4 h-4 text-primary bg-slate-100 border-slate-200 rounded focus:ring-primary dark:focus:ring-primary dark:ring-offset-slate-950 focus:ring-2 dark:bg-slate-800 dark:border-slate-700"
                                            />
                                        </div>
                                    )}

                                    {/* Icon */}
                                    {item.iconLink ? (
                                        <img src={item.iconLink} alt="" className="w-5 h-5 mr-3" />
                                    ) : isFolder(item.mimeType) ? (
                                        <Folder className="w-5 h-5 mr-3 text-slate-400 fill-slate-400" />
                                    ) : (
                                        <File className="w-5 h-5 mr-3 text-slate-400" />
                                    )}

                                    <div className="flex-1 overflow-hidden">
                                        <p className="text-sm font-medium text-slate-900 dark:text-slate-100 truncate">{item.name}</p>
                                        {item.modifiedTime && (
                                            <p className="text-xs text-slate-500 dark:text-slate-400 truncate">
                                                Modificado: {new Date(item.modifiedTime).toLocaleDateString()}
                                            </p>
                                        )}
                                    </div>
                                </li>
                            ))}
                        </ul>
                    )}
                </div>

                <div className="px-6 py-4 border-t bg-slate-50 dark:bg-slate-900 flex justify-between sm:justify-between items-center">
                    <div className="text-sm text-slate-500">
                        {mode === 'folder'
                            ? (selectedItems.size > 0 ? '1 selected folder' : `Select current folder: ${folderHistory.length > 0 ? folderHistory[folderHistory.length - 1].name : 'Root'}`)
                            : `${selectedItems.size} file(s) selected`}
                    </div>
                    <div className="flex gap-2">
                        <Button variant="secondary" onClick={onClose}>Cancel</Button>
                        <Button onClick={handleConfirmSelection} disabled={mode === 'file' && selectedItems.size === 0}>
                            {mode === 'folder' ? 'Confirm Folder' : 'Import Selected'}
                        </Button>
                    </div>
                </div>
            </div>
        </Modal>
    );
};

