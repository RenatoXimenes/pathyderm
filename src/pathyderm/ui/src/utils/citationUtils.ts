import { getCitationRegex, CITATION_STRIP_REGEX } from './citationConstants';

export interface ExtractedCitation {
    id: string;      // The raw ID found in the text (e.g., "DOC_123" or "1")
    index: number;   // Sequential 1-based index (1, 2, 3...)
    sourceId: string; // The ID to lookup in sources (often same as id)
    page?: string;
    lines?: string;
    filename?: string; // If embedded in the tag
}

const appendCandidate = (values: string[], value: unknown) => {
    if (value === null || value === undefined) return;
    const text = String(value).trim();
    if (!text || values.includes(text)) return;
    values.push(text);

    if (text.includes('::')) {
        const root = text.split('::', 1)[0].trim();
        if (root && !values.includes(root)) values.push(root);
        const safe = text.replace(/::/g, '_');
        if (safe && !values.includes(safe)) values.push(safe);
    }

    if (text.startsWith('doc-')) {
        const stripped = text.substring(4);
        if (stripped && !values.includes(stripped)) values.push(stripped);
        if (text.includes('_')) {
            const root = text.split('_', 1)[0].trim();
            if (root && !values.includes(root)) values.push(root);
        }
    }
};

export const getSourceIdentifiers = (source: any): string[] => {
    const values: string[] = [];
    appendCandidate(values, source?.citation_id);
    appendCandidate(values, source?.document_id);
    appendCandidate(values, source?.full_doc_id);
    appendCandidate(values, source?.doc_hash_id);
    appendCandidate(values, source?.chunk_id);
    appendCandidate(values, source?.parent_doc_id);
    appendCandidate(values, source?.original_uuid);
    appendCandidate(values, source?.id);
    return values;
};

const getCanonicalSourceIdentifiers = (source: any): string[] => {
    const values: string[] = [];
    appendCandidate(values, source?.citation_id);
    appendCandidate(values, source?.full_doc_id);
    appendCandidate(values, source?.doc_hash_id);
    appendCandidate(values, source?.chunk_id);
    appendCandidate(values, source?.parent_doc_id);
    appendCandidate(values, source?.original_uuid);
    appendCandidate(values, source?.id);
    return values;
};

export const getSourceDocumentId = (source: any): string | null => {
    const value = source?.document_id
        ?? source?.full_doc_id
        ?? source?.doc_hash_id
        ?? source?.parent_doc_id
        ?? source?.id;
    if (value === null || value === undefined) return null;
    const text = String(value).trim();
    return text || null;
};

