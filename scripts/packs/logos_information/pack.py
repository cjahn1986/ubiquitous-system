"""Build the pack from cached sources: pack.py MODULE_DIR SOURCE_DIR OUT (run build.py, which fetches the sources first)."""
import json, re, sys, time
sys.path.insert(0, sys.argv[1]); import heraclitus as H, greek
SP, OUT = sys.argv[2], sys.argv[3]
NOW = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
def tei_verses(path, chapter):
    s = open(f'{SP}/tei/{path}', encoding='utf-8').read(); i = s.index(f'subtype="chapter" n="{chapter}"'); k = s.find('subtype="chapter"', i + 30)
    out = []
    for m in re.finditer(r'subtype="verse" n="(\d+)">(.*?)</div>', s[i:k if k > 0 else None], re.S):
        t = re.sub(r'<head\b.*?</head>', '', m.group(2), flags=re.S); t = ' '.join(re.sub(r'<[^>]+>', ' ', t).split())
        out.append({'ref': f'{chapter}.{m.group(1)}', 'text': t})
    return out
PACK = 'Logos ↔ Information reading pack'
def doc(id, title, author, lang, era, segs, source, notes, work, tags):
    return {'id': id, 'title': title, 'author': author, 'kind': 'classic', 'lang': lang, 'era': era, 'collection': PACK, 'tags': tags,
            'source': source, 'notes': notes, 'segments': segs, 'meta': {'work': work, 'pack': 'logos-information'}, 'added': NOW, 'by': 'reading-pack'}
docs = []
# ---- John 1 ------------------------------------------------------------------------------------
docs.append(doc('pack-li-john1-grc', 'John 1 — Greek (Westcott & Hort)', 'Gospel of John', 'grc', 'ancient', tei_verses('tlg0031.tlg004.perseus-grc2.xml', 1),
    'https://github.com/PerseusDL/canonical-greekLit (tlg0031.tlg004.perseus-grc2)',
    'Westcott & Hort, The New Testament in the Original Greek (1881). Perseus Digital Library, CC BY-SA 4.0. Note WH\'s punctuation of 1:3-4 ("…οὐδὲ ἕν. ὃ γέγονεν ἐν αὐτῷ ζωὴ ἦν"), which differs from the English.',
    'tlg0031.tlg004', ['logos', 'john', 'greek']))
docs.append(doc('pack-li-john1-eng', 'John 1 — English (World English Bible)', 'Gospel of John', 'eng', 'ancient', tei_verses('tlg0031.tlg004.perseus-eng2.xml', 1),
    'https://github.com/PerseusDL/canonical-greekLit (tlg0031.tlg004.perseus-eng2)', 'World English Bible (public domain). Perseus Digital Library.',
    'tlg0031.tlg004', ['logos', 'john', 'english']))
# ---- Heraclitus --------------------------------------------------------------------------------
b = H.burnet(f'{SP}/src/herak.html'); d = H.diels(f'{SP}/tei/tlg0626.tlg002.1st1K-grc1.xml'); conc = H.concordance(b, d)
first = {x['n']: (x['bywater'][0] if x['bywater'] else None) for x in d}
primary = {}
for k, dks in conc.items():
    if not dks: continue
    own = [x for x in dks if first.get(x) in b[k]['nums']]               # DK fragments whose own Bywater number is this entry
    primary[k] = own or dks[:1]                                          # (Burnet 41-42 belongs to both B12 and B91)
greek_segs = []
for x in d:
    byw = ', '.join(x['bywater']) if x['bywater'] else ''
    tail = ' · '.join(filter(None, [x['source'], f'Bywater {byw}' if byw else '']))
    greek_segs.append({'ref': x['n'], 'text': x['text'] + (f'  [{tail}]' if tail else '')})
by_dk = {}
for k in b:
    for dk in primary.get(k, []): by_dk.setdefault(dk, []).append(k)
def bn(k): return '–'.join([b[k]['nums'][0], b[k]['nums'][-1]]) if len(b[k]['nums']) > 1 else k
order = {x['n']: i for i, x in enumerate(d)}
eng_segs = [{'ref': dk, 'text': ' / '.join(f'(Burnet {bn(k)}) ' + re.sub(r'\s*R\.\s?P\.\s*\S*\s*$', '', b[k]['text']) for k in ks)} for dk, ks in sorted(by_dk.items(), key=lambda kv: order[kv[0]])]
eng_segs += [{'ref': f'Burnet {bn(k)}', 'text': f'(Burnet {bn(k)}; a report about Heraclitus, not a fragment in Diels) ' + b[k]['text']} for k in b if k not in primary]
docs.append(doc('pack-li-heraclitus-grc', 'Heraclitus, Fragments — Greek (Diels 1922, DK numbering)', 'Heraclitus', 'grc', 'ancient', greek_segs,
    'https://github.com/OpenGreekAndLatin/First1KGreek (tlg0626.tlg002.1st1K-grc1)',
    'H. Diels, Die Fragmente der Vorsokratiker, vol. 1 (1922). Open Greek and Latin, First1KGreek, CC BY-SA 4.0. Rows are DK B-numbers; after each fragment, in brackets: the ancient author who quotes it, and its number in Bywater\'s edition. Diels prints some fragments inside the quoting author\'s words (e.g. B31 inside Clement).',
    'tlg0626.tlg002', ['logos', 'heraclitus', 'presocratics', 'greek']))
