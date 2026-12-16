"""Read-only Unreal package discovery; no archive decoding or game edits."""
from pathlib import Path

def inventory(root):
    for file in sorted(root.rglob('*')):
        if file.is_symlink() or not file.is_file():
            continue
        ext=file.suffix.lower()
        if ext in {'.pak','.utoc','.ucas','.uasset','.ubulk','.uexp'}:
            paired=None
            if ext in {'.utoc','.ucas'}:
                paired=file.with_suffix('.ucas' if ext=='.utoc' else '.utoc').is_file()
            yield {'file':str(file.relative_to(root)), 'type':'iostore' if ext in {'.utoc','.ucas'} else 'unreal-candidate',
                   'bytes':file.stat().st_size,'paired':paired,'status':'inventory-only; export DDS using authorized engine-specific tools'}
