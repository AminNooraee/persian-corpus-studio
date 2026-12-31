import copy,json,tempfile,unittest,zipfile
from pathlib import Path
from lxml import etree
from extractor import extract,Extractor,parse,W
from audit import audit,compare
from pipeline import run,read,check_audit,valid_cache
from chunker import chunks,quality
from test_chunker import p,DOCS
from test_extractor import body,p as xml_p
from quality_report import html_report

NS='xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
def part(tag,content):return f'<w:{tag} {NS}>{content}</w:{tag}>'
def fixture(path,content,extras=None):
    # Minimal OOXML package for parser regression, not an Office-rendering reference.
    with zipfile.ZipFile(path,'w') as z:
        z.writestr('word/document.xml',part('document','<w:body>'+content+'</w:body>'))
        for name,xml in (extras or {}).items():z.writestr('word/'+name+'.xml',xml)

class QualityTests(unittest.TestCase):
    def test_wrapped_cells(self):
        r=body('<w:tbl><w:sdt><w:sdtContent><w:tr><w:ins><w:tc>'+xml_p('متن')+'</w:tc></w:ins></w:tr></w:sdtContent></w:sdt></w:tbl>')
        a=compare(r,list(Extractor().blocks(r)))
        self.assertEqual(a['physical_cells_total'],1)
        self.assertTrue(a['cell_paths_exact'])
    def test_header_audit(self):
        with tempfile.TemporaryDirectory() as t:
            f=Path(t)/'a.docx';fixture(f,xml_p('بدنه'),{'header1':part('hdr',xml_p('سربرگ')),'footer1':part('ftr',xml_p('پابرگ'))})
            d=extract(f);check_audit(audit(f,d))
            d['headers_footers']['word/header1.xml'][0]['text']='wrong'
            with self.assertRaises(ValueError):check_audit(audit(f,d))
    def test_unresolved_reference_in_header(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);inputs=root/'in';inputs.mkdir()
            fixture(inputs/'a.docx',xml_p('متن'),{'header1':part('hdr','<w:p><w:r><w:footnoteReference w:id="42"/></w:r></w:p>')})
            with self.assertRaises(ValueError):run(inputs,root/'work','fixed',10,1,{})
            self.assertFalse((root/'work'/'LATEST.json').exists())
    def test_duplicate_note_ids(self):
        with tempfile.TemporaryDirectory() as t:
            f=Path(t)/'a.docx';fixture(f,xml_p('متن'),{'footnotes':part('footnotes','<w:footnote w:id="1">'+xml_p('الف')+'</w:footnote><w:footnote w:id="1">'+xml_p('ب')+'</w:footnote>')})
            with self.assertRaisesRegex(ValueError,'duplicate note'):extract(f)
    def test_partial_cache_manifest(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);(root/'qa.json').write_text('{}')
            from corpus import filehash
            (root/'cache_manifest.json').write_text(json.dumps({'files':{'qa.json':filehash(root/'qa.json')}}))
            self.assertFalse(valid_cache(root,{'qa.json','normalized.json','audit.json'}))
    def test_overlap_audit(self):
        pars=[p('a','یک دو سه چهار پنج شش هفت هشت')]
        cs=list(chunks(pars,DOCS,[],'x','fixed',4,2))
        self.assertEqual(quality(pars,cs,4,2)['coverage_ratio'],1)
        with self.assertRaisesRegex(AssertionError,'Overlap cap'):quality(pars,cs,4,1)
    def test_search_view_tamper(self):
        pars=[p('a','سلام')]
        cs=list(chunks(pars,DOCS,[],'x','fixed',4,0));cs[0]['search_text']='tampered'
        with self.assertRaises(AssertionError):quality(pars,cs,4,0)
    def test_report_and_empty_document(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);inputs=root/'in';inputs.mkdir();ws=root/'work'
            fixture(inputs/'a.docx',xml_p('متن')+xml_p('متن')+xml_p('ـ'))
            fixture(inputs/'empty.docx',xml_p(''))
            dest,r=run(inputs,ws,'paragraph',1,0,{})
            report=read(dest/'quality_report.json')
            self.assertEqual(report['flag_counts']['no_eligible_chunks'],1)
            self.assertEqual(report['flag_counts']['repeated_search_paragraphs'],1)
            self.assertEqual(report['flag_counts']['empty_search_chunks'],1)
            self.assertEqual(r['quality']['coverage_ratio'],1)
            self.assertTrue(Path(read(ws/'LATEST.json')['quality_html']).is_file())
            report['documents'][0]['source_paths']=['<script>alert(1)</script>']
            self.assertNotIn('<script>',html_report(report))
if __name__=='__main__':unittest.main()
