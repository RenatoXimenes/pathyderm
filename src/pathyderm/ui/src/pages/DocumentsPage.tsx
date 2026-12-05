import React, { useState, useEffect, useRef } from "react";
import { Button, Modal, Input } from "../components/UI/UI";
import { AlertTriangle } from "lucide-react";
import DocumentList from "../components/documents/DocumentList";
import DocumentUploader from "../components/documents/DocumentUploader";
import DocumentViewer from "../components/documents/DocumentViewer";
import DocumentSidebar from "../components/documents/DocumentSidebar";
import { GoogleDrivePicker } from "../components/documents/GoogleDrivePicker";
import { documentAPI, folderAPI, driveAPI } from "../services/api";
import {
  Folder,
  FolderPlus,
  Trash2,
  Upload,
  FileText,
  ChevronRight,
  CloudDownload,
  Menu,
  Settings,
} from "lucide-react";
import { toast, Toaster } from "sonner";
import DocumentSettingsModal from "../components/documents/DocumentSettingsModal";

interface Document {
  id: string;
  filename: string;
  content_type: string;
  file_size: number;
  uploaded_at: string;
  status: string;
  processing_meta?: string;
  error_message?: string;
}

interface Folder {
  id: string;
  name: string;
  fact_triples_enabled?: boolean | null;
}

const DEFAULT_FOLDER_NAME = "General";

// Live timer for in-progress processing stages
const LiveTimer: React.FC<{ startedAt: number }> = ({ startedAt }) => {
  const [elapsed, setElapsed] = useState(0);

  useEffect(() => {
    const update = () => setElapsed(Math.floor(Date.now() / 1000 - startedAt));
    update();
    const id = setInterval(update, 1000);
    return () => clearInterval(id);
  }, [startedAt]);

  const mins = Math.floor(elapsed / 60);
  const secs = elapsed % 60;
  return (
    <span className="font-mono text-blue-600 dark:text-blue-400 text-lg mt-1 block">
      ⏱ {mins}:{secs.toString().padStart(2, '0')}
    </span>
  );
};

