import os
import sys

PROJECT_ROOT = "/home/pmtuzvtv/public_html/myproject"

if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "myproject.settings")
os.environ["DJANGO_ENV"] = "production"

try:
    import pymysql
    pymysql.install_as_MySQLdb()
except ImportError:
    pass

from myproject.wsgi import application