import { getSourceDocumentId, getSourceIdentifiers, resolveSourceByCitation } from './citationUtils';

describe('citationUtils', () => {
  const sources = [
    {
      citation_id: '7',
      id: 7,
      document_id: 2352,
      full_doc_id: 'doc-2352::p3::c6',
      chunk_id: 'doc-2352::p3::c6',
      filename: 'contestacao.pdf',
      page_number: [3],
    },
    {
      citation_id: '11',
      id: 11,
      document_id: 2354,
      chunk_id: 'doc-2354::p45::c133',
      filename: 'contracheque.pdf',
      page_number: [45],
    },
  ];

  test('collects citation and alias identifiers', () => {
    expect(getSourceIdentifiers(sources[0])).toEqual(
      expect.arrayContaining(['7', '2352', 'doc-2352::p3::c6', 'doc-2352_p3_c6', 'doc-2352'])
    );
  });

  test('resolves sources by citation id and aliases', () => {
    expect(resolveSourceByCitation({ sources, citationKey: '7' }).sourceIndex).toBe(0);
    const legacySources = sources.map(({ citation_id, ...rest }) => rest);
    expect(resolveSourceByCitation({ sources: legacySources, citationKey: '2354' }).sourceIndex).toBe(1);
    expect(resolveSourceByCitation({ sources: legacySources, citationKey: 'doc-2352_1' }).sourceIndex).toBe(0);
    expect(resolveSourceByCitation({ sources: legacySources, citationKey: 'doc-2352_p3_c6' }).sourceIndex).toBe(0);
  });

  test('uses strict citation_id matching when canonical ids exist', () => {
    expect(resolveSourceByCitation({ sources, citationKey: '2352' }).sourceIndex).toBeNull();
    expect(resolveSourceByCitation({ sources, citationKey: '1' }).sourceIndex).toBeNull();
  });

  test('prefers canonical document id for document loading', () => {
    expect(getSourceDocumentId(sources[0])).toBe('2352');
  });
});
