import React, { useState, useEffect, useRef } from "react";
import { Document, Page, pdfjs } from "react-pdf";
import ReactMarkdown from "react-markdown";
import rehypeRaw from "rehype-raw";
import remarkBreaks from "remark-breaks";
import {
  Loader2,
  ZoomIn,
  ZoomOut,
  ChevronLeft,
  ChevronRight,
  Lock,
  Unlock,
  X,
} from "lucide-react";
import { documentAPI } from "../../services/api";
import "react-pdf/dist/Page/AnnotationLayer.css";
import "react-pdf/dist/Page/TextLayer.css";

// Configure PDF.js worker
// Using a specific version to avoid mismatch. The API reports 5.4.296.
pdfjs.GlobalWorkerOptions.workerSrc = `https://unpkg.com/pdfjs-dist@5.4.296/build/pdf.worker.min.mjs`;

const MarkdownFitRenderer: React.FC<{
  processed: string;
  markdownScale: number;
  isPdf: boolean;
}> = ({ processed, markdownScale, isPdf }) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const [fontSize, setFontSize] = useState(markdownScale);

  React.useLayoutEffect(() => {
    setFontSize(markdownScale);
  }, [processed, markdownScale]);

  React.useLayoutEffect(() => {
    if (!isPdf) return;

    const container = containerRef.current;
    if (!container) return;
    const parent = container.parentElement;
    if (!parent) return;

    const parentStyle = window.getComputedStyle(parent);
    const parentContentHeight = parent.clientHeight 
      - parseFloat(parentStyle.paddingTop || "0") 
      - parseFloat(parentStyle.paddingBottom || "0");
      
    const containerHeight = container.offsetHeight;

    if (containerHeight > parentContentHeight + 5 && fontSize > 0.4) {
      setFontSize(prev => prev * 0.95);
    }
  }, [fontSize, processed, markdownScale, isPdf]);

  return (
    <div
      ref={containerRef}
      className="prose prose-sm dark:prose-invert prose-headings:text-center prose-img:mx-auto prose-p:indent-8 prose-p:text-justify prose-p:my-1 mx-auto w-full max-w-none origin-top-left prose-pre:my-1 prose-pre:p-3 prose-pre:leading-tight [&_pre_br]:hidden"
      style={{
        fontSize: `${fontSize}em`,
        lineHeight: 1.6,
      }}
    >
      <ReactMarkdown
        rehypePlugins={[rehypeRaw]}
        remarkPlugins={[remarkBreaks]}
      >
        {processed}
      </ReactMarkdown>
    </div>
  );
};

interface DocumentViewerProps {
  documentId: string;
  onClose: () => void;
  initialPage?: number;
  highlightLines?: string;
  highlightText?: string;
  className?: string;
  documentName?: string;
}