docs.append(doc('pack-li-heraclitus-eng', 'Heraclitus, Fragments — English (Burnet 1920, matched to DK)', 'Heraclitus', 'eng', 'ancient', eng_segs,
    'https://en.wikisource.org/wiki/Early_Greek_Philosophy/Herakleitos_of_Ephesos',
    'John Burnet, Early Greek Philosophy, 3rd ed. (1920), ch. III; public domain; text from Wikisource. Burnet follows Bywater\'s numbering; each fragment is placed under its Diels (DK) number via the Bywater numbers Diels prints, so rows line up with the Greek. "(Burnet n)" gives Burnet\'s own number. Hand matches: Burnet 23 = second half of B31; 51a = B4; 91a = B113. Burnet 14, 43, 87 are testimonia (no DK B-fragment) and come last.',
    'tlg0626.tlg002', ['logos', 'heraclitus', 'presocratics', 'english']))
# ---- De anima II.12 and III.2 --------------------------------------------------------------------
from deanima_en import UNITS
dag, dae = [], []
for (bk, ch, start), units in UNITS.items():
    g, ratio, m, i = greek.chapter(f'{SP}/tei/tlg0086.tlg002.1st1K-grc1.xml', f'{SP}/tei/tlg0086.tlg002.1st1K-grc2.xml', bk, ch, start)
    assert i == m, f'{bk}.{ch}: only {i}/{m} Bekker markers placed'
    parts = greek.split_units(g, [u[0] for u in units])
    for n, ((anchor, en), gt) in enumerate(zip(units, parts), 1):
        ref = f'{bk}.{ch}.{n}'; dag.append({'ref': ref, 'text': gt}); dae.append({'ref': ref, 'text': en})
docs.append(doc('pack-li-deanima-grc', 'Aristotle, De anima II.12 and III.2 — Greek (Bekker 1837, Bekker lines from Ross)', 'Aristotle', 'grc', 'classical', dag,
    'https://github.com/OpenGreekAndLatin/First1KGreek (tlg0086.tlg002.1st1K-grc1, -grc2)',
    'Text: Bekker, Aristotelis Opera vol. 3 (Oxford 1837). Bekker line numbers in square brackets (every fifth line) transferred from Ross, Aristoteles De anima (1956) by word alignment. Both via Open Greek and Latin, First1KGreek, CC BY-SA 4.0. Rows are reading units matched to Hicks\'s English, not standard divisions. Key lines for the logos debate: 424a24 κατὰ τὸν λόγον; 424a27 λόγος τις; 424a31 λύεται ὁ λόγος; 426a27–b7 λόγος δ\' ἡ συμφωνία.',
    'tlg0086.tlg002', ['logos', 'aristotle', 'de anima', 'greek']))
docs.append(doc('pack-li-deanima-eng', 'Aristotle, De anima II.12 and III.2 — English (Hicks 1907)', 'Aristotle', 'eng', 'classical', dae,
    'https://archive.org/details/aristotledeanima011344mbp',
    'R. D. Hicks, Aristotle De Anima (Cambridge 1907), translation pp. 105–107 and 113–121; public domain. Cleaned by hand from the Internet Archive scan: Hicks\'s margin summaries and section numbers removed, OCR errors fixed; wording otherwise as printed. Rows match the Greek reading units.',
    'tlg0086.tlg002', ['logos', 'aristotle', 'de anima', 'english']))
pack = {'version': 1, 'app': 'research-hub', 'pack': {'id': 'logos-information', 'title': PACK, 'built': NOW,
        'about': 'The primary texts behind the debate on Logos ↔ Information: John 1, the fragments of Heraclitus, and Aristotle De anima II.12 and III.2, each in Greek beside a public-domain English translation, aligned for the Translation matrix.',
        'licence': 'Greek texts and the World English Bible via Perseus Digital Library and Open Greek and Latin (CC BY-SA 4.0); Burnet 1920 and Hicks 1907 are public domain.'},
        'docs': docs, 'nodes': [], 'links': [], 'trails': [], 'data': []}
json.dump(pack, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
for x in docs: print(f"{x['id']:28} {len(x['segments']):4} rows  {sum(len(s['text']) for s in x['segments']):7,} chars  {x['title']}")
