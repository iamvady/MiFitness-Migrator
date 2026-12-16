"""Build a reviewed source-only archive without runtime state."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import os
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FIXED = {
    'AGENTS.md', 'README.md', 'run.py', 'PLAN.cmd', 'IMPORT.cmd', 'FINISH.cmd', 'METRICS.cmd', 'TEST.cmd', 'GHI-CLOUD.cmd',
    '.gitattributes', '.gitignore', '.vscode/tasks.json', '.vscode/settings.json',
    'private/README.md', 'logs/README.md', 'reference/global-contract.json',
    'tools/package.py'
}

def allowed(path):
    name = path.as_posix()
    if name in FIXED:
        return True
    if path.parent.as_posix() in {'app','tests'}:
        return path.suffix == '.py'
    if path.parent.as_posix() == 'docs':
        return path.suffix == '.md'
    if name.startswith('app/vendor/'):
        return (path.suffix == '.py' or path.name in
                {'METADATA','LICENSE','LICENSE.md','LICENSE.txt','NOTICE','THIRD_PARTY_NOTICES',
                 'wheels.sha256'} or name=='app/vendor/certifi/cacert.pem')
    return False

def main():
    output = ROOT/'dist'
    output.mkdir(exist_ok=True)
    dest = output/'MiFitness-Migrator.zip'
    files=[]
    for path in ROOT.rglob('*'):
        rel=path.relative_to(ROOT)
        if not allowed(rel) or not path.is_file():continue
        if path.is_symlink() or path.resolve()!=path.absolute():
            raise ValueError('Unexpected link in source tree')
        files.append(rel.as_posix())
    if not FIXED.issubset(files):raise ValueError('Missing project files')
    with tempfile.TemporaryDirectory(dir=output) as temp:
        draft=Path(temp)/'release.zip'
        with ZipFile(draft,'w',ZIP_DEFLATED) as z:
            for name in sorted(files):z.write(ROOT/name,'MiFitness-Migrator/'+name)
        with ZipFile(draft) as z:
            if z.testzip() is not None:raise ValueError('Archive integrity error')
        os.replace(draft,dest)
    print(dest.name,len(files),'files')

if __name__=='__main__':main()
