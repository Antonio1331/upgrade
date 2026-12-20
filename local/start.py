"""Local bootstrap for the standalone distribution, Python 3.11+."""
from pathlib import Path
import os, secrets, subprocess, sys, venv
root = Path(__file__).resolve().parent
os.chdir(root)
if sys.version_info < (3,11):
    sys.exit('Python 3.11+ required')
if sys.prefix == sys.base_prefix:
    exe = root / ('.venv/Scripts/python.exe' if os.name == 'nt' else '.venv/bin/python')
    if not exe.exists() or not (exe.parent / ('pip.exe' if os.name == 'nt' else 'pip')).exists(): venv.create(root / '.venv', with_pip=True)
    sys.exit(subprocess.call([str(exe), 'start.py', *sys.argv[1:]]))

def execute(*args):
    subprocess.check_call([sys.executable, *args])

stamp = Path('.venv/installed.txt')
requirements = Path('requirements.txt').read_bytes()
if not stamp.exists() or stamp.read_bytes() != requirements:
    execute('-m','pip','install','-r','requirements.txt')
    if stamp.parent.exists(): stamp.write_bytes(requirements)
env = Path('.env')
text = (env if env.exists() else Path('.env.example')).read_text(encoding='utf-8-sig')
if not any(x.startswith('DJANGO_SECRET_KEY=') and x.split('=',1)[1].strip() for x in text.splitlines()):
    text = '\n'.join(x for x in text.splitlines() if not x.startswith('DJANGO_SECRET_KEY='))
    env.write_text(text+'\nDJANGO_SECRET_KEY='+secrets.token_urlsafe(64)+'\n',encoding='utf8')
    env.chmod(0o600)
demo = '--demo' in sys.argv
os.environ['UPGRADE_DEMO'] = str(int(demo))
os.environ['DJANGO_SETTINGS_MODULE']='config.settings'
import django
django.setup()
from django.core.management import call_command
from django.db import transaction
from apps.users.models import User
call_command('migrate',interactive=False,verbosity=0)
if '--test' in sys.argv:
    call_command('test','apps')
    sys.exit()
if demo:
    from apps.demo import seed
    with transaction.atomic():
        if not User.objects.exists(): seed()
        print('DEMO ONLY: http://localhost:8000/  login / temporary password')
        for role in ('superadmin','admin','teacher','student'):
            u=User.objects.filter(role=role).first()
            pw=secrets.token_urlsafe(12)
            u.username=role
            u.set_password(pw)
            u.save()
            print(role,pw,flush=True)
elif not User.objects.filter(role='superadmin',is_active=True).exists():
    call_command('createsuperuser')
print('http://localhost:8000/admin',flush=True)
call_command('runserver','127.0.0.1:8000',use_reloader=False)
