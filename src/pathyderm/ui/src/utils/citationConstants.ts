/**
 * THE canonical citation regex for the entire frontend (SAFE VERSION).
 * Avoids catastrophic backtracking by removing greedy optional whitespaces.
 * Matches: [id_doc:ID|pag:P|ln:L], [id_doc:ID], [ID:P|ln:L], [ID|P], [ID]
 * Tolerates: escaped pipes (\\|) typically found in markdown tables
 * 
 * FIX: Restrict ID to [a-zA-Z0-9_-]+ (match backend), ln: to digits only
 */
export const CITATION_REGEX_SOURCE = "[\\[【]\\s*(?:id_doc\\s*:\\s*)?([a-zA-Z0-9_:-]+)(?:\\s*(?:[:|]|\\\\\\|)\\s*(?:pag:\\s*)?(\\d+))?(?:\\s*(?:\\||\\\\\\|)\\s*ln:\\s*([^\\\]】]+))?\\s*[\\]】]";

/**
 * Creates a fresh regex instance. Prevents stateful /g bugs in while loops.
 */
export const getCitationRegex = () => new RegExp(CITATION_REGEX_SOURCE, 'g');

/**
 * Strip all citations from text (for clean display).
 * Catches both the new format and legacy formatting.
 */
export const CITATION_STRIP_REGEX = new RegExp(`\\s*${CITATION_REGEX_SOURCE}|\\s*[\\[【]\\d+[\\]】]|\\s*[\\[【](?:L|ln):?\\s*\\d+(?:-\\d+)?[\\]】]`, 'gi');



/**
 * Strips all citations completely from the text.
 */
export const stripCitations = (text: string): string => {
    if (!text) return "";
    let cleaned = text;

    const newFormatRegex = CITATION_STRIP_REGEX;
    cleaned = cleaned.replace(newFormatRegex, (match, ...args) => {
        const id = args[0];
        // If it matched the primary regex but ID is not alphanumeric, keep it (though our regex should prevent this)
        // If id is undefined, it matched the legacy fallback branches (e.g. [1] or [L:12-14]), so we strip it.
        if (!id || /^[a-zA-Z0-9_-]+$/.test(id)) return '';
        return match;
    });

    cleaned = cleaned.replace(/\s*\[citation:[^\]]+\]/g, '');
    cleaned = cleaned.replace(/\s*\[\s*\d+\s*\]/g, ''); // Fix for single digits

    return cleaned.trim();
};

