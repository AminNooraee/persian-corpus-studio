# Changelog

## 1.1.0-rc.1 — Quality audit candidate

- Audit header/footer paragraphs and exact physical table-cell paths, including wrapped cells.
- Reject duplicate ZIP members, duplicate/missing note IDs and unresolved note references in all extracted scopes.
- Revalidate cached audit data, required cache/snapshot files, normalized chunk text and actual overlap bounds.
- Add per-document JSON and offline HTML diagnostics with Unicode, duplicate-paragraph, exclusion and short-chunk review flags.
- Add synthetic gold paragraph benchmark and regression tests.
- Migration: code signatures change, so extraction and chunk caches are rebuilt; chunk IDs may change across this upgrade. Dataset schema remains v1.

## 1.0.0 — 2026-12-31

First standalone DOCX-to-RAG corpus release.

- Native OOXML extraction and independent structural audit.
- Non-destructive Persian and Arabic normalization.
- Content-addressed corpus snapshots and JSON/JSONL datasets.
- Configurable fixed, paragraph and sentence/structure-aware chunking.
- Incremental per-document extraction and chunk caches; stable passage IDs under unrelated document additions.
- Validated publication, previous-output preservation on errors, source metadata and rights flags.
- Standalone Windows setup and CLI, original synthetic demo, bilingual documentation, MIT source-code license and CI workflow.
