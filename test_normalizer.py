import unittest,copy
from normalizer import normalize,transform,scoped
def paragraph(path,text,segments=None):
    return {'type':'paragraph','path':path,'text':text,'segments':segments if segments is not None else [{'type':'text','value':text}]}
class Tests(unittest.TestCase):
    def test_mixed_text(self):
        s='كتاب ۱۲٣ مي‌روم؛ بِسْمِ اللَّهِ'
        n=normalize(s)
        self.assertEqual(n['display_text'],s)
        self.assertEqual(n['search_text'],'کتاب 123 می‌روم؛ بِسْمِ اللَّهِ')
        self.assertEqual(n['search_relaxed'],'کتاب 123 می روم؛ بسم الله')
    def test_arabic_distinctions(self):
        s='عَلَى إِنَّ أُمَّة ة ه ء ى ي'
        n=normalize(s)
        self.assertEqual(n['display_text'],s)
        self.assertEqual(n['search_relaxed'],'على إن أمة ة ه ء ى ی')
    def test_presentation_and_controls(self):
        n=normalize('ﻛﺘﺎﺏ\u200f\u0640\t۱۲\n')
        self.assertEqual(n['search_text'],'کتاب 12')
    def test_no_spelling_guess(self):
        self.assertEqual(normalize('می روم')['search_text'],'می روم')
        self.assertEqual(normalize('میروم')['search_text'],'میروم')
    def test_structure_and_scope(self):
        box=paragraph('/p1/textbox/p1','داخل')
        body=paragraph('/p1','متن',[{'type':'text','value':'متن'},{'type':'textbox','blocks':[box]},{'type':'symbol','font':'x','char_hex':'F072'},{'type':'footnote_reference','note_id':'1'}])
        note=paragraph('/p1','پاورقی')
        d={'schema_version':'0.4','sha256':'a'*64,'blocks':[body],'notes':{'footnotes':{'1':[note]},'endnotes':{}},'headers_footers':{}}
        original=copy.deepcopy(d)
        result,qa=transform(d)
        self.assertEqual(d,original)
        self.assertTrue(qa['raw_preserved'])
        self.assertEqual(qa['unique_paragraph_ids'],3)
        self.assertEqual(qa['issues']['unmapped_legacy_symbols'],1)
        self.assertEqual(list(scoped(result))[0][1]['segments'][-1],body['segments'][-1])
        self.assertEqual(transform(d)[0],result)
    def test_duplicate_rejected(self):
        d={'schema_version':'0.4','sha256':'a'*64,'blocks':[paragraph('/p','a'),paragraph('/p','b')],'notes':{},'headers_footers':{}}
        with self.assertRaises(ValueError):transform(d)
    def test_idempotence(self):
        for s in ['ﻻ ۱۲۳\u200e','بِسْمِ اللَّهِ','کـتاب\u200c من','ا\u0654']:
            n=normalize(s)
            self.assertEqual(normalize(n['search_text'])['search_text'],n['search_text'])
            self.assertEqual(normalize(n['search_relaxed'])['search_relaxed'],n['search_relaxed'])
if __name__=='__main__':unittest.main()
