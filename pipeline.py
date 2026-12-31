"""Single-entry, local DOCX -> audited corpus -> RAG dataset."""
from __future__ import annotations
import argparse,csv,datetime,hashlib,json,os,shutil,tempfile,traceback,uuid
from pathlib import Path
from collections import Counter
import extractor,audit,normalizer,corpus,chunker,quality_report,context_links

HERE=Path(__file__).resolve().parent
SCHEMA='pcs.rag.dataset.v1'
def dump(p,x):
    p.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf-8')
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def code_hash(names):
    return corpus.digest({n:corpus.filehash(HERE/n) for n in names})
def atomic_json(p,x):
    t=p.with_name(p.name+'.'+uuid.uuid4().hex+'.tmp');dump(t,x);os.replace(t,p)
def valid_cache(path,required):
    try:
        m=read(path/'cache_manifest.json')
        return set(m['files'])==set(required) and all(Path(n).name==n and corpus.filehash(path/n)==sha for n,sha in m['files'].items())
    except (OSError,ValueError,KeyError,TypeError):return False
def cache_write(path,writer):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=Path(tempfile.mkdtemp(prefix='.cache-',dir=path.parent))
    try:
        writer(tmp)
        dump(tmp/'cache_manifest.json',{'files':{p.name:corpus.filehash(p) for p in tmp.iterdir() if p.is_file()}})
        # Callers hold exclusive workspace lock; a corrupt cache is retained separately.
        if path.exists():path.rename(path.with_name(path.name+'.invalid-'+uuid.uuid4().hex))
        tmp.rename(path)
    except BaseException:
        shutil.rmtree(tmp,ignore_errors=True);raise

def check_audit(q):
    checks=[q['body']]+[v for kind in q['notes'].values() for v in kind.values()]+list(q['headers_footers'].values())
    for x in checks:
        if not (x['paragraphs_exact']==x['paragraphs_total'] and x['paragraph_order_exact'] and not x['duplicate_paragraph_paths']
                and x['table_paths_exact'] and x['cell_paths_exact'] and x['textbox_paths_exact'] and x['physical_cells_total']==x['physical_cells_found']
                and x['note_refs_exact']==x['note_refs_total'] and x['symbols_exact']==x['symbols_total']):
            raise ValueError('Structural audit mismatch')

def ingest(path,sha,cache_root,signature):
    cache=cache_root/signature/sha
    reused=valid_cache(cache,{'normalized.json','audit.json','qa.json'})
    if not reused:
        def writer(tmp):
            doc=extractor.extract(path)
            if doc['sha256']!=sha:raise ValueError('Input changed during extraction')
            q=audit.audit(path,doc);check_audit(q)
            if corpus.filehash(path)!=sha:raise ValueError('Input changed during audit')
            # Unsupported structural wrappers and unresolved notes block export; unmapped symbols are reported.
            blocking={'unsupported_altChunk','unhandled_block_wrapper','unresolved_note_references'}
            if any(w['type'] in blocking for w in doc['warnings']):raise ValueError('Unsupported or unresolved source structure')
            normalized,qa=normalizer.transform(doc)
            dump(tmp/'normalized.json',normalized);dump(tmp/'audit.json',q);dump(tmp/'qa.json',qa)
        cache_write(cache,writer)
    if corpus.filehash(path)!=sha:raise ValueError('Input changed after hashing')
    d=read(cache/'normalized.json');qa=read(cache/'qa.json');check_audit(read(cache/'audit.json'))
    if d['sha256']!=sha or not qa['raw_preserved'] or qa['idempotence']!='pass':raise ValueError('Cache provenance invalid')
    return cache,d,qa,reused

def scan(root):
    if not root.is_dir():raise ValueError('Input directory not found')
    files=[]
    for p in root.rglob('*'):
        if p.is_symlink():continue
        if p.is_file() and p.suffix.lower()=='.docx' and not p.name.startswith('~$'):
            if not p.resolve().is_relative_to(root.resolve()):raise ValueError('Input escapes root')
            files.append(p)
    return sorted(files,key=lambda p:(p.relative_to(root).as_posix().casefold(),p.relative_to(root).as_posix()))

def export_row(c,docs,snapshot,links):
    d=docs[c['document_id']]
    return {'id':c['chunk_id'],'text':c['display_text'],'raw_text':c['raw_text'],'search_text':c['search_text'],'search_relaxed':c['search_relaxed'],
      'metadata':{'schema':SCHEMA,'snapshot_id':snapshot,'document_id':c['document_id'],'source_paths':[a['relative_path'] for a in d['aliases']],
                  'title':d['title'],'source_url':d['source_url'],'rights_status':d['rights_status'],'release_allowed':d['release_allowed'],
                  'scope':c['scope'],'container_context':c['container_context'],'heading_contexts':c['heading_contexts'],
                  'source_spans':c['source_spans'],'paragraph_note_refs':c['paragraph_note_refs'],'paragraph_legacy_symbol_count':c['paragraph_legacy_symbol_count'],
                  'word_count':c['word_count'],'chunk_config':c['config'],'context_links':links}}

