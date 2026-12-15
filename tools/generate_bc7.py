#!/usr/bin/env python3
import random
from pathlib import Path
def block(a,b,indices,p0=0,p1=0):
    v=64
    pos=7
    def put(x,n):
        nonlocal v,pos
        v |= x << pos
        pos += n
    for c in range(4):
        put(a[c],7)
        put(b[c],7)
    put(p0,1)
    put(p1,1)
    for i,x in enumerate(indices):
        put(x,3 if i==0 else 4)
    assert pos==128
    return v.to_bytes(16,'little')
rng=random.Random(250)
for name,alpha,complexity in [('opaque',127,False),('gradient',127,True),('transparent',0,True)]:
    data=bytearray()
    for i in range(65536):
        a=[rng.randrange(128) for _ in range(3)]+[alpha]
        b=([rng.randrange(128) for _ in range(3)]+[alpha]) if complexity else a
        indices=[rng.randrange(8)]+[rng.randrange(16) for _ in range(15)]
        data.extend(block(a,b,indices,int(alpha==127),int(alpha==127)))
    path=Path('/tmp/neurovram-'+name+'.bc7')
    path.write_bytes(data)
    print(path)
