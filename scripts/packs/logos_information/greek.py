"""Clean Bekker (1837) Greek for a De anima chapter, with Bekker line markers transferred from Ross (1956)."""
import re, html, unicodedata, difflib
SKIP = ('note', 'bibl', 'del', 'figure', 'gap', 'ref', 'fw', 'head')
def raw_chapter(s, book, ch):
    i = s.index(f'subtype="book" n="{book}"'); j = s.index(f'subtype="chapter" n="{ch}"', i)
    k = s.find('<div', j + 30); t = s[j:k if k > 0 else None]; return t[t.index('>') + 1:]
def to_text(t):
    for tag in SKIP: t = re.sub(rf'<{tag}\b.*?</{tag}>', '', t, flags=re.S)
    t = re.sub(r'<[^>]+>', ' ', t); return re.sub(r'\s+', ' ', html.unescape(t)).strip()
def fold(w): return ''.join(c for c in unicodedata.normalize('NFD', w) if not unicodedata.combining(c)).lower().replace('ς', 'σ')
def words(t): return [m for m in re.finditer(r'[^\W\d_]+', t)]
def ross_markers(s, book, ch, start):
    t = raw_chapter(s, book, ch); page, col, last, out = int(start[:-1]), start[-1], 0, []
    def lb(m):
        nonlocal page, col, last
        n = int(m.group(1))
        if n % 5: return ' '
        if n < last: col, page = ('b', page) if col == 'a' else ('a', page + 1)
        last = n; return f' MARK{page}{col}{n} '
    t = to_text(re.sub(r'<lb n="(\d+)"\s*/>', lb, t))
    toks, marks = [], []
    for m in re.finditer(r'MARK(\d+[ab]\d+)|([^\W\d_]+)', t):
        if m.group(1): marks.append((len(toks), m.group(1)))
        else: toks.append(fold(m.group(2)))
    return toks, marks
def chapter(bekker_path, ross_path, book, ch, start):
    b = to_text(re.sub(r'<lb\s*/>', ' ', raw_chapter(open(bekker_path, encoding='utf-8').read(), book, ch)))
    rtoks, marks = ross_markers(open(ross_path, encoding='utf-8').read(), book, ch, start)
    bw = words(b); btoks = [fold(m.group(0)) for m in bw]
    sm = difflib.SequenceMatcher(None, rtoks, btoks, autojunk=False)
    r2b = {}
    for a, bb, n in sm.get_matching_blocks():
        for k in range(n): r2b[a + k] = bb + k
    inserts = []
    for ri, label in marks:
        j = next((r2b[x] for x in range(ri, min(ri + 6, len(rtoks))) if x in r2b), None)   # nearest matched word at/after the marker
        if j is not None: inserts.append((bw[j].start(), label))
    for pos, label in sorted(inserts, reverse=True): b = b[:pos] + f'[{label}] ' + b[pos:]
    return b, sm.ratio(), len(marks), len(inserts)
GREEK = re.compile(r'[\u0370-\u03ff\u1f00-\u1fff]')
def split_units(text, anchors):
    """Split before each anchor (matched on Greek letters only, ignoring accents, case and punctuation)."""
    idx = [i for i, c in enumerate(text) if GREEK.match(c)]; letters = ''.join(fold(text[i]) for i in idx)
    cuts = [0]
    for a in anchors[1:]:
        key = ''.join(fold(c) for c in a if GREEK.match(c))
        hits = [m.start() for m in re.finditer(re.escape(key), letters)]
        assert len(hits) >= 1, f'anchor not found: {a}'
        pos = idx[next(h for h in hits if idx[h] > cuts[-1])]
        pre = re.search(r'\[\d+[ab]\d+\]\s*$', text[:pos])      # a line marker just before the anchor belongs to the new unit
        cuts.append(pre.start() if pre else pos)
    return [text[a:b].strip() for a, b in zip(cuts, cuts[1:] + [len(text)])]
