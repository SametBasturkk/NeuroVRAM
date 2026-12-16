"""Fetch the official free Random Game Linux ZIP, without executing its contents."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import zipfile

PAGE = 'https://ue4split.itch.io/random-game'
FILENAME = 'RandomGame_Linux.zip'
CAP = 600 * 1024**2


def main():
    import requests
    from bs4 import BeautifulSoup
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--page', default=PAGE, help='Official itch.io game page')
    parser.add_argument('--filename', default=FILENAME, help='Exact publicly downloadable ZIP name')
    args = parser.parse_args()
    page_url, filename = args.page.rstrip('/'), args.filename
    if Path(filename).name != filename or not filename.lower().endswith('.zip'):
        raise ValueError('expected plain ZIP filename')
    root = args.destination
    root.mkdir(parents=True, exist_ok=False)
    session = requests.Session()
    session.headers['User-Agent'] = 'Mozilla/5.0 (X11; Linux x86_64) NeuroVRAM benchmark'
    page = session.get(page_url, timeout=60)
    page.raise_for_status()
    soup = BeautifulSoup(page.text, 'html.parser')
    ids = set()
    for node in soup.select('[data-upload_id], [data-upload-id]'):
        for parent in [node, *list(node.parents)[:4]]:
            if filename in parent.get_text() and 'upload' in (parent.get('class') or []):
                ids.add(node.get('data-upload_id') or node.get('data-upload-id'))
                break
    if len(ids) != 1:
        raise RuntimeError(f'Cannot uniquely identify official Linux upload: {ids}')
    upload = ids.pop()
    csrf = soup.select_one('meta[name=csrf_token], meta[name=csrf-token]')
    response = session.post(f'{page_url}/file/{upload}?source=view_game',
                            data={'csrf_token': csrf.get('content') or csrf.get('value') or ''} if csrf else {},
                            headers={'Referer': page_url, 'X-Requested-With': 'XMLHttpRequest'},
                            timeout=60)
    response.raise_for_status()
    url = response.json()['url']
    archive = root / filename
    total = 0
    sha = hashlib.sha256()
    with session.get(url, stream=True, timeout=(30, 180)) as download:
        download.raise_for_status()
        with archive.open('xb') as out:
            for chunk in download.iter_content(1024*1024):
                total += len(chunk)
                if total > CAP:
                    raise ValueError('Download exceeds cap')
                sha.update(chunk)
                out.write(chunk)
    print(json.dumps({'game': page_url, 'upload_id': upload, 'filename': filename,
                      'bytes': total, 'sha256': sha.hexdigest()}), flush=True)
    # Extract only PAKs and their safety-relevant sidecars, not executables.
    with zipfile.ZipFile(archive) as z:
        members = [i for i in z.infolist() if '/Content/Paks/' in i.filename and Path(i.filename).suffix.lower() in
                   {'.pak', '.sig', '.utoc', '.ucas'} and not i.is_dir()]
        if not members or sum(i.file_size for i in members) > 2*1024**3:
            raise ValueError('No PAK or excessive expanded size')
        for info in members:
            target = root / 'original' / info.filename
            if not target.resolve().is_relative_to((root/'original').resolve()):
                raise ValueError('Unsafe ZIP path')
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, target.open('xb') as dst:
                shutil.copyfileobj(src, dst)
            print(f'Extracted {info.filename} ({info.file_size} bytes)', flush=True)


if __name__ == '__main__':
    main()
