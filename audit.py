"""Independent XML inventory and structural comparison. Not visual ground truth."""
from pathlib import Path
import re
from collections import Counter
from zipfile import ZipFile
from lxml import etree as E
from extractor import iter_nodes

NS={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main','mc':'http://schemas.openxmlformats.org/markup-compatibility/2006'}
W='{'+NS['w']+'}'
# XPath: final revision view, first Choice, fallback only when no Choice.
CANON='not(ancestor::w:del or ancestor::w:moveFrom or ancestor::mc:Choice[preceding-sibling::mc:Choice] or ancestor::mc:Fallback[preceding-sibling::mc:Choice])'

def xml(data):
    return E.fromstring(data,E.XMLParser(resolve_entities=False,no_network=True))
def xp(root,expr):
    return root.xpath(expr,namespaces=NS)
def inv(root):
    paragraphs=xp(root,'.//w:p['+CANON+']')
    tables=xp(root,'.//w:tbl['+CANON+']')
    boxes=xp(root,'.//w:txbxContent['+CANON+']')
    records={}
    for p in paragraphs:
        # Select runs belonging to this paragraph, not text in embedded paragraphs.
        elems=xp(p,'.//*[self::w:t or self::w:tab or self::w:ptab or self::w:br or self::w:cr or self::w:noBreakHyphen or self::w:softHyphen or self::w:sym or self::w:footnoteReference or self::w:endnoteReference]['+CANON+' and not(ancestor::w:pPr or ancestor::w:rPr)]')
        tokens=[]; notes=[]; symbols=[]
        for e in elems:
            nearest=xp(e,'ancestor::w:p[1]')
            if not nearest or nearest[0]!=p: continue
            k=E.QName(e).localname
            if k=='t': tokens.append(e.text or '')
            elif k in ('tab','ptab'): tokens.append('\t')
            elif k in ('br','cr'): tokens.append('\n')
            elif k=='noBreakHyphen': tokens.append('\u2011')
            elif k=='softHyphen': tokens.append('\u00ad')
            elif k=='sym': symbols.append((e.get(W+'font'),e.get(W+'char')))
            else: notes.append((k,e.get(W+'id')))
        records[p.getroottree().getpath(p)]=(''.join(tokens),notes,symbols)
    return records,{t.getroottree().getpath(t) for t in tables},{b.getroottree().getpath(b) for b in boxes}

def compare(root,blocks):
    expected,tables,boxes=inv(root); actual={}; at=[]; ab=[]; dup=0
    for b in iter_nodes(blocks):
        k=b['path']; typ=b['type']
        if typ=='paragraph':
            if k in actual: dup+=1
            notes=[('footnoteReference' if s['type']=='footnote_reference' else 'endnoteReference',s['note_id']) for s in b['segments'] if s['type'] in ('footnote_reference','endnote_reference')]
            symbols=[(s['font'],s['char_hex']) for s in b['segments'] if s['type']=='symbol']
            actual[k]=(b['text'],notes,symbols)
        elif typ=='table': at.append(k)
        elif typ=='textbox': ab.append(k)
    er=[k for k,v in expected.items() if v[0].strip()]
    refs=sum(len(v[1]) for v in expected.values()); syms=sum(len(v[2]) for v in expected.values())
    expected_cells={c.getroottree().getpath(c) for c in xp(root,'.//w:tc['+CANON+']')}
    actual_cell_paths=[c['path'] for b in iter_nodes(blocks) if b['type']=='table' for row in b['rows'] for c in row['cells']]
    count_cells=len(expected_cells)
    actual_cells=sum(len(row['cells']) for b in iter_nodes(blocks) if b['type']=='table' for row in b['rows'])
    return dict(paragraphs_total=len(expected),paragraphs_exact=sum(actual.get(k)==v for k,v in expected.items()),
                nonempty_total=len(er),nonempty_text_exact=sum(k in actual and actual[k][0]==expected[k][0] for k in er),
                missing_paragraph_paths=list(expected.keys()-actual.keys()),extra_paragraph_paths=list(actual.keys()-expected.keys()),
                duplicate_paragraph_paths=dup,paragraph_order_exact=list(expected)==list(actual),
                tables_total=len(tables),tables_found=len(tables.intersection(at)),table_paths_exact=len(at)==len(tables) and set(at)==tables,
                physical_cells_total=count_cells,physical_cells_found=actual_cells,cell_paths_exact=len(actual_cell_paths)==count_cells and set(actual_cell_paths)==expected_cells,
                textboxes_total=len(boxes),textboxes_found=len(boxes.intersection(ab)),textbox_paths_exact=len(ab)==len(boxes) and set(ab)==boxes,
                note_refs_total=refs,note_refs_exact=sum(len(v[1]) for k,v in expected.items() if k in actual and actual[k][1]==v[1]),
                symbols_total=syms,symbols_exact=sum(len(v[2]) for k,v in expected.items() if k in actual and actual[k][2]==v[2]))

def audit(path,d):
    with ZipFile(path) as z:
        root=xml(z.read('word/document.xml')); body=xp(root,'./w:body')[0]
        body_report=compare(body,d['blocks']); notes={}
        for name,tag in [('footnotes','footnote'),('endnotes','endnote')]:
            p='word/'+name+'.xml'
            if p not in z.namelist(): continue
            nr=xml(z.read(p)); checks={}
            for n in xp(nr,'./w:'+tag+'[not(@w:type) or @w:type="normal"]'):
                nid=n.get(W+'id'); checks[nid]=compare(n,d['notes'][name].get(nid,[]))
            notes[name]=checks
        extras={n:compare(xml(z.read(n)),d['headers_footers'].get(n,[])) for n in z.namelist() if re.fullmatch(r'word/(header|footer)[0-9]+\.xml',n)}
        if set(extras)!=set(d['headers_footers']): raise ValueError('Header/footer inventory mismatch')
        return {'body':body_report,'notes':notes,'headers_footers':extras,
                'raw_xml_table_count':len(xp(body,'.//w:tbl')),
                'raw_xml_paragraph_count':len(xp(body,'.//w:p')),
                'audit_scope':'Canonical OOXML structural inventory; not visual/human reference'}
