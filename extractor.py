"""PCS native DOCX extraction. No normalization, no OCR, no network."""
from __future__ import annotations
from pathlib import Path
import argparse, hashlib, json, zipfile
from collections import Counter
from lxml import etree as E

W='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
MC='{http://schemas.openxmlformats.org/markup-compatibility/2006}'
R='{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
SKIP={W+'del',W+'moveFrom'}
MAX_EXPANDED=250_000_000

def parse(data):
    return E.fromstring(data,E.XMLParser(resolve_entities=False,no_network=True,huge_tree=False))

def wval(node,path):
    x=node.find(path)
    return x.get(W+'val') if x is not None else None

class Extractor:
    def __init__(self,styles=None):
        self.styles=styles or {}; self.warnings=[]; self.alt_count=0; self.symbol_count=0
    def path(self,e):
        return e.getroottree().getpath(e)
    def children(self,e):
        for c in e:
            if not isinstance(c.tag,str) or c.tag in SKIP: continue
            if c.tag==MC+'AlternateContent':
                choices=c.findall(MC+'Choice'); fallback=c.find(MC+'Fallback')
                chosen=choices[0] if choices else fallback
                self.alt_count+=1
                # Choosing first stored Choice is deterministic; actual Word rendering may differ.
                if chosen is not None:
                    yield from self.children(chosen)
                else: self.warnings.append({'type':'empty_alternate_content','path':self.path(c)})
            else: yield c
    def inline(self,e):
        for c in self.children(e):
            t=c.tag
            if t==W+'t': yield {'type':'text','value':c.text or ''}
            elif t in (W+'tab',W+'ptab'): yield {'type':'text','value':'\t'}
            elif t in (W+'br',W+'cr'): yield {'type':'break','value':'\n','kind':c.get(W+'type','textWrapping')}
            elif t==W+'noBreakHyphen': yield {'type':'text','value':'\u2011'}
            elif t==W+'softHyphen': yield {'type':'text','value':'\u00ad'}
            elif t==W+'sym':
                self.symbol_count+=1
                yield {'type':'symbol','font':c.get(W+'font'),'char_hex':c.get(W+'char'),'path':self.path(c)}
            elif t in (W+'footnoteReference',W+'endnoteReference'):
                yield {'type':'footnote_reference' if t==W+'footnoteReference' else 'endnote_reference','note_id':c.get(W+'id')}
            elif t==W+'txbxContent':
                yield {'type':'textbox','path':self.path(c),'blocks':list(self.blocks(c))}
            elif t in (W+'instrText',W+'fldChar'):
                yield {'type':'field_instruction' if t==W+'instrText' else 'field_boundary','value':c.text or c.get(W+'fldCharType','')}
            elif t in (W+'pPr',W+'rPr',W+'delText',W+'lastRenderedPageBreak'): continue
            elif t in (W+'drawing',W+'pict',W+'object'):
                yield {'type':'embedded_object','kind':E.QName(c).localname,'path':self.path(c)}
                yield from self.inline(c)
            elif t==W+'hyperlink':
                yield {'type':'hyperlink_start','relationship_id':c.get(R+'id'),'anchor':c.get(W+'anchor')}
                yield from self.inline(c)
                yield {'type':'hyperlink_end'}
            else: yield from self.inline(c)
    def paragraph(self,e):
        seq=list(self.inline(e)); style=wval(e,W+'pPr/'+W+'pStyle')
        st=self.styles.get(style,{})
        level=wval(e,W+'pPr/'+W+'outlineLvl')
        if level is None: level=st.get('outline_level')
        num=e.find(W+'pPr/'+W+'numPr')
        return {'type':'paragraph','path':self.path(e),'style_id':style,'style_name':st.get('name'),
                'outline_level':level,'list_id':wval(num,W+'numId') if num is not None else None,
                'list_level':wval(num,W+'ilvl') if num is not None else None,
                'text':''.join(x['value'] for x in seq if x['type'] in ('text','break')),
                'segments':seq}
    def structural(self,e,target):
        for c in self.children(e):
            if c.tag==target: yield c
            elif c.tag in (W+'sdt',W+'sdtContent',W+'ins',W+'moveTo',W+'customXml'): yield from self.structural(c,target)
    def table(self,e):
        rows=[]
        for row in self.structural(e,W+'tr'):
            cells=[]
            for cell in self.structural(row,W+'tc'):
                vm=cell.find(W+'tcPr/'+W+'vMerge')
                cells.append({'path':self.path(cell),'grid_span':wval(cell,W+'tcPr/'+W+'gridSpan') or '1',
                              'vertical_merge':vm.get(W+'val','continue') if vm is not None else None,
                              'blocks':list(self.blocks(cell))})
            rows.append({'path':self.path(row),'cells':cells})
        return {'type':'table','path':self.path(e),'rows':rows}
    def blocks(self,e):
        for c in self.children(e):
            if c.tag==W+'p': yield self.paragraph(c)
            elif c.tag==W+'tbl': yield self.table(c)
            elif c.tag==W+'txbxContent': yield {'type':'textbox','path':self.path(c),'blocks':list(self.blocks(c))}
            elif c.tag in (W+'sectPr',W+'tcPr',W+'tblPr',W+'trPr'): continue
            elif c.tag in (W+'sdt',W+'sdtContent',W+'ins',W+'moveTo',W+'customXml'): yield from self.blocks(c)
            elif c.tag==W+'altChunk':
                self.warnings.append({'type':'unsupported_altChunk','path':self.path(c)})
            # Unknown top-level wrappers are retained as warnings, not silently interpreted.
            elif any(x.tag in (W+'p',W+'tbl') for x in c.iterdescendants() if isinstance(x.tag,str)):
                self.warnings.append({'type':'unhandled_block_wrapper','path':self.path(c),'tag':c.tag})

