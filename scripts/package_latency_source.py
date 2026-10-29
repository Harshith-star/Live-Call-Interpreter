"""Explicit source/fixture allowlist for transferring this experiment to our VM."""
import os
import tarfile
from pathlib import Path

root=Path(__file__).resolve().parents[1]
out=root/'.deploy'/'aws-artifacts';out.mkdir(parents=True,exist_ok=True)
with tarfile.open(out/'source.tar.gz','w:gz') as archive:
    for folder in ('worker','scripts','backend','tests','deploy','auth','frontend','docs'):
        for directory,dirs,files in os.walk(root/folder):
            dirs[:]=[d for d in dirs if d not in ('node_modules','__pycache__','dist','.pytest_cache')]
            for name in files:
                path=Path(directory)/name
                if path.suffix in ('.pem','.key','.crt','.pyc') or name in ('livekit.yaml','auth-secret'):continue
                if path.suffix not in ('.py','.mjs','.js','.css','.html','.json','.md','.yml','.yaml','.sh','.txt','.ps1','.bat') and not name.startswith(('Dockerfile','Caddyfile')):continue
                archive.add(path,arcname=path.relative_to(root))
    for path in root.iterdir():
        if path.is_file() and (path.name in ('.gitignore','.dockerignore','.env.example','pytest.ini') or path.suffix in ('.md','.yml','.txt','.ps1','.bat','.Dockerfile')):
            archive.add(path,arcname=path.name)
with tarfile.open(out/'fixtures.tar.gz','w:gz') as archive:
    archive.add(root/'benchmark-fixtures',arcname='benchmark-fixtures')
print('Source and FLEURS fixture archives prepared; credentials excluded.')