export const resolveSourceByCitation = ({
    sources = [],
    citationKey,
    filename,
    page,
    lines,
}: {
    sources?: any[];
    citationKey?: string | number | null;
    filename?: string | null;
    page?: string | number | (string | number)[] | null;
    lines?: string | null;

}): { source: any | null; sourceIndex: number | null } => {
    if (!Array.isArray(sources) || sources.length === 0) {
        return { source: null, sourceIndex: null };
    }

    const lineMatch = (source: any, targetLines: string | null | undefined): boolean => {
        if (!targetLines || targetLines === '0-0') return true;
        const targetLineParts = targetLines.split('-').map(str => parseInt(str.trim(), 10)).filter(n => !isNaN(n));
        if (targetLineParts.length === 0) return true;
        
        const targetStart = targetLineParts[0];
        
        const sourceStart = source.start_line ?? source?.meta?.start_line;
        const sourceEnd = source.end_line ?? source?.meta?.end_line;
        
        if (sourceStart === undefined || sourceEnd === undefined) return true;
        
        return targetStart >= sourceStart && targetStart <= sourceEnd;
    };

    const key = citationKey === null || citationKey === undefined ? '' : String(citationKey).trim();
    const usesCanonicalCitationIds = sources.some(source => String(source?.citation_id || '').trim());
    
    let fallbackMatch: any = null;
    let fallbackIndex: number | null = null;
    
    if (key) {
        const keyCandidates: string[] = [];
        appendCandidate(keyCandidates, key);
        for (let i = 0; i < sources.length; i++) {
            const sourceIds = usesCanonicalCitationIds
                ? getCanonicalSourceIdentifiers(sources[i])
                : getSourceIdentifiers(sources[i]);
            if (keyCandidates.some(candidate => sourceIds.includes(candidate))) {
                if (!fallbackMatch) {
                    fallbackMatch = sources[i];
                    fallbackIndex = i;
                }
                if (lineMatch(sources[i], lines)) {
                    return { source: sources[i], sourceIndex: i };
                }
            }
        }
        if (fallbackMatch) {
            return { source: fallbackMatch, sourceIndex: fallbackIndex };
        }
    }

    const normalizePage = (p: any) => (p === null || p === undefined ? null : String(p).trim());
    const targetPage = normalizePage(Array.isArray(page) ? page[0] : page);
    if (!usesCanonicalCitationIds && filename && filename !== 'Unknown' && filename !== 'lookup') {
        let fallbackFileMatch: any = null;
        let fallbackFileIndex: number | null = null;
        
        for (let i = 0; i < sources.length; i++) {
            const item = sources[i];
            const itemFilename = item?.source_filename || item?.filename;
            if (itemFilename !== filename) continue;
            
            let pageMatches = false;
            if (!targetPage) {
                pageMatches = true;
            } else {
                const itemPages = item?.page_number;
                if (Array.isArray(itemPages)) {
                    pageMatches = itemPages.some((p: any) => normalizePage(p) === targetPage);
                } else {
                    pageMatches = normalizePage(itemPages) === targetPage;
                }
            }
            
            if (pageMatches) {
                if (!fallbackFileMatch) {
                    fallbackFileMatch = item;
                    fallbackFileIndex = i;
                }
                if (lineMatch(item, lines)) {
                    return { source: item, sourceIndex: i };
                }
            }
        }
        if (fallbackFileMatch) {
            return { source: fallbackFileMatch, sourceIndex: fallbackFileIndex };
        }
    }

    if (!usesCanonicalCitationIds && /^-?\d+$/.test(key)) {
        const numeric = Number(key);
        const oneBased = numeric - 1;
        if (oneBased >= 0 && oneBased < sources.length) {
            return { source: sources[oneBased], sourceIndex: oneBased };
        }
        if (numeric >= 0 && numeric < sources.length) {
            return { source: sources[numeric], sourceIndex: numeric };
        }
    }

    return { source: null, sourceIndex: null };
};

export const extractCitations = (text: string): ExtractedCitation[] => {
    if (!text) return [];

    const citations: ExtractedCitation[] = [];
    const citationMap = new Map<string, number>();
    let nextCitationIndex = 1;

    // Pattern 1: New format using unified regex
    const newFormatRegex = getCitationRegex();
    let match;
    while ((match = newFormatRegex.exec(text)) !== null) {
        const id = match[1];
        if (!citationMap.has(id)) {
            citationMap.set(id, nextCitationIndex++);
            citations.push({
                id: id,
                index: citationMap.get(id)!,
                sourceId: id,
                page: match[2] ? match[2].replace(/[\[\]\s:]/g, '') : undefined,
                lines: match[3] ? match[3].replace(/[L\s:]/g, '') : undefined
            });
        }
    }

    // Pattern 2: Legacy format [citation:ID|Source|Page|Lines]
    // Note: We might want to handle this if the new format loop didn't catch everything.
    // Ideally, the backend standardizes, but let's be robust.
    const legacyRegex = /\[citation:([^|]+)\|([^|]+)\|([^|]+)(?:\|((?:[^\]]|\[[^\]]*\])+))?\]/g;
    while ((match = legacyRegex.exec(text)) !== null) {
        const id = match[1];
        if (!citationMap.has(id)) {
            citationMap.set(id, nextCitationIndex++);
            citations.push({
                id: id,
                index: citationMap.get(id)!,
                sourceId: id,
                filename: match[2],
                page: match[3].replace(/:/g, ''),
                lines: match[4] ? match[4].replace(/:/g, '') : undefined
            });
        }
    }

    return citations;
};

export const stripCitations = (text: string): string => {
    if (!text) return "";
    let cleaned = text;

    // Pattern 1: New format using unified string replacement
    const newFormatRegex = CITATION_STRIP_REGEX;
    cleaned = cleaned.replace(newFormatRegex, (match, ...args) => {
        const id = args[0];
        if (/^\d+$/.test(id) || id.startsWith('doc-')) {
            return '';
        }
        return match;
    });

    // Pattern 2: Legacy format [citation:...]
    const legacyRegex = /\s*\[citation:[^\]]+\]/g;
    cleaned = cleaned.replace(legacyRegex, '');

    // Pattern 3: Simple numeric citations [1], [1, 2], [1, 2, 3] etc.
    const numericRegex = /\s*\[\s*\d+(?:\s*,\s*\d+)*\s*\]/g;
    cleaned = cleaned.replace(numericRegex, '');

    return cleaned.trim();
};


