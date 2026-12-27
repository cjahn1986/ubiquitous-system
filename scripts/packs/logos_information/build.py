#!/usr/bin/env python3
"""Rebuild the Logos <-> Information reading pack (tools/research/data/packs/logos-information.json).

Downloads the open sources into research/cache/packs/logos-information/ (git-ignored), then builds:
  John 1 ............ Westcott & Hort Greek + World English Bible (Perseus, CC BY-SA 4.0)
  Heraclitus ........ Diels 1922 Greek (Open Greek and Latin, CC BY-SA 4.0) + Burnet 1920 English
                      (public domain, Wikisource), matched through the Bywater numbers Diels prints
  De anima II.12/III.2  Bekker 1837 Greek with Bekker line numbers transferred from Ross 1956 by word
                      alignment (both OGL, CC BY-SA 4.0) + Hicks 1907 English, hand-cleaned from the
                      Internet Archive scan (deanima_en.py; compare with archive.org/details/aristotledeanima011344mbp)

  python3 scripts/packs/logos_information/build.py [--out PATH]
"""
import argparse, os, subprocess, sys, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
GH = 'https://raw.githubusercontent.com/'
SOURCES = {
    'tei/tlg0031.tlg004.perseus-grc2.xml': GH + 'PerseusDL/canonical-greekLit/master/data/tlg0031/tlg004/tlg0031.tlg004.perseus-grc2.xml',
    'tei/tlg0031.tlg004.perseus-eng2.xml': GH + 'PerseusDL/canonical-greekLit/master/data/tlg0031/tlg004/tlg0031.tlg004.perseus-eng2.xml',
    'tei/tlg0626.tlg002.1st1K-grc1.xml': GH + 'OpenGreekAndLatin/First1KGreek/master/data/tlg0626/tlg002/tlg0626.tlg002.1st1K-grc1.xml',
    'tei/tlg0086.tlg002.1st1K-grc1.xml': GH + 'OpenGreekAndLatin/First1KGreek/master/data/tlg0086/tlg002/tlg0086.tlg002.1st1K-grc1.xml',
    'tei/tlg0086.tlg002.1st1K-grc2.xml': GH + 'OpenGreekAndLatin/First1KGreek/master/data/tlg0086/tlg002/tlg0086.tlg002.1st1K-grc2.xml',
    'src/herak.html': 'https://en.wikisource.org/wiki/Early_Greek_Philosophy/Herakleitos_of_Ephesos',
}
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', default=os.path.join(ROOT, 'tools', 'research', 'data', 'packs', 'logos-information.json'))
    a = ap.parse_args()
    cache = os.path.join(ROOT, 'research', 'cache', 'packs', 'logos-information')
    for rel, url in SOURCES.items():
        path = os.path.join(cache, rel)
        if os.path.exists(path): continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        req = urllib.request.Request(url, headers={'User-Agent': 'research-hub-pack-builder/0.1 (personal research tool)'})
        with urllib.request.urlopen(req, timeout=120) as r, open(path, 'wb') as f: f.write(r.read())
        print('fetched', rel, file=sys.stderr)
    sys.exit(subprocess.run([sys.executable, '-I', os.path.join(HERE, 'pack.py'), HERE, cache, a.out]).returncode)
if __name__ == '__main__':
    main()
