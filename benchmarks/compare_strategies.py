"""Compare all chunkers on exactly the same corpus, with no retrieval claims."""
from pathlib import Path
import argparse,csv,json,sys,time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from run_benchmark import generate,verify
import chunker,context_links
from pipeline import run

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--output',type=Path,required=True)
    ap.add_argument('--input',type=Path,help='Optional existing DOCX directory; default creates synthetic gold.')
    ap.add_argument('--documents',type=int,default=50)
    ap.add_argument('--long-paragraphs',type=int,default=1000)
    ap.add_argument('--max-words',type=int,default=160)
    ap.add_argument('--overlap-words',type=int,default=24)
    a=ap.parse_args();out=a.output.resolve()
    if a.documents<1 or a.long_paragraphs<0 or not 0<=a.overlap_words<a.max_words:raise ValueError('Invalid settings')
    if a.input and (out.is_relative_to(a.input.resolve()) or a.input.resolve().is_relative_to(out)):raise ValueError('Input/output must be disjoint')
    out.mkdir(parents=True,exist_ok=False)
    ws=out/'workspace'
    if a.input:inputs=a.input;gold=None
    else:
        inputs=out/'input';gold=generate(inputs,a.documents,a.long_paragraphs)
    _,baseline=run(inputs,ws,'paragraph',a.max_words,a.overlap_words,{})
    if gold is not None:verify(ws,baseline,gold)
    sid=baseline['snapshot_id'];m,pars,docs,refs=chunker.load_snapshot(ws/'corpora'/sid)
    rows=[]
    for s in chunker.STRATEGIES:
        t=time.perf_counter()
        cs=list(chunker.chunks(pars,docs,refs,sid,s,a.max_words,a.overlap_words))
        q=chunker.quality(pars,cs,a.max_words,a.overlap_words)
        assert q['coverage_ratio']==1 and not q['missing_paragraph_ids']
        graph=context_links.build(pars,cs,refs)
        q.update(strategy=s,seconds=round(time.perf_counter()-t,3),**context_links.metrics(graph))
        rows.append(q)
        print(s,json.dumps(q,ensure_ascii=False),flush=True)
    summary={'status':'pass','snapshot_id':sid,'documents':len(docs),'input_kind':'synthetic_gold' if gold is not None else 'local_documents',
             'max_words':a.max_words,'overlap_words_cap':a.overlap_words,'interpretation':'Structural comparison only; no semantic relevance or visual-layout accuracy claim.',
             'reports':rows}
    (out/'comparison.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding='utf-8')
    with (out/'comparison.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    print('COMPARISON:',out/'comparison.json')
if __name__=='__main__':main()
