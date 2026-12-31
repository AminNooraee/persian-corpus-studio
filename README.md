# Persian Corpus Studio (PCS)

**An offline, provenance-preserving DOCX-to-RAG dataset pipeline for Persian and Arabic.**

Version: 1.2.0-rc.1 · Python 3.11+ · MIT (source code only) · [راهنمای فارسی](docs/README_FA.md)

PCS converts a folder of Word documents into a versioned SQLite/JSONL corpus and chunk-level JSON/JSONL datasets. It keeps raw text, structural relationships, normalized retrieval views, and source offsets together. It does not require an LLM, API key, vector database, or internet access after dependency installation.

## Quick start

From the repository root, on Windows PowerShell:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1
.\.venv\Scripts\python.exe examples\make_demo.py --output input
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\run.ps1
```

On Linux/macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -v
python examples/make_demo.py --output input
python pipeline.py --input input --workspace workspace
```

The demo generates an original artificial document; no external book is included. Replace the demo input with your own authorized DOCX files in a separate input folder.

## Use your own documents

Place Word files in a directory (recursive traversal) and choose a **separate, non-nested** workspace:

```bash
python pipeline.py --input /path/to/documents --workspace /path/to/pcs-workspace \
  --strategy paragraph --max-words 160 --overlap-words 24
```

Windows:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\run.ps1 -InputDirectory "D:\Books" -Workspace "D:\PCS_Workspace" -Strategy paragraph -MaxWords 160 -OverlapWords 24
```

Run the same command after adding, editing, deleting or renaming input documents. The latest input inventory determines the next dataset. Content hashes and algorithm/configuration hashes enable reuse of extraction/normalization and chunk artifacts for unchanged documents. The corpus index and output JSON files are rebuilt or reused as appropriate; old snapshots and successful outputs are retained. Identical DOCX bytes share one document ID, with multiple source paths recorded as aliases. Chunk IDs remain stable when unrelated documents are added; changing chunk configuration or code may change IDs.

### Configurable chunking

| Strategy | Behavior |
|---|---|
| fixed | Word windows with overlap up to the configured cap |
| paragraph (default) | Packs paragraphs; splits an oversized paragraph at word boundaries |
| sentence_structure | Heuristic punctuation boundaries and explicit heading context |
| hierarchical | Balanced contiguous sentence groups within explicit heading/scope/container boundaries |
| lexical_structure | Same boundaries, with a lexical Jaccard affinity penalty at candidate cuts |

All methods preserve document, body/note scope, and physical table-cell/textbox boundaries. No semantic model is used. The word budget counts whitespace-delimited words, **not model tokens**. Use the downstream model's tokenizer before embedding or generation.

### Source catalog (optional)

The default catalog is empty. Copy it to source_catalog.local.json and add metadata keyed by the exact SHA-256 of each DOCX, then pass --catalog (or PowerShell -Catalog). Supported keys are title, source_url, source_kind, rights_status and release_allowed. By default, unknown sources are unverified and not approved for publication. A flag does not establish legal permission.

## Architecture

```mermaid
flowchart TD
 A[DOCX input directory] --> B[Hash + incremental cache]
 B --> C[OOXML extraction]
 C --> D[Independent structural audit]
 D --> E[Non-destructive normalization]
 E --> F[Versioned SQLite + JSONL corpus]
 F --> G[Configurable chunking]
 G --> H[Coverage + reconstruction checks]
 H --> I[dataset.json and dataset.jsonl]
```

| Module | Responsibility |
|---|---|
| extractor.py | DOCX ZIP/XML parser; paragraphs, nested tables, textboxes, note references, styles and legacy glyph metadata |
| audit.py | Canonical XML inventory; text, paths, order, table and note consistency |
| normalizer.py | Raw-preserving NFC display and strict/relaxed search views |
| corpus.py | Stable document/paragraph IDs, source metadata, SQLite and portable JSONL |
| chunker.py | Three chunking strategies, source spans and coverage |
| pipeline.py | Orchestration, immutable snapshots, caching, validation, safe publication |
| test_*.py | Unit and integration tests, including incremental and failed-publish behavior |

## Output

Read workspace/LATEST.json for the absolute paths of the latest successful output. Each successful run has its own directory.

```text
workspace/
  LATEST.json
  cache/extract/
  cache/chunks/
  corpora/<snapshot-id>/
    corpus.sqlite3
    documents.jsonl
    paragraphs.jsonl
    notes.jsonl
    note_refs.jsonl
    manifest.json
    summary.json
  runs/<run-id>/
    dataset.json
    dataset.jsonl
    summary.json