const DocumentsPage: React.FC = () => {
  const [documents, setDocuments] = useState<Document[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showUploadModal, setShowUploadModal] = useState(false);
  const [showViewerModal, setShowViewerModal] = useState(false);
  const [showMetaModal, setShowMetaModal] = useState(false);
  const [showErrorModal, setShowErrorModal] = useState(false);
  const [showDrivePicker, setShowDrivePicker] = useState(false);
  const [googleDriveFiles, setGoogleDriveFiles] = useState<any[]>([]);
  const [selectedDocument, setSelectedDocument] = useState<Document | null>(
    null,
  );
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [showSettingsModal, setShowSettingsModal] = useState(false);

  const [selectedDocumentIds, setSelectedDocumentIds] = useState<Set<string>>(new Set());
  const [isDeletingSelected, setIsDeletingSelected] = useState(false);

  // Folder state
  const [folders, setFolders] = useState<Folder[]>([]);
  const [currentFolder, setCurrentFolder] = useState<Folder | null>(null); // defaults to first folder
  const [showCreateFolderModal, setShowCreateFolderModal] = useState(false);
  const [newFolderName, setNewFolderName] = useState("");
  const [creatingFolder, setCreatingFolder] = useState(false);
  const defaultFolderRequest = useRef<Promise<Folder | null> | null>(null);

  useEffect(() => {
    fetchFolders().then((f) => {
      if (f.length > 0 && !currentFolder) {
         setCurrentFolder(f[0]);
      }
    });

    const handleToggleSidebar = () => setSidebarOpen(prev => !prev);
    const handleCloseSidebars = () => setSidebarOpen(false);
    window.addEventListener('documents-toggle-sidebar', handleToggleSidebar);
    window.addEventListener('close-sidebars', handleCloseSidebars);
    return () => {
      window.removeEventListener('documents-toggle-sidebar', handleToggleSidebar);
      window.removeEventListener('close-sidebars', handleCloseSidebars);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (currentFolder) {
      fetchDocuments();
    }
  }, [currentFolder]);

  // Poll for document status if any are processing
  useEffect(() => {
    const hasProcessingDocs = documents.some(
      (d) => d.status === "processing" || d.status === "pending" || d.status === "uploading"
    );

    if (!hasProcessingDocs) return;

    const intervalId = setInterval(async () => {
      try {
        const folderId = currentFolder ? currentFolder.id : null;
        const response = await documentAPI.getDocuments(folderId);
        setDocuments(response.data.documents || []);
      } catch (error) {
        console.error("Error polling documents:", error);
      }
    }, 3000);

    return () => clearInterval(intervalId);
  }, [documents, currentFolder]);

  const fetchDocuments = async () => {
    setLoading(true);
    setError(null);
    try {
      const folderId = currentFolder ? currentFolder.id : null;
      const response = await documentAPI.getDocuments(folderId);
      setDocuments(response.data.documents || []);
    } catch (error) {
      console.error("Error fetching documents:", error);
      setError("Could not close temporary folder: %s");
    } finally {
      setLoading(false);
    }
  };

  const handleToggleSelect = (id: string) => {
    setSelectedDocumentIds((prev) => {
      const newSet = new Set(prev);
      if (newSet.has(id)) {
        newSet.delete(id);
      } else {
        newSet.add(id);
      }
      return newSet;
    });
  };

  const handleSelectRange = (ids: string[], select: boolean) => {
    setSelectedDocumentIds((prev) => {
      const newSet = new Set(prev);
      ids.forEach((id) => {
        if (select) newSet.add(id);
        else newSet.delete(id);
      });
      return newSet;
    });
  };

  const handleToggleSelectAll = (selectAll: boolean) => {
    if (selectAll) {
      setSelectedDocumentIds(new Set(documents.map((d) => d.id)));
    } else {
      setSelectedDocumentIds(new Set());
    }
  };

  const fetchFolders = async () => {
    try {
      const response = await folderAPI.getFolders();
      const newFolders = response.data.folders || [];
      setFolders(newFolders);
      return newFolders;
    } catch (error) {
      console.error("Error fetching folders:", error);
      return [];
    }
  };

  const handleUploadModalClose = () => {
    setShowUploadModal(false);
    fetchDocuments();
  };

  const handleUploadComplete = () => {
    handleUploadModalClose();
  };

  const handleDeleteDocument = async (document: Document) => {
    if (
      !window.confirm(`Are you sure you want to delete "${document.filename}"?`)
    )
      return;

    try {
      await documentAPI.deleteDocument(document.id);
      fetchDocuments();
    } catch (error) {
      console.error("Error deleting document:", error);
      alert("Could not close temporary folder: %s");
    }
  };

  const handleDeleteAllDocuments = async () => {
    const folderName = currentFolder ? `"${currentFolder.name}"` : "ROOT";
    if (
      !window.confirm(
        `Are you sure you want to delete ALL documents in ${folderName}?`,
      )
    )
      return;

    try {
      const folderId = currentFolder ? currentFolder.id : null;
      await documentAPI.deleteAllDocuments(folderId);
      fetchDocuments();
    } catch (error) {
      console.error(error);
      alert("Failed to delete all");
    }
  };

  const handleDeleteSelectedDocuments = async () => {
    if (selectedDocumentIds.size === 0) return;
    if (
      !window.confirm(
        `Are you sure you want to delete ${selectedDocumentIds.size} selected document(s)?`,
      )
    )
      return;

    setIsDeletingSelected(true);
    try {
      const deletePromises = Array.from(selectedDocumentIds).map((id) =>
        documentAPI.deleteDocument(id)
      );
      await Promise.all(deletePromises);
      setSelectedDocumentIds(new Set());
      fetchDocuments();
      toast.success(`${selectedDocumentIds.size} documents deleted`);
    } catch (error) {
      console.error("Error deleting selected documents:", error);
      toast.error("Could not close temporary folder: %s");
      // Still refresh to show successful deletions
      fetchDocuments();
    } finally {
      setIsDeletingSelected(false);
    }
  };

  const handleReprocessDocument = async (document: Document) => {
    if (!window.confirm(`Reprocess "${document.filename}"? This will clear the current extraction metadata.`)) {
      return;
    }
    
    try {
      const maxPages = localStorage.getItem('pathrag_doc_max_pages');
      await documentAPI.reprocessDocument(document.id, maxPages ? { max_pages_limit: maxPages } : undefined);
      toast.success("Processing rebooted in line.");
      fetchDocuments();
    } catch (error: any) {
      console.error("Error reprocessing document:", error);
      toast.error(error.response?.data?.detail || "Failed to restart process");
    }
  };

  const handleCreateFolder = async () => {
    if (!newFolderName.trim()) return;
    setCreatingFolder(true);
    try {
      await folderAPI.createFolder(newFolderName);
      setShowCreateFolderModal(false);
      setNewFolderName("");
      fetchFolders();
    } catch (error) {
      console.error(error);
      alert("Synchronising \"%s\"");
    } finally {
      setCreatingFolder(false);
    }
  };

  const handleDeleteFolder = async (folder: Folder, e: React.MouseEvent) => {
    e.stopPropagation();
    if (
      !window.confirm(
        `Delete folder "${folder.name}" and ALL documents inside?`,
      )
    )
      return;

    try {
      await folderAPI.deleteFolder(folder.id);
      if (currentFolder && currentFolder.id === folder.id)
        setCurrentFolder(null);
      fetchFolders();
    } catch (error) {
      console.error(error);
      alert("Could not close temporary folder: %s");
    }
  };

  const handleViewDocument = (document: Document) => {
    setSelectedDocument(document);
    setShowViewerModal(true);
  };

  const handleViewMeta = (document: Document) => {
    setSelectedDocument(document);
    setShowMetaModal(true);
  };

  const handleShowError = (document: Document) => {
    setSelectedDocument(document);
    setShowErrorModal(true);
  };

  const ensureFolderAndExecute = async (action: () => void) => {
    if (currentFolder) {
      action();
      return;
    }
    if (folders.length > 0) {
      setCurrentFolder(folders[0]);
      action();
      return;
    }
    if (!defaultFolderRequest.current) {
      defaultFolderRequest.current = (async () => {
        try {
          await folderAPI.createFolder(DEFAULT_FOLDER_NAME);
          const foldersRes = await folderAPI.getFolders();
          const apiFolders: Folder[] = foldersRes.data.folders || [];
          setFolders(apiFolders);
          const folder = apiFolders.find((f) => f.name === DEFAULT_FOLDER_NAME) ?? apiFolders[0];
          if (folder) setCurrentFolder(folder);
          return folder ?? null;
        } catch {
          toast.error("You need to create a folder first.");
          setShowCreateFolderModal(true);
          return null;
        }
      })().finally(() => {
        defaultFolderRequest.current = null;
      });
    }
    const folder = await defaultFolderRequest.current;
    if (folder) action();
  };

  return (
    <div className="flex-1 flex flex-row min-h-0 bg-slate-100 dark:bg-slate-950 relative justify-center">
      <div className="flex-1 flex flex-col min-h-0 max-w-7xl w-full p-0 md:p-6">
        <div className="flex-1 flex overflow-hidden bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-700 shadow-sm relative">
          
          <DocumentSidebar
            isOpen={sidebarOpen}
            toggleSidebar={() => setSidebarOpen(!sidebarOpen)}
            folders={folders}
            currentFolder={currentFolder}
            setCurrentFolder={setCurrentFolder}
            handleDeleteFolder={handleDeleteFolder}
            onNewFolder={() => setShowCreateFolderModal(true)}
          />

          <div className="flex-1 flex flex-col min-w-0 bg-white dark:bg-slate-900 relative">
            
            {/* Header / Toolbar like PromptDesignPage */}
            <div className="flex min-h-[56px] py-2 md:py-0 md:h-14 border-b border-slate-200 dark:border-slate-700 items-center justify-between px-3 md:px-4 shrink-0 bg-white dark:bg-slate-800 z-10 gap-2 md:gap-4 flex-wrap md:flex-nowrap">
              
              <div className="flex items-center gap-2 shrink-0">
                <button
                  onClick={() => setSidebarOpen(!sidebarOpen)}
                  className="p-2 hover:bg-slate-100 dark:hover:bg-slate-700 rounded-lg text-slate-500 dark:text-slate-400 transition-colors shrink-0"
                  title="Collapse / Expand Folders"
                >
                  <Menu className="w-5 h-5" />
                </button>
                
                <div className="h-6 w-px bg-slate-200 dark:bg-slate-700 shrink-0 mx-1 hidden md:block"></div>

                <div className="flex items-center gap-2 text-sm sm:text-base text-slate-500 overflow-x-auto pb-1 sm:pb-0 scrollbar-hide shrink-0">
                  <Folder className="w-4 h-4 sm:w-5 sm:h-5 mr-1.5 flex-shrink-0" />
                  <span className="font-semibold text-slate-800 dark:text-slate-200 truncate max-w-[150px] sm:max-w-[400px]">
                    {currentFolder ? currentFolder.name : "Select a folder"}
                  </span>

                </div>
              </div>

              {/* Action Buttons */}
              <div className="flex items-center gap-2 sm:gap-3 w-full md:w-auto justify-end">
                <Button
                  onClick={() => ensureFolderAndExecute(() => setShowUploadModal(true))}
                  title="Upload File"
                  className="px-3"
                >
                  <Upload className="w-4 h-4 md:mr-2" />
                  <span className="hidden md:inline">Upload</span>
                </Button>
                <Button
                  onClick={() => ensureFolderAndExecute(() => setShowDrivePicker(true))}
                  variant="secondary"
                  title="Import from Google Drive"
                  className="px-3"
                >
                  <div className="flex items-center justify-center gap-1.5">
                    <img src="/drive.ico" alt="Drive" className="w-4 h-4 object-contain" />
                    <span className="hidden md:inline">Drive</span>
                  </div>
                </Button>
                {selectedDocumentIds.size > 0 && (
                  <Button
                    onClick={handleDeleteSelectedDocuments}
                    variant="danger"
                    disabled={isDeletingSelected}
                    title="Delete Selected"
                    className="px-3"
                  >
                    <Trash2 className="w-4 h-4 md:mr-2" />
                    <span className="hidden md:inline">
                      {isDeletingSelected ? "Deleting..." : `Delete (${selectedDocumentIds.size})`}
                    </span>
                  </Button>
                )}
                <Button
                  onClick={handleDeleteAllDocuments}
                  variant="danger"
                  disabled={documents.length === 0}
                  title="Clear All Documents"
                  className="px-3 ml-auto md:ml-0"
                >
                  <Trash2 className="w-4 h-4 md:mr-2" />
                  <span className="hidden md:inline">Clear</span>
                </Button>
                <div className="h-6 w-px bg-slate-200 dark:bg-slate-700 hidden md:block ml-1 mr-1"></div>
                <button
                  onClick={() => setShowSettingsModal(true)}
                  className="p-1.5 text-slate-500 hover:text-slate-800 hover:bg-slate-100 rounded-lg dark:text-slate-400 dark:hover:bg-slate-700 transition-colors"
                  title="Processing Settings"
                >
                  <Settings className="w-5 h-5" />
                </button>
              </div>
            </div>

            <div className="flex-1 overflow-y-auto w-full p-4 md:p-6 bg-slate-50/50 dark:bg-slate-900/50">
              {/* Document List */}
              <div className="bg-white dark:bg-slate-800 rounded-lg shadow-sm">
                {currentFolder ? (
                  <DocumentList
                    documents={documents}
                    loading={loading}
                    onDelete={handleDeleteDocument}
                    onView={handleViewDocument}
                    onShowMeta={handleViewMeta}
                    onShowError={handleShowError}
                    onReprocess={handleReprocessDocument}
                    selectedDocumentIds={selectedDocumentIds}
                    onToggleSelect={handleToggleSelect}
                    onSelectRange={handleSelectRange}
                    onToggleSelectAll={handleToggleSelectAll}
                  />
                ) : (
                  <div className="flex flex-col items-center justify-center py-20 text-slate-400">
                     <Folder className="w-16 h-16 mb-4 opacity-20" />
                     <p className="font-medium text-slate-500">No folder active</p>
                     <p className="text-sm mt-1">Create a folder with the "New Folder" button to start adding documents.</p>
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>

        {/* Modals */}
        <Modal
          isOpen={showUploadModal}
          onClose={handleUploadModalClose}
          title="Document Upload"
        >
          <div className="p-4">
            <DocumentUploader
              onUploadComplete={handleUploadComplete}
              folderId={currentFolder?.id || null}
              googleDriveFiles={googleDriveFiles}
              onClearGoogleDriveFiles={() => setGoogleDriveFiles([])}
            />
            <div className="mt-4 flex justify-end">
              <Button
                variant="secondary"
                onClick={handleUploadModalClose}
              >
                Close
              </Button>
            </div>
          </div>
        </Modal>

        <DocumentSettingsModal
          isOpen={showSettingsModal}
          onClose={() => setShowSettingsModal(false)}
        />



        {showViewerModal && selectedDocument && (
          <div className="fixed inset-0 z-50 bg-slate-900/30 flex items-center justify-center p-4">
            <div className="w-full h-full max-w-[95vw] max-h-[95vh]">
              <DocumentViewer
                documentId={selectedDocument.id}
                documentName={selectedDocument.filename}
                onClose={() => setShowViewerModal(false)}
              />
            </div>
          </div>
        )}

        <Modal
          isOpen={showCreateFolderModal}
          onClose={() => setShowCreateFolderModal(false)}
          title="New Folder"
        >
          <div className="p-4 space-y-4">
            <Input
              label="Folder Name"
              value={newFolderName}
              onChange={(e) => setNewFolderName(e.target.value)}
              placeholder="e.g. Contracts, Finance..."
              autoFocus
            />
            <div className="flex justify-end gap-3 mt-4">
              <Button
                variant="secondary"
                onClick={() => setShowCreateFolderModal(false)}
              >
                Cancel
              </Button>
              <Button
                onClick={handleCreateFolder}
                disabled={!newFolderName.trim() || creatingFolder}
              >
                Create
              </Button>
            </div>
          </div>
        </Modal>

        <Modal
          isOpen={showMetaModal}
          onClose={() => setShowMetaModal(false)}
          title="Extract Metadata"
        >
          <div className="p-4 text-sm">
            {selectedDocument?.processing_meta ? (
              (() => {
                try {
                  const meta = JSON.parse(selectedDocument.processing_meta);

                  const stageLabels: Record<string, string> = {
                    extraction: "📄 Text Extraction",
                    ingestion: "🧠 Embedding and Entity Extraction",
                  };

                  return (
                    <div className="space-y-2">
                      {/* Live timer for in-progress stage */}
                      {meta._current_stage && meta._stage_started_at && selectedDocument.status === "processing" && (
                        <div className="bg-blue-50 dark:bg-blue-900/20 border border-blue-200 dark:border-blue-800 rounded-lg p-3 mb-3">
                          <div className="flex items-center gap-2 text-blue-700 dark:text-blue-300 text-sm font-medium">
                            <span className="animate-spin inline-block w-4 h-4 border-2 border-blue-400 border-t-transparent rounded-full"></span>
                            {stageLabels[meta._current_stage] || meta._current_stage}
                          </div>
                          <LiveTimer startedAt={meta._stage_started_at} />
                        </div>
                      )}

                      {/* Failed at indicator */}
                      {meta._failed_at && (
                        <div className="bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-lg p-3 mb-3">
                          <span className="text-red-600 dark:text-red-400 text-sm">
                            ? Failed after {meta._failed_at.toFixed(1)}s
                          </span>
                        </div>
                      )}

                      {meta.total !== undefined && (
                        <div className="flex justify-between border-b border-slate-100 pb-2">
                          <span className="text-slate-500">Total Time:</span>
                          <span className="font-mono text-slate-700 dark:text-slate-300">
                            {meta.total?.toFixed(2)}s
                          </span>
                        </div>
                      )}
                      <div className="flex justify-between border-b border-slate-100 pb-2">
                        <span className="text-slate-500">
                          Extraction (PDF/Txt):
                        </span>
                        <span className="font-mono text-slate-700 dark:text-slate-300">
                          {meta.extraction !== undefined ? `${meta.extraction.toFixed(2)}s` : "-"}
                        </span>
                      </div>
                      <div className="flex justify-between border-b border-slate-100 pb-2">
                        <span className="text-slate-500">Extraction (LLM):</span>
                        <span className="font-mono text-slate-700 dark:text-slate-300">
                          {meta.llm_extraction !== undefined ? `${meta.llm_extraction.toFixed(2)}s` : "-"}
                        </span>
                      </div>
                      <div className="flex justify-between border-b border-slate-100 pb-2">
                        <span className="text-slate-500">Vectoring:</span>
                        <span className="font-mono text-slate-700 dark:text-slate-300">
                          {meta.vectorization !== undefined ? `${meta.vectorization.toFixed(2)}s` : "-"}
                        </span>
                      </div>
                      <div className="flex justify-between border-b border-slate-100 pb-2">
                        <span className="text-slate-500">
                          Embedding Model:
                        </span>
                        <span
                          className="font-mono text-slate-700 dark:text-slate-300 text-xs truncate max-w-[150px] text-right"
                          title={meta.embedding_model}
                        >
                          {meta.embedding_model || "N/A"}
                        </span>
                      </div>
                      <div className="flex justify-between border-b border-slate-100 pb-2">
                        <span className="text-slate-500">Chunk Size (tokens):</span>
                        <span className="font-mono text-slate-700 dark:text-slate-300">
                          {meta.chunk_token_size ?? "N/A"}
                        </span>
                      </div>
                      <div className="flex justify-between border-b border-slate-100 pb-2">
                        <span className="text-slate-500">Chunk Overlap:</span>
                        <span className="font-mono text-slate-700 dark:text-slate-300">
                          {meta.chunk_overlap_token_size ?? "N/A"}
                        </span>
                      </div>
                      <div className="flex justify-between border-b border-slate-100 pb-2">
                        <span className="text-slate-500">Minimum Chunk:</span>
                        <span className="font-mono text-slate-700 dark:text-slate-300">
                          {meta.chunk_min_token_size ?? "N/A"}
                        </span>
                      </div>
                      <div className="flex justify-between border-b border-slate-100 pb-2">
                        <span className="text-slate-500">
                          Model Extraction (LLM):
                        </span>
                        <span
                          className="font-mono text-slate-700 dark:text-slate-300 text-xs truncate max-w-[150px] text-right"
                          title={meta.llm_model}
                        >
                          {meta.llm_model || "N/A"}
                        </span>
                      </div>
                      <div className="flex justify-between border-b border-slate-100 pb-2">
                        <span className="text-slate-500">Extracted entities:</span>
                        <span className="font-mono text-slate-700 dark:text-slate-300">
                          {meta.extracted_entities !== undefined ? meta.extracted_entities : "-"}
                        </span>
                      </div>
                      <div className="flex justify-between border-b border-slate-100 pb-2">
                        <span className="text-slate-500">Extracted Relationships:</span>
                        <span className="font-mono text-slate-700 dark:text-slate-300">
                          {meta.extracted_relations !== undefined ? meta.extracted_relations : "-"}
                        </span>
                      </div>
                      <div className="flex justify-between border-b border-slate-100 pb-2">
                        <span className="text-slate-500">Vectorized Chunks:</span>
                        <span className="font-mono text-slate-700 dark:text-slate-300">
                          {meta.vector_chunks !== undefined ? meta.vector_chunks : "-"}
                        </span>
                      </div>
                      <div className="flex justify-between border-b border-slate-100 pb-2">
                        <span className="text-slate-500">Method:</span>
                        <span className="font-mono text-slate-700 dark:text-slate-300">
                          {meta.extraction_method || "N/A"}
                        </span>
                      </div>
                      <div className="flex justify-between pt-2">
                        <span className="text-slate-500">Images:</span>
                        <span className="font-mono text-slate-700 dark:text-slate-300">
                          {meta.image_count || 0}
                        </span>
                      </div>
                    </div>
                  );
                } catch (e) {
                  return <p>Error reading metadata.</p>;
                }
              })()
            ) : (
              <p className="text-slate-500 italic">
                In the available methadata.
              </p>
            )}
            <div className="mt-6 flex justify-end">
              <Button onClick={() => setShowMetaModal(false)}>Close</Button>
            </div>
          </div>
        </Modal>

        {/* Error Details Modal */}
        <Modal
          isOpen={showErrorModal}
          onClose={() => setShowErrorModal(false)}
          title="Error Details"
        >
          <div className="p-4">
            {selectedDocument && (
              <div className="space-y-4">
                <div className="flex items-center gap-2 text-red-600 dark:text-red-400">
                  <AlertTriangle className="w-5 h-5 shrink-0" />
                  <span className="font-medium">Failed to parse document</span>
                </div>
                <div className="text-sm text-slate-500 dark:text-slate-400">
                  <span className="font-medium text-slate-700 dark:text-slate-200">File:</span>{' '}
                  {selectedDocument.filename}
                </div>
                <div className="bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-lg p-4 max-h-80 overflow-auto">
                  <pre className="text-sm text-red-700 dark:text-red-300 whitespace-pre-wrap break-words font-mono">
                    {selectedDocument.error_message || 'In the details error available.'}
                  </pre>
                </div>
              </div>
            )}
            <div className="mt-6 flex justify-end">
              <Button onClick={() => setShowErrorModal(false)}>Close</Button>
            </div>
          </div>
        </Modal>

        <GoogleDrivePicker
          isOpen={showDrivePicker}
          onClose={() => setShowDrivePicker(false)}
          onSelect={async (files: any[]) => {
            // Instead of importing directly, we pass them to the DocumentUploader
            setGoogleDriveFiles(files);
            setShowDrivePicker(false);
            setShowUploadModal(true);
          }}
        />
      </div>
    </div>
  );
};

export default DocumentsPage;
// trigger hot-reload
