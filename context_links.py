"""Build deterministic contextual navigation without modifying passage text.
No inferred verse/translation or semantic relations are asserted.
"""
from collections import defaultdict
from chunker import group_key,canonical

def build(pars,chunks,refs):
    by_id={p['paragraph_id']:p for p in pars}
    by_para=defaultdict(list);by_scope=defaultdict(list);back=defaultdict(list);by_row=defaultdict(list)
    by_chunk={c['chunk_id']:c for c in chunks}
    if len(by_chunk)!=len(chunks):raise ValueError('Duplicate chunk ID')
    def ids(c):return list(dict.fromkeys(s['paragraph_id'] for s in c['source_spans']))
    def row_key(c):
        ctx=c['container_context']
        for j in range(len(ctx)-1,-1,-1):
            item=ctx[j]
            if item['kind']=='table_cell':
                return (c['document_id'],c['scope'],canonical(ctx[:j]),item['table_path'],item['row'])
        return None
    keys=[]
    for c in chunks:
        cid=c['chunk_id'];pids=ids(c)
        for pid in pids:
            if by_id[pid]['document_id']!=c['document_id']:raise ValueError('Cross-document source')
            by_para[pid].append(cid)
        by_scope[(c['document_id'],c['scope'])].append(cid)
        row=row_key(c)
        if row is not None:by_row[row].append(cid)
        g={group_key(by_id[pid],True) for pid in pids}
        keys.append(next(iter(g)) if len(g)==1 else None)
    for r in refs:
        if not r['resolved']:raise ValueError('Unresolved note')
        key=(r['document_id'],r['kind']+':'+str(r['note_id']))
        if by_id[r['paragraph_id']]['document_id']!=r['document_id']:raise ValueError('Cross-document note ref')
        back[key].append({'paragraph_id':r['paragraph_id'],'segment_index':r.get('segment_index'),
                          'source_chunk_ids':by_para[r['paragraph_id']]})
    result={}
    for i,c in enumerate(chunks):
        cid=c['chunk_id'];did=c['document_id'];scope=c['scope']
        paths=[]
        for path in c['heading_contexts']:
            hydrated=[]
            for h in path:
                pid=h['paragraph_id'];p=by_id[pid]
                if p['document_id']!=did or p['scope']!='body':raise ValueError('Invalid heading link')
                hydrated.append({'paragraph_id':pid,'level':h['level'],'chunk_ids':by_para[pid]})
            paths.append(hydrated)
        notes=[]
        for r in c['paragraph_note_refs']:
            key=(did,r['kind']+':'+str(r['note_id']))
            targets=by_scope[key]
            notes.append({'paragraph_id':r['paragraph_id'],'segment_index':r.get('segment_index'),
                          'kind':r['kind'],'note_id':r['note_id'],'target_chunk_ids':targets,
                          'status':'indexed' if targets else 'no_indexed_text'})
        result[cid]={'schema':'pcs.context.v1','heading_paths':paths,
                     'previous_chunk_id':chunks[i-1]['chunk_id'] if i>0 and keys[i] is not None and keys[i]==keys[i-1] else None,
                     'next_chunk_id':chunks[i+1]['chunk_id'] if i+1<len(chunks) and keys[i] is not None and keys[i]==keys[i+1] else None,
                     'table_row_peer_chunk_ids':[x for x in by_row[row_key(c)] if x!=cid] if row_key(c) is not None else [],
                     'note_targets':notes,'note_backlinks':back[(did,scope)]}
    return result

def metrics(graph):
    refs=[r for g in graph.values() for r in g['note_targets']]
    return {'chunks_with_heading_context':sum(any(g['heading_paths']) for g in graph.values()),
            'chunks_with_neighbors':sum(bool(g['previous_chunk_id'] or g['next_chunk_id']) for g in graph.values()),
            'chunks_with_table_row_peers':sum(bool(g['table_row_peer_chunk_ids']) for g in graph.values()),
            'chunk_note_links':len(refs),'indexed_note_links':sum(r['status']=='indexed' for r in refs),
            'note_links_without_indexed_text':sum(r['status']=='no_indexed_text' for r in refs)}
