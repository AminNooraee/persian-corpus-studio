"""Diagnostic report; no source excerpts or external assets. Warnings are not semantic scores."""
from collections import Counter, defaultdict
from html import escape
from chunker import quality

def audit_metrics(a):
    scopes=[a['body'],*[v for kind in a['notes'].values() for v in kind.values()],*a['headers_footers'].values()]
    keys=('paragraphs_total','paragraphs_exact','tables_total','physical_cells_total','physical_cells_found','note_refs_total','note_refs_exact','symbols_total','symbols_exact','textboxes_total')
    return {'scopes_audited':len(scopes),**{k:sum(s[k] for s in scopes) for k in keys}}

def build(docs,grouped_p,grouped_r,chunks,diagnostics,size,overlap):
    by_doc=defaultdict(list)
    for c in chunks:by_doc[c['document_id']].append(c)
    result=[]
    for did,d in sorted(docs.items()):
        pars=grouped_p[did]; cs=by_doc[did]
        q=quality(pars,cs,size,overlap)
        eligible=[p for p in pars if p['nonempty'] and (p['scope']=='body' or p['scope'].startswith(('footnotes:','endnotes:')))]
        texts=Counter(p['search_text'] for p in eligible if p['search_text'])
        repeats=sum(n-1 for n in texts.values() if n>1)
        diag=diagnostics[did]
        flags=[]
        if not cs:flags.append('no_eligible_chunks')
        if any(not c['search_text'] for c in cs):flags.append('empty_search_chunks')
        if q['short_chunks']:flags.append('short_chunks')
        if repeats:flags.append('repeated_search_paragraphs')
        if diag['unicode_issues']:flags.append('unicode_issues')
        if diag['warnings']:flags.append('extraction_warnings')
        if not d['release_allowed']:flags.append('release_not_allowed')
        result.append({'document_id':did,'source_paths':[a['relative_path'] for a in d['aliases']],
            'quality':q,'diagnostics':diag,'repeated_search_paragraphs':repeats,
            'empty_search_chunks':sum(not c['search_text'] for c in cs),
            'excluded_nonempty_paragraphs':sum(p['nonempty'] for p in pars)-len(eligible),
            'unresolved_note_refs':sum(not r['resolved'] for r in grouped_r[did]),
            'flags':flags})
    return {'schema':'pcs.quality.v1','status':'review' if any(d['flags'] for d in result) else 'pass',
            'interpretation':'Structural checks passed; review flags are heuristic, not evidence of extraction or retrieval failure. No source text included; filenames may be sensitive.',
            'max_words':size,'overlap_words_cap':overlap,'short_chunk_rule':'word_count < max_words / 4',
            'documents':result,'flag_counts':dict(Counter(f for d in result for f in d['flags']))}

def html_report(report):
    def e(v):return escape(str(v),quote=True)
    rows=[]
    for d in report['documents']:
        q=d['quality']
        rows.append('<tr>'+''.join('<td>'+e(v)+'</td>' for v in (
            ', '.join(d['source_paths']),q['chunks'],f"{q['coverage_ratio']:.1%}",q['short_chunks'],d['repeated_search_paragraphs'],
            d['empty_search_chunks'],d['excluded_nonempty_paragraphs'],', '.join(d['flags']) or 'none'))+'</tr>')
    return ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
        '<title>PCS Quality Report</title><style>body{font:16px system-ui;margin:32px;color:#182535;background:#fafbfc}h1{margin-bottom:8px}p{max-width:920px}table{border-collapse:collapse;width:100%;background:white}th,td{padding:10px;text-align:left;border:1px solid #dbe1e8;overflow-wrap:anywhere}th{background:#e7edf5}.table{overflow:auto}</style>'
        '<h1>Persian Corpus Studio — Quality Report</h1><p>Status: <strong>'+e(report['status'])+'</strong></p><p>'+e(report['interpretation'])+'</p>'
        '<p>Short chunk: '+e(report['short_chunk_rule'])+'. See quality_report.json for detailed audit and Unicode counts.</p>'
        '<div class="table"><table><thead><tr><th>Source</th><th>Chunks</th><th>Coverage</th><th>Short</th><th>Repeated paragraphs</th><th>Empty search</th><th>Excluded</th><th>Review flags</th></tr></thead><tbody>'
        +''.join(rows)+'</tbody></table></div></html>')
