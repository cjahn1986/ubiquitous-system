"""Heraclitus: Diels (1922) Greek by DK number + Burnet (1920) English, matched through Bywater's numbers."""
import re, html
from html.parser import HTMLParser
class Text(HTMLParser):
    def __init__(self): super().__init__(); self.out = []; self.skip = 0
    def handle_starttag(self, tag, a):
        if tag in ('script', 'style', 'sup') or dict(a).get('class', '').find('reference') >= 0: self.skip += 1
        if tag in ('p', 'br', 'div', 'dd', 'li'): self.out.append('\n')
    def handle_endtag(self, tag):
        if tag in ('script', 'style', 'sup') and self.skip: self.skip -= 1
        if tag in ('p', 'div'): self.out.append('\n')
    def handle_data(self, d):
        if not self.skip: self.out.append(d)
def burnet(path):
    p = Text(); p.feed(open(path, encoding='utf-8').read()); t = ''.join(p.out)
    t = t[t.index('(1) It is wise to hearken'):].replace('\u200b', '')
    t = re.sub(r'\[\d+\]', '', t)                       # footnote markers
    t = t[:t.index('66.The doxographical tradition')]  # Burnet's numbered list ends with (129, 130); § 66 follows
    frs, last, prev = {}, 0, None
    for para in re.split(r'\n\s*\n', t):
        m = re.match(r'\s*\((\d{1,3}[a-z]?(?:\s*[-–,]\s*\d{1,3}[a-z]?)*)\)\s+(.*)', para, re.S)
        if not m:
            if prev and para.strip():                      # a fragment running over two paragraphs (e.g. 111)
                frs[prev]['text'] = (frs[prev]['text'] + ' ' + re.sub(r'\s*R\.\s?P\.\s*[\d\s,a-z.]*\.?\s*$', '', ' '.join(para.split()))).strip()
            continue
        nums = []
        for part in re.split(r'\s*,\s*', m.group(1)):
            a = re.split(r'\s*[-–]\s*', part)
            nums += [str(x) for x in range(int(a[0]), int(a[1]) + 1)] if len(a) == 2 else [a[0]]
        n = nums[0]
        order = lambda x: int(re.match(r'\d+', x).group(0)) + ((ord(x[-1]) - 96) / 100 if x[-1].isalpha() else 0)
        if order(n) <= last: break
        last = order(nums[-1])
        body = re.sub(r'\s*R\.\s?P\.\s*[\d\s,a-z.]*\.?\s*$', '', ' '.join(m.group(2).split()))   # Ritter & Preller refs
        prev = None
        if not body.startswith('Same as'): frs[n] = {'nums': nums, 'text': body.strip()}; prev = n   # skip Burnet's cross-references
    return frs
def diels(path):
    s = open(path, encoding='utf-8').read(); out = []
    for m in re.finditer(r'<div type="textpart" subtype="fragment"[^>]*n="([^"]+)">(.*?)</div>', s, re.S):
        n, body = m.group(1), m.group(2)
        lab = re.search(r'<label[^>]*>(.*?)</label>', body, re.S); bib = re.search(r'<bibl[^>]*>(.*?)</bibl>', body, re.S)
        lab = html.unescape(re.sub(r'<[^>]+>', '', lab.group(1))).strip() if lab else ''
        src = ' '.join(html.unescape(re.sub(r'<[^>]+>', '', bib.group(1))).split()) if bib else ''
        txt = re.sub(r'<(label|bibl)\b.*?</\1>', '', body, flags=re.S); txt = re.sub(r'<pb[^>]*/>', '', txt)
        txt = ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', txt)).split())
        inner = lab.strip('[] ').replace('Bywater', '')
        # "Anm." = mentioned in the note to that fragment; "vgl." = compare: neither is the same fragment
        byw = [t for t in re.findall(r'\d+[a-z]?', re.split(r'vgl', inner)[0]) if t != '0'] if re.match(r'\d', inner) and 'Anm' not in inner else []
        out.append({'n': n, 'label': lab, 'bywater': byw, 'source': src, 'text': txt})
    return out

def concordance(b, d):
    """Burnet entry key -> list of DK numbers"""
    by = {}
    for x in d:
        for t in x['bywater']: by.setdefault(t, []).append(x['n'])
    out = {}
    for k, v in b.items():
        dks = []
        for t in v['nums']:
            hit = by.get(t) or ([] if t[-1].isalpha() else [x for kk, xs in by.items() if re.match(r'\d+', kk).group(0) == t for x in xs])
            for x in hit or []:
                if x not in dks: dks.append(x)
        out[k] = dks
    out.update(MANUAL)
    return out
MANUAL = {'51a': ['4'],   # oxen and vetches: Diels labels B4 from Bywater's J. of Philology article, not by number
          '23': ['31'],    # "it becomes liquid sea, and is measured by the same tale": the second half of B31, under one Diels label
          '91a': ['113']}  # "thought is common to all": Diels labels B113 [91], Burnet numbers it 91a   # Burnet 51a (oxen and vetches) = DK B4, which Diels labels from Bywater's J. of Philology article, not by number
