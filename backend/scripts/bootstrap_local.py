"""Explicit repeatable project dependency installation. No system installs or migration."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--install', action='store_true', help='Install locked project dependencies; npm lifecycle scripts disabled')
    args = parser.parse_args()
    node = shutil.which('node')
    if not node: raise SystemExit('Install Node >=24 manually first. No system installation performed.')
    npm = Path(node).parent / 'node_modules/npm/bin/npm-cli.js'
    if not npm.exists(): raise SystemExit('npm CLI not available')
    python = ROOT / 'backend/.venv/Scripts/python.exe'
    if not python.exists():
        if not args.install: raise SystemExit('Missing backend/.venv; use --install for project-only setup')
        subprocess.run([sys.executable, '-m', 'venv', str(ROOT / 'backend/.venv')], check=True)
    if args.install:
        subprocess.run([str(python), '-m', 'pip', 'install', '-r', 'requirements.txt'], cwd=ROOT / 'backend', check=True)
        for folder in ('admin-dashboard', 'whatsapp-bot', 'public-web', 'whatsapp-bot/bridge'):
            subprocess.run([node, str(npm), 'ci', '--ignore-scripts', '--no-fund'], cwd=ROOT / folder, check=True)
    print('Dependencies checked. PostgreSQL, private local configuration and explicit migrations remain operator prerequisites.')


if __name__ == '__main__': main()
