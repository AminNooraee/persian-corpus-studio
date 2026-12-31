import tempfile,unittest,shutil
from pathlib import Path
from docx import Document
from pipeline import run,read
def doc(path,text):
    d=Document();d.add_heading('فصل',1);d.add_paragraph(text);d.save(path)
class PipelineTests(unittest.TestCase):
    def test_incremental_and_failed_publish(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);inputs=root/'inputs';inputs.mkdir();ws=root/'workspace'
            doc(inputs/'a.docx','متن نمونه اول')
            p1,r1=run(inputs,ws,'paragraph',160,24,{})
            self.assertEqual((r1['extracted_new'],r1['chunked_new_documents']),(1,1))
            p2,r2=run(inputs,ws,'paragraph',160,24,{})
            self.assertEqual((r2['extraction_cache_hits'],r2['chunk_cache_hits']),(1,1))
            self.assertEqual((p1/'dataset.jsonl').read_bytes(),(p2/'dataset.jsonl').read_bytes())
            old_ids={x['id'] for x in read(p2/'dataset.json')}
            doc(inputs/'b.docx','متن نمونه دوم')
            p3,r3=run(inputs,ws,'paragraph',160,24,{})
            self.assertEqual((r3['extracted_new'],r3['extraction_cache_hits'],r3['chunked_new_documents'],r3['chunk_cache_hits']),(1,1,1,1))
            self.assertTrue(old_ids.issubset({x['id'] for x in read(p3/'dataset.json')}))
            shutil.copyfile(inputs/'a.docx',inputs/'alias.docx')
            p4,r4=run(inputs,ws,'paragraph',160,24,{})
            self.assertEqual(r4['document_count'],2)
            self.assertEqual(r4['corpus_summary']['source_aliases'],3)
            latest=read(ws/'LATEST.json')
            (inputs/'bad.docx').write_text('not a docx')
            with self.assertRaises(ValueError):run(inputs,ws,'paragraph',160,24,{})
            self.assertEqual(read(ws/'LATEST.json'),latest)
            self.assertTrue((p4/'dataset.json').exists())
            self.assertEqual(read(ws/'last_error.json')['status'],'error')
            (inputs/'bad.docx').unlink()
            # Changing chunk configuration must not repeat document extraction.
            p5,r5=run(inputs,ws,'fixed',4,1,{})
            self.assertEqual(r5['extracted_new'],0)
            self.assertEqual(r5['chunked_new_documents'],2)
    def test_empty_input_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            r=Path(t);i=r/'input';i.mkdir()
            with self.assertRaises(ValueError):run(i,r/'workspace','paragraph',160,24,{})
if __name__=='__main__':unittest.main()
