import argparse

from .app import Hospital
from .records import Records

parser = argparse.ArgumentParser(prog='python -m hospital', description='Patients, doctors and appointments.')
parser.add_argument('--file', default='hospital.db', help='where the records are kept (default: hospital.db)')
parser.add_argument('--example', action='store_true', help='start with made-up patients, the first time')
options = parser.parse_args()
Hospital(Records(options.file), options.example).run()
