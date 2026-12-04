"""Print the main report and visually review the images under build/array8-publishing/pages."""
import argparse
import hashlib
import json
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[2]
DATES={'array8-first':'2026-12-03','array8-active':'2026-12-04','array8-corners':'2026-12-04','array8-reference':'2026-12-04'}


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--browser',required=True,help='Chromium or Google Chrome executable')
    p.add_argument('--stage',choices=DATES,default='array8-first')
    args=p.parse_args()
    stage=args.stage
    date=DATES[stage]
    tag=stage+'-'+date.replace('-','')
    report=ROOT/'docs/research'/stage
    qa=(ROOT/'build/array8-publishing' if stage=='array8-first' else ROOT/'build'/(stage+'-publication'))/'pages'
    qa.mkdir(parents=True,exist_ok=True)
    pdf=report/'technical-report.pdf'
    records=[]
    with sync_playwright() as api:
        browser=api.chromium.launch(executable_path=args.browser)
        for width in (1280,390):
            page=browser.new_page(viewport=dict(width=width,height=860))
            for source in sorted(report.glob('*.html')):
                page.goto(source.as_uri(),wait_until='load')
                page.evaluate('document.fonts.ready')
                checks=page.evaluate("""() => ({width:innerWidth,overflow:document.documentElement.scrollWidth-innerWidth,figures:[...document.images].map(i=>i.complete && i.naturalWidth>0)})""")
                assert checks['overflow']<=1 and all(checks['figures']), (source,checks)
                records.append(dict(page=source.name,**checks))
                if width==1280 and source.name=='index.html':
                    if stage=='array8-reference':
                        sections = ['budget', 'noise', 'startup', 'control', 'reproduce']
                        chapters = [(name,(report/(name+'.html')).read_text()) for name in sections]
                        page.evaluate("""chapters => {
                            const main = document.querySelector('main');
                            main.querySelector('nav')?.remove();
                            for (const [name, html] of chapters) {
                                const doc = new DOMParser().parseFromString(html, 'text/html');
                                const content = doc.querySelector('main');
                                content.querySelector('nav')?.remove();
                                const article = document.createElement('article');
                                article.id = 'chapter-' + name;
                                article.append(...content.childNodes);
                                main.append(article);
                            }
                            for (const link of main.querySelectorAll('a[href]')) {
                                for (const [name] of chapters) {
                                    if (link.getAttribute('href') === name + '.html')
                                        link.setAttribute('href', '#chapter-' + name);
                                }
                            }
                        }""",chapters)
                        page.add_style_tag(content="""@media print {
                          article {break-before:page}
                          h2,h3 {break-before:auto;break-after:avoid-page}
                          h2 {margin-top:1.1em}
                          figure {break-inside:avoid-page}
                          th,td {font-size:9pt}
                          tr {break-inside:avoid-page}
                          pre {white-space:pre-wrap;overflow-wrap:anywhere}
                        }""")
                        page.evaluate("Promise.all([...document.images].map(i=>i.decode()))")
                    page.evaluate(r"""([prefix,base,reportDir])=>{for(const a of document.querySelectorAll('a[href]'))if(a.href.startsWith(prefix) && !a.getAttribute('href').startsWith('#')) {let path=a.href.slice(prefix.length); if(path.startsWith(reportDir) && path.endsWith('.html')) path=path.replace(/index\.html$/, 'README.md').replace(/\.html$/, '.md'); a.href=base+path;}}""",[ROOT.as_uri()+'/',f'https://github.com/Kevin-Kaiyo/open-microled-driver-asic/blob/{tag}/',f'docs/research/{stage}/'])
                    page.pdf(path=pdf,prefer_css_page_size=True,print_background=True,display_header_footer=True,
                             header_template='<span></span>',footer_template=f'<div style="width:100%;margin:0 19mm;font:9px Arial;color:#496a75;display:flex;justify-content:space-between"><span>Open MicroLED Driver ASIC · 8 × 8 · {date}</span><span class="pageNumber"></span></div>')
            page.close()
        browser.close()
    doc=pymupdf.open(pdf)
    if stage=='array8-reference':
        combined=''.join(p.get_text().replace(' ', '').replace('\n', '') for p in doc)
        for source in ('README','budget','noise','startup','control','reproduce'):
            title=(report/(source+'.md')).read_text().splitlines()[0].removeprefix('# ')
            assert title.replace(' ', '') in combined, ('Missing PDF chapter',source)
    previews=[]
    for i,page in enumerate(doc):
        pix=page.get_pixmap(matrix=pymupdf.Matrix(1.1,1.1))
        out=qa/f'page-{i+1:02d}.png'
        pix.save(out)
        im=Image.open(out).convert('RGB')
        im.thumbnail((330,460))
        previews.append(im)
    for start in range(0,len(previews),6):
        canvas=Image.new('RGB',(1020,970),'#dee3e7')
        for j,im in enumerate(previews[start:start+6]):
            x,y=8+(j%3)*340,5+(j//3)*482
            canvas.paste(im,(x,y))
            ImageDraw.Draw(canvas).text((x+4,y+460),str(start+j+1),fill='black')
        canvas.save(qa/f'sheet-{start//6+1}.png')
    data=dict(web=records,pdf_pages=len(doc),pdf_sha256=hashlib.sha256(pdf.read_bytes()).hexdigest())
    (ROOT/'evidence'/stage/'report-checks.json').write_text(json.dumps(data,indent=2)+'\n')
    print(len(doc),'pages')


if __name__=='__main__':
    main()