def run(input_dir,workspace,strategy,size,overlap,catalog):
    if not __debug__:raise RuntimeError('Run Python without -O; quality checks require assertions')
    if strategy not in chunker.STRATEGIES or size<1 or not 0<=overlap<size:raise ValueError('Invalid chunk configuration')
    input_dir=input_dir.resolve();workspace=workspace.resolve()
    if workspace.is_relative_to(input_dir) or input_dir.is_relative_to(workspace):raise ValueError('Input and workspace must be separate, non-nested folders')
    if not isinstance(catalog,dict):raise ValueError('Catalog must be a mapping keyed by DOCX SHA-256')
    files=scan(input_dir)
    if not files:raise ValueError('No DOCX files found')
    workspace.mkdir(parents=True,exist_ok=True)
    lock=workspace/'.pipeline.lock'
    try:fd=os.open(lock,os.O_WRONLY|os.O_CREAT|os.O_EXCL)
    except FileExistsError:raise RuntimeError('Workspace locked; ensure no pipeline is running before removing stale .pipeline.lock')
    with os.fdopen(fd,'w') as f:f.write(str(os.getpid()))
    runid=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ')+'_'+uuid.uuid4().hex[:8]
    staging=workspace/'runs'/('.building-'+runid)
    report={'run_id':runid,'status':'running','input_files':len(files),'extracted_new':0,'extraction_cache_hits':0,'chunked_new_documents':0,'chunk_cache_hits':0,'errors':[]}
    try:
        staging.mkdir(parents=True)
        extraction_sig=code_hash(['extractor.py','audit.py','normalizer.py','pipeline.py'])
        chunk_sig=code_hash(['chunker.py','normalizer.py','corpus.py','pipeline.py'])
        phase=staging/'normalized';phase.mkdir()
        rows=[];seen_hashes=set();warning_counts=Counter();diagnostics={}
        for p in files:
            rel=p.relative_to(input_dir)
            # Case-sensitive or distinct filenames with same stem cannot silently overwrite.
            target=phase/rel.with_suffix('')/'normalized.json'
            if target.exists():raise ValueError('Conflicting DOCX relative names: '+str(rel))
            print('INGEST',rel,flush=True)
            try:
                sha=corpus.filehash(p)
                cache,d,qa,hit=ingest(p,sha,workspace/'cache'/'extract',extraction_sig)
                report['extraction_cache_hits' if hit else 'extracted_new']+=1
                if sha not in seen_hashes:
                    warning_counts.update(w['type'] for w in d['warnings'])
                    seen_hashes.add(sha)
                    diagnostics[sha]={'warnings':Counter(w['type'] for w in d['warnings']), 'normalization_counts':qa['counts'], 'unicode_issues':qa['issues'], 'structural_audit':quality_report.audit_metrics(read(cache/'audit.json'))}
                target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(cache/'normalized.json',target)
                rows.append({'file':rel.as_posix(),'status':'ok','sha256':sha,'raw_preserved':True,'idempotence':'pass','paragraphs':qa['counts']['paragraphs'],'unique_paragraph_ids':qa['unique_paragraph_ids']})
            except Exception as e:report['errors'].append({'file':rel.as_posix(),'error':str(e)})
        if report['errors']:raise ValueError('One or more input documents failed. No new dataset published.')
        with (phase/'summary.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,list(rows[0]));w.writeheader();w.writerows(rows)
        snapshot,m=corpus.build(phase,workspace/'corpora',catalog)
        m,pars,docs,refs=chunker.load_snapshot(snapshot)
        # Chunk per document, enabling stable IDs and incremental caching across corpus membership changes.
        grouped_p={k:[] for k in docs};grouped_r={k:[] for k in docs}
        for p in pars:grouped_p[p['document_id']].append(p)
        for r in refs:grouped_r[r['document_id']].append(r)
        chunks=[]
        for did in sorted(docs):
            d=docs[did];local_p=grouped_p[did];local_r=grouped_r[did]
            rev=corpus.digest([chunk_sig,did,strategy,size,overlap])
            cachekey=corpus.digest([rev,d['source_kind'],d['release_allowed']])
            cache=workspace/'cache'/'chunks'/cachekey
            hit=valid_cache(cache,{'chunks.jsonl'})
            if not hit:
                def writer(tmp):
                    cs=list(chunker.chunks(local_p,{did:d},local_r,rev,strategy,size,overlap))
                    q=chunker.quality(local_p,cs,size,overlap)
                    if q['missing_paragraph_ids']:raise ValueError('Chunk coverage failed')
                    chunker.write_jsonl(tmp/'chunks.jsonl',cs)
                cache_write(cache,writer)
            cs=list(chunker.jsonl(cache/'chunks.jsonl'))
            q=chunker.quality(local_p,cs,size,overlap)
            if q['missing_paragraph_ids']:raise ValueError('Cached chunk coverage failed')
            if any(c['snapshot_id']!=rev or c['document_id']!=did or c['config']!={'strategy':strategy,'max_words':size,'overlap_words_cap':overlap} for c in cs):raise ValueError('Cached chunk provenance mismatch')
            report['chunk_cache_hits' if hit else 'chunked_new_documents']+=1
            chunks.extend(cs)
        if any(not ref['resolved'] for ref in refs):raise ValueError('Unresolved note references in corpus')
        q=chunker.quality(pars,chunks,size,overlap)
        if q['missing_paragraph_ids'] or not chunks:raise ValueError('Empty or incomplete chunk dataset')
        graph=context_links.build(pars,chunks,refs)
        dataset=[export_row(c,docs,m['snapshot_id'],graph[c['chunk_id']]) for c in chunks]
        chunker.write_jsonl(staging/'dataset.jsonl',dataset);dump(staging/'dataset.json',dataset)
        if list(chunker.jsonl(staging/'dataset.jsonl'))!=dataset or read(staging/'dataset.json')!=dataset:raise ValueError('Export roundtrip failed')
        # Recheck input inventory and hashes before publication.
        if [p.relative_to(input_dir).as_posix() for p in scan(input_dir)]!=[p.relative_to(input_dir).as_posix() for p in files] or any(corpus.filehash(input_dir/r['file'])!=r['sha256'] for r in rows):
            raise ValueError('Inputs changed during pipeline')
        report.update(status='pass',snapshot_id=m['snapshot_id'],corpus_summary=m['summary'],quality=q,
                      strategy=strategy,max_words=size,overlap_words_cap=overlap,context_links=context_links.metrics(graph),warnings=dict(warning_counts),
                      dataset_files={n:corpus.filehash(staging/n) for n in ('dataset.json','dataset.jsonl')},
                      document_count=len(docs),dataset_records=len(dataset),empty_search_chunks=sum(not c['search_text'] for c in chunks),documents_without_chunks=sorted(set(docs)-{c['document_id'] for c in chunks}))
        quality=quality_report.build(docs,grouped_p,grouped_r,chunks,diagnostics,size,overlap)
        dump(staging/'quality_report.json',quality)
        (staging/'quality_report.html').write_text(quality_report.html_report(quality),encoding='utf-8')
        report['quality_report_files']={n:corpus.filehash(staging/n) for n in ('quality_report.json','quality_report.html')}
        shutil.rmtree(phase)
        dump(staging/'summary.json',report)
        dest=workspace/'runs'/runid;staging.rename(dest)
        atomic_json(workspace/'LATEST.json',{'run_id':runid,'snapshot_id':m['snapshot_id'],'dataset_jsonl':str(dest/'dataset.jsonl'),'dataset_json':str(dest/'dataset.json'),'summary':str(dest/'summary.json'),'quality_report':str(dest/'quality_report.json'),'quality_html':str(dest/'quality_report.html')})
        return dest,report
    except BaseException as e:
        report['status']='error';report['failure']=str(e)
        shutil.rmtree(staging,ignore_errors=True)
        atomic_json(workspace/'last_error.json',report)
        raise
    finally:lock.unlink(missing_ok=True)

def main():
    a=argparse.ArgumentParser();a.add_argument('--input',type=Path,required=True);a.add_argument('--workspace',type=Path,required=True);a.add_argument('--strategy',choices=chunker.STRATEGIES,default='paragraph');a.add_argument('--max-words',type=int,default=160);a.add_argument('--overlap-words',type=int,default=24);a.add_argument('--catalog',type=Path,default=HERE/'source_catalog.json');args=a.parse_args()
    dest,r=run(args.input,args.workspace,args.strategy,args.max_words,args.overlap_words,read(args.catalog))
    print(json.dumps(r,ensure_ascii=False,indent=2));print('DATASET:',dest/'dataset.jsonl');print('SUMMARY:',dest/'summary.json')
if __name__=='__main__':main()