```

dataset.json is an array of chunk records; dataset.jsonl has one record per line. See [output schema](docs/OUTPUT_SCHEMA.md) and [synthetic example](examples/example_record.json). The latter is generated from the included artificial demo, not from any external book.

For embedding, a reasonable starting point is text (NFC display view); for lexical search, use search_text or search_relaxed; for quotations, use raw_text and source spans. These are **retrieval passages**, not generated QA instruction pairs. PCS does not perform embedding or vector indexing.

## Quality and failure behavior

- Extraction and structure checks against canonical OOXML; alternate representations are selected deterministically rather than duplicated.
- Raw source structure is preserved through normalization and verified by hash/round-trip checks.
- SQLite foreign-key and integrity checks; export round trips; chunk coverage and reconstruction.
- Any failed document blocks the new dataset. The previous LATEST.json stays unchanged. Inspect workspace/last_error.json, fix or remove the failing input, and rerun.
- A workspace lock prevents overlapping runs. Remove a stale lock only after verifying that no process is running.
- Generated datasets and source files are intentionally ignored by Git. Store private inputs and workspaces outside the repository. Cache and old runs consume disk space and are retained; manage retention deliberately.

## Evaluation

Development validation: 3 real Persian/Arabic DOCX files, plus artificial test documents. With paragraph chunking (160 words, overlap cap 24), the integrated pipeline produced 376 passages across the three real documents, covering all 110,565 eligible source codepoints. Prior Windows execution confirmed the same passage count and coverage. The standalone release is tested locally with 26+ unit/integration cases; the repository workflow is configured for Linux/Windows on Python 3.11–3.13 and must run before claiming its matrix passed. These results measure structural extraction/coverage, not semantic retrieval accuracy or visual reproduction. No test books or extracted book data are distributed.

## Limitations

DOCX only; no PDF/OCR, image/chart understanding, semantic chunking, LLM question generation, embeddings, vector indexing, or GUI. Textboxes and note scopes are processed but visual reading order and unsupported drawing content are not fully validated. Legacy font symbols remain recorded as raw font/code metadata and are not guessed into Unicode. Heading contexts depend on extractable outline levels. References attached to chunks are paragraph-level, not exact in-chunk positions. Memory use is not yet optimized for very large corpora. Rights flags do not enforce access control.

## License

MIT for this repository's original source code and documentation. Documents processed with PCS and resulting datasets are not covered by that license; users must independently verify rights to process, use and distribute them.

## Quality diagnostics and benchmark (1.1 candidate)

Each successful run also writes `quality_report.json` and an offline `quality_report.html` (locations in `LATEST.json`). The report contains per-document structural counts, Unicode observations, exact duplicate search-paragraph counts, short/empty-search chunks, and excluded nonempty paragraphs. A review flag is not a failure or semantic accuracy score. No source excerpts are included, but filenames may be sensitive.

Run the synthetic gold/stress benchmark in a **new output directory**:

```powershell
.\.venv\Scripts\python.exe benchmarks\run_benchmark.py --output benchmark_50 --documents 50 --long-paragraphs 1000
```

On Linux use `python benchmarks/run_benchmark.py --output benchmark_50 --documents 50 --long-paragraphs 1000`. The benchmark validates exact body paragraphs against generated gold, full eligible-source coverage, identical cold/warm dataset hashes and cache hits. It is not a visual-layout or RAG relevance benchmark. Use `--documents 200` for a larger workload. Do not commit generated datasets or local reports.

This candidate retains the dataset v1 schema. Source/code signatures change between releases; caches rebuild and chunk IDs may change. Keep previous datasets and re-index if upgrading. Existing successful runs are not overwritten.

## Structure-aware chunking (1.2 candidate)

The default remains `paragraph`; select `hierarchical` or `lexical_structure` explicitly. Both preserve explicit headings, note scopes, table cells and textboxes; they balance long sentences and optimize contiguous core partitions (chunk count, short cores, lexical boundary penalty if enabled, then balance). Whole-unit overlap is added only into available space and stays within the configured cap. The lexical strategy uses local word overlap, not embeddings or translation matching. The budget is whitespace words, not model tokens.

All strategies now export additive `metadata.context_links`: heading chunk IDs, previous/next IDs within the same structural group, table-row peer IDs, note target IDs and reverse pointers to referring passages. These do not alter passage text or source offsets. Empty/unindexed notes are explicitly labeled. Use these links for controlled context expansion; they are not semantic relationships. No automatic verse/translation matching is claimed.

Compare all five strategies on identical input:

```powershell
.\.venv\Scripts\python.exe benchmarks\compare_strategies.py --output benchmark_compare_50 --documents 50 --long-paragraphs 1000
```

Or add `--input "D:\Books"` for local DOCX files. Output includes comparison.json and comparison.csv. It measures coverage, redundancy, chunk lengths, unavoidable small structural groups, context link counts and runtime; it is not a retrieval benchmark. Model-specific token budgets and embedding-based semantic segmentation require a selected tokenizer/model and are not implemented in this candidate.

Version migration: chunk IDs may change due to code signatures; rebuild downstream indexes. Dataset v1 retains existing fields and adds optional context_links metadata.
