"""Local evidence-preserving chunking benchmark. Units are whitespace words, not model tokens."""
from __future__ import annotations
import argparse,collections,csv,hashlib,json,re,statistics,time
from pathlib import Path
from normalizer import normalize

STRATEGIES=('fixed','paragraph','sentence_structure','hierarchical','lexical_structure')
STRUCTURED={'sentence_structure','hierarchical','lexical_structure'}
SCHEMA='pcs.chunk.v1'
def canonical(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def digest(x):return hashlib.sha256(canonical(x).encode('utf-8')).hexdigest()
def filehash(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def jsonl(p):
    with p.open(encoding='utf-8') as f:
        for line in f:
            if line.strip():yield json.loads(line)
def write_jsonl(p,rows):
    with p.open('w',encoding='utf-8',newline='\n') as f:
        for r in rows:f.write(canonical(r)+'\n')

def load_snapshot(root):
    m=json.loads((root/'manifest.json').read_text(encoding='utf-8'))
    if m['schema']!='pcs.corpus.v1' or digest(m['fingerprint'])!=m['snapshot_id']:raise ValueError('Invalid corpus manifest')
    if set(m['files'])!={'documents.jsonl','paragraphs.jsonl','notes.jsonl','note_refs.jsonl','corpus.sqlite3','summary.json'}:raise ValueError('Incomplete corpus manifest')
    for name,sha in m['files'].items():
        if Path(name).name!=name or filehash(root/name)!=sha:raise ValueError('Corpus file integrity mismatch: '+name)
    pars=list(jsonl(root/'paragraphs.jsonl')); docs={d['document_id']:d for d in jsonl(root/'documents.jsonl')}
    notes=list(jsonl(root/'note_refs.jsonl'))
    if len(pars)!=m['summary']['paragraphs'] or len(docs)!=m['summary']['documents'] or len(notes)!=m['summary']['note_refs']:raise ValueError('Manifest counts mismatch')
    if len({p['paragraph_id'] for p in pars})!=len(pars):raise ValueError('Duplicate paragraph IDs')
    by_id={p['paragraph_id']:p for p in pars}
    for p in pars:
        if p['document_id'] not in docs or hashlib.sha256(p['raw_text'].encode('utf-8')).hexdigest()!=p['source_text_sha256']:raise ValueError('Invalid paragraph provenance')
    if any(e['paragraph_id'] not in by_id or by_id[e['paragraph_id']]['document_id']!=e['document_id'] for e in notes):raise ValueError('Invalid note reference')
    return m,pars,docs,notes

def group_key(p,aware):
    # A paragraph inside a cell or textbox must not be mixed with surrounding text.
    return (p['document_id'],p['scope'],canonical(p['container_context']),
            canonical(p['heading_context']) if aware and p['scope']=='body' else '')
def groups(pars,aware):
    current=[];last=None
    # Corpus exporter stores paragraph traversal order; verify monotonic positions per scope.
    previous={}
    for p in pars:
        k=(p['document_id'],p['scope']);pos=p['position']
        if k in previous and pos<=previous[k]:raise ValueError('Nonmonotonic paragraph order')
        previous[k]=pos
        if not p['scope']=='body' and not p['scope'].startswith(('footnotes:','endnotes:')):continue
        if not p['raw_text'].strip():continue
        key=group_key(p,aware)
        if current and key!=last:
            yield current;current=[]
        current.append(p);last=key
    if current:yield current

def words(p):
    text=p['raw_text'];matches=list(re.finditer(r'\S+',text))
    return [(p['paragraph_id'],0 if i==0 else m.start(),matches[i+1].start() if i+1<len(matches) else len(text)) for i,m in enumerate(matches)]

def make_units(group,strategy,size,by_id):
    units=[]
    for p in group:
        w=words(p)
        if strategy=='fixed':units.extend([[x] for x in w]);continue
        if strategy=='paragraph':sections=[w]
        else:
            sections=[];current=[]
            for x in w:
                current.append(x); text=p['raw_text'][x[1]:x[2]].rstrip()
                # Conservative punctuation heuristic; decimals such as 3.14 do not end a sentence.
                if re.search(r'[.!؟?!؛…][»”"\)\]]*$',text):
                    sections.append(current);current=[]
            if current:sections.append(current)
        for section in sections:
            # New structure-aware methods split very long sentences into balanced units.
            if strategy in ('hierarchical','lexical_structure') and len(section)>size:
                parts=(len(section)+size-1)//size
                base,extra=divmod(len(section),parts)
                offset=0
                for j in range(parts):
                    end=offset+base+(j<extra)
                    units.append(section[offset:end]);offset=end
            else:
                units.extend(section[i:i+size] for i in range(0,len(section),size))
    return units

def pack(units,size,overlap):
    # Overlap only entire units, with a strict cap; oversized units already split.
    i=0
    while i<len(units):
        j=i;count=0
        while j<len(units) and count+len(units[j])<=size:
            count+=len(units[j]);j+=1
        if j==i:raise ValueError('Unit too large')
        yield [span for u in units[i:j] for span in u]
        if j==len(units):break
        next_i=j; reused=0
        while next_i>i+1 and reused+len(units[next_i-1])<=overlap:
            reused+=len(units[next_i-1]);next_i-=1
        # Do not emit a chunk with only previously emitted material.
        while next_i<j and reused+len(units[j])>size:
            reused-=len(units[next_i]);next_i+=1
        i=next_i

def balanced_pack(units,size,overlap,by_id,lexical=False):
    """Partition contiguous sentence units, minimizing chunk count, short cores, then
    boundary cost / imbalance. Add optional whole-unit overlap only into spare budget."""
    n=len(units)
    if not n:return
    if any(not 0<len(u)<=size for u in units):raise ValueError('Invalid sentence unit')
    penalties=[0]*(n+1)
    if lexical:
        vocab=[]
        for u in units:
            text=' '.join(by_id[pid]['raw_text'][a:b] for pid,a,b in u)
            vocab.append(set(re.findall(r'\w+',normalize(text)['search_relaxed'])))
        for j in range(1,n):
            a,b=vocab[j-1],vocab[j]
            # Integer Jaccard affinity. Splitting lexically related units costs more.
            penalties[j]=1000*len(a&b)//max(1,len(a|b))
    best=[None]*(n+1);end=[0]*n;best[n]=(0,0,0,0)
    for i in range(n-1,-1,-1):
        count=0
        for j in range(i,n):
            count+=len(units[j])
            if count>size:break
            tail=best[j+1]
            score=(1+tail[0],int(4*count<size)+tail[1],penalties[j+1]+tail[2],(size-count)**2+tail[3])
            if best[i] is None or score<best[i]:
                best[i]=score;end[i]=j+1
    i=0;prev=0
    while i<n:
        j=end[i];count=sum(map(len,units[i:j]));k=i;reused=0
        while k>prev and reused+len(units[k-1])<=min(overlap,size-count):
            k-=1;reused+=len(units[k])
        yield [span for u in units[k:j] for span in u]
        prev=i;i=j

def merge_spans(items):
    out=[]
    for pid,start,end in items:
        if out and out[-1]['paragraph_id']==pid and out[-1]['end']==start:out[-1]['end']=end
        else:out.append({'paragraph_id':pid,'start':start,'end':end})
    return out

def render(spans,by_id):
    return '\n'.join(by_id[s['paragraph_id']]['raw_text'][s['start']:s['end']] for s in spans)

def chunks(pars,docs,refs,sid,strategy,size,overlap):
    if strategy not in STRATEGIES or size<1 or overlap<0 or overlap>=size:raise ValueError('Invalid chunk configuration')
    by_id={p['paragraph_id']:p for p in pars};by_ref=collections.defaultdict(list)
    for e in refs:by_ref[e['paragraph_id']].append(e)
    for g in groups(pars,strategy in STRUCTURED):
        units=make_units(g,strategy,size,by_id)
        packed=balanced_pack(units,size,overlap,by_id,strategy=='lexical_structure') if strategy in ('hierarchical','lexical_structure') else pack(units,size,overlap)
        for items in packed:
            spans=merge_spans(items);raw=render(spans,by_id); views=normalize(raw)
            p=by_id[spans[0]['paragraph_id']];ids=list(dict.fromkeys(s['paragraph_id'] for s in spans))
            edges=[r for pid in ids for r in by_ref[pid]]
            config={'strategy':strategy,'max_words':size,'overlap_words_cap':overlap}
            yield {'chunk_id':digest([SCHEMA,sid,config,spans]),'snapshot_id':sid,'config':config,
                   'document_id':p['document_id'],'scope':p['scope'],'container_context':p['container_context'],
                   'heading_contexts':[json.loads(x) for x in dict.fromkeys(canonical(by_id[pid]['heading_context']) for pid in ids)],
                   'source_spans':spans,'raw_text':raw,'display_text':views['display_text'],'search_text':views['search_text'],
                   'search_relaxed':views['search_relaxed'],'word_count':len(items),'paragraph_note_refs':edges,
                   'paragraph_legacy_symbol_count':sum(len(by_id[pid]['legacy_symbols']) for pid in ids),
                   'release_allowed':docs[p['document_id']]['release_allowed'],'source_kind':docs[p['document_id']]['source_kind']}

def quality(pars,result,size,overlap=None):
    by_id={p['paragraph_id']:p for p in pars}
    eligible={p['paragraph_id'] for p in pars if (p['scope']=='body' or p['scope'].startswith(('footnotes:','endnotes:'))) and p['raw_text'].strip()}
    spans=collections.defaultdict(list);highwater={};total_covered=0;words=[];seen=set();short=0
    for c in result:
        assert c['chunk_id'] not in seen;seen.add(c['chunk_id'])
        assert c['raw_text']==render(c['source_spans'],by_id)
        views=normalize(c['raw_text'])
        assert all(c[k]==views[k] for k in ('display_text','search_text','search_relaxed'))
        repeated_words=0
        expected_headings=[json.loads(x) for x in dict.fromkeys(canonical(by_id[s['paragraph_id']]['heading_context']) for s in c['source_spans'])]
        assert c['heading_contexts']==expected_headings, 'Heading metadata mismatch'
        if c.get('config',{}).get('strategy') in STRUCTURED:
            assert len({group_key(by_id[s['paragraph_id']],True) for s in c['source_spans']})==1, 'Heading boundary crossed'
        assert 0<c['word_count']<=size and len(re.findall(r'\S+',c['raw_text']))==c['word_count']
        words.append(c['word_count']); short+=c['word_count']<size/4
        for s in c['source_spans']:
            p=by_id[s['paragraph_id']];assert s['paragraph_id'] in eligible
            assert p['document_id']==c['document_id'] and p['scope']==c['scope'] and p['container_context']==c['container_context']
            start,end=s['start'],s['end'];assert 0<=start<end<=len(p['raw_text'])
            pid=s['paragraph_id'];prior=highwater.get(pid,0)
            assert start<=prior, 'Source spans out of order or gapped'
            repeated_words+=len(re.findall(r'\S+',p['raw_text'][start:min(end,prior)]))
            highwater[pid]=max(prior,end)
            spans[pid].append((start,end));total_covered+=end-start
        assert repeated_words<c['word_count'], 'Chunk has no new source words'
        if overlap is not None: assert repeated_words<=overlap, 'Overlap cap exceeded'
    unique=0;miss=[]
    for pid in eligible:
        end=0;count=0
        for a,b in sorted(spans[pid]):
            if b>end: count+=b-max(a,end);end=b
        unique+=count
        if count!=len(by_id[pid]['raw_text']):miss.append(pid)
    expected=sum(len(by_id[pid]['raw_text']) for pid in eligible)
    short_groups=sum(4*sum(len(re.findall(r'\S+',p['raw_text'])) for p in g)<size for g in groups(pars,True))
    return {'chunks':len(result),'eligible_paragraphs':len(eligible),'covered_paragraphs':len(eligible)-len(miss),
            'eligible_chars':expected,'unique_chars_covered':unique,'coverage_ratio':unique/expected if expected else 1.0,
            'repeated_source_chars':total_covered-unique,'redundancy_ratio':(total_covered-unique)/expected if expected else 0.0,
            'mean_words':round(statistics.mean(words),3) if words else 0,'median_words':statistics.median(words) if words else 0,
            'max_words':max(words,default=0),'short_chunks':short,'short_chunk_ratio':short/len(words) if words else 0.0,'intrinsically_short_heading_groups':short_groups,'reconstruction':'pass','missing_paragraph_ids':sorted(miss)}

def main():
    a=argparse.ArgumentParser();a.add_argument('--snapshot',type=Path,required=True);a.add_argument('--output',type=Path,required=True);a.add_argument('--max-words',type=int,default=160);a.add_argument('--overlap-words',type=int,default=24);args=a.parse_args()
    m,pars,docs,refs=load_snapshot(args.snapshot);out=args.output;out.mkdir(parents=True,exist_ok=False);reports=[]
    for s in STRATEGIES:
        t=time.perf_counter();result=list(chunks(pars,docs,refs,m['snapshot_id'],s,args.max_words,args.overlap_words))
        q=quality(pars,result,args.max_words,args.overlap_words)
        if q['missing_paragraph_ids']:raise ValueError('Coverage failure')
        name=out/(s+'.jsonl');write_jsonl(name,result)
        # Confirm persisted data round-trips.
        assert list(jsonl(name))==result
        # Separate real vs synthetic statistics; the synthetic long document can dominate aggregates.
        strata={}
        for kind in sorted({d['source_kind'] for d in docs.values()}):
            subset=[p for p in pars if docs[p['document_id']]['source_kind']==kind]
            selected=[c for c in result if c['source_kind']==kind]
            strata[kind]=quality(subset,selected,args.max_words,args.overlap_words)
        q.update(strategy=s,seconds=time.perf_counter()-t,sha256=filehash(name),by_source_kind=strata);reports.append(q)
        print(s,canonical(q),flush=True)
    summary={'schema':SCHEMA,'snapshot_id':m['snapshot_id'],'max_words':args.max_words,'overlap_words_cap':args.overlap_words,
             'units':'whitespace-delimited words, not LLM tokens','excluded_paragraphs':sum(not ((p['scope']=='body' or p['scope'].startswith(('footnotes:','endnotes:'))) and p['raw_text'].strip()) for p in pars),'reports':reports}
    (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    print('SUMMARY:',out/'summary.json')
if __name__=='__main__':main()
