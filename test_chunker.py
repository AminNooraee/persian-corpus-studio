import unittest
from chunker import chunks,quality,words,make_units,group_key,STRATEGIES
def p(ident,text,position=0,scope='body',ctx=None,heading=None):
    return {'paragraph_id':ident,'document_id':'doc','scope':scope,'position':position,'raw_text':text,'container_context':ctx or [],'heading_context':heading or [],'legacy_symbols':[]}
DOCS={'doc':{'source_kind':'test','release_allowed':False}}
class Tests(unittest.TestCase):
    def check(self,pars,strategy,size=3,overlap=1,refs=None):
        cs=list(chunks(pars,DOCS,refs or [],'snapshot',strategy,size,overlap))
        self.assertEqual(quality(pars,cs,size)['coverage_ratio'],1)
        self.assertEqual(cs,list(chunks(pars,DOCS,refs or [],'snapshot',strategy,size,overlap)))
        self.assertTrue(all(not c['release_allowed'] for c in cs))
        return cs
    def test_all_strategies_long_paragraph(self):
        pars=[p('a','  یک دو سه چهار پنج شش هفت هشت نه  ')]
        for s in STRATEGIES:self.check(pars,s)
    def test_exact_whitespace(self):
        pars=[p('a','  یک\tدو\nسه  ')]
        c=self.check(pars,'fixed',3,0)[0]
        self.assertEqual(c['raw_text'],pars[0]['raw_text'])
    def test_scope_and_table_boundaries(self):
        pars=[p('a','متن',0),p('b','جدول',1,ctx=[{'kind':'table_cell','path':'/t'}]),p('c','ادامه',2),p('n','پاورقی',0,scope='footnotes:1'),p('h','سربرگ',0,scope='word/header1.xml')]
        for s in STRATEGIES:
            cs=self.check(pars,s,5,0);self.assertEqual(len(cs),4)
    def test_note_metadata(self):
        pars=[p('a','متن',0),p('n','پاورقی',0,scope='footnotes:1')]
        ref={'paragraph_id':'a','kind':'footnotes','note_id':'1','resolved':True}
        cs=self.check(pars,'fixed',3,1,[ref]);self.assertEqual(cs[0]['paragraph_note_refs'],[ref])
    def test_heading_boundary(self):
        pars=[p('a','الف',0,heading=[{'paragraph_id':'a','level':0}]),p('b','ب',1,heading=[{'paragraph_id':'b','level':0}])]
        self.assertEqual(len(self.check(pars,'fixed',10,0)),1)
        self.assertEqual(len(self.check(pars,'sentence_structure',10,0)),2)
    def test_decimal_punctuation(self):
        par=p('a','عدد ۳.۱۴ است. جمله بعدی؟')
        units=make_units([par],'sentence_structure',20,{'a':par})
        self.assertEqual([len(u) for u in units],[3,2])
    def test_overlap_cap(self):
        cs=self.check([p('a','۱ ۲ ۳ ۴ ۵ ۶ ۷ ۸ ۹ ۱۰')],'fixed',4,1)
        self.assertEqual([c['word_count'] for c in cs],[4,4,4])
    def test_invalid_budget(self):
        with self.assertRaises(ValueError):list(chunks([p('a','الف')],DOCS,[],'x','fixed',2,2))
if __name__=='__main__':unittest.main()
