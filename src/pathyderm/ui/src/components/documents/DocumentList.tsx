import React from "react";
import { Eye, Trash2, FileText, ArrowUpRight, AlertTriangle, RefreshCw, ArrowUp, ArrowDown, ArrowUpDown } from "lucide-react";
import { format } from "date-fns";

type SortColumn = "filename" | "content_type" | "file_size" | "page_count" | "uploaded_at" | "status" | null;
type SortDirection = "asc" | "desc";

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

const getPageCount = (doc: Document): number | null => {
  if (!doc.processing_meta) return null;
  try {
    const meta = JSON.parse(doc.processing_meta);
    return meta.page_count ?? null;
  } catch {
    return null;
  }
};

const isActivelyProcessing = (doc: Document): boolean => {
  if (doc.status.toLowerCase() !== 'processing') return false;
  if (!doc.processing_meta) return false;
  try {
    const meta = JSON.parse(doc.processing_meta);
    // It's only actively running if it has the stage markings
    return !!(meta._current_stage && meta._stage_started_at);
  } catch {
    return false;
  }
};

const getProgressData = (doc: Document): { percent: number; text: string; stage: string } | null => {
  if (doc.status.toLowerCase() !== 'processing' || !doc.processing_meta) return null;
  try {
    const meta = JSON.parse(doc.processing_meta);
    if (meta.progress_percent !== undefined) {
      return {
        percent: meta.progress_percent,
        text: meta.progress_text || `${meta.progress_percent}%`,
        stage: meta._current_stage || 'Processing'
      };
    }
    return null;
  } catch {
    return null;
  }
};

interface DocumentListProps {
  documents: Document[];
  loading: boolean;
  onDelete: (doc: Document) => void;
  onView: (doc: Document) => void;
  onShowMeta: (doc: Document) => void;
  onShowError: (doc: Document) => void;
  onReprocess: (doc: Document) => void;
  reprocessingIds?: Set<string>;
  selectedDocumentIds?: Set<string>;
  onToggleSelect?: (docId: string) => void;
  onSelectRange?: (docIds: string[], select: boolean) => void;
  onToggleSelectAll?: (selectAll: boolean) => void;
}