def iter_nodes(blocks):
    for b in blocks:
        yield b
        if b['type']=='paragraph':
            for x in b['segments']:
                if x['type']=='textbox':
                    yield x; yield from iter_nodes(x['blocks'])
        elif b['type']=='table':
            for row in b['rows']:
                for c in row['cells']: yield from iter_nodes(c['blocks'])
        elif b['type']=='textbox': yield from iter_nodes(b['blocks'])

def collect_style(z):
    if 'word/styles.xml' not in z.namelist(): return {}
    root=parse(z.read('word/styles.xml')); result={}
    for s in root.findall(W+'style'):
        sid=s.get(W+'styleId')
        result[sid]={'name':wval(s,W+'name'),'outline_level':wval(s,W+'pPr/'+W+'outlineLvl'),'based_on':wval(s,W+'basedOn')}
    for x in result.values():
        parent=x.get('based_on'); seen=set()
        while parent in result and parent not in seen:
            seen.add(parent)
            if x['outline_level'] is None: x['outline_level']=result[parent]['outline_level']
            parent=result[parent]['based_on']
    return result

def extract(path):
    path=Path(path)
    with zipfile.ZipFile(path) as z:
        if len(z.namelist())!=len(set(z.namelist())): raise ValueError('Duplicate ZIP entries')
        if sum(x.file_size for x in z.infolist())>MAX_EXPANDED: raise ValueError('expanded archive exceeds limit')
        ex=Extractor(collect_style(z)); body=parse(z.read('word/document.xml')).find(W+'body')
        blocks=list(ex.blocks(body)); notes={}; extras={}
        for name,tag in [('footnotes','footnote'),('endnotes','endnote')]:
            part='word/'+name+'.xml'; notes[name]={}
            if part not in z.namelist(): continue
            for n in parse(z.read(part)).findall(W+tag):
                if n.get(W+'type') not in (None,'normal'): continue
                nid=n.get(W+'id')
                if nid is None or nid in notes[name]: raise ValueError('Missing or duplicate note ID')
                notes[name][nid]=list(ex.blocks(n))
        for n in z.namelist():
            import re
            if re.fullmatch(r'word/(header|footer)[0-9]+\.xml',n): extras[n]=list(ex.blocks(parse(z.read(n))))
        nodes=list(iter_nodes(blocks))
        all_nodes=nodes+[b for groups in notes.values() for blocks in groups.values() for b in iter_nodes(blocks)]+[b for blocks in extras.values() for b in iter_nodes(blocks)]
        refs=[s for b in all_nodes if b['type']=='paragraph' for s in b['segments'] if s['type'] in ('footnote_reference','endnote_reference')]
        missing=[s for s in refs if s['note_id'] not in notes['footnotes' if s['type']=='footnote_reference' else 'endnotes']]
        if missing: ex.warnings.append({'type':'unresolved_note_references','refs':missing})
        if ex.symbol_count: ex.warnings.append({'type':'legacy_font_symbols','count':ex.symbol_count,'detail':'Raw character/font preserved; no guessed Unicode mapping.'})
        if ex.alt_count: ex.warnings.append({'type':'alternate_content','count':ex.alt_count,'detail':'First Choice or Fallback selected; not visual rendering.'})
        return {'schema_version':'0.4','file':path.name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
                'blocks':blocks,'notes':notes,'headers_footers':extras,
                'stats':dict(Counter(b['type'] for b in nodes)),'warnings':ex.warnings}

def main():
    a=argparse.ArgumentParser();a.add_argument('file',type=Path);a.add_argument('--output',type=Path,required=True);args=a.parse_args()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(extract(args.file),ensure_ascii=False,indent=2),encoding='utf-8')
if __name__=='__main__':main()
