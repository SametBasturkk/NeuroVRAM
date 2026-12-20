"""Private, bounded, persistent optimization cache (not a game asset store).
SQLite uses atomic transactions and cross-process locking. All cache hits
check the versioned key and checksum; corrupted/incompatible entries miss.
No pickle, no paths from cached metadata, and no runtime network access.
"""
from contextlib import closing
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import platform
import sqlite3
import stat
import time
import threading

ROOT=Path(__file__).resolve().parent
MIB=1024**2
ENTRY_LIMIT=32*MIB
_STATS={'disk_hits':0,'disk_misses':0,'disk_writes':0,'disk_errors':0}
_LOCK=threading.Lock()
def _stat(key):
    with _LOCK:_STATS[key]+=1
def stats():
    with _LOCK:return dict(_STATS)

def path():
    override=os.environ.get('NEUROVRAM_CACHE_DIR')
    if override=='off':return None
    return Path(override).expanduser() if override else Path(os.environ.get('XDG_CACHE_HOME',Path.home()/'.cache'))/'neurovram'

def forbid_source(source):
    p=path()
    if p is not None and p.resolve().is_relative_to(Path(source).resolve()):
        raise ValueError('disk cache must be outside the original game directory')

@lru_cache(maxsize=1)
def revision():
    import numpy,PIL
    h=hashlib.sha256(f'cache-v1|{platform.machine()}|{numpy.__version__}|{PIL.__version__}'.encode())
    h.update(os.environ.get("NEUROVRAM_NATIVE","").encode())
    for name in ('diskcache.py','neurovram.py','quality.py','dds.py','advanced.py','coverage_opt.py','bc7.py','universal.py','multi_dds.py','shared_cooked.py','lighting.py','cooked.py','cpu.py'):
        p=ROOT/name
        if p.exists():h.update(p.read_bytes())
    for native in (ROOT/'bin/libneurovram_cpu.so',ROOT/'build/native/libneurovram_cpu.so',ROOT/'native/cpu.c',ROOT/'bin/libneurovram_encoder.so',ROOT/'build/native/libneurovram_encoder.so'):
        if native.exists():h.update(native.read_bytes())
    return h.hexdigest()

def key(kind,settings,source):
    h=hashlib.sha256()
    h.update(json.dumps([revision(),kind,settings],sort_keys=True,separators=(',',':')).encode())
    h.update(source)
    return h.hexdigest()

def _limit():
    try:return max(16,min(2048,int(os.environ.get('NEUROVRAM_CACHE_MIB','512'))))*MIB
    except ValueError:return 512*MIB

def _private(p, directory=False):
    s=p.lstat()
    return (s.st_uid==os.getuid() and not s.st_mode&0o077 and
            (stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode) and s.st_nlink==1))

def _connection():
    root=path()
    if root is None:return None
    root.mkdir(parents=True,mode=0o700,exist_ok=True)
    if not _private(root,True):raise ValueError('cache directory must be private and owned by user')
    db=root/'optimization-v1.sqlite3'
    # Create private file without a symlink-following open.
    try:
        fd=os.open(db,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600);os.close(fd)
    except FileExistsError:pass
    if not _private(db):raise ValueError('unsafe cache database')
    for suffix in ('-journal','-wal','-shm'):
        p=Path(str(db)+suffix)
        try:
            if not _private(p):raise ValueError('unsafe cache auxiliary file')
        except FileNotFoundError:pass
    c=sqlite3.connect(db,timeout=2)
    try:
        c.execute('PRAGMA trusted_schema=OFF')
        c.execute('PRAGMA synchronous=NORMAL')
        c.execute('PRAGMA busy_timeout=2000')
        c.execute('CREATE TABLE IF NOT EXISTS entries (key TEXT PRIMARY KEY, value BLOB NOT NULL, checksum TEXT NOT NULL, touched INTEGER NOT NULL, weight INTEGER NOT NULL)')
        c.execute('CREATE INDEX IF NOT EXISTS lru ON entries(touched)')
        c.commit()
        return c
    except Exception:
        c.close();raise