/**
 * Extracts a sentence or excerpt from the answer around a `[N]` quote marker
 * (or `[id_doc:...]`). Used by CitationSidebar as a highlight fallback
 * when LLM did not issue inline `[ln:N]` and start_line/end_line range
 * Chunk is bigger than ChatPage threshold.
 *
 * Strategy:
 * 1. Finds all citations in the text via getCitationRegex() + numerical `[N]`.
 * 2. If `instanceId` has been passed (numerical string), it takes Nth occurrence;
 *    If not, take the first one that matches `index`.
 * 3. Walk back to `.`/`!`/`?`/`\n` or start of text to find start of sentence.
 * 4. Walk forward to the next Bundary to find an end.
 * 5. Strip citations + line marks of the returned snippet.
 *
 * Returns `undefined` if you can't locate.
 */
export const extractCitationSnippet = (
    answerText: string,
    index: number | string,
    instanceId?: string
): string | undefined => {
    if (!answerText || index === undefined || index === null) return undefined;

    const indexStr = String(index);
    const targetInstance = instanceId !== undefined && instanceId !== null
        ? parseInt(String(instanceId), 10)
        : NaN;

    // Collect all relevant quote positions.
    // Match TANTO `[N]` quanto `[id_doc:...]`/lookup formats.
    type Hit = { start: number; end: number; matchedIndex: string };
    const hits: Hit[] = [];

    // Pattern 1: [id_doc:ID...] — gets ID
    const newFormatRegex = getCitationRegex();
    let m: RegExpExecArray | null;
    while ((m = newFormatRegex.exec(answerText)) !== null) {
        hits.push({ start: m.index, end: m.index + m[0].length, matchedIndex: m[1] });
    }

    // Pattern 2: Numeric [N] (not escaped, out of quote:...)
    const numRegex = /\[(\d+)\](?!\(citation)/g;
    while ((m = numRegex.exec(answerText)) !== null) {
        // Avoid double-count if already captured by newFormatRegex
        if (!hits.some(h => h.start === m!.index)) {
            hits.push({ start: m.index, end: m.index + m[0].length, matchedIndex: m[1] });
        }
    }

    if (hits.length === 0) return undefined;

    // Filter hits matching the index. If instanceId specific, get the Nth.
    const matching = hits.filter(h => h.matchedIndex === indexStr);
    if (matching.length === 0) {
        // Fallback: Takes the Nth hit GLOBAL if instanceId exists
        if (!isNaN(targetInstance) && hits[targetInstance]) {
            return extractAroundPosition(answerText, hits[targetInstance].start);
        }
        return undefined;
    }

    let chosen: Hit;
    if (!isNaN(targetInstance) && matching[targetInstance]) {
        chosen = matching[targetInstance];
    } else {
        chosen = matching[0]; // first occurrence
    }

    return extractAroundPosition(answerText, chosen.start);
};

/**
 * Helper: walk backward/forward from `pos` to sentencing union
 * (`.`, `!`, `?`, `\n`, or text borders). Returns clean snippet (without
 * quote marketers).
 */
const extractAroundPosition = (text: string, pos: number): string => {
    const SENTENCE_BOUNDARIES = /[.!?\n]/;
    const MAX_SNIPPET = 400; // chars max — avoids covering whole paragraph

    // Backward walk
    let start = pos;
    while (start > 0 && pos - start < MAX_SNIPPET) {
        const ch = text[start - 1];
        if (SENTENCE_BOUNDARIES.test(ch)) break;
        start--;
    }

    // Forward walk
    let end = pos;
    while (end < text.length && end - pos < MAX_SNIPPET) {
        const ch = text[end];
        if (SENTENCE_BOUNDARIES.test(ch)) {
            end++; // inclui o delimiter
            break;
        }
        end++;
    }

    let snippet = text.slice(start, end);

    // Strip quotes + line markers + html
    snippet = stripCitations(snippet);
    snippet = snippet.replace(/\[(?:L|ln):?\s*\d+(?:-\d+)?\s*\]/gi, '');
    snippet = snippet.replace(/<[^>]*>/g, '');
    snippet = snippet.trim();

    return snippet;
};
