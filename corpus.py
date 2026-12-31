"""Immutable local corpus snapshot, exact source provenance, no external services."""
from __future__ import annotations
import argparse,copy,csv,hashlib,json,sqlite3,tempfile,shutil
from pathlib import Path
from collections import Counter

VERSION='pcs.corpus.v1'
def canon(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def digest(x):return hashlib.sha256(canon(x).encode('utf-8')).hexdigest()
def sha_text(s):return hashlib.sha256(s.encode('utf-8')).hexdigest()
def filehash(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def walk(blocks,context=()):
    for b in blocks:
        t=b['type']
        if t=='paragraph':
            yield b,context
            for s in b['segments']:
                if s['type']=='textbox':
                    yield from walk(s['blocks'],context+({'kind':'textbox','path':s['path'],'host_paragraph_id':b['paragraph_id']},))
        elif t=='table':
            for ri,row in enumerate(b['rows']):
                for ci,c in enumerate(row['cells']):
                    yield from walk(c['blocks'],context+({'kind':'table_cell','table_path':b['path'],'cell_path':c['path'],'row':ri,'physical_cell':ci,'grid_span':c['grid_span'],'vertical_merge':c['vertical_merge']},))
        elif t=='textbox':
            yield from walk(b['blocks'],context+({'kind':'textbox','path':b['path']},))
        else: raise ValueError('Unsupported structural node '+t)

def extract_records(doc):
    did=doc['sha256']; records=[]; edges=[]; notes=[]; seen=set()
    scopes=[('body',doc['blocks'])]
    for kind,items in doc['notes'].items():
        for k,blocks in items.items():
            scope=kind+':'+str(k)
            notes.append({'document_id':did,'kind':kind,'note_id':str(k),'scope':scope})
            scopes.append((scope,blocks))
    for part,blocks in doc['headers_footers'].items():scopes.append((part,blocks))
    note_keys={(n['kind'],n['note_id']) for n in notes}
    for scope,blocks in scopes:
        headings=[]
        for position,(p,context) in enumerate(walk(blocks)):
            n=p['normalization']; ident=p['paragraph_id']
            expected=sha_text(json.dumps([did,scope,p['path']],ensure_ascii=False,separators=(',',':')))
            if ident!=expected or ident in seen or n['scope']!=scope or n['source_text_sha256']!=sha_text(p['text']):
                raise ValueError('Paragraph provenance check failed: '+ident)
            seen.add(ident)
            # Heading context only for explicit body headings outside embedded structures.
            level=p.get('outline_level')
            try:level=int(level) if level is not None else None
            except (ValueError,TypeError):level=None
            if scope=='body' and not context and level is not None and 0<=level<=8 and p['text'].strip():
                headings=[h for h in headings if h['level']<level]
                headings.append({'paragraph_id':ident,'level':level})
            record={'paragraph_id':ident,'document_id':did,'scope':scope,'position':position,'xml_path':p['path'],
                    'container_context':list(context),'heading_context':list(headings),'style_id':p.get('style_id'),
                    'outline_level':p.get('outline_level'),'list_id':p.get('list_id'),'list_level':p.get('list_level'),
                    'raw_text':p['text'],'display_text':n['display_text'],'search_text':n['search_text'],'search_relaxed':n['search_relaxed'],
                    'source_text_sha256':n['source_text_sha256'],'changes':n['changes'],
                    'nonempty':bool(p['text'].strip()),'searchable':bool(n['search_text']),
                    'legacy_symbols':[s for s in p['segments'] if s['type']=='symbol']}
            records.append(record)
            for si,s in enumerate(p['segments']):
                if s['type'] in ('footnote_reference','endnote_reference'):
                    kind='footnotes' if s['type']=='footnote_reference' else 'endnotes'
                    k=str(s['note_id'])
                    edges.append({'document_id':did,'paragraph_id':ident,'segment_index':si,'kind':kind,'note_id':k,'resolved':(kind,k) in note_keys})
    return records,notes,edges

def load_run(root,catalog):
    with (root/'summary.csv').open(encoding='utf-8-sig',newline='') as f: rows=list(csv.DictReader(f))
    if not rows or any(r['status']!='ok' or r['raw_preserved'].lower()!='true' or r['idempotence']!='pass' for r in rows):
        raise ValueError('Phase5 run has failed or incomplete checks')
    docs={}
    for r in sorted(rows,key=lambda x:x['file'].replace('\\','/')):
        rel=Path(r['file'].replace('\\','/'))
        if rel.is_absolute() or '..' in rel.parts:raise ValueError('unsafe input path')
        source=root/rel.with_suffix('')/'normalized.json'
        d=json.loads(source.read_text(encoding='utf-8')); did=d['sha256']
        if did!=r['sha256'] or d.get('schema_version')!='0.4' or d.get('normalization_policy',{}).get('id')!='pcs.fa-ar.search.v1':
            raise ValueError('Source mismatch: '+str(rel))
        pars,notes,edges=extract_records(d)
        original=copy.deepcopy(d)
        expected_raw=original.pop('source_json_sha256')
        original.pop('normalization_policy')
        for blocks in [original['blocks']]+[b for kind in original['notes'].values() for b in kind.values()]+list(original['headers_footers'].values()):
            for p,_ in walk(blocks):
                # Preserve host IDs until traversal reaches children.
                p.pop('normalization')
        for blocks in [original['blocks']]+[b for kind in original['notes'].values() for b in kind.values()]+list(original['headers_footers'].values()):
            # IDs are removed after traversing, since nested boxes refer to hosts.
            for p,_ in list(walk(blocks)):p.pop('paragraph_id')
        if digest(original)!=expected_raw:raise ValueError('Phase4 original structure hash mismatch')
        if len(pars)!=int(r['paragraphs']) or len(pars)!=int(r['unique_paragraph_ids']):raise ValueError('Paragraph count mismatch')
        # Same byte-identical DOCX: merge aliases only if normalized structure is identical, ignoring filename-dependent fields.
        compare=digest({k:v for k,v in d.items() if k not in ('file','source_json_sha256')})
        alias={'relative_path':rel.as_posix(),'normalized_json_sha256':filehash(source)}
        if did in docs:
            if docs[did]['content_digest']!=compare:raise ValueError('Conflicting normalized versions for identical DOCX')
            docs[did]['meta']['aliases'].append(alias);continue
        meta={'document_id':did,'docx_sha256':did,'aliases':[alias],'normalization_policy':d['normalization_policy']['id'],
              'source_json_sha256':d['source_json_sha256'],'normalized_object_sha256':digest(d),
              'title':rel.stem,'source_url':None,'source_kind':'synthetic_test' if rel.parts[0]=='synthetic' else 'unknown',
              'rights_status':'internal_test_only' if rel.parts[0]=='synthetic' else 'unverified','release_allowed':False}
        extra=catalog.get(did,{})
        allowed={'title','source_url','source_kind','rights_status','release_allowed'}
        if not isinstance(extra,dict) or set(extra)-allowed:raise ValueError('Unexpected catalog metadata field')
        for k,v in extra.items():
            if k=='release_allowed' and type(v) is not bool:raise ValueError('release_allowed must be boolean')
            if k!='release_allowed' and v is not None and not isinstance(v,str):raise ValueError('Catalog metadata values must be strings')
        meta.update(extra)
        docs[did]={'meta':meta,'doc':d,'pars':pars,'notes':notes,'edges':edges,'content_digest':compare}
    return docs

SCHEMA="""
PRAGMA foreign_keys=ON;
CREATE TABLE documents(document_id TEXT PRIMARY KEY, metadata_json TEXT NOT NULL, normalized_json TEXT NOT NULL);
CREATE TABLE paragraphs(paragraph_id TEXT PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(document_id), scope TEXT NOT NULL, position INTEGER NOT NULL, xml_path TEXT NOT NULL, raw_text TEXT NOT NULL, display_text TEXT NOT NULL, search_text TEXT NOT NULL, search_relaxed TEXT NOT NULL, record_json TEXT NOT NULL, UNIQUE(document_id,scope,position), UNIQUE(document_id,scope,xml_path));
CREATE TABLE notes(document_id TEXT NOT NULL REFERENCES documents(document_id),kind TEXT NOT NULL,note_id TEXT NOT NULL,scope TEXT NOT NULL,PRIMARY KEY(document_id,kind,note_id));
CREATE TABLE note_refs(paragraph_id TEXT NOT NULL REFERENCES paragraphs(paragraph_id),segment_index INTEGER NOT NULL,document_id TEXT NOT NULL REFERENCES documents(document_id),kind TEXT NOT NULL,note_id TEXT NOT NULL,resolved INTEGER NOT NULL CHECK(resolved IN(0,1)),PRIMARY KEY(paragraph_id,segment_index));
CREATE INDEX paragraphs_doc_scope ON paragraphs(document_id,scope,position);
"""
def jsonl(path,rows):
    with path.open('w',encoding='utf-8',newline='\n') as f:
        for r in rows:f.write(canon(r)+'\n')

def build(root,out,catalog):
    docs=load_run(root,catalog)
    fingerprint={'schema':VERSION,'documents':[v['meta'] for _,v in sorted(docs.items())]}
    snapshot_id=digest(fingerprint)
    out.mkdir(parents=True,exist_ok=True)
    dest=out/snapshot_id
    if dest.exists():
        m=json.loads((dest/'manifest.json').read_text(encoding='utf-8'))
        if m['snapshot_id']!=snapshot_id or m['fingerprint']!=fingerprint or set(m['files'])!={'documents.jsonl','paragraphs.jsonl','notes.jsonl','note_refs.jsonl','corpus.sqlite3','summary.json'} or any(filehash(dest/name)!=sha for name,sha in m['files'].items()):raise ValueError('Existing snapshot fails integrity verification')
        return dest,m
    tmp=Path(tempfile.mkdtemp(prefix='.building-',dir=out))
    try:
        values=[v for _,v in sorted(docs.items())]
        paragraphs=[p for v in values for p in v['pars']]
        notes=[n for v in values for n in v['notes']]
        edges=[e for v in values for e in v['edges']]
        if len({p['paragraph_id'] for p in paragraphs})!=len(paragraphs):raise ValueError('Global paragraph ID collision')
        jsonl(tmp/'documents.jsonl',[v['meta'] for v in values]);jsonl(tmp/'paragraphs.jsonl',paragraphs)
        jsonl(tmp/'notes.jsonl',notes);jsonl(tmp/'note_refs.jsonl',edges)
        db=sqlite3.connect(tmp/'corpus.sqlite3')
        try:
            db.executescript(SCHEMA)
            with db:
                for v in values:
                    db.execute('INSERT INTO documents VALUES(?,?,?)',(v['meta']['document_id'],canon(v['meta']),canon(v['doc'])))
                db.executemany('INSERT INTO paragraphs VALUES(?,?,?,?,?,?,?,?,?,?)',[(p['paragraph_id'],p['document_id'],p['scope'],p['position'],p['xml_path'],p['raw_text'],p['display_text'],p['search_text'],p['search_relaxed'],canon(p)) for p in paragraphs])
                db.executemany('INSERT INTO notes VALUES(?,?,?,?)',[(n['document_id'],n['kind'],n['note_id'],n['scope']) for n in notes])
                db.executemany('INSERT INTO note_refs VALUES(?,?,?,?,?,?)',[(e['paragraph_id'],e['segment_index'],e['document_id'],e['kind'],e['note_id'],int(e['resolved'])) for e in edges])
            assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
            assert not db.execute('PRAGMA foreign_key_check').fetchall()
            for name,n in [('documents',len(values)),('paragraphs',len(paragraphs)),('notes',len(notes)),('note_refs',len(edges))]:
                assert db.execute('SELECT count(*) FROM '+name).fetchone()[0]==n
            for v in values:
                actual=db.execute('SELECT normalized_json FROM documents WHERE document_id=?',(v['meta']['document_id'],)).fetchone()[0]
                assert json.loads(actual)==v['doc']
            assert {r[0]:json.loads(r[1]) for r in db.execute('SELECT paragraph_id,record_json FROM paragraphs')}=={p['paragraph_id']:p for p in paragraphs}
        finally:db.close()
        summary={'documents':len(values),'source_aliases':sum(len(v['meta']['aliases']) for v in values),'paragraphs':len(paragraphs),'nonempty_paragraphs':sum(p['nonempty'] for p in paragraphs),'searchable_paragraphs':sum(p['searchable'] for p in paragraphs),'notes':len(notes),'note_refs':len(edges),'unresolved_refs':sum(not e['resolved'] for e in edges),'legacy_symbols':sum(len(p['legacy_symbols']) for p in paragraphs),'release_allowed_documents':sum(v['meta']['release_allowed'] for v in values),'scope_counts':dict(Counter(p['scope'].split(':')[0] for p in paragraphs)),'integrity':'pass'}
        (tmp/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
        files={p.name:filehash(p) for p in sorted(tmp.iterdir()) if p.is_file()}
        manifest={'snapshot_id':snapshot_id,'schema':VERSION,'fingerprint':fingerprint,'summary':summary,'files':files}
        (tmp/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
        tmp.rename(dest);return dest,manifest
    except BaseException:
        shutil.rmtree(tmp,ignore_errors=True);raise

def main():
    a=argparse.ArgumentParser();a.add_argument('--input',type=Path,required=True);a.add_argument('--output',type=Path,required=True);a.add_argument('--catalog',type=Path,default=Path(__file__).with_name('source_catalog.json'));args=a.parse_args()
    catalog=json.loads(args.catalog.read_text(encoding='utf-8'))
    dest,m=build(args.input,args.output,catalog)
    print(json.dumps(m['summary'],ensure_ascii=False,indent=2));print('SNAPSHOT:',dest);print('SUMMARY:',dest/'summary.json')
if __name__=='__main__':main()
