from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
with ZipFile('public/upgrade.zip','w',ZIP_DEFLATED) as z:
    for folder in ['apps','config','public/ui','static','templates']:
        for p in Path(folder).rglob('*'):
            if p.is_file() and '__pycache__' not in p.parts: z.write(p)
    for f in ['requirements.txt','manage.py','README.md']: z.write(f)
    for f in ['start.py','start.bat','demo.bat','.env.example','README.txt']: z.write('local/'+f,f)
    z.write('local/.env.example','.env')
    z.writestr('.gitignore','.venv/\n.env\n*.sqlite3*\n__pycache__/\n')
