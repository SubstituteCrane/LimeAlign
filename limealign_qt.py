"""Lime Align: starts the program.  py limealign_qt.py"""
import sys

if __name__ == "__main__":
    try:
        from limeqt.main import main
    except ImportError as e:
        py = "py" if sys.platform == "win32" else "python3"
        sys.exit(f"Missing library ({e.name}). Run in this folder:  {py} -m pip install -r requirements.txt\n"
                 f"Не хватает библиотеки ({e.name}). Выполните в этой папке:  {py} -m pip install -r requirements.txt")
    sys.exit(main())
