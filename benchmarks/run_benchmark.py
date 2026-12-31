"""Reproducible synthetic integration/stress benchmark with explicit paragraph gold data."""
import argparse,json,sys,time
from pathlib import Path
from collections import defaultdict
from docx import Document
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from pipeline import run,read
from chunker import jsonl

def generate(root,count,long_paragraphs):
    root.mkdir(parents=True,exist_ok=False)
    gold={}
    for i in range(count):
        d=Document();name=f'case_{i:04d}.docx'
        title=f'فصل آزمایشی {i}';d.add_heading(title,1);expected=[title]
        sample=['متن فارسی با نیم‌فاصله','كِتاب و يَوم و ۱۲۳','عبارت ۳.۱۴ در متن. جمله دوم؟','خط اول\tخط دوم\nخط سوم','متن تکراری','دادهٔ آزمایش','عبارت دارای اعراب','نمونهٔ پژوهش نامرتبط','۰۰۱۲ و ٤٥٦','ـ'][i%10]
        d.add_paragraph(sample);expected.append(sample)
        if i%5==0:
            t=d.add_table(rows=2,cols=2)
            for cell,value in zip([c for row in t.rows for c in row.cells],['نام','مقدار','آزمایش','۱۲']):
                cell.text=value;expected.append(value)
        if i%5==1:
            sub='بخش دوم';d.add_heading(sub,2);expected.append(sub)
        if i%5==2:
            d.sections[0].header.paragraphs[0].text='سربرگ آزمایشی'
        if i%5==3:
            d.add_paragraph(sample);expected.append(sample)
        if i==count-1:
            for j in range(long_paragraphs):
                value=f'بند {j} '+('داده نمونه برای بررسی دقیق قطعه‌بندی. '*15).strip()
                d.add_paragraph(value);expected.append(value)
        d.save(root/name);gold[name]=expected
    return gold

def verify(ws,report,gold):
    snapshot=ws/'corpora'/report['snapshot_id']
    docs={d['document_id']:d['aliases'][0]['relative_path'] for d in jsonl(snapshot/'documents.jsonl')}
    actual=defaultdict(list)
    for p in jsonl(snapshot/'paragraphs.jsonl'):
        if p['scope']=='body':actual[docs[p['document_id']]].append(p['raw_text'])
    if dict(actual)!=gold:raise AssertionError('Gold paragraph mismatch')
    assert report['quality']['coverage_ratio']==1 and report['document_count']==len(gold)

def main():
    a=argparse.ArgumentParser();a.add_argument('--output',type=Path,required=True);a.add_argument('--documents',type=int,default=50);a.add_argument('--long-paragraphs',type=int,default=1000);args=a.parse_args()
    if args.documents<1 or args.long_paragraphs<0:raise ValueError('Invalid workload')
    root=args.output.resolve();root.mkdir(parents=True,exist_ok=False);inputs=root/'input';ws=root/'workspace'
    gold=generate(inputs,args.documents,args.long_paragraphs)
    (root/'gold.json').write_text(json.dumps(gold,ensure_ascii=False),encoding='utf-8')
    reports=[]
    for label in ('cold','warm'):
        t=time.perf_counter();dest,r=run(inputs,ws,'paragraph',160,24,{})
        elapsed=time.perf_counter()-t;verify(ws,r,gold)
        reports.append({'mode':label,'seconds':round(elapsed,3),'documents':r['document_count'],'records':r['dataset_records'],'coverage':r['quality']['coverage_ratio'],
                        'extraction_cache_hits':r['extraction_cache_hits'],'chunk_cache_hits':r['chunk_cache_hits'],'dataset_hashes':r['dataset_files']})
    assert reports[0]['dataset_hashes']==reports[1]['dataset_hashes']
    assert reports[1]['extraction_cache_hits']==reports[1]['chunk_cache_hits']==args.documents
    summary={'status':'pass','gold_body_paragraphs':sum(map(len,gold.values())),'workload':'synthetic; not semantic or visual fidelity','runs':reports}
    (root/'benchmark_summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print(json.dumps(summary,indent=2))
if __name__=='__main__':main()