def encode(row,parts):
    meta=json.dumps({'row':row,'parts':None if parts is None else [[k,len(v)] for k,v in sorted(parts.items())]},sort_keys=True,separators=(',',':'),allow_nan=False).encode()
    return len(meta).to_bytes(4,'little')+meta+(b'' if parts is None else b''.join(v for k,v in sorted(parts.items())))

def decode(data):
    if not 4<=len(data)<=ENTRY_LIMIT:raise ValueError('invalid cache size')
    n=int.from_bytes(data[:4],'little')
    if not 1<=n<=65536 or n+4>len(data):raise ValueError('invalid header')
    meta=json.loads(data[4:4+n]);offset=4+n
    row=meta['row'];parts=meta['parts']
    if not isinstance(row,dict):raise ValueError('invalid row')
    result=None
    if parts is not None:
        result={}
        for k,length in parts:
            if k not in {'dds','.uasset','.uexp','.ubulk','.uptnl'} or k in result or not isinstance(length,int) or length<0 or offset+length>len(data):raise ValueError('invalid part')
            result[k]=data[offset:offset+length];offset+=length
    if offset!=len(data):raise ValueError('invalid trailing bytes')
    return result,row

def get(k):
    if path() is None:return None
    try:
        c=_connection()
        if c is None:return None
        with closing(c),c:
            r=c.execute('SELECT value,checksum,touched FROM entries WHERE key=? AND weight<=?',(k,ENTRY_LIMIT+128)).fetchone()
            if r:
                value,checksum,last_touch=r
                try:
                    if hashlib.sha256(value).hexdigest()!=checksum:raise ValueError('checksum mismatch')
                    result=decode(value)
                except (ValueError,TypeError,KeyError,UnicodeError,IndexError,AttributeError):
                    c.execute('DELETE FROM entries WHERE key=?',(k,))
                else:
                    # Coalesce repeated touches so warm parallel reads do not
                    # all take SQLite's writer lock. Keep checksum checks on every hit.
                    now=time.time_ns()
                    if now-last_touch>=60_000_000_000 or last_touch>now:
                        c.execute('UPDATE entries SET touched=? WHERE key=? AND touched=?',(now,k,last_touch))
                    _stat('disk_hits');return result
        _stat('disk_misses')
    except (OSError,sqlite3.Error,ValueError):
        _stat('disk_errors')
    return None

def put(k,row,parts):
    if path() is None:return
    try:
        if parts is not None and sum(map(len,parts.values()))>ENTRY_LIMIT:return
        value=encode(row,parts)
        if len(value)>min(ENTRY_LIMIT,_limit()//4):return
        c=_connection()
        if c is None:return
        with closing(c),c:
            c.execute('BEGIN IMMEDIATE')
            c.execute('DELETE FROM entries WHERE key=?',(k,))
            weight=len(value)+128;limit=_limit()
            total=c.execute('SELECT coalesce(sum(weight),0) FROM entries').fetchone()[0]
            # Evict in deterministic batches; retain room for metadata/pages.
            while total+weight>limit*9//10:
                victims=c.execute('SELECT key,weight FROM entries ORDER BY touched,key LIMIT 64').fetchall()
                if not victims:break
                c.executemany('DELETE FROM entries WHERE key=?',((x[0],) for x in victims));total-=sum(x[1] for x in victims)
            c.execute('INSERT INTO entries VALUES(?,?,?,?,?)',(k,value,hashlib.sha256(value).hexdigest(),time.time_ns(),weight))
            _stat('disk_writes')
    except (OSError,sqlite3.Error,ValueError,TypeError):
        _stat('disk_errors')

def clear():
    if path() is None:return
    c=_connection()
    with closing(c):
        c.execute('DELETE FROM entries');c.commit()
        c.execute('VACUUM')

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--clear',action='store_true')
    args=parser.parse_args()
    if args.clear:clear()
    print(json.dumps({'directory':str(path()),**stats()}))
