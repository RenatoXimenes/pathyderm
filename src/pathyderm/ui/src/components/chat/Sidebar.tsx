import React, { useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { useChat } from '../../context/ChatContext';
import { clearThreadUUID } from '../../utils/threadStorage';
import { folderAPI } from '../../services/api';
import { MessageSquare, Plus, Trash2 } from 'lucide-react';
import AppSidebar from '../layout/AppSidebar';

interface SidebarProps {
    isOpen: boolean;
    toggleSidebar: () => void;
}

const Sidebar: React.FC<SidebarProps> = ({ isOpen, toggleSidebar }) => {
    const navigate = useNavigate();
    const { threadId } = useParams();
    const { threads, deleteThread, createThread } = useChat();
    const [deleting, setDeleting] = useState<string | null>(null);

    const handleNewChat = async () => {
        try {
            // Fetch folders to get the last created folder
            let latestFolderId = null;
            try {
                const response = await folderAPI.getFolders();
                const folderList = response.data.folders || [];
                if (folderList.length > 0) {
                    const latestFolder = [...folderList].sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime())[0];
                    if (latestFolder) {
                        latestFolderId = String(latestFolder.id);
                    }
                }
            } catch (err) {
                console.error("Failed to fetch folders for new chat", err);
            }

            const newThread = await createThread("New Conversation", latestFolderId);
            if (newThread && newThread.uuid) {
                navigate(`/chat/${newThread.uuid}`);
            } else {
                navigate('/chat');
            }
            if (window.innerWidth < 1024) toggleSidebar(); 
        } catch (error) {
            console.error("Failed to create new chat:", error);
            navigate('/chat');
        }
    };

    const handleDelete = async (e: React.MouseEvent, uuid: string) => {
        e.stopPropagation();
        if (window.confirm('Are you sure you want to delete this chat?')) {
            setDeleting(uuid);
            await deleteThread(uuid);
            setDeleting(null);
            if (threadId === uuid) {
                clearThreadUUID();
                navigate('/chat');
            }
        }
    };

    return (
        <>
            <AppSidebar isOpen={isOpen} toggleSidebar={toggleSidebar}>
                {/* Header */}
                <div className="p-3 shrink-0 flex items-center h-14">
                    <button
                        onClick={handleNewChat}
                        className="w-full flex items-center justify-center gap-2 bg-white border border-slate-200 hover:bg-slate-50 text-slate-700 px-4 py-2 rounded-lg text-sm font-medium transition-colors"
                    >
                        <Plus className="w-4 h-4" />
                        <span>New Chat</span>
                    </button>
                </div>

                {/* Thread List */}
                <div className="flex-1 overflow-y-auto px-2 pb-3 space-y-0.5">
                    {threads.length === 0 ? (
                        <div className="text-center text-slate-400 text-sm py-8 px-4">
                            No previous conversations
                        </div>
                    ) : (
                        threads.map((thread) => (
                            <div
                                key={thread.uuid}
                                onClick={() => {
                                    navigate(`/chat/${thread.uuid}`);
                                    if (window.innerWidth < 1024) toggleSidebar(); // Close on mobile selection
                                }}
                                className={`
                  group flex items-center gap-3 px-3 py-2 rounded-md cursor-pointer text-sm transition-colors
                  ${threadId === thread.uuid
                                        ? 'bg-slate-100 text-slate-900 dark:bg-slate-800 dark:text-slate-100'
                                        : 'text-slate-500 hover:bg-slate-50 hover:text-slate-900 dark:text-slate-400 dark:hover:bg-slate-800/50'}
                `}
                            >
                                <MessageSquare className="w-4 h-4 shrink-0 opacity-60" />
                                <span className="flex-1 truncate">
                                    {thread.title || 'New Conversation'}
                                </span>
                                <button
                                    onClick={(e) => handleDelete(e, thread.uuid)}
                                    disabled={deleting === thread.uuid}
                                    className="opacity-0 group-hover:opacity-100 p-1 hover:bg-red-100 hover:text-red-600 rounded transition-all dark:hover:bg-red-900/30"
                                    title="Delete conversation"
                                >
                                    <Trash2 className="w-3 h-3" />
                                </button>
                            </div>
                        ))
                    )}
                </div>

            </AppSidebar>
        </>
    );
};

export default Sidebar;
