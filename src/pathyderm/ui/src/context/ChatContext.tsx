
import React, { createContext, useState, useContext, useEffect, useCallback } from 'react';
import { chatAPI } from '../services/api';
import { useAuth } from './AuthContext';

interface Thread {
    uuid: string;
    title: string;
    created_at?: string;
    updated_at?: string;
    user_id?: string;
}

interface ChatContextType {
    threads: Thread[];
    loading: boolean;
    error: string | null;
    refreshThreads: () => void;
    deleteThread: (uuid: string) => Promise<boolean>;
    createThread: (title?: string, folderId?: string | null) => Promise<any>;
    updateThread: (uuid: string, title?: string, folderId?: string | null) => Promise<any>;
}

const ChatContext = createContext<ChatContextType | undefined>(undefined);

export const useChat = () => {
    const context = useContext(ChatContext);
    if (!context) throw new Error('useChat must be used within ChatProvider');
    return context;
};

export const ChatProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
    const { isAuthenticated } = useAuth();
    const [threads, setThreads] = useState<Thread[]>([]);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState<string | null>(null);

    const fetchThreads = useCallback(async () => {
        if (!isAuthenticated) {
            setThreads([]);
            return;
        }

        setLoading(true);
        try {
            const response = await chatAPI.getThreads();
            if (response && response.data && response.data.threads) {
                setThreads(response.data.threads);
            }
        } catch (err) {
            console.error('Error fetching threads:', err);
            setError('Failed to load chats');
        } finally {
            setLoading(false);
        }
    }, [isAuthenticated]);

    useEffect(() => {
        fetchThreads();
    }, [fetchThreads]);

    const refreshThreads = () => {
        fetchThreads();
    };

    const deleteThread = async (uuid: string) => {
        try {
            await chatAPI.deleteThread(uuid);
            setThreads(prev => prev.filter(t => t.uuid !== uuid));
            return true;
        } catch (err) {
            console.error('Error deleting thread:', err);
            return false;
        }
    };

    const createThread = async (title = "New Chat", folderId?: string | null) => {
        try {
            const response = await chatAPI.createThread(title, folderId);
            if (response && response.data) {
                setThreads(prev => [response.data, ...prev]);
                return response.data;
            }
        } catch (err) {
            console.error('Error creating thread:', err);
            throw err;
        }
    };

    const updateThread = async (uuid: string, title?: string, folderId?: string | null) => {
        try {
            // Optimistic update
            setThreads(prev => prev.map(t =>
                t.uuid === uuid ? { ...t, title: title || t.title } : t
            ));
            const response = await chatAPI.updateThread(uuid, title, folderId);
            return response.data;
        } catch (err) {
            console.error('Error updating thread:', err);
            refreshThreads(); // revert on error
            throw err;
        }
    };

    const contextValue = React.useMemo(() => ({
        threads, loading, error, refreshThreads, deleteThread, createThread, updateThread
    }), [threads, loading, error, refreshThreads]);

    return (
        <ChatContext.Provider value={contextValue}>
            {children}
        </ChatContext.Provider>
    );
};
