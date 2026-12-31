# RAG record schema (pcs.rag.dataset.v1)

JSONL encodes one object per line; JSON encodes the same objects in an array.

| Field | Type | Meaning |
|---|---|---|
| id | string | SHA-256 chunk identifier, derived from algorithm revision, document and source spans |
| text | string | Display view (NFC), a starting point for embedding |
| raw_text | string | Exact source substrings joined by newline between spans |
| search_text | string | Folded search view; common Arabic/Persian character and digit variants normalized |
| search_relaxed | string | Additional removal of common Arabic vowel marks and ZWNJ-to-space conversion |
| metadata.schema | string | pcs.rag.dataset.v1 |
| metadata.snapshot_id | string | Versioned corpus snapshot |
| metadata.document_id | string | SHA-256 of source DOCX bytes |
| metadata.source_paths | array[string] | Relative input aliases |
| metadata.title, source_url | string / null | Catalog or fallback provenance |
| metadata.rights_status, release_allowed | string, boolean | User-provided metadata, not license verification |
| metadata.scope | string | body or notes scope |
| metadata.container_context | array | Table cell, textbox and host context |
| metadata.heading_contexts | array | Explicit heading paths when available |
| metadata.source_spans | array | paragraph_id, start inclusive, end exclusive in Python Unicode codepoints |
| metadata.paragraph_note_refs | array | Paragraph-level note references, not exact slice positions |
| metadata.paragraph_legacy_symbol_count | integer | Unmapped symbol records in contributing paragraphs |
| metadata.word_count | integer | Whitespace-delimited words |
| metadata.chunk_config | object | strategy, max_words, overlap_words_cap |

Retrieve the paragraph by paragraph_id from corpus.sqlite3 or paragraphs.jsonl and slice raw_text[start:end] to reconstruct the chunk. Source offsets are not page coordinates or byte offsets. The full normalized document (including segment metadata) is retained in the SQLite documents table. Header/footer passages are not indexed by default. The manifest records file hashes to detect accidental corruption; it is not a signed security boundary.

### Additive context metadata (1.2 candidate)

`metadata.context_links` has schema `pcs.context.v1`:

- `heading_paths`: ordered heading paragraph IDs, levels, and list of chunk IDs for each heading.
- `previous_chunk_id`, `next_chunk_id`: adjacent chunk IDs only within an identical heading/scope/container group, or null.
- `table_row_peer_chunk_ids`: other chunks in the same physical table row (not merged into the current passage).
- `note_targets`: paragraph-level note reference, target chunk IDs, and status indexed/no_indexed_text.
- `note_backlinks`: referring paragraph IDs, segment indices, source chunk IDs.

All chunk IDs refer to the same exported dataset. When a source paragraph is unindexed or has no materialized chunk, its ID list is empty. Notes and headings are not copied into text; context expansion is the consumer's choice. Links are structural, not inferred translations.
