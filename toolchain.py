"""Bundled NeuroVRAM tool discovery. No runtime downloads."""
import os
from pathlib import Path
import shutil

ROOT=Path(__file__).resolve().parent

def bundled_binary(name):
    if name not in {'repak','retoc','cue-reader'}:raise ValueError('unknown tool')
    p=ROOT/'bin'/name
    return str(p) if p.is_file() and os.access(p,os.X_OK) else None

def resolve_binary(name,override=None):
    # An explicit path remains useful for development. The packaged executable
    # wins over PATH when no override is supplied.
    return override or bundled_binary(name) or shutil.which(name) or name

def bundled_cooked():
    p=ROOT/'vendor'/'ue4-dds-tools'/'src'/'main.py'
    return str(p) if p.is_file() else None

def status():
    return {'cue-reader':{'path':bundled_binary('cue-reader'),'bundled':bool(bundled_binary('cue-reader'))},
            'repak':{'path':resolve_binary('repak'),'bundled':bool(bundled_binary('repak'))},
            'retoc':{'path':resolve_binary('retoc'),'bundled':bool(bundled_binary('retoc'))},
            'cooked':{'path':bundled_cooked(),'bundled':bool(bundled_cooked())}}
