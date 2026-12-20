"""Build pinned CUE4Parse reader; no proprietary Oodle distribution."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
NAME='CUE4Parse.1.2.2.202612.nupkg'
SHA256='750c768f302361501b0929a467522226759bf1ea3058c3d46ac77599722bf9b8'
URL='https://github.com/FabianFG/CUE4Parse/releases/download/1.2.2.202612/'+NAME

def build(package,output):
    package=Path(package).resolve();output=Path(output).resolve()
    if hashlib.sha256(package.read_bytes()).hexdigest()!=SHA256:
        raise ValueError('CUE4Parse package digest mismatch')
    if output.exists():raise ValueError('output already exists')
    project=ROOT/'native/cue-reader'
    with tempfile.TemporaryDirectory(prefix='nv-cue-build-') as tmp:
        work=Path(tmp);src=work/'project';shutil.copytree(project,src,ignore=shutil.ignore_patterns('obj','bin'))
        pkgs=work/'packages';pkgs.mkdir()
        feed=work/'feed';feed.mkdir();shutil.copyfile(package,feed/NAME)
        env=os.environ.copy();env['NUGET_PACKAGES']=str(pkgs)
        command=['dotnet','restore',str(src/'CueReader.csproj'),'-r','linux-x64','-p:SelfContained=true','--source',str(feed),'--source','https://api.nuget.org/v3/index.json']
        subprocess.run(command,env=env,check=True)
        subprocess.run(['dotnet','publish',str(src/'CueReader.csproj'),'-c','Release','-r','linux-x64','--self-contained','true','--no-restore','-o',str(output)],env=env,check=True)
        shutil.copyfile(project/'LICENSE-CUE4Parse',output/'LICENSE-CUE4Parse')
        notices=output/'dependency-notices';notices.mkdir()
        records=[]
        for spec in sorted(pkgs.glob('*/*/*.nuspec')):
            target=notices/spec.parent.parent.name/spec.parent.name
            target.mkdir(parents=True,exist_ok=True)
            shutil.copy2(spec,target/spec.name)
            records.append(str(spec.relative_to(pkgs)))
            for p in spec.parent.rglob('*'):
                if p.is_file() and p.name.upper().startswith(('LICENSE','LICENCE','COPYING','NOTICE','COPYRIGHT','THIRD-PARTY','THIRDPARTY')):
                    dst=target/p.relative_to(spec.parent);dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,dst)
        (notices/'packages.json').write_text(json.dumps(records,indent=2)+'\n')
    return output

if __name__=='__main__':
    print(build(*sys.argv[1:]))
