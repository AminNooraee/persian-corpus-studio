import unittest,tempfile,json,copy,csv
from pathlib import Path
from corpus import build,extract_records,digest,sha_text
def make_p(scope,path,text,extra=()):
    did='a'*64
    return {'type':'paragraph','path':path,'text':text,'segments':[{'type':'text','value':text},*extra],
            'paragraph_id':sha_text(json.dumps([did,scope,path],ensure_ascii=False,separators=(',',':'))),
            'normalization':{'scope':scope,'source_text_sha256':sha_text(text),'display_text':text,'search_text':text,'search_relaxed':text,'changes':[]}}
def document():
    p=make_p('body','/p','متن',[{'type':'footnote_reference','note_id':'1'}])
    n=make_p('footnotes:1','/p','پاورقی')
    d={'schema_version':'0.4','file':'test.docx','sha256':'a'*64,'blocks':[p],'notes':{'footnotes':{'1':[n]},'endnotes':{}},'headers_footers':{}}
    raw=copy.deepcopy(d)
    for b in [raw['blocks'][0],raw['notes']['footnotes']['1'][0]]: b.pop('normalization');b.pop('paragraph_id')
    d['source_json_sha256']=digest(raw);d['normalization_policy']={'id':'pcs.fa-ar.search.v1'}
    return d
class Tests(unittest.TestCase):
    def test_note_relation(self):
        p,n,e=extract_records(document());self.assertEqual((len(p),len(n),len(e)),(2,1,1));self.assertTrue(e[0]['resolved'])
    def test_missing_note(self):
        d=document();d['notes']['footnotes']={};self.assertFalse(extract_records(d)[2][0]['resolved'])
    def test_bad_provenance(self):
        d=document();d['blocks'][0]['text']='modified'
        with self.assertRaises(ValueError):extract_records(d)
    def test_snapshot_reproducible_and_corruption_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'input';(root/'test').mkdir(parents=True)
            d=document();(root/'test'/'normalized.json').write_text(json.dumps(d),encoding='utf-8')
            fields=['file','status','raw_preserved','idempotence','sha256','paragraphs','unique_paragraph_ids']
            with (root/'summary.csv').open('w',newline='',encoding='utf-8') as f:
                w=csv.writer(f);w.writerow(fields);w.writerow(['test.docx','ok','True','pass','a'*64,2,2])
            output=Path(tmp)/'output';dest,m=build(root,output,{})
            self.assertEqual(m['summary']['paragraphs'],2)
            self.assertEqual(build(root,output,{})[0],dest)
            (dest/'paragraphs.jsonl').write_text('corrupt',encoding='utf-8')
            with self.assertRaises(ValueError):build(root,output,{})
if __name__=='__main__':unittest.main()
