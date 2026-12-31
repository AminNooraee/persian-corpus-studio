"""PCS 0.5: non-destructive Unicode normalization; structure and source text retained."""
from __future__ import annotations
import copy, hashlib, json, re, unicodedata as ud
from collections import Counter

POLICY={
    'id':'pcs.fa-ar.search.v1',
    'display':'NFC only',
    'search':'NFC; Arabic presentation form compatibility expansion; Arabic/Persian digit folding; Arabic yeh/kaf folding; tatweel removal; selected invisible directional controls removed; whitespace folded; ZWNJ kept; Arabic vowels kept',
    'relaxed':'search plus Arabic vowel marks U+064B–U+0652 and U+0670 removed; ZWNJ converted into space',
    'raw':'original phase4 text and segments unchanged',
    'legacy_symbols':'font and code retained in source segments; not rendered or guessed',
    'language':'no automatic language identification or spelling correction; folds apply only to search views',
}
DIGITS=str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩','01234567890123456789')
LETTERS=str.maketrans({'ي':'ی','ك':'ک'})
BIDI=set('\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069')
VOWELS={chr(x) for x in range(0x064B,0x0653)}|{'\u0670'}
def normalize(text):
    """Return text views and counts of character-level changes; no source edits."""
    edits=Counter()
    def step(s,fn,key):
        t=fn(s)
        if t!=s: edits[key]+=1
        return t
    display=step(text,lambda x:ud.normalize('NFC',x),'nfc')
    def forms(s):
        return ''.join(ud.normalize('NFKC',c) if 0xfb50<=ord(c)<=0xfdff or 0xfe70<=ord(c)<=0xfefc else c for c in s)
    v=step(display,forms,'presentation_forms')
    v=step(v,lambda s:s.translate(DIGITS),'digit_fold')
    v=step(v,lambda s:s.translate(LETTERS),'yeh_kaf_fold')
    v=step(v,lambda s:s.replace('\u0640',''),'tatweel')
    v=step(v,lambda s:''.join(c for c in s if c not in BIDI),'bidi_controls')
    v=step(v,lambda s:' '.join(s.split()),'whitespace')
    v=step(v,lambda s:ud.normalize('NFC',s),'final_nfc')
    r=step(v,lambda s:''.join(c for c in s if c not in VOWELS),'relaxed_vowels')
    r=step(r,lambda s:' '.join(s.replace('\u200c',' ').split()),'relaxed_zwnj')
    r=ud.normalize('NFC',r)
    return {'display_text':display,'search_text':v,'search_relaxed':r,'changes':sorted(edits)}

def nodes(blocks):
    for b in blocks:
        if b['type']=='paragraph':
            yield b
            for s in b['segments']:
                if s['type']=='textbox':yield from nodes(s['blocks'])
        elif b['type']=='table':
            for row in b['rows']:
                for c in row['cells']:yield from nodes(c['blocks'])
        elif b['type']=='textbox': yield from nodes(b['blocks'])

def scoped(doc):
    for p in nodes(doc['blocks']):yield 'body',p
    for kind,notes in doc['notes'].items():
        for ident,blocks in notes.items():
            for p in nodes(blocks):yield kind+':'+str(ident),p
    for part,blocks in doc['headers_footers'].items():
        for p in nodes(blocks):yield part,p

def pid(doc,scope,p):
    # Delimited canonical tuple; stable within an immutable DOCX revision.
    raw=json.dumps([doc['sha256'],scope,p['path']],ensure_ascii=False,separators=(',',':'))
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()

def stable_hash(obj):
    return hashlib.sha256(json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')).hexdigest()

def transform(doc):
    if doc.get('schema_version')!='0.4':
        raise ValueError('expected an original phase4 document schema 0.4')
    before=stable_hash(doc); out=copy.deepcopy(doc); counters=Counter(); seen=set(); issues=Counter()
    for scope,p in scoped(out):
        if 'normalization' in p or 'paragraph_id' in p:raise ValueError('already annotated')
        ident=pid(out,scope,p)
        if ident in seen:raise ValueError('duplicate paragraph identity: '+scope+' '+p['path'])
        seen.add(ident); views=normalize(p['text'])
        p['paragraph_id']=ident
        p['normalization']={**views,'scope':scope,'source_text_sha256':hashlib.sha256(p['text'].encode('utf-8')).hexdigest()}
        counters['paragraphs']+=1
        counters['nonempty']+=bool(p['text'].strip())
        counters['display_changed']+=views['display_text']!=p['text']
        counters['search_changed']+=views['search_text']!=p['text']
        counters['relaxed_changed']+=views['search_relaxed']!=views['search_text']
        counters['search_empty_from_nonempty']+=bool(p['text'].strip()) and not bool(views['search_text'])
        for edit in views['changes']:counters['rule_'+edit]+=1
        for s in p['segments']:
            if s['type']=='symbol':issues['unmapped_legacy_symbols']+=1
        for c in p['text']:
            if c=='\ufffd':issues['replacement_characters']+=1
            elif c=='\ufffc':issues['object_replacement_characters']+=1
            elif ud.category(c)=='Co':issues['private_use_characters']+=1
            elif ud.category(c)=='Cc' and c not in '\n\r\t':issues['unexpected_controls']+=1
            elif ud.category(c)=='Cf' and c not in BIDI and c not in ('\u200c','\u200d','\u00ad'):issues['other_format_characters']+=1
        if normalize(views['search_text'])['search_text']!=views['search_text']:
            raise AssertionError('search view not idempotent')
        if normalize(views['search_relaxed'])['search_relaxed']!=views['search_relaxed']:
            raise AssertionError('relaxed view not idempotent')
    # Round-trip proof: stripping ONLY new fields yields the original JSON object.
    reverse=copy.deepcopy(out)
    for scope,p in scoped(reverse):
        del p['paragraph_id'];del p['normalization']
    raw_preserved=stable_hash(reverse)==before and reverse==doc and stable_hash(doc)==before
    if not raw_preserved:raise AssertionError('source structure changed')
    out['normalization_policy']=POLICY
    out['source_json_sha256']=before
    return out,{'raw_preserved':raw_preserved,'unique_paragraph_ids':len(seen),'idempotence':'pass',
                'counts':dict(counters),'issues':dict(issues),'source_json_sha256':before}
