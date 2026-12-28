"""HTML rendering helpers shared by the dashboard screens."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from html import escape

from .. import __version__, db

CSS = """
:root{--bg:#f7f4ec;--panel:#fffdf7;--ink:#1f1d1a;--muted:#6b665c;--line:#ded8c8;--accent:#7a3b1d;
--ok:#2f6b3a;--warn:#9a6b00;--bad:#a4262c;--mark:#ffe9a8;--chip:#efe9da;--okbg:#e6f1e4;--badbg:#f7e1df}
@media (prefers-color-scheme:dark){:root{--bg:#16150f;--panel:#1f1d17;--ink:#ebe6d8;--muted:#a19a88;
--line:#38342a;--accent:#e0915e;--ok:#7cc48a;--warn:#e0b84f;--bad:#f07a7f;--mark:#5a4a12;--chip:#2c2920;
--okbg:#1f3322;--badbg:#3d1f1f}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.5 "Iowan Old Style","Palatino Linotype",Palatino,Georgia,serif}
a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}
header{display:flex;align-items:baseline;gap:2rem;padding:.9rem 2rem;border-bottom:1px solid var(--line);
background:var(--panel);position:sticky;top:0;z-index:2}
header .brand{font-size:1.25rem;letter-spacing:.04em;font-variant:small-caps;color:var(--ink)}
header nav a{margin-right:1.2rem;color:var(--muted);font-variant:small-caps;letter-spacing:.05em}
header nav a.on{color:var(--accent);border-bottom:2px solid var(--accent)}
header .mode{margin-left:auto;font-size:.8rem;color:var(--muted)}
main{max-width:1280px;margin:0 auto;padding:1.5rem 2rem 4rem}
h1{font-weight:normal;font-size:1.6rem;margin:.2rem 0 1rem}h2{font-weight:normal;font-size:1.15rem;
margin:1.8rem 0 .6rem;border-bottom:1px solid var(--line);padding-bottom:.2rem}
h3{font-weight:normal;font-size:1rem;margin:1rem 0 .4rem;color:var(--muted);font-variant:small-caps}
.stats{display:flex;gap:1.6rem;flex-wrap:wrap;color:var(--muted);margin-bottom:1rem;font-size:.9rem}
.stats b{color:var(--ink);font-size:1.15rem;font-weight:normal;margin-right:.25rem}
table{width:100%;border-collapse:collapse;background:var(--panel);border:1px solid var(--line)}
th,td{text-align:left;padding:.5rem .7rem;border-bottom:1px solid var(--line);vertical-align:top}
th{font-weight:normal;color:var(--muted);font-variant:small-caps;letter-spacing:.04em;font-size:.9rem}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
form.filters{display:flex;gap:.6rem;flex-wrap:wrap;align-items:end;margin-bottom:1rem}
label{display:flex;flex-direction:column;font-size:.8rem;color:var(--muted);gap:.15rem}
input,select,button,textarea{font:inherit;font-size:.9rem;padding:.3rem .5rem;border:1px solid var(--line);
background:var(--panel);color:var(--ink);border-radius:3px}button{cursor:pointer}
textarea{width:100%;min-height:3.2rem;font-family:inherit}textarea.filled{background:var(--mark)}
button.primary{background:var(--accent);color:var(--panel);border-color:var(--accent)}
form.stack{display:flex;flex-direction:column;gap:.55rem;background:var(--panel);border:1px solid var(--line);
padding:.9rem 1rem;border-radius:4px}form.stack .row{display:flex;gap:.6rem;flex-wrap:wrap}
form.stack .row>label{flex:1}form.inline{display:flex;gap:.5rem;flex-wrap:wrap;align-items:end;margin:.4rem 0}
details{margin:.8rem 0}summary{cursor:pointer;color:var(--accent)}
.badge{display:inline-block;font:12px/1.6 ui-monospace,Menlo,Consolas,monospace;padding:0 .4rem;
border-radius:3px;background:var(--chip);color:var(--muted);white-space:nowrap}
.g-A,.g-B{color:var(--ok)}.g-C{color:var(--warn)}.g-D,.g-E{color:var(--bad)}
.k-assertion{color:var(--ink)}.k-interpretation{color:var(--accent)}.k-hypothesis{color:var(--warn);font-style:italic}
.chip{display:inline-block;background:var(--chip);border-radius:10px;padding:0 .55rem;margin:.1rem .2rem .1rem 0;
font-size:.85rem}
blockquote{margin:.3rem 0 0;padding:.1rem 0 .1rem .7rem;border-left:3px solid var(--line);color:var(--muted);
font-style:italic}
tr.contradicted td:first-child{box-shadow:inset 4px 0 0 var(--bad)}
.stance-contradicts{color:var(--bad);font-weight:bold}.stance-supports{color:var(--ok)}
.stance-qualifies{color:var(--warn)}.stance-duplicates{color:var(--muted)}
.inactive{opacity:.55}.inactive .statement{text-decoration:line-through}
.pagetext{white-space:pre-wrap;background:var(--panel);border:1px solid var(--line);padding:1.2rem 1.4rem;
font:14px/1.6 ui-monospace,Menlo,Consolas,monospace;max-height:70vh;overflow:auto}
mark{background:var(--mark);color:inherit;padding:0 .1rem}
.pager a,.pager span{display:inline-block;min-width:2rem;text-align:center;margin:0 .15rem .3rem 0;
padding:.1rem .3rem;border:1px solid var(--line);border-radius:3px;background:var(--panel)}
.pager span{background:var(--accent);color:var(--panel);border-color:var(--accent)}
.pager a.ocr{border-style:dashed}.pager a.has{font-weight:bold}
.muted{color:var(--muted)}.small{font-size:.85rem}.empty{padding:2rem;text-align:center;color:var(--muted)}
.cols{display:grid;grid-template-columns:3fr 2fr;gap:2rem}@media(max-width:900px){.cols{grid-template-columns:1fr}}
dl{display:grid;grid-template-columns:max-content 1fr;gap:.2rem 1rem;margin:0}dt{color:var(--muted)}dd{margin:0}
footer{color:var(--muted);font-size:.8rem;text-align:center;padding:2rem}
code{font:13px ui-monospace,Menlo,Consolas,monospace}
.flash{padding:.6rem 1rem;border-radius:4px;margin-bottom:1rem;background:var(--okbg);border:1px solid var(--ok)}
.flash.err{background:var(--badbg);border-color:var(--bad)}
.grid{overflow-x:auto}.grid table{min-width:100%}.grid td{min-width:14rem}
.grid th.aspect,.grid td.aspect{min-width:10rem;max-width:14rem;background:var(--chip)}
.cell-claim{margin-bottom:.55rem;font-size:.9rem;line-height:1.35}
.matrix td{text-align:center;font-size:.9rem}.matrix td.diag{color:var(--line)}
.matrix td.agree{background:var(--okbg)}.matrix td.clash{background:var(--badbg)}.matrix td.mixed{background:var(--mark)}
.timeline{border-left:2px solid var(--line);margin-left:.5rem;padding-left:1.2rem}
.timeline .year{font-size:1.1rem;margin:1rem 0 .3rem;position:relative}
.timeline .year::before{content:"";position:absolute;left:-1.62rem;top:.45rem;width:.7rem;height:.7rem;
border-radius:50%;background:var(--accent)}
ul.gaps{list-style:none;padding:0;margin:0}ul.gaps li{padding:.45rem 0;border-bottom:1px solid var(--line)}
.gap-contradiction,.gap-empty{color:var(--bad)}.gap-single_source,.gap-weak,.gap-no_assertion{color:var(--warn)}
.gap-uncompared,.gap-unassigned,.gap-unused_source{color:var(--accent)}
.cand{display:flex;gap:.5rem;align-items:flex-start;padding:.3rem 0;border-bottom:1px solid var(--line)}
.cand label{flex-direction:row;gap:.5rem;font-size:.9rem;color:var(--ink)}
mark.prop{background:transparent;border-bottom:2px dashed var(--accent);padding:0}
.navcount{display:inline-block;min-width:1.2rem;padding:0 .35rem;margin-left:.25rem;border-radius:9px;
background:var(--accent);color:var(--panel);font-size:.75rem;text-align:center;font-variant:normal}
.proposal{background:var(--panel);border:1px solid var(--line);border-left:4px dashed var(--accent);
border-radius:4px;padding:.8rem 1rem;margin:.8rem 0}.proposal .head{display:flex;gap:.5rem;align-items:baseline;
flex-wrap:wrap}.proposal .ctx{font:13px/1.55 ui-monospace,Menlo,Consolas,monospace;background:var(--bg);
padding:.5rem .7rem;border-radius:3px;margin:.5rem 0;white-space:pre-wrap}
.proposal .actions{display:grid;grid-template-columns:3fr 2fr;gap:1rem;margin-top:.6rem}
@media(max-width:900px){.proposal .actions{grid-template-columns:1fr}}
.flag{display:inline-block;background:var(--mark);border-radius:3px;padding:0 .4rem;font-size:.8rem;margin-right:.3rem}
.bulk{position:sticky;top:3.4rem;z-index:1;background:var(--bg);padding:.4rem 0}
"""

APP_JS = """// Synoptic dashboard: selecting text on a page fills the quote box of the claim form.
document.addEventListener('mouseup', function () {
  var sel = window.getSelection();
  var text = sel ? sel.toString().trim() : '';
  var box = document.querySelector('.pagetext');
  var quote = document.querySelector('textarea[name=quote]');
  if (!text || !box || !quote || !box.contains(sel.anchorNode)) return;
  quote.value = text.replace(/\\s+/g, ' ');
  quote.classList.add('filled');
});
"""

PLURAL = {"assertion": "Assertions", "interpretation": "Interpretations", "hypothesis": "Hypotheses"}
STANCE_MARK = {"contradicts": "⚡", "supports": "✓", "qualifies": "~", "duplicates": "="}


@dataclass
class Ctx:
    """Per-request rendering context."""
    writable: bool = False
    pending: int = 0  # proposals waiting for review (shown in the navigation)
    token: str = ""
    path: str = "/"
    flash: tuple[str, str] | None = None  # (kind, message)
    qs: dict = field(default_factory=dict)


def h(v) -> str:
    return escape("" if v is None else str(v))


def _workbench() -> bool:
    from .hub import tools_dir
    return tools_dir() is not None


def page_html(title: str, active: str, body: str, ctx: Ctx | None = None) -> str:
    ctx = ctx or Ctx()
    count = f'<span class="navcount" title="pending proposals">{ctx.pending}</span>' if ctx.pending else ""
    nav = "".join(f'<a href="/{k}" class="{"on" if k == active else ""}">{label}</a>'
                  for k, label in (("library", "Library"), ("claims", "Claims"), ("entities", "Entities"),
                                   ("questions", "Questions"), ("review", "Review" + count),
                                   ("audit", "Audit log")))
    if _workbench():
        nav += '<a href="/tools/research/" title="the Research Hub: explore, map, read the classics">Workbench ↗</a>'
    mode = "writes via gateway" if ctx.writable else "read-only"
    flash = ""
    if ctx.flash:
        kind, msg = ctx.flash
        flash = f"<div class='flash {'err' if kind == 'err' else ''}'>{h(msg)}</div>"
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{h(title)} · Synoptic</title>
<style>{CSS}</style><script src="/static/app.js" defer></script></head><body><header>
<span class="brand">Synoptic</span><nav>{nav}</nav><span class="mode">{mode}</span></header>
<main>{flash}{body}</main><footer>Synoptic {__version__} · local only · data: {h(db.db_path())}
· every write goes through the <code>syn</code> gateway and the audit log</footer></body></html>"""


def grade_badge(g: str) -> str:
    return f'<span class="badge g-{h(g)}" title="evidence grade">{h(g)}</span>'


def kind_badge(k: str) -> str:
    return f'<span class="badge k-{h(k)}">{h(k)}</span>'


def stance_marks(stances) -> str:
    return "".join(f' <span class="stance-{s}" title="{s}">{STANCE_MARK[s]}</span>' for s in sorted(stances or ()))


def highlight(text: str, quotes: list[tuple[int, str]], proposals: list[tuple[int, str]] = ()) -> str:
    """Escape page text and wrap each claim's quote in <mark> (best effort, tolerant of spacing).
    Pending proposals' quotes get a dashed <mark class=prop>; where they overlap a claim, the claim wins."""
    from ..extraction import locate
    taken: list[tuple[int, int, str]] = []
    for prefix, items in (("q", quotes), ("p", proposals)):
        for item_id, q in items:
            span = locate(text, q)
            if span and not any(s < span[1] and span[0] < e for s, e, _ in taken):
                taken.append((span[0], span[1], f"{prefix}{item_id}"))
    taken.sort()
    out, pos = [], 0
    for s, e, ref in taken:
        out.append(h(text[pos:s]))
        if ref[0] == "q":
            out.append(f'<mark id="{ref}" title="claim #{ref[1:]}">{h(text[s:e])}</mark>')
        else:
            out.append(f'<mark class="prop" id="{ref}" title="proposal #{ref[1:]} (pending review)">'
                       f'{h(text[s:e])}</mark>')
        pos = e
    out.append(h(text[pos:]))
    return "".join(out)


def options(values, current=None, blank: str | None = "any") -> str:
    """<option>s from values (strings, or (value, label) pairs)."""
    out = [f'<option value="">{h(blank)}</option>'] if blank is not None else []
    for v in values:
        val, label = v if isinstance(v, tuple) else (v, v)
        sel = " selected" if current is not None and str(current) == str(val) else ""
        out.append(f'<option value="{h(val)}"{sel}>{h(label)}</option>')
    return "".join(out)


def select(name: str, values, current, label: str, blank: str | None = "any") -> str:
    return f'<label>{label}<select name="{name}">{options(values, current, blank)}</select></label>'


def form(ctx: Ctx, action: str, inner: str, *, cls: str = "stack", button: str = "Save",
         back: str | None = None) -> str:
    """A POST form carrying the session token and the page to return to. Empty when read-only."""
    if not ctx.writable:
        return ""
    return (f'<form method="post" action="{h(action)}" class="{cls}">'
            f'<input type="hidden" name="csrf" value="{h(ctx.token)}">'
            f'<input type="hidden" name="back" value="{h(back or ctx.path)}">{inner}'
            f'<div><button class="primary">{h(button)}</button></div></form>')
