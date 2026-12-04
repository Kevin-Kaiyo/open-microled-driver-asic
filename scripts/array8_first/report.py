"""Build the offline array report and check every relative document/image target."""
from pathlib import Path
from urllib.parse import unquote, urlsplit
import importlib.util
import html
import argparse

import markdown

ROOT = Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('report_styles',ROOT/'scripts/driver_pvt_20261117/render_html.py')
base=importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)

STYLE=base.STYLE+"""
h1,h2,h3{font-family:"Tw Cen MT","PingFang SC","Noto Sans CJK SC",sans-serif}
body{font-family:"Bahnschrift","PingFang SC","Noto Sans CJK SC",sans-serif}
figure img{max-height:580px} h2{scroll-margin:1em} .table-wrap th{white-space:normal}
@media print{h2{break-before:page;border:0;margin:0 0 .4em;padding:0}h1{margin:0 0 .5em}
figure img{max-height:94mm} .table-wrap th,.table-wrap td{padding:.3em .42em}main{max-width:none}
p{margin-bottom:.55em} figure{margin:.5em 0} main{padding:0}}
"""


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage', choices=('array8-first','array8-active','array8-corners','array8-reference'), default='array8-first')
    doc=ROOT/'docs/research'/parser.parse_args().stage
    sources=sorted(doc.glob('*.md'))
    translated={p.name:('index.html' if p.name=='README.md' else p.with_suffix('.html').name) for p in sources}
    for src in sources:
        name=translated[src.name]
        text=src.read_text()
        assert not any(token in text for token in ('MICRO_LOW_RATE','RESULT_TABLE','SLOW_RESULT','BANK_RESULT')), src
        body=markdown.markdown(text,extensions=['tables','fenced_code','toc'])
        for md, web in translated.items():
            body=body.replace(f'href="{md}"',f'href="{web}"')
        body=body.replace('<table>', '<div class="table-wrap" tabindex="0" role="region" aria-label="数据表"><table>').replace('</table>', '</table></div>')
        nav='<a href="index.html">研究报告</a><a href="technical-report.pdf">PDF</a><a href="reproduce.html">复现与原始数据</a>'
        title=html.escape(text.splitlines()[0].removeprefix('# '))
        (doc/name).write_text(f'<!doctype html>\n<html lang="zh-CN"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{title}</title><style>{STYLE}</style></head><body><main><nav>{nav}</nav>{body}</main></body></html>\n')
    for page in translated.values():
        parser=base.LocalLinks()
        parser.feed((doc/page).read_text())
        for target in parser.links:
            url=urlsplit(target)
            if not url.scheme and url.path and url.path!='technical-report.pdf':
                assert (doc/unquote(url.path)).resolve().is_file(),(page,target)


if __name__=='__main__':
    main()