const DocumentViewer: React.FC<DocumentViewerProps> = ({
  documentId,
  onClose,
  initialPage,
  highlightLines,
  highlightText,
  className,
  documentName,
}) => {
  const [pdfFile, setPdfFile] = useState<string | null>(null);
  const [isPdf, setIsPdf] = useState<boolean>(true);
  const [markdownText, setMarkdownText] = useState("");
  const [numPages, setNumPages] = useState<number | null>(null);
  const [pageNumber, setPageNumber] = useState(initialPage || 1);
  const [pdfScale, setPdfScale] = useState(0.9);
  const [markdownScale, setMarkdownScale] = useState(0.9);
  const [isSynced, setIsSynced] = useState(true);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [pageHeights, setPageHeights] = useState<Record<number, number>>({});

  const [pdfError, setPdfError] = useState<string | null>(null);

  const [highlightColor, setHighlightColor] = useState<
    "yellow" | "blue" | "green"
  >(() => {
    if (typeof window !== "undefined") {
      return (
        (localStorage.getItem("pathrag_highlight_color") as any) || "yellow"
      );
    }
    return "yellow";
  });
  const [showPalette, setShowPalette] = useState(false);
  const [palettePos, setPalettePos] = useState({ top: 0, left: 0 });

  const highlightColorMap = {
    yellow: "bg-yellow-200 dark:bg-yellow-900/50",
    blue: "bg-blue-200 dark:bg-blue-900/50",
    green: "bg-green-200 dark:bg-green-900/50",
  };

  useEffect(() => {
    const handleColorChange = () => {
      setHighlightColor(
        (localStorage.getItem("pathrag_highlight_color") as any) || "yellow",
      );
    };
    window.addEventListener(
      "pathrag_highlight_color_changed",
      handleColorChange,
    );
    return () =>
      window.removeEventListener(
        "pathrag_highlight_color_changed",
        handleColorChange,
      );
  }, []);

  const markdownRef = useRef<HTMLDivElement>(null);
  const pdfContainerRef = useRef<HTMLDivElement>(null);
  const pdfUrlRef = useRef<string | null>(null);
  const scrollLockRef = useRef<"pdf" | "markdown" | "manual" | null>(null);
  const scrollTimeoutRef = useRef<NodeJS.Timeout | null>(null);

  // Calculate highlight ranges by text matching (clones sidebar approach).
  // We clean BOTH the chunk text AND the full document text before comparing,
  // then map the match position back to original document line numbers.
  const highlightRanges = React.useMemo(() => {
    console.log("[DocumentViewer] Calculating highlight ranges...", {
      highlightText: highlightText?.substring(0, 80),
      highlightLines,
      markdownTextLen: markdownText?.length,
      initialPage,
    });

    // ── Helper: build cleaned doc + char→line map ──
    const buildCleanMap = (raw: string) => {
      const rawLines = raw.split("\n");
      const cleanedParts: string[] = [];
      const lineMap: number[] = []; // lineMap[charIdx] = originalLineNum (1-based)

      let lastLineNum = 0;
      for (let i = 0; i < rawLines.length; i++) {
        const lineMatch = rawLines[i].match(/\[(?:L|ln:?)?\s*(\d+)\s*\]/i);
        const originalLineNum = lineMatch ? parseInt(lineMatch[1], 10) : lastLineNum + 1;
        lastLineNum = originalLineNum;
        const cleanedLine = rawLines[i]
          .replace(/\[(?:L|ln:?)?\s*\d+\s*\]/gi, "")
          .replace(/<!--[\s\S]*?-->/g, "")
          .replace(/<[^>]*>/g, "");

        for (let c = 0; c < cleanedLine.length; c++) {
          lineMap.push(originalLineNum);
        }
        if (i < rawLines.length - 1) {
          lineMap.push(originalLineNum); // newline char
          cleanedParts.push(cleanedLine + "\n");
        } else {
          cleanedParts.push(cleanedLine);
        }
      }
      return { cleanedText: cleanedParts.join(""), lineMap };
    };

    // ── Helper: build page→lineRange map from raw text ──
    const buildPageLineMap = (raw: string): Map<number, { startLine: number; endLine: number }> => {
      const pageMap = new Map<number, { startLine: number; endLine: number }>();
      const rawLines = raw.split("\n");
      const pageRegex = /(?:#|<!--)\s*Page\s+(\d+)\s*(?:-->)?/i;
      let lastLineNum = 0;
      let currentPage = 0;

      for (let i = 0; i < rawLines.length; i++) {
        const lineMatch = rawLines[i].match(/\[(?:L|ln:?)?\s*(\d+)\s*\]/i);
        const lineNum = lineMatch ? parseInt(lineMatch[1], 10) : lastLineNum + 1;
        lastLineNum = lineNum;

        const pageMatch = pageRegex.exec(rawLines[i]);
        if (pageMatch) {
          if (currentPage > 0 && pageMap.has(currentPage)) {
            pageMap.get(currentPage)!.endLine = lineNum - 1;
          }
          currentPage = parseInt(pageMatch[1], 10);
          pageMap.set(currentPage, { startLine: lineNum, endLine: Infinity });
        }
      }
      if (currentPage > 0 && pageMap.has(currentPage)) {
        pageMap.get(currentPage)!.endLine = lastLineNum;
      }
      return pageMap;
    };

    // ── Priority 1: Line numbers ──
    if (highlightLines) {
      const parts = highlightLines.replace(/[\[\]]/g, "").split(/[,;]/);
      const ranges: { start: number; end: number }[] = [];
      parts.forEach((p) => {
        const trim = p.trim();
        if (trim.includes("-")) {
          const [s, e] = trim.split("-").map(Number);
          if (!isNaN(s) && !isNaN(e) && (s !== 0 || e !== 0)) ranges.push({ start: s, end: e });
        } else {
          const n = Number(trim);
          if (!isNaN(n) && n !== 0) ranges.push({ start: n, end: n });
        }
      });
      if (ranges.length > 0) {
        console.log("[DocumentViewer] Using line numbers:", ranges);
        return ranges;
      }
    }

    // ── Priority 2: Text matching (page-scoped) ──
    if (highlightText && markdownText) {
      try {
        const cleanChunk = highlightText
          .replace(/\[(?:L|ln:?)?\s*\d+\s*\]/gi, "")
          .replace(/<!--[\s\S]*?-->/g, "")
          .replace(/<[^>]*>/g, "")
          .trim();

        if (cleanChunk.length >= 5) {
          const { cleanedText: cleanDoc, lineMap } = buildCleanMap(markdownText);
          const chunkLines = cleanChunk.split(/\r?\n/).filter(l => l.trim());

          // Build page boundaries to prefer matches on the target page
          const pageLineMap = initialPage ? buildPageLineMap(markdownText) : null;
          const targetPageRange = initialPage && pageLineMap ? pageLineMap.get(initialPage) : null;

          // Helper: find ALL matches of a pattern in cleanDoc
          const findAllMatches = (pattern: string): { index: number; length: number }[] => {
            const matches: { index: number; length: number }[] = [];
            try {
              const regex = new RegExp(pattern, "gi");
              let m;
              while ((m = regex.exec(cleanDoc)) !== null) {
                matches.push({ index: m.index, length: m[0].length });
                // Avoid infinite loop on zero-length matches
                if (m[0].length === 0) regex.lastIndex++;
              }
            } catch { /* regex might fail with exotic chars */ }
            return matches;
          };

          // Helper: pick the best match (prefer one on target page)
          const pickBestMatch = (matches: { index: number; length: number }[]): { index: number; length: number } | null => {
            if (matches.length === 0) return null;
            if (matches.length === 1) return matches[0];
            if (targetPageRange) {
              // Prefer match whose start line falls within the target page
              const onPage = matches.find(m => {
                const line = lineMap[m.index] || 1;
                return line >= targetPageRange.startLine && line <= targetPageRange.endLine;
              });
              if (onPage) return onPage;
            }
            // Fallback: first match
            return matches[0];
          };

          // Step 1: Find the approximate region using progressive search
          let regionStartIdx = -1;
          for (let take = Math.min(10, chunkLines.length); take >= 1; take--) {
            const searchText = chunkLines.slice(0, take).join("\n").trim();
            if (searchText.length < 8) continue;

            const escaped = searchText.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
            const pattern = escaped.replace(/\s+/g, "[\\s]+");
            const allMatches = findAllMatches(pattern);
            const match = pickBestMatch(allMatches);

            if (match) {
              regionStartIdx = match.index;
              break;
            }
          }

          if (regionStartIdx >= 0) {
            // Step 2: Match each individual line within a window around the region
            const matchedLineNums = new Set<number>();
            const windowStart = Math.max(0, regionStartIdx - 500);
            const windowEnd = Math.min(cleanDoc.length, regionStartIdx + cleanChunk.length * 3 + 500);
            const windowText = cleanDoc.substring(windowStart, windowEnd);

            for (const line of chunkLines) {
              const trimmedLine = line.trim();
              if (trimmedLine.length < 3) continue;
              try {
                const lineEsc = trimmedLine.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
                const linePattern = lineEsc.replace(/\s+/g, "[\\s]+");
                const lineRegex = new RegExp(linePattern, "i");
                const lineMatch = lineRegex.exec(windowText);
                if (lineMatch) {
                  const charIdx = windowStart + lineMatch.index;
                  const lineNum = lineMap[charIdx] || 1;
                  matchedLineNums.add(lineNum);
                }
              } catch { /* skip exotic chars */ }
            }

            if (matchedLineNums.size > 0) {
              // Convert to ranges (merge only consecutive line numbers)
              const sortedLines = Array.from(matchedLineNums).sort((a, b) => a - b);
              const ranges: { start: number; end: number }[] = [];
              let rangeStart = sortedLines[0];
              let rangeEnd = sortedLines[0];
              for (let i = 1; i < sortedLines.length; i++) {
                if (sortedLines[i] === rangeEnd + 1) {
                  rangeEnd = sortedLines[i];
                } else {
                  ranges.push({ start: rangeStart, end: rangeEnd });
                  rangeStart = sortedLines[i];
                  rangeEnd = sortedLines[i];
                }
              }
              ranges.push({ start: rangeStart, end: rangeEnd });

              console.log(`[DocumentViewer] Per-line match SUCCESS: ${ranges.map(r => `${r.start}-${r.end}`).join(', ')} (${matchedLineNums.size} lines, page=${initialPage})`);
              return ranges;
            }
          }
          console.warn("[DocumentViewer] Text match FAILED for all attempts");
        }
      } catch (e) {
        console.error("[DocumentViewer] Error in text matching:", e);
      }
    }

    return [];
  }, [highlightLines, highlightText, markdownText, initialPage]);

  useEffect(() => {
    const fetchData = async () => {
      try {
        setLoading(true);
        setError(null);
        setPdfError(null);

        console.log(`Fetching content and extracted text for document: ${documentId}`);
        const [contentResponse, extractedResponse] = await Promise.all([
          documentAPI.getDocumentContent(documentId),
          documentAPI.getDocumentExtractedText(documentId)
        ]);

        const assumedIsPdf = documentName ? documentName.toLowerCase().endsWith('.pdf') : true;
        setIsPdf(assumedIsPdf);

        if (assumedIsPdf) {
          // Handle blob correctly
          const pdfBlob =
            contentResponse.data instanceof Blob
              ? contentResponse.data
              : new Blob([contentResponse.data], { type: "application/pdf" });

          if (pdfBlob.size === 0) {
            throw new Error("Received empty PDF file");
          }

          const pdfUrl = URL.createObjectURL(pdfBlob);
          pdfUrlRef.current = pdfUrl;
          setPdfFile(pdfUrl);
        }

        const rawContent =
          extractedResponse.data.content || "No content extracted.";
        setMarkdownText(rawContent);
      } catch (err: any) {
        console.error("Error loading document:", err);
        setError(
          "Failed to load document content. " +
          (err.response?.data?.detail || err.message || ""),
        );
      } finally {
        setLoading(false);
      }
    };

    if (documentId) fetchData();

    return () => {
      if (pdfUrlRef.current) URL.revokeObjectURL(pdfUrlRef.current);
      if (scrollTimeoutRef.current) clearTimeout(scrollTimeoutRef.current!);
    };
  }, [documentId, documentName]);

  // Initial scroll to page
  useEffect(() => {
    if (initialPage && !loading && numPages) {
      // Small delay to ensure rendering
      setTimeout(() => scrollToPage(initialPage), 500);
    }
  }, [initialPage, loading, numPages]);

  const onDocumentLoadSuccess = ({ numPages }: { numPages: number }) => {
    setNumPages(numPages);
    setPdfError(null);
  };

  const onDocumentLoadError = (err: Error) => {
    console.error("PDF Load Error:", err);
    setPdfError(err.message);
  };

  // Track dynamic PDF page heights
  useEffect(() => {
    if (!pdfContainerRef.current) return;

    const updateHeights = () => {
      const pages =
        pdfContainerRef.current?.querySelectorAll(".pdf-page-wrapper");
      if (!pages) return;

      const newHeights: Record<number, number> = {};
      let changed = false;

      pages.forEach((page) => {
        const pageNum = parseInt(page.getAttribute("data-page-number") || "0");
        if (pageNum > 0) {
          const height = page.getBoundingClientRect().height;
          // Only update if height changed by more than 1px to avoid infinite loops from subpixel rounding
          if (
            !pageHeights[pageNum] ||
            Math.abs(pageHeights[pageNum] - height) > 1
          ) {
            newHeights[pageNum] = height;
            changed = true;
          }
        }
      });

      if (changed) {
        setPageHeights((prev) => ({ ...prev, ...newHeights }));
      }
    };

    // Initial measurement
    updateHeights();

    // Observe resizes (e.g. from zoom changes)
    const observer = new ResizeObserver(() => {
      updateHeights();
    });

    const pages = pdfContainerRef.current.querySelectorAll(".pdf-page-wrapper");
    pages.forEach((page) => observer.observe(page));

    return () => observer.disconnect();
  }, [pdfScale, numPages, isSynced]);

  const scrollToPage = (page: number) => {
    setPageNumber(page);
    scrollLockRef.current = "manual";

    if (pdfContainerRef.current) {
      const pageElement = pdfContainerRef.current.querySelector(
        `[data-page-number="${page}"]`,
      );
      pageElement?.scrollIntoView({ behavior: "smooth", block: "start" });
    }

    if (isSynced && markdownRef.current) {
      const marker = markdownRef.current.querySelector(`#page-marker-${page}`);
      marker?.scrollIntoView({ behavior: "smooth", block: "start" });
    }

    if (scrollTimeoutRef.current) clearTimeout(scrollTimeoutRef.current);
    scrollTimeoutRef.current = setTimeout(() => {
      scrollLockRef.current = null;
    }, 1000);
  };

  const handlePdfScroll = (e: React.UIEvent<HTMLDivElement>) => {
    if (
      !isSynced ||
      scrollLockRef.current === "markdown" ||
      scrollLockRef.current === "manual"
    )
      return;

    scrollLockRef.current = "pdf";
    if (scrollTimeoutRef.current) clearTimeout(scrollTimeoutRef.current);
    scrollTimeoutRef.current = setTimeout(
      () => (scrollLockRef.current = null),
      150,
    );

    const container = e.currentTarget;

    // Update page number for UI
    const pages = container.querySelectorAll(".pdf-page-wrapper");
    let currentPage = pageNumber;
    let minDistance = Number.MAX_VALUE;

    pages.forEach((page) => {
      const rect = page.getBoundingClientRect();
      const containerRect = container.getBoundingClientRect();
      const distance = Math.abs(rect.top - containerRect.top);
      if (distance < minDistance) {
        minDistance = distance;
        currentPage = parseInt(page.getAttribute("data-page-number") || "1");
      }
    });

    if (currentPage !== pageNumber) {
      setPageNumber(currentPage);
    }

    // 1:1 Pixel-for-Pixel Scroll Sync
    if (markdownRef.current) {
      markdownRef.current.scrollTop = container.scrollTop;
    }
  };

  const handleMarkdownScroll = (e: React.UIEvent<HTMLDivElement>) => {
    if (
      !isSynced ||
      scrollLockRef.current === "pdf" ||
      scrollLockRef.current === "manual"
    )
      return;

    scrollLockRef.current = "markdown";
    if (scrollTimeoutRef.current) clearTimeout(scrollTimeoutRef.current);
    scrollTimeoutRef.current = setTimeout(
      () => (scrollLockRef.current = null),
      150,
    );

    const container = e.currentTarget;

    // Update page number for UI
    const markers = container.querySelectorAll(".page-marker");
    let currentPage = pageNumber;
    let minDistance = Number.MAX_VALUE;

    markers.forEach((marker) => {
      const rect = marker.getBoundingClientRect();
      const containerRect = container.getBoundingClientRect();
      const distance = Math.abs(rect.top - containerRect.top);
      if (distance < minDistance) {
        minDistance = distance;
        currentPage = parseInt(marker.getAttribute("data-page") || "1");
      }
    });

    if (currentPage !== pageNumber) {
      setPageNumber(currentPage);
    }

    // 1:1 Pixel-for-Pixel Scroll Sync
    if (pdfContainerRef.current) {
      pdfContainerRef.current.scrollTop = container.scrollTop;
    }
  };

  const [mobileActiveTab, setMobileActiveTab] = useState<"pdf" | "text">(
    "text",
  );

  const pageChunks = React.useMemo(() => {
    if (!markdownText) return [];
    const pageMarkerRegex = /(?:#|<!--)\s*Page\s+(\d+)\s*(?:-->)?/i;
    const allLinesOriginal = markdownText.split(/\r?\n/);

    let chunks: { pageNum: number; lines: { text: string; originalLineNum: number }[] }[] = [];
    let currentChunkObj = { pageNum: 0, lines: [] as { text: string; originalLineNum: number }[] };
    chunks.push(currentChunkObj);

    let hasPageMarkers = false;
    let lastLineNum = 0;

    allLinesOriginal.forEach((line) => {
      // Extract line number from [L:XX], [ln:XX], or [XX] markers if present
      const lineMatch = line.match(/\[(?:L|ln:?)?\s*(\d+)\s*\]/i);
      let originalLineNum = lineMatch ? parseInt(lineMatch[1], 10) : lastLineNum + 1;
      lastLineNum = originalLineNum;

      const match = pageMarkerRegex.exec(line);

      if (match) {
        hasPageMarkers = true;
        const beforeMarker = line.substring(0, match.index);
        if (beforeMarker.trim()) {
          currentChunkObj.lines.push({ text: beforeMarker, originalLineNum });
        }

        const pageNum = parseInt(match[1]);
        currentChunkObj = { pageNum, lines: [] };
        chunks.push(currentChunkObj);

        const afterMarker = line.substring(match.index + match[0].length);
        if (afterMarker.trim()) {
          currentChunkObj.lines.push({ text: afterMarker, originalLineNum });
        }
      } else {
        currentChunkObj.lines.push({ text: line, originalLineNum });
      }
    });

    if (!hasPageMarkers) {
      const totalPages = numPages || 1;
      chunks = [];
      const linesPerPage = Math.ceil(allLinesOriginal.length / totalPages);

      for (let p = 0; p < totalPages; p++) {
        const start = p * linesPerPage;
        const end = Math.min(start + linesPerPage, allLinesOriginal.length);
        const chunkLines = allLinesOriginal.slice(start, end).map((text, i) => ({
          text,
          originalLineNum: start + i + 1
        }));
        chunks.push({ pageNum: p + 1, lines: chunkLines });
      }
    }
    return chunks;
  }, [markdownText, numPages]);

  if (loading)
    return (
      <div className="flex justify-center items-center h-full">
        <Loader2 className="animate-spin text-blue-500 w-8 h-8" />
      </div>
    );
  if (error)
    return <div className="p-4 bg-red-50 text-red-600 rounded">{error}</div>;




  return (
    <div
      className={`flex flex-col h-full bg-white rounded-lg shadow-xl overflow-hidden border border-slate-200 dark:bg-slate-800 dark:border-slate-700 ${className || ""}`}
    >
      {/* Toolbar */}
      <div className="flex justify-between items-center p-3 bg-white border-b border-slate-200 dark:bg-slate-900 dark:border-slate-700 shadow-sm z-10">
        <div className="flex items-center gap-4">
          <h3 className="hidden sm:block font-semibold text-slate-700 dark:text-slate-200">
            {documentName ? `Compare Document - ${documentName}` : "Document Comparison"}
          </h3>

          {/* Mobile Tabs */}
          {isPdf && (
            <div className="flex md:hidden bg-slate-100 dark:bg-slate-800 p-1 rounded-md">
              <button
                onClick={() => setMobileActiveTab("pdf")}
                className={`px-3 py-1 text-sm font-medium rounded ${mobileActiveTab === "pdf" ? "bg-white dark:bg-slate-700 shadow-sm text-blue-600 dark:text-blue-400" : "text-slate-500 hover:text-slate-700 dark:text-slate-400"}`}
              >
                PDF
              </button>
              <button
                onClick={() => setMobileActiveTab("text")}
                className={`px-3 py-1 text-sm font-medium rounded ${mobileActiveTab === "text" ? "bg-white dark:bg-slate-700 shadow-sm text-blue-600 dark:text-blue-400" : "text-slate-500 hover:text-slate-700 dark:text-slate-400"}`}
              >
                Text
              </button>
            </div>
          )}

          {isPdf && (
            <button
              onClick={() => setIsSynced(!isSynced)}
              className={`hidden md:flex p-1.5 rounded transition-colors ${isSynced ? "bg-blue-100 text-blue-600 dark:bg-blue-900/50 dark:text-blue-400" : "text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800"}`}
              title={isSynced ? "Sync On" : "Sync Off"}
            >
              {isSynced ? (
                <Lock className="w-4 h-4" />
              ) : (
                <Unlock className="w-4 h-4" />
              )}
            </button>
          )}
          {isPdf && (
            <span className="hidden sm:inline text-sm text-slate-500">
              Page {pageNumber} / {numPages || "--"}
            </span>
          )}
        </div>

        <div className="flex items-center gap-2">
          {isPdf && (
            <>
              <span className="sm:hidden text-sm text-slate-500 mr-2">
                {pageNumber}/{numPages || "--"}
              </span>
              <button
                onClick={() => scrollToPage(pageNumber - 1)}
                disabled={pageNumber <= 1}
                className="p-1 text-slate-500 hover:bg-slate-100 rounded disabled:opacity-30"
              >
                <ChevronLeft className="w-5 h-5" />
              </button>
              <button
                onClick={() => scrollToPage(pageNumber + 1)}
                disabled={pageNumber >= (numPages || 1)}
                className="p-1 text-slate-500 hover:bg-slate-100 rounded disabled:opacity-30"
              >
                <ChevronRight className="w-5 h-5" />
              </button>
              <div className="w-px h-6 bg-slate-300 mx-2"></div>
            </>
          )}
          <button
            onClick={onClose}
            className="p-1 text-slate-500 hover:text-red-500 hover:bg-red-50 rounded"
          >
            <X className="w-5 h-5" />
          </button>
        </div>
      </div>

      <div className="flex flex-1 overflow-hidden">
        {/* PDF Panel */}
        {isPdf && (
          <div
            className={`flex-col border-r border-slate-200 dark:border-slate-700 min-w-0 flex-1 ${mobileActiveTab === "pdf" ? "flex" : "hidden md:flex"}`}
          >
            <div className="p-2 bg-slate-50 dark:bg-slate-800 border-b border-slate-200 dark:border-slate-700 flex justify-between items-center text-xs font-semibold text-slate-500 uppercase">
              <span>Original (PDF)</span>
              <div className="flex items-center gap-1">
                <button
                  onClick={() => setPdfScale((s) => Math.max(0.5, s - 0.1))}
                  className="p-1 hover:bg-slate-200 rounded"
                >
                  <ZoomOut className="w-3 h-3" />
                </button>
                <span>{Math.round(pdfScale * 100)}%</span>
                <button
                  onClick={() => setPdfScale((s) => Math.min(3.0, s + 0.1))}
                  className="p-1 hover:bg-slate-200 rounded"
                >
                  <ZoomIn className="w-3 h-3" />
                </button>
              </div>
            </div>
            <div
              className="flex-1 overflow-y-auto p-4 bg-slate-200/50 dark:bg-black/20"
              ref={pdfContainerRef}
              onScroll={handlePdfScroll}
            >
              <div className="flex flex-col items-center">
                {pdfError && (
                  <div className="m-4 p-4 bg-red-100 text-red-700 rounded-lg border border-red-200 text-sm">
                    <strong>Error while rendering PDF:</strong> {pdfError}
                    <p className="mt-2 text-xs">
                      This may occur if the file is corrupted or if
                      There's a problem with the viewer.
                    </p>
                  </div>
                )}
                <Document
                  file={pdfFile}
                  onLoadSuccess={onDocumentLoadSuccess}
                  onLoadError={onDocumentLoadError}
                  loading={<Loader2 className="animate-spin text-slate-400" />}
                  className="shadow-lg"
                >
                  {Array.from(new Array(numPages || 0), (el, index) => {
                    const pNum = index + 1;
                    const isVisible = Math.abs(pNum - pageNumber) <= 4;
                    return (
                      <div
                        key={`page_${pNum}`}
                        className="pdf-page-wrapper mb-4 last:mb-0"
                        data-page-number={pNum}
                        style={{ minHeight: pageHeights[pNum] ? `${pageHeights[pNum]}px` : `${Math.floor(pdfScale * 1.5 * 841)}px` }}
                      >
                        {isVisible ? (
                          <Page
                            pageNumber={pNum}
                            scale={pdfScale * 1.5}
                            renderTextLayer={false}
                            renderAnnotationLayer={false}
                            className="shadow-sm border border-slate-200"
                          />
                        ) : (
                          <div
                            className="w-full h-full bg-slate-100 dark:bg-slate-800 flex items-center justify-center text-slate-400 text-sm border border-slate-200 shadow-sm transition-opacity"
                            style={{ aspectRatio: '1 / 1.414', minHeight: pageHeights[pNum] ? `${pageHeights[pNum]}px` : `${Math.floor(pdfScale * 1.5 * 841)}px` }}
                          >
                            Page {pNum}
                          </div>
                        )}
                      </div>
                    )
                  })}
                </Document>
              </div>
            </div>
          </div>
        )}

        {/* Markdown Panel */}
        <div
          className={`flex-col min-w-0 bg-white dark:bg-slate-900 flex-1 ${!isPdf || mobileActiveTab === "text" ? "flex" : "hidden md:flex"}`}
        >
          <div className="p-2 bg-slate-50 dark:bg-slate-800 border-b border-slate-200 dark:border-slate-700 flex justify-between items-center text-xs font-semibold text-slate-500 uppercase">
            <span>Extracted Text</span>
            <div className="flex items-center gap-1">
              <button
                onClick={() => setMarkdownScale((s) => Math.max(0.5, s - 0.1))}
                className="p-1 hover:bg-slate-200 rounded"
              >
                <ZoomOut className="w-3 h-3" />
              </button>
              <span className="w-8 text-center">
                {Math.round(markdownScale * 100)}%
              </span>
              <button
                onClick={() => setMarkdownScale((s) => Math.min(2.0, s + 0.1))}
                className="p-1 hover:bg-slate-200 rounded"
              >
                <ZoomIn className="w-3 h-3" />
              </button>
            </div>
          </div>
          <div
            className="flex-1 overflow-y-auto p-4 bg-slate-200/50 dark:bg-black/20 relative"
            ref={markdownRef}
            onScroll={handleMarkdownScroll}
            onClick={(e) => {
              const target = e.target as HTMLElement;
              const markElement = target.closest("mark");
              if (markElement) {
                const containerRect = e.currentTarget.getBoundingClientRect();
                const markRect = markElement.getBoundingClientRect();
                setPalettePos({
                  top:
                    markRect.bottom -
                    containerRect.top +
                    e.currentTarget.scrollTop +
                    5,
                  left:
                    markRect.left -
                    containerRect.left +
                    e.currentTarget.scrollLeft,
                });
                setShowPalette(true);
              } else {
                setShowPalette(false);
              }
            }}
          >
            {showPalette && (
              <div
                className="absolute z-50 flex gap-2 p-2 bg-white dark:bg-slate-800 rounded-lg shadow-lg border border-slate-200 dark:border-slate-700"
                style={{ top: palettePos.top, left: palettePos.left }}
                onClick={(e) => e.stopPropagation()}
              >
                <button
                  onClick={() => {
                    setHighlightColor("yellow");
                    localStorage.setItem("pathrag_highlight_color", "yellow");
                    window.dispatchEvent(
                      new Event("pathrag_highlight_color_changed"),
                    );
                    setShowPalette(false);
                  }}
                  className={`w-6 h-6 rounded-full bg-yellow-400 border-2 ${highlightColor === "yellow" ? "border-slate-800 dark:border-white" : "border-transparent"}  transition-transform`}
                  title="Yellow"
                ></button>
                <button
                  onClick={() => {
                    setHighlightColor("blue");
                    localStorage.setItem("pathrag_highlight_color", "blue");
                    window.dispatchEvent(
                      new Event("pathrag_highlight_color_changed"),
                    );
                    setShowPalette(false);
                  }}
                  className={`w-6 h-6 rounded-full bg-blue-400 border-2 ${highlightColor === "blue" ? "border-slate-800 dark:border-white" : "border-transparent"}  transition-transform`}
                  title="Blue"
                ></button>
                <button
                  onClick={() => {
                    setHighlightColor("green");
                    localStorage.setItem("pathrag_highlight_color", "green");
                    window.dispatchEvent(
                      new Event("pathrag_highlight_color_changed"),
                    );
                    setShowPalette(false);
                  }}
                  className={`w-6 h-6 rounded-full bg-green-400 border-2 ${highlightColor === "green" ? "border-slate-800 dark:border-white" : "border-transparent"}  transition-transform`}
                  title="Green"
                ></button>
              </div>
            )}
            <div className="flex flex-col items-center custom-markdown-viewer w-full">
              {pageChunks.map((chunk, idx) => {
                let chunkLines = [...chunk.lines];
                // Trim leading/trailing empty lines
                while (chunkLines.length > 0 && chunkLines[0].text.trim() === "") chunkLines.shift();
                while (chunkLines.length > 0 && chunkLines[chunkLines.length - 1].text.trim() === "") chunkLines.pop();

                // Skip rendering completely empty chunks on page 0
                if (chunkLines.length === 0 && chunk.pageNum === 0) return null;

                const processed = chunkLines
                  .map(({ text: line, originalLineNum }) => {
                    const isHighlighted = highlightRanges.some(
                      (r) =>
                        originalLineNum >= r.start &&
                        originalLineNum <= r.end,
                    );
                    const currentHighlightClass =
                      highlightColorMap[highlightColor];

                    if (!isHighlighted) return line;

                    const blockMatch = line.match(/^(\s*(?:#+\s*|\* |\- |\+ |\d+\.\s*|> \s*)*)(.*)$/);
                    const prefix = blockMatch ? blockMatch[1] : '';
                    const content = blockMatch ? blockMatch[2] : line;

                    if (!content.trim()) return line;

                    // HTML tables: add direct class to <td>/<th>/<tr>
                    if (/<(table|tr|td|th|tbody|thead)[\s>]/i.test(content)) {
                      const modifiedContent = content.replace(
                        /<(td|th|tr)\b([^>]*)>/gi,
                        `<$1$2 class="${currentHighlightClass} pathrag-highlight text-slate-900 dark:text-slate-100 cursor-pointer">`
                      );
                      return `${prefix}${modifiedContent}`;
                    }

                    // Markdown tables: mark each cell individually
                    // to preserve the syntax `| cell | cell |`
                    if (/^\|/.test(content.trim()) && content.includes('|')) {
                      const highlighted = content.replace(
                        /(?<=\|)\s*([^|]+?)\s*(?=\|)/g,
                        (_, cellText) => {
                          const trimmed = cellText.trim();
                          if (!trimmed || /^[-:]+$/.test(trimmed)) return ` ${cellText} `;
                          return ` <mark class="${currentHighlightClass} rounded-sm px-0.5 cursor-pointer">${trimmed}</mark> `;
                        }
                      );
                      return `${prefix}${highlighted}`;
                    }

                    return `${prefix}<mark class="${currentHighlightClass} rounded-sm px-0.5 py-0.5 cursor-pointer">${content}</mark>`;
                  })
                  .join("\n");

                return (
                  <div
                    key={`page_${chunk.pageNum}_${idx}`}
                    className={`markdown-page-wrapper mb-4 last:mb-0 page-marker transition-transform transform-gpu shadow-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 ${!isPdf ? "w-full max-w-4xl min-h-screen !h-auto" : ""}`}
                    id={
                      chunk.pageNum > 0
                        ? `page-marker-${chunk.pageNum}`
                        : undefined
                    }
                    data-page={chunk.pageNum > 0 ? chunk.pageNum : undefined}
                    style={isPdf ? {
                      width: `${892 * markdownScale}px`,
                      height: pageHeights[chunk.pageNum]
                        ? `${pageHeights[chunk.pageNum]}px`
                        : `${Math.floor(pdfScale * 1.5 * 841)}px`,
                      paddingTop: `${60 * markdownScale}px`,
                      paddingRight: `${40 * markdownScale}px`,
                      paddingBottom: `${60 * markdownScale}px`,
                      paddingLeft: `${40 * markdownScale}px`,
                      overflow: "hidden",
                      boxSizing: "border-box",
                    } : {
                      padding: "2rem",
                      boxSizing: "border-box",
                    }}
                  >
                    <MarkdownFitRenderer 
                      processed={processed} 
                      markdownScale={markdownScale} 
                      isPdf={isPdf} 
                    />
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

export default DocumentViewer;
