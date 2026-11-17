"""Export the existing draw.io source without rebuilding its layout."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import xml.etree.ElementTree as ET

import fitz

ROOT = Path(__file__).resolve().parent.parent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--drawio', default=os.environ.get('DRAWIO_EXE'))
    args = parser.parse_args()
    candidates = [args.drawio, shutil.which('drawio'), shutil.which('draw.io.exe'),
                  'C:/Program Files/draw.io/draw.io.exe',
                  str(Path.home()/'AppData/Local/Programs/draw.io/draw.io.exe')]
    exe = next((str(p) for p in candidates if p and Path(p).is_file()), None)
    if not exe:
        parser.error('Provide --drawio with the draw.io executable path.')

    source = ROOT/'docs/er-diagram.drawio'
    original_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    graph = ET.parse(source).getroot()
    pages = graph.findall('diagram')
    assert len(pages) == 2
    rows = [c for c in pages[1].findall('.//mxCell') if '-row-' in c.get('id', '')]
    edges = pages[1].findall('.//mxCell[@edge="1"]')
    assert len(rows) == 36 and len(edges) == 9
    logs = []
    exports = [('pdf', None, 'er-diagram.pdf'),
               ('svg', 1, 'er-conceptual.svg'), ('svg', 2, 'er-logical.svg')]
    for fmt, page, name in exports:
        destination = ROOT/'docs'/name
        command = [exe, '--export', '--format', fmt, '--output', str(destination),
                   '--border', '24', '--disable-update']
        if page is None:
            command.extend(['--all-pages', '--crop'])
        else:
            command.extend(['--page-index', str(page)])
        command.append(str(source))
        print('Exporting '+name, flush=True)
        result = subprocess.run(command, capture_output=True, timeout=55,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        logs.append({'format':fmt, 'page':page, 'returncode':result.returncode,
                     'stdout':result.stdout.decode('utf-8', errors='replace')[-1000:],
                     'stderr':result.stderr.decode('utf-8', errors='replace')[-1000:]})
        if result.returncode or not destination.is_file():
            raise RuntimeError(json.dumps(logs[-1]))

    pdf = fitz.open(ROOT/'docs/er-diagram.pdf')
    assert len(pdf) == 2
    for page, name in zip(pdf, ['er-conceptual.png','er-logical.png']):
        page.get_pixmap(matrix=fitz.Matrix(1.5,1.5), alpha=False).save(ROOT/'docs'/name)
    assert hashlib.sha256(source.read_bytes()).hexdigest() == original_hash
    report = {'pages':2, 'tables':7, 'columns':36, 'foreign_keys':9,
              'source':'docs/er-diagram.drawio', 'source_sha256':original_hash,
              'renderer':'draw.io Desktop CLI', 'language':'English',
              'layout_rebuilt':False, 'exports':logs}
    (ROOT/'results').mkdir(exist_ok=True)
    (ROOT/'results/diagram-validation.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'exported_pages':2, 'fields':36, 'foreign_keys':9}), flush=True)


if __name__ == '__main__':
    main()
