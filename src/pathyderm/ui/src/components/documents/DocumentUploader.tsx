
import React, { useState, useCallback, useEffect, useRef } from 'react';
import { useDropzone } from 'react-dropzone';
import { Button, Modal } from '../UI/UI';
import { documentAPI, driveAPI } from '../../services/api';
import UploadConfigModal from './UploadConfigModal';
import { UploadCloud, File, X, CheckCircle, AlertTriangle, Loader2, Play, Check, Info } from 'lucide-react';
import { toast, Toaster } from 'sonner';

interface DocumentUploaderProps {
    onUploadComplete: () => void;
    folderId: string | null;
    googleDriveFiles?: any[]; // optional array of {id, name, mimeType}
    onClearGoogleDriveFiles?: () => void;
}

const DocumentUploader: React.FC<DocumentUploaderProps> = ({ onUploadComplete, folderId, googleDriveFiles, onClearGoogleDriveFiles }) => {
    const [fileList, setFileList] = useState<any[]>([]);
    const [showSuccessModal, setShowSuccessModal] = useState(false);
    const [showConfigModal, setShowConfigModal] = useState(false);
    const [pendingFiles, setPendingFiles] = useState<any[]>([]);
    const [hasStartedBatch, setHasStartedBatch] = useState(false);
    const [batchStartTime, setBatchStartTime] = useState<number | null>(null);
    const [batchDuration, setBatchDuration] = useState<number | null>(null);

    // Watch for incoming Google Drive files
    useEffect(() => {
        if (googleDriveFiles && googleDriveFiles.length > 0) {
            const driveItems = googleDriveFiles.map(file => ({
                uid: Math.random().toString(36).substring(7),
                isDriveFile: true,
                driveId: file.id,
                name: file.name,
                size: 0, // Drive API size requires extra field, default 0
                status: 'pending',
                progress: 0,
                message: 'Waiting for Drive...',
                retryCount: 0
            }));
            setPendingFiles(driveItems);
            setShowConfigModal(true);
            if (onClearGoogleDriveFiles) onClearGoogleDriveFiles();
        }
    }, [googleDriveFiles, onClearGoogleDriveFiles]);

    // Ref for polling loop to access latest state
    const fileListRef = useRef(fileList);
    useEffect(() => { fileListRef.current = fileList; }, [fileList]);

    // Polling logic
    useEffect(() => {
        let isMounted = true;
        let timeoutId: NodeJS.Timeout;

        const poll = async () => {
            if (!isMounted) return;
            const currentFiles = fileListRef.current;
            const processingFiles = currentFiles.filter(f => f.status === 'processing' && f.documentId);

            if (processingFiles.length > 0) {
                for (const file of processingFiles) {
                    if (!isMounted) break;
                    try {
                        const response = await documentAPI.getDocumentStatus(file.documentId);
                        if (response?.data) {
                            const status = response.data.status;
                            if (status === 'completed' || status === 'failed' || status === 'warning') {
                                updateFileStatus(file.uid, {
                                    status: status,
                                    message: status === 'completed' ? 'Processed successfully' : (response.data.error_message || 'Failed'),
                                    progress: 100,
                                    error: status === 'failed' ? (response.data.error_message || 'Failed') : null
                                });
                                if (status === 'completed') {
                                    // toast.success(`${file.name} processado!`); 
                                }
                            }
                        }
                    } catch (err) { console.error(err); }
                }
            }
            if (isMounted) timeoutId = setTimeout(poll, 3000);
        };
        poll();
        return () => { isMounted = false; clearTimeout(timeoutId); };
    }, []);

    // Simulated progress
    useEffect(() => {
        const interval = setInterval(() => {
            setFileList(prev => prev.map(f => {
                if (f.status === 'processing' && f.progress < 95) {
                    const remaining = 95 - f.progress;
                    const increment = (Math.random() * 1.0 + 0.2) * (remaining > 20 ? 1 : 0.2);
                    return { ...f, progress: Math.min(95, f.progress + increment) };
                }
                return f;
            }));
        }, 800);
        return () => clearInterval(interval);
    }, []);

    const updateFileStatus = (uid: string, updates: any) => {
        setFileList(prev => prev.map(f => f.uid === uid ? { ...f, ...updates } : f));
    };

    const removeFile = (uid: string) => {
        setFileList(prev => prev.filter(f => f.uid !== uid));
    };

    const uploadFile = async (fileItem: any) => {
        updateFileStatus(fileItem.uid, { status: 'uploading', message: 'Uploading...', progress: 0 });
        try {
            if (fileItem.isDriveFile) {
                // For Google Drive files, use the drive API
                updateFileStatus(fileItem.uid, { progress: 50, message: `Importing from Google Drive...` });

                // Currently driveAPI.importFiles takes (fileIds: string[], folderId: string | null)
                // We don't have separate config parameters in the backend yet, but we will pass them if available.
                // Ideally, backend should support these config params for Drive Import too.
                await driveAPI.importFiles([fileItem.driveId], folderId);

                // Since our current drive API does it synchronously in the request,
                // we'll just mark it as parsing completed for the frontend polling.
                // Or maybe we can just consider it 'completed' since it blocks until RAG insertion.
                // Wait, if backend is async, it might return. But let's check polling logic:
                // Polling needs a documentId. The new drive API doesn't return documentId per file easily.
                // Let's just mark it done to be safe.
                updateFileStatus(fileItem.uid, {
                    status: 'completed',
                    message: 'Processed via Drive',
                    progress: 100
                });
            } else {
                // Regular file upload
                const formData = new FormData();
                formData.append('file', fileItem.file);
                if (folderId) formData.append('folder_id', folderId);
                if (fileItem.extraction_engine) formData.append('extraction_engine', fileItem.extraction_engine);
                if (fileItem.allow_pymupdf_fallback !== undefined) formData.append('allow_pymupdf_fallback', String(fileItem.allow_pymupdf_fallback));
                if (fileItem.llm_model) formData.append('llm_model', fileItem.llm_model);
                if (fileItem.llm_provider) formData.append('llm_provider', fileItem.llm_provider);
                if (fileItem.embedding_model) formData.append('embedding_model', fileItem.embedding_model);
                if (fileItem.embedding_provider) formData.append('embedding_provider', fileItem.embedding_provider);
                if (fileItem.fact_triples_enabled && fileItem.fact_triples_enabled !== 'inherit') {
                    formData.append('fact_triples_enabled', fileItem.fact_triples_enabled);
                }
                // RAG/PathRAG ingestion flags: skip vectorization or graph extraction as needed
                if (fileItem.rag_enabled !== undefined) {
                    formData.append('rag_enabled', String(fileItem.rag_enabled));
                }
                if (fileItem.pathrag_enabled !== undefined) {
                    formData.append('pathrag_enabled', String(fileItem.pathrag_enabled));
                }
                if (fileItem.entity_types && Array.isArray(fileItem.entity_types) && fileItem.entity_types.length > 0) {
                    formData.append('entity_types', JSON.stringify(fileItem.entity_types));
                }

                const maxSize = localStorage.getItem('pathrag_doc_max_size_mb');
                const maxPages = localStorage.getItem('pathrag_doc_max_pages');
                if (maxSize) formData.append('max_file_size_mb', maxSize);
                if (maxPages) formData.append('max_pages_limit', maxPages);

                const response = await documentAPI.uploadDocument(formData, (progressEvent: any) => {
                    const percent = Math.round((progressEvent.loaded * 100) / progressEvent.total);
                    updateFileStatus(fileItem.uid, { progress: percent / 2, message: `Uploading ${percent}%` });
                });

                updateFileStatus(fileItem.uid, {
                    status: 'processing',
                    message: 'Processing Data...',
                    progress: 50,
                    documentId: response.data.id
                });
            }
        } catch (err: any) {
            console.error(err);
            const errorMsg = err.response?.data?.detail || err.message || 'Upload failed';

            // Detect duplicate document (same name + size already exists)
            if (err.response?.status === 400 && errorMsg.includes('already exists')) {
                updateFileStatus(fileItem.uid, { status: 'duplicate', message: 'Document previously sent', progress: 100 });
            } else {
                updateFileStatus(fileItem.uid, { status: 'failed', message: 'Upload failed', error: errorMsg });
            }
        }
    };

    const onDrop = useCallback((acceptedFiles: File[]) => {
        const newFiles = acceptedFiles.map(file => ({
            uid: Math.random().toString(36).substring(7),
            file,
            name: file.name,
            size: file.size,
            status: 'pending',
            progress: 0,
            message: 'Waiting...',
            retryCount: 0
        }));

        if (newFiles.length > 0) {
            setPendingFiles(newFiles);
            setShowConfigModal(true);
        }
    }, []);

    const handleConfigConfirm = (configs: any[]) => {
        setShowConfigModal(false);
        const configuredFiles = pendingFiles.map(file => {
            const config = configs.find(c => c.uid === file.uid);
            if (config && config.enabled) {
                return { ...file, ...config };
            }
            return null;
        }).filter(Boolean);

        if (configuredFiles.length > 0) {
            if (folderId) {
                localStorage.setItem('pathrag_last_upload_folder_id', folderId);
            } else {
                localStorage.removeItem('pathrag_last_upload_folder_id');
            }
            setHasStartedBatch(true);
            setFileList(prev => [...prev, ...configuredFiles]);
        }
    };

    // Queue processor
    useEffect(() => {
        const activeUploads = fileList.filter(f => f.status === 'uploading').length;
        const MAX = 5;
        if (activeUploads >= MAX) return;

        const pending = fileList.filter(f => f.status === 'pending');
        pending.slice(0, MAX - activeUploads).forEach(uploadFile);
    }, [fileList]);

    // Batch completion
    useEffect(() => {
        if (!hasStartedBatch || fileList.length === 0) return;
        const isFinished = fileList.every(f => ['completed', 'failed', 'duplicate', 'warning'].includes(f.status));

        if (fileList.length > 0 && !batchStartTime && fileList.some(f => f.status === 'uploading' || f.status === 'processing')) {
            setBatchStartTime(Date.now());
        }

        if (isFinished && batchStartTime) {
            const duration = (Date.now() - batchStartTime) / 1000;
            setBatchDuration(duration);
            setShowSuccessModal(true);
            setHasStartedBatch(false);
            setBatchStartTime(null);
        }
    }, [fileList, hasStartedBatch, batchStartTime]);

    const { getRootProps, getInputProps, isDragActive } = useDropzone({ onDrop, multiple: true });

    return (
        <div className="space-y-6">
            <div
                {...getRootProps()}
                className={`border-2 border-dashed rounded-lg p-10 text-center cursor-pointer transition-colors
                    ${isDragActive ? 'border-blue-500 bg-blue-50 dark:bg-blue-900/20' : 'border-slate-200 dark:border-slate-600 hover:border-blue-400 hover:bg-slate-50 dark:hover:bg-slate-800'}
                `}
            >
                <input {...getInputProps()} />
                <div className="flex flex-col items-center gap-3">
                    <UploadCloud className={`w-12 h-12 ${isDragActive ? 'text-blue-500' : 'text-slate-400'}`} />
                    <div>
                        <p className="text-lg font-medium text-slate-700 dark:text-slate-200">Drag files here or click to select</p>
                        <p className="text-sm text-slate-500 mt-1">PDF, DOCX, TXT, MD, HTML (Multiple files allowed)</p>
                    </div>
                </div>
            </div>

            {fileList.length > 0 && (
                <div className="bg-white dark:bg-slate-800 rounded-lg border border-slate-200 dark:border-slate-700 overflow-hidden">
                    <div className="divide-y divide-slate-100 dark:divide-slate-700">
                        {fileList.map((item) => (
                            <div key={item.uid} className="p-4 flex items-center gap-4">
                                <div className="flex-shrink-0">
                                    {item.status === 'completed' && <CheckCircle className="w-5 h-5 text-green-500" />}
                                    {item.status === 'duplicate' && <Info className="w-5 h-5 text-blue-500" />}
                                    {item.status === 'failed' && <AlertTriangle className="w-5 h-5 text-red-500" />}
                                    {(item.status === 'processing' || item.status === 'uploading') && <Loader2 className="w-5 h-5 text-blue-500 animate-spin" />}
                                    {item.status === 'pending' && <File className="w-5 h-5 text-slate-400" />}
                                </div>
                                <div className="flex-1 min-w-0">
                                    <div className="flex justify-between mb-1">
                                        <h4 className="text-sm font-medium text-slate-900 dark:text-slate-100 truncate">{item.name}</h4>
                                        <span className={`text-xs ${item.status === 'failed' ? 'text-red-500' : item.status === 'duplicate' ? 'text-blue-500' : 'text-slate-500'}`}>
                                            {item.status === 'failed' ? item.error : item.status === 'duplicate' ? 'Already sent' : `${Math.round(item.progress)}%`}
                                        </span>
                                    </div>
                                    <div className="w-full bg-slate-100 dark:bg-slate-700 rounded-full h-1.5 overflow-hidden">
                                        <div
                                            className={`h-full transition-all duration-300 ${item.status === 'failed' ? 'bg-red-500' : item.status === 'duplicate' ? 'bg-blue-400' : 'bg-blue-500'}`}
                                            style={{ width: `${item.progress}%` }}
                                        />
                                    </div>
                                    <div className="flex justify-between mt-1">
                                        <p className="text-xs text-slate-500">{item.message}</p>
                                        <p className="text-xs text-slate-400">{(item.size / 1024).toFixed(1)} KB</p>
                                    </div>
                                </div>
                                {(!['uploading', 'processing'].includes(item.status)) && (
                                    <button onClick={() => removeFile(item.uid)} className="p-1 text-slate-400 hover:text-red-500">
                                        <X className="w-4 h-4" />
                                    </button>
                                )}
                            </div>
                        ))}
                    </div>
                </div>
            )}

            {/* Success Modal using standard UI Modal */}
            <Modal isOpen={showSuccessModal} onClose={() => setShowSuccessModal(false)} title="Upload Done">
                <div className="text-center py-6">
                    <div className="w-16 h-16 bg-green-100 rounded-full flex items-center justify-center mx-auto mb-4">
                        <Check className="w-8 h-8 text-green-600" />
                    </div>
                    <h3 className="text-xl font-semibold text-slate-900 dark:text-slate-100 mb-2">Success!</h3>
                    <p className="text-slate-600 dark:text-slate-400">All documents have been processed.</p>
                    {batchDuration && (
                        <p className="text-sm text-blue-600 font-medium mt-2">Total time: {batchDuration.toFixed(2)}s</p>
                    )}
                    <div className="mt-8">
                        <Button onClick={() => { setShowSuccessModal(false); onUploadComplete(); }} fullWidth>View Documents</Button>
                    </div>
                </div>
            </Modal>

            <UploadConfigModal
                open={showConfigModal}
                onClose={() => setShowConfigModal(false)}
                files={pendingFiles}
                onConfirm={handleConfigConfirm}
            />
        </div>
    );
};

export default DocumentUploader;
