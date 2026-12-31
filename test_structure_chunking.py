import tempfile,unittest
from pathlib import Path
from test_chunker import p,DOCS
from chunker import chunks,quality,STRATEGIES
import context_links
from pipeline import run,read
from test_quality import fixture,part,xml_p

class StructureTests(unittest.TestCase):
    def test_long_sentence_balanced(self):
        pars=[p('a',' '.join(['واژه']*161))]
        old=list(chunks(pars,DOCS,[],'x','sentence_structure',160,24))
        new=list(chunks(pars,DOCS,[],'x','hierarchical',160,24))
        self.assertEqual(quality(pars,old,160,24)['short_chunks'],1)
        self.assertEqual(quality(pars,new,160,24)['short_chunks'],0)
        self.assertEqual([c['word_count'] for c in new],[81,80])
        self.assertEqual(quality(pars,new,160,24)['coverage_ratio'],1)
    def test_boundary_and_determinism(self):
        pars=[p('a','الف ب ج د ه. '*12,0,heading=[{'paragraph_id':'a','level':0}]),
              p('b','متن دوم',1,heading=[{'paragraph_id':'b','level':0}]),
              p('n','پاورقی',0,scope='footnotes:1')]
        for s in ('hierarchical','lexical_structure'):
            cs=list(chunks(pars,DOCS,[],'x',s,16,3))
            self.assertEqual(cs,list(chunks(pars,DOCS,[],'x',s,16,3)))
            self.assertEqual(quality(pars,cs,16,3)['coverage_ratio'],1)
            self.assertTrue(all(len(c['heading_contexts'])==1 for c in cs))
    def test_lexical_boundary(self):
        # Count and short-core constraints tie; lexical alignment breaks the tie.
        pars=[p('a','سیب سیب. سیب سیب. سیب سیب. موز موز. موز موز.')]
        h=list(chunks(pars,DOCS,[],'x','hierarchical',6,0))
        l=list(chunks(pars,DOCS,[],'x','lexical_structure',6,0))
        self.assertEqual([c['word_count'] for c in h],[4,6])
        self.assertEqual([c['word_count'] for c in l],[6,4])
        self.assertEqual(quality(pars,l,6,0)['coverage_ratio'],1)
        self.assertEqual(len(h),len(l))
    def test_randomized_budgets_and_coverage(self):
        import random
        rng=random.Random(2026)
        for _ in range(60):
            size=rng.randint(1,25);overlap=rng.randrange(size)
            pars=[p(str(i),' '.join(rng.choice(['واژه','كِتاب','فارسی؟','۳.۱۴','نمونه.']) for _ in range(rng.randint(1,70))),i) for i in range(rng.randint(1,6))]
            for strategy in ('hierarchical','lexical_structure'):
                cs=list(chunks(pars,DOCS,[],'x',strategy,size,overlap))
                self.assertEqual(quality(pars,cs,size,overlap)['coverage_ratio'],1)
    def test_context_bidirectional_and_empty_note(self):
        h=[{'paragraph_id':'h','level':0}]
        pars=[p('h','فصل',0,heading=h),p('a','متن عربی',1,heading=h),p('b','ترجمه فارسی',2,heading=h),
              p('n','پاورقی',0,scope='footnotes:1'),p('empty','',0,scope='footnotes:2')]
        refs=[{'document_id':'doc','paragraph_id':'a','segment_index':1,'kind':'footnotes','note_id':n,'resolved':True} for n in ['1','2']]
        cs=list(chunks(pars,DOCS,refs,'snap','hierarchical',2,0))
        graph=context_links.build(pars,cs,refs)
        a=next(c for c in cs if c['source_spans'][0]['paragraph_id']=='a')
        note=next(c for c in cs if c['scope']=='footnotes:1')
        links=graph[a['chunk_id']]
        self.assertEqual(links['note_targets'][0]['target_chunk_ids'],[note['chunk_id']])
        self.assertEqual(links['note_targets'][1]['status'],'no_indexed_text')
        self.assertIn(a['chunk_id'],graph[note['chunk_id']]['note_backlinks'][0]['source_chunk_ids'])
        self.assertIsNotNone(links['next_chunk_id'])
        self.assertIsNone(graph[note['chunk_id']]['previous_chunk_id'])
        self.assertTrue(links['heading_paths'][0][0]['chunk_ids'])
    def test_table_row_peers(self):
        def cell(row,i):return [{'kind':'table_cell','table_path':'/tbl','cell_path':f'/tbl/{row}/{i}','row':row,'physical_cell':i}]
        pars=[p('a','الف',0,ctx=cell(0,0)),p('b','ب',1,ctx=cell(0,1)),p('c','ج',2,ctx=cell(1,0))]
        cs=list(chunks(pars,DOCS,[],'x','hierarchical',20,0));g=context_links.build(pars,cs,[])
        self.assertEqual(g[cs[0]['chunk_id']]['table_row_peer_chunk_ids'],[cs[1]['chunk_id']])
        self.assertEqual(g[cs[2]['chunk_id']]['table_row_peer_chunk_ids'],[])
        self.assertIsNone(g[cs[0]['chunk_id']]['next_chunk_id'])
    def test_pipeline_export_links(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);inp=root/'input';inp.mkdir();ws=root/'ws'
            fixture(inp/'a.docx','<w:p><w:r><w:t>متن</w:t><w:footnoteReference w:id="3"/></w:r></w:p>',
                    {'footnotes':part('footnotes','<w:footnote w:id="3">'+xml_p('پاورقی')+'</w:footnote>')})
            dest,report=run(inp,ws,'hierarchical',160,24,{})
            rows=read(dest/'dataset.json');body=next(r for r in rows if r['metadata']['scope']=='body')
            note=next(r for r in rows if r['metadata']['scope']=='footnotes:3')
            self.assertEqual(body['raw_text'],'متن')
            self.assertEqual(body['metadata']['context_links']['note_targets'][0]['target_chunk_ids'],[note['id']])
            self.assertEqual(report['context_links']['indexed_note_links'],1)
            dest2,r2=run(inp,ws,'hierarchical',160,24,{})
            self.assertEqual((dest/'dataset.jsonl').read_bytes(),(dest2/'dataset.jsonl').read_bytes())
            self.assertEqual(r2['chunk_cache_hits'],1)
if __name__=='__main__':unittest.main()
