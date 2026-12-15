from pathlib import Path
import math, subprocess, re
here=Path(__file__).resolve().parent
data=bytearray()
for y in range(256):
 for x in range(256):
  u=x/256*2*math.pi; v=(y/256-.5)*math.pi
  a=math.cos(v)*math.cos(u); b=math.cos(v)*math.sin(u); c=math.sin(v)
  land=math.sin(5*a+2*b)*math.cos(6*c-2*b)+.55*math.sin(13*b+5*c)+.3*math.cos(23*a-8*c)
  rgb=(220,235,245) if abs(c)>.94 else ((90,145,65) if land>.22 else (20,65,145))
  rgb=[max(0,min(127,int((k+8*math.sin(35*a+17*b)*math.cos(31*c))/2))) for k in rgb]
  bits=64; pos=7
  for k in rgb+[127]:
   bits|=k<<pos;pos+=7;bits|=k<<pos;pos+=7
  bits|=3<<pos
  data.extend(bits.to_bytes(16,'little'))
(here/'earth.bc7').write_bytes(data)
p=subprocess.run(['/tmp/neurovram-replace','/tmp/neurovram-pca.spv',str(here/'earth.bc7')],cwd=here,text=True,capture_output=True)
print(p.stdout,p.stderr)
(here/'metrics.txt').write_text(p.stdout+p.stderr)
if p.returncode or 'ACCEPT:' not in p.stdout: raise SystemExit('GPU encoder rejected texture or failed')
(here/'output.bc1').replace(here/'earth.bc1')
