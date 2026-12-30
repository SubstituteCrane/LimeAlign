"""Lime Align: starts the program.  py limealign_qt.py"""
import os
import sys

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")   # the search shares the work between the cores itself; two layers of threads only get in each other's way

if __name__ == "__main__":
    from multiprocessing import freeze_support
    freeze_support()                                 # a copy started to help with a calculation goes no further than this line
    try:
        from subopt import pool
        from limeqt.main import main
    except ImportError as e:
        py = "py" if sys.platform == "win32" else "python3"
        sys.exit(f"Missing library ({e.name}). Run in this folder:  {py} -m pip install -r requirements.txt\n"
                 f"Не хватает библиотеки ({e.name}). Выполните в этой папке:  {py} -m pip install -r requirements.txt")
    pool.allowed = True
    sys.exit(main())