const DocumentList: React.FC<DocumentListProps> = ({
  documents,
  loading,
  onDelete,
  onView,
  onShowMeta,
  onShowError,
  onReprocess,
  reprocessingIds = new Set(),
  selectedDocumentIds = new Set(),
  onToggleSelect,
  onSelectRange,
  onToggleSelectAll,
}) => {
  const [lastSelectedIndex, setLastSelectedIndex] = React.useState<number | null>(null);
  const [sortColumn, setSortColumn] = React.useState<SortColumn>(() => {
    const saved = localStorage.getItem("pathrag_docs_sort_col");
    return (saved as SortColumn) || null;
  });
  const [sortDirection, setSortDirection] = React.useState<SortDirection>(() => {
    const saved = localStorage.getItem("pathrag_docs_sort_dir");
    return (saved as SortDirection) || "asc";
  });

  const handleSort = (column: SortColumn) => {
    let newCol: SortColumn = column;
    let newDir: SortDirection = "asc";

    if (sortColumn === column) {
      if (sortDirection === "asc") {
        newDir = "desc";
      } else {
        newCol = null;
        newDir = "asc";
      }
    }

    setSortColumn(newCol);
    setSortDirection(newDir);

    if (newCol) {
      localStorage.setItem("pathrag_docs_sort_col", newCol);
      localStorage.setItem("pathrag_docs_sort_dir", newDir);
    } else {
      localStorage.removeItem("pathrag_docs_sort_col");
      localStorage.removeItem("pathrag_docs_sort_dir");
    }
  };

  const sortedDocuments = React.useMemo(() => {
    if (!sortColumn) return documents;
    
    return [...documents].sort((a, b) => {
      let valA: any = a[sortColumn as keyof Document] || "";
      let valB: any = b[sortColumn as keyof Document] || "";
      
      if (sortColumn === "page_count") {
        valA = getPageCount(a) || 0;
        valB = getPageCount(b) || 0;
      }
      
      if (typeof valA === "string" && typeof valB === "string") {
        valA = valA.toLowerCase();
        valB = valB.toLowerCase();
      }
      
      if (valA < valB) return sortDirection === "asc" ? -1 : 1;
      if (valA > valB) return sortDirection === "asc" ? 1 : -1;
      return 0;
    });
  }, [documents, sortColumn, sortDirection]);

  const handleRowSelect = (index: number, docId: string, event: React.MouseEvent) => {
    if (event.shiftKey && lastSelectedIndex !== null && onSelectRange) {
      const start = Math.min(index, lastSelectedIndex);
      const end = Math.max(index, lastSelectedIndex);
      const rangeIds = sortedDocuments.slice(start, end + 1).map(d => d.id);
      const isTargetSelected = selectedDocumentIds?.has(docId);
      onSelectRange(rangeIds, !isTargetSelected);
    } else {
      if (onToggleSelect) {
        onToggleSelect(docId);
      }
    }
    setLastSelectedIndex(index);
  };

  const SortableHeader = ({
    column,
    label,
    align = "left",
  }: {
    column: SortColumn;
    label: string;
    align?: "left" | "center" | "right";
  }) => {
    let justifyCls = "justify-start";
    let textCls = "text-left";
    if (align === "center") {
      justifyCls = "justify-center";
      textCls = "text-center";
    } else if (align === "right") {
      justifyCls = "justify-end";
      textCls = "text-right";
    }

    return (
      <th
        className={`px-2 py-3 font-medium cursor-pointer hover:bg-slate-200/50 dark:hover:bg-slate-600/50 transition-colors select-none ${textCls}`}
        onClick={() => handleSort(column)}
      >
        <div className={`flex items-center gap-1.5 ${justifyCls}`}>
          {label}
          <div className="flex flex-col text-slate-400">
            {sortColumn !== column && (
              <ArrowUpDown className="w-3 h-3 opacity-50" />
            )}
            {sortColumn === column && sortDirection === "asc" && (
              <ArrowUp className="w-3 h-3 text-blue-600 dark:text-blue-400" />
            )}
            {sortColumn === column && sortDirection === "desc" && (
              <ArrowDown className="w-3 h-3 text-blue-600 dark:text-blue-400" />
            )}
          </div>
        </div>
      </th>
    );
  };

  const formatFileSize = (bytes: number) => {
    if (bytes === 0) return "0 Bytes";
    const k = 1024;
    const sizes = ["Bytes", "KB", "MB", "GB"];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + " " + sizes[i];
  };

  const statusColor = (status: string) => {
    switch (status.toLowerCase()) {
      case "processing":
        return "text-blue-600 bg-blue-100 dark:bg-blue-900/30 dark:text-blue-400";
      case "completed":
        return "text-green-600 bg-green-100 dark:bg-green-900/30 dark:text-green-400";
      case "failed":
        return "text-red-600 bg-red-100 dark:bg-red-900/30 dark:text-red-400";
      case "uploading":
        return "text-amber-600 bg-amber-100 dark:bg-amber-900/30 dark:text-amber-400";
      case "warning":
        return "text-yellow-800 bg-yellow-200 dark:bg-yellow-900/50 dark:text-yellow-400";
      default:
        return "text-slate-600 bg-slate-100 dark:bg-slate-800 dark:text-slate-400";
    }
  };

  if (loading) {
    return (
      <div className="w-full p-8 text-center text-slate-500 animate-pulse">
        Loading documents...
      </div>
    );
  }

  if (documents.length === 0) {
    return (
      <div className="w-full p-12 text-center border-2 border-dashed border-slate-200 rounded-lg dark:border-slate-700">
        <FileText className="w-12 h-12 mx-auto text-slate-300 mb-2" />
        <p className="text-slate-500 dark:text-slate-400">
          In the document found.
        </p>
      </div>
    );
  }

  return (
    <div className="w-full">
      {/* Mobile Card View */}
      <div className="grid grid-cols-1 gap-4 md:hidden">
        {sortedDocuments.map((doc, index) => {
          const isSelected = selectedDocumentIds.has(doc.id);
          const progressData = getProgressData(doc);
          
          return (
          <div
            key={doc.id}
            className={`p-4 rounded-lg flex flex-col gap-3 transition-all duration-300 relative overflow-hidden ${
              isActivelyProcessing(doc)
                ? 'bg-blue-50/30 dark:bg-blue-900/10 border-blue-200 dark:border-blue-500/30'
                : 'bg-white dark:bg-slate-800 border-slate-200 dark:border-slate-700 shadow-sm'
            } border`}
          >
            {/* Removed the background fill for Mobile View to keep it clean, or keep it subtle */}
            
            <div className="flex items-start justify-between gap-3 overflow-hidden relative z-10">
              <div className="flex items-start gap-2 overflow-hidden">
                {onToggleSelect && (
                  <input
                    type="checkbox"
                    checked={isSelected}
                    onChange={() => {}}
                    onClick={(e) => handleRowSelect(index, doc.id, e)}
                    className="mt-1.5 w-4 h-4 text-blue-600 rounded border-slate-200 dark:border-slate-600 focus:ring-accent-500/20 focus:border-accent-500 dark:focus:ring-blue-400 bg-white dark:bg-slate-700"
                  />
                )}
                <span className="text-xs font-mono text-slate-400 dark:text-slate-500 mt-1.5 shrink-0">
                  {index + 1}.
                </span>
                <div
                  className="font-medium text-slate-900 dark:text-slate-100 break-words line-clamp-2"
                  title={doc.filename}
                >
                  {doc.filename}
                </div>
              </div>
              <div className="flex items-center gap-1.5 shrink-0">
                  {doc.status.toLowerCase() === 'completed' ? (
                    <div className="w-2 h-2 rounded-full bg-green-500" />
                  ) : progressData ? (
                    <div className="flex flex-col w-32 gap-1 items-end">
                      <div className="flex justify-between w-full text-[10px] text-slate-500 dark:text-slate-400">
                        <span className="truncate max-w-[80px]" title={progressData.stage}>{progressData.stage}</span>
                        <span>{progressData.percent}%</span>
                      </div>
                      <div className="h-1.5 w-full bg-slate-100 dark:bg-slate-700 rounded-full overflow-hidden">
                        <div 
                          className="h-full bg-blue-500 transition-all duration-300"
                          style={{ width: `${progressData.percent}%` }}
                        />
                      </div>
                    </div>
                  ) : (
                    <span className={`text-[10px] px-2 py-0.5 rounded-full font-medium ${statusColor(doc.status)}`}>
                      {doc.status}
                    </span>
                  )}
                {doc.status === 'failed' && doc.error_message && (
                  <button
                    onClick={() => onShowError(doc)}
                    className="p-1 text-red-500 hover:bg-red-100 rounded-full dark:hover:bg-red-900/30 transition-colors"
                    title="View error details"
                  >
                    <AlertTriangle className="w-4 h-4" />
                  </button>
                )}
                {doc.status === 'warning' && doc.error_message && (
                  <button
                    onClick={() => onShowError(doc)}
                    className="p-1 text-yellow-600 hover:bg-yellow-100 rounded-full dark:hover:bg-yellow-900/30 transition-colors"
                    title="Warning: Processing limits exceeded"
                  >
                    <AlertTriangle className="w-4 h-4 text-yellow-500 fill-yellow-200 dark:fill-yellow-900/50" />
                  </button>
                )}
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-y-2 gap-x-4 text-xs text-slate-500 dark:text-slate-400">
              <span className="bg-slate-100 text-slate-600 px-2 py-0.5 rounded border border-slate-200 dark:bg-slate-700 dark:text-slate-300 dark:border-slate-600 font-mono">
                {doc.content_type.split("/").pop()}
              </span>
              <span className="font-mono">{formatFileSize(doc.file_size)}</span>
              {getPageCount(doc) !== null && (
                <span className="font-mono">{getPageCount(doc)} Page.</span>
              )}
              <span title={format(new Date(doc.uploaded_at), "dd/MM/yyyy HH:mm")}>
                {format(new Date(doc.uploaded_at), "dd/MM/yyyy")}
              </span>
            </div>

            <div className="mt-2 pt-3 border-t border-slate-100 dark:border-slate-700 flex items-center justify-end gap-2">
              <button
                onClick={() => onReprocess(doc)}
                disabled={reprocessingIds.has(doc.id)}
                className={`flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-md transition-colors ${
                  reprocessingIds.has(doc.id)
                    ? 'text-slate-400 bg-slate-100 border border-slate-200 cursor-not-allowed dark:bg-slate-800 dark:text-slate-500 dark:border-slate-700'
                    : 'text-violet-600 bg-violet-50 border border-violet-100 hover:bg-violet-100 dark:text-violet-400 dark:bg-violet-900/20 dark:border-violet-800/30 dark:hover:bg-violet-900/40'
                }`}
                title={reprocessingIds.has(doc.id) ? "Wait 60 seconds to try again" : "Reset Extraction"}
              >
                <RefreshCw className={`w-4 h-4 ${reprocessingIds.has(doc.id) ? 'animate-spin' : ''}`} /> 
              </button>
              <button
                onClick={() => onView(doc)}
                className="flex items-center gap-1.5 px-3 py-1.5 text-sm text-blue-600 bg-blue-50 border border-blue-100 hover:bg-blue-100 rounded-md dark:text-blue-400 dark:bg-blue-900/20 dark:border-blue-800/30 dark:hover:bg-blue-900/40 transition-colors"
                title="View"
              >
                <Eye className="w-4 h-4" /> View
              </button>
              <button
                onClick={() => onShowMeta(doc)}
                className="flex items-center gap-1.5 px-3 py-1.5 text-sm text-slate-600 bg-slate-50 border border-slate-200 hover:bg-slate-100 rounded-md dark:text-slate-300 dark:bg-slate-800 dark:border-slate-600 dark:hover:bg-slate-700 transition-colors"
                title="Metadados"
              >
                <ArrowUpRight className="w-4 h-4" /> Meta
              </button>
              <button
                onClick={() => onDelete(doc)}
                className="flex items-center gap-1.5 px-3 py-1.5 text-sm text-red-600 bg-red-50 border border-red-100 hover:bg-red-100 rounded-md dark:text-red-400 dark:bg-red-900/20 dark:border-red-800/30 dark:hover:bg-red-900/40 transition-colors"
                title="Delete"
              >
                <Trash2 className="w-4 h-4" />
              </button>
            </div>
          </div>
        )})}
      </div>

      {/* Desktop Table View */}
      <div className="hidden md:block rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 shadow-sm overflow-hidden">
        <table className="w-full text-sm text-left table-fixed">
          <colgroup>
            {onToggleSelectAll && <col className="w-8" />}
            <col className="w-9" />
            <col className="w-[180px]" />
            <col className="w-16" />
            <col className="w-20" />
            <col className="w-14" />
            <col className="w-24" />
            <col className="w-28" />
            <col className="w-[108px]" />
          </colgroup>
          <thead className="text-xs text-slate-500 uppercase bg-slate-50 dark:bg-slate-700/50 dark:text-slate-400">
            <tr>
              {onToggleSelectAll && (
                <th className="px-2 py-3 text-center">
                  <input
                    type="checkbox"
                    checked={documents.length > 0 && selectedDocumentIds.size === documents.length}
                    onChange={(e) => onToggleSelectAll(e.target.checked)}
                    className="w-4 h-4 text-blue-600 rounded border-slate-200 dark:border-slate-600 focus:ring-accent-500/20 focus:border-accent-500 dark:focus:ring-blue-400 bg-white dark:bg-slate-700"
                  />
                </th>
              )}
              <th className="px-2 py-3 font-medium text-center">#</th>
              <SortableHeader column="filename" label="File" />
              <SortableHeader column="content_type" label="Type" />
              <SortableHeader column="file_size" label="Size" align="right" />
              <SortableHeader column="page_count" label="Pages" align="center" />
              <SortableHeader column="uploaded_at" label="Date" />
              <SortableHeader column="status" label="Status" align="center" />
              <th className="px-2 py-3 font-medium text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-700">
            {sortedDocuments.map((doc, index) => {
              const isSelected = selectedDocumentIds.has(doc.id);
              const progressData = getProgressData(doc);
              return (
              <tr
                key={doc.id}
                className={`transition-all duration-300 relative ${isSelected ? 'bg-blue-50/50 dark:bg-blue-900/20' : ''} ${
                  isActivelyProcessing(doc)
                    ? 'bg-blue-50/40 dark:bg-blue-900/20'
                    : 'hover:bg-slate-50 dark:hover:bg-slate-700/30'
                }`}
              >
                {onToggleSelect && (
                  <td className="px-2 py-3 text-center">
                    <input
                      type="checkbox"
                      checked={isSelected}
                      onChange={() => {}}
                      onClick={(e) => handleRowSelect(index, doc.id, e)}
                      className="w-4 h-4 text-blue-600 rounded border-slate-200 dark:border-slate-600 focus:ring-accent-500/20 focus:border-accent-500 dark:focus:ring-blue-400 bg-white dark:bg-slate-700"
                    />
                  </td>
                )}
                <td className="px-2 py-3 text-slate-400 dark:text-slate-500 text-center text-xs font-mono">
                  {index + 1}
                </td>
                <td
                  className="px-2 py-3 font-medium text-slate-900 dark:text-slate-100 truncate relative z-10"
                  title={doc.filename}
                >
                  {doc.filename}
                </td>
                <td className="px-2 py-3 text-slate-500 dark:text-slate-400">
                  <span className="bg-slate-100 text-slate-600 text-[10px] px-1 py-0.5 rounded border border-slate-200 dark:bg-slate-700 dark:text-slate-300 dark:border-slate-600 font-mono truncate block">
                    {doc.content_type.split("/").pop()}
                  </span>
                </td>
                <td className="px-2 py-3 text-slate-500 dark:text-slate-400 text-right font-mono text-[11px] relative z-10 whitespace-nowrap">
                  {formatFileSize(doc.file_size)}
                </td>
                <td className="px-2 py-3 text-slate-500 dark:text-slate-400 text-center font-mono text-[11px]">
                  {getPageCount(doc) ?? "-"}
                </td>
                <td
                  className="px-2 py-3 text-slate-500 dark:text-slate-400 text-xs relative z-10 truncate"
                  title={format(new Date(doc.uploaded_at), "dd/MM/yyyy HH:mm")}
                >
                  {format(new Date(doc.uploaded_at), "dd/MM/yyyy")}
                </td>
                <td className="px-2 py-3 text-center relative z-10">
                  <div className="flex flex-col items-center justify-center w-full">
                     {doc.status.toLowerCase() === 'completed' ? (
                        <div 
                          className="w-2.5 h-2.5 rounded-full bg-green-500" 
                          title="completed" 
                        />
                     ) : progressData ? (
                        <div className="w-full flex flex-col gap-1 items-center">
                          <div className="flex justify-between w-full text-[10px] text-slate-500 dark:text-slate-400">
                            <span className="truncate max-w-[80px]" title={progressData.stage}>{progressData.stage}</span>
                            <span>{progressData.percent}%</span>
                          </div>
                          <div className="h-1.5 w-full bg-slate-200 dark:bg-slate-700 rounded-full overflow-hidden">
                            <div 
                              className="h-full bg-blue-500 transition-all duration-300"
                              style={{ width: `${progressData.percent}%` }}
                            />
                          </div>
                          {progressData.text !== `${progressData.percent}%` && (
                            <span className="text-[9px] text-slate-400 mt-0.5 truncate max-w-full" title={progressData.text}>
                              {progressData.text}
                            </span>
                          )}
                        </div>
                     ) : (
                        <span className={`text-[10px] px-2 py-0.5 rounded-full font-medium relative z-10 ${statusColor(doc.status)}`}>
                          {doc.status}
                        </span>
                     )}
                    {doc.status === 'failed' && doc.error_message && (
                      <button
                        onClick={() => onShowError(doc)}
                        className="p-1 text-red-500 hover:bg-red-100 rounded-full dark:hover:bg-red-900/30 transition-colors"
                        title="View error details"
                      >
                        <AlertTriangle className="w-4 h-4" />
                      </button>
                    )}
                    {doc.status === 'warning' && doc.error_message && (
                      <button
                        onClick={() => onShowError(doc)}
                        className="p-1 text-yellow-600 hover:bg-yellow-100 rounded-full dark:hover:bg-yellow-900/30 transition-colors"
                        title="Warning: Processing limits exceeded"
                      >
                        <AlertTriangle className="w-4 h-4 text-yellow-500 fill-yellow-200 dark:fill-yellow-900/50" />
                      </button>
                    )}
                  </div>
                </td>
                <td className="px-2 py-3 text-right">
                  <div className="flex items-center justify-end gap-1">
                    <button
                      onClick={() => onReprocess(doc)}
                      disabled={reprocessingIds.has(doc.id)}
                      className={`p-1.5 rounded transition-colors ${
                        reprocessingIds.has(doc.id)
                          ? 'text-slate-300 cursor-not-allowed dark:text-slate-600'
                          : 'text-violet-600 hover:bg-violet-50 dark:text-violet-400 dark:hover:bg-slate-700'
                      }`}
                      title={reprocessingIds.has(doc.id) ? "Wait 60 seconds to try again" : "Reset Extraction"}
                    >
                      <RefreshCw className={`w-4 h-4 ${reprocessingIds.has(doc.id) ? 'animate-spin' : ''}`} />
                    </button>
                    <button
                      onClick={() => onView(doc)}
                      className="p-1.5 text-blue-600 hover:bg-blue-50 rounded dark:text-blue-400 dark:hover:bg-slate-700 transition-colors"
                      title="View"
                    >
                      <Eye className="w-4 h-4" />
                    </button>
                    <button
                      onClick={() => onShowMeta(doc)}
                      className="p-1.5 text-slate-500 hover:bg-slate-100 rounded dark:text-slate-400 dark:hover:bg-slate-700 transition-colors"
                      title="Metadados"
                    >
                      <ArrowUpRight className="w-4 h-4" />
                    </button>
                    <button
                      onClick={() => onDelete(doc)}
                      className="p-1.5 text-red-500 hover:bg-red-50 rounded dark:text-red-400 dark:hover:bg-slate-700 transition-colors"
                      title="Delete"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>
                </td>
              </tr>
            )})}
          </tbody>
        </table>
      </div>
    </div>
  );
};

export default DocumentList;
