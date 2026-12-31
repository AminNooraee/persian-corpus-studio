import unittest
from extractor import Extractor,iter_nodes,parse
from audit import compare
NS='xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
def body(s): return parse(('<w:body '+NS+'>'+s+'</w:body>').encode())
def p(s):return '<w:p><w:r><w:t>'+s+'</w:t></w:r></w:p>'
def tbl(s):return '<w:tbl><w:tr><w:tc>'+s+'</w:tc></w:tr></w:tbl>'

class Tests(unittest.TestCase):
    def check(self,r):
        ex=Extractor();blocks=list(ex.blocks(r));a=compare(r,blocks)
        self.assertEqual(a['paragraphs_exact'],a['paragraphs_total'])
        self.assertTrue(a['paragraph_order_exact'])
        self.assertTrue(a['table_paths_exact'])
        self.assertTrue(a['textbox_paths_exact'])
        return blocks
    def test_tab_stop_not_text_and_symbol(self):
        r=body('<w:p><w:pPr><w:tabs><w:tab w:val="left" w:pos="900"/></w:tabs></w:pPr><w:r><w:t>می‌روم</w:t><w:tab/><w:t>بِسْمِ</w:t><w:sym w:font="Legacy" w:char="F072"/></w:r></w:p>')
        b=self.check(r)[0];self.assertEqual(b['text'],'می‌روم\tبِسْمِ')
        self.assertEqual(b['segments'][-1]['char_hex'],'F072')
    def test_nested_table_and_merge(self):
        r=body('<w:tbl><w:tr><w:tc><w:tcPr><w:gridSpan w:val="2"/></w:tcPr>'+p('outer')+tbl(p('inner'))+'</w:tc></w:tr></w:tbl>')
        b=self.check(r)[0];self.assertEqual(b['rows'][0]['cells'][0]['grid_span'],'2')
        self.assertEqual([n['text'] for n in iter_nodes([b]) if n['type']=='paragraph'],['outer','inner'])
    def test_alternate_textbox(self):
        a='<w:p><w:r><w:t>قبل</w:t><mc:AlternateContent><mc:Choice Requires="wps"><w:txbxContent>'+tbl(p('درون'))+'</w:txbxContent></mc:Choice><mc:Fallback><w:txbxContent>'+tbl(p('تکرار'))+'</w:txbxContent></mc:Fallback></mc:AlternateContent><w:t>بعد</w:t></w:r></w:p>'
        b=self.check(body(a));self.assertEqual(b[0]['text'],'قبلبعد')
        self.assertEqual([x['text'] for x in iter_nodes(b) if x['type']=='paragraph'],['قبلبعد','درون'])
    def test_note_and_revision(self):
        a='<w:p><w:r><w:t>محتوا</w:t><w:footnoteReference w:id="42"/></w:r><w:del>'+p('حذف')+'</w:del><w:ins><w:r><w:t> جدید</w:t></w:r></w:ins></w:p>'
        b=self.check(body(a))[0];self.assertEqual(b['text'],'محتوا جدید')
        self.assertIn({'type':'footnote_reference','note_id':'42'},b['segments'])
    def test_audit_detects_missing(self):
        a=compare(body(p('expected')),[])
        self.assertEqual(a['paragraphs_total'],1);self.assertEqual(a['paragraphs_exact'],0)
        self.assertFalse(a['paragraph_order_exact'])
if __name__=='__main__':unittest.main()
