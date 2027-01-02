"""Checks the Lime Align code for network, system and "dangerous" calls.

Run:  python check_safety.py
The script reads every .py file of the project and parses it (module ast):
it looks for imports and calls through which the program could reach the network, start
another program or run downloaded code. It runs nothing and changes nothing.

Allowed exceptions, for work with the hardware and only in their own files:
* subopt/audio_io.py may load sounddevice (the sound card), and only inside a function,
  that is only when you press a measuring button;
* limeqt/guide.py may ask the system to open the project page in the browser (addresses are in limeqt/base.py), only on a click;
* limeqt/hw.py and limeqt/main.py may replace their own settings file and the project file (os.replace);
* subopt/pool.py may start copies of this same program to share a calculation between the processor cores, and
  limealign_qt.py may call freeze_support, which those copies need in the ready builds;
* subopt/minidsp_cli.py may start one program, minidsp-rs, whose path you
  gave yourself. The check makes sure it is started with a list of arguments and shell=False
  (without the Windows command line).
* subopt/minidsp_usb.py may load hid (hidapi) and select, both only inside a function: the built-in link to a
  miniDSP 2x4 HD over USB. It opens only devices with the USB number 2752:0011.
Any other file with such calls is an error.
"""
import ast
import io
import os
import re
import sys
import tokenize

FORBIDDEN_MODULES = {
    "socket", "ssl", "http", "urllib", "urllib2", "urllib3", "requests", "httpx", "aiohttp", "ftplib",
    "smtplib", "poplib", "imaplib", "telnetlib", "xmlrpc", "websocket", "websockets", "asyncio",
    "subprocess", "multiprocessing", "ctypes", "cffi", "winreg", "_winapi", "pty", "pickle", "marshal",
    "shelve", "importlib", "runpy", "webbrowser", "zipimport", "code", "codeop", "pip", "setuptools",
}
FORBIDDEN_CALLS = {"eval", "exec", "compile", "__import__", "breakpoint"}
ALWAYS_BAD_ATTRS = {"system", "popen", "spawnl", "spawnv", "spawnve", "execv", "execve", "execl", "startfile", "fork", "kill"}
FILE_ATTRS = {"remove", "unlink", "rmdir", "removedirs", "rmtree", "chmod", "chown", "rename", "replace"}
ALLOWED_IMPORTS = {"numpy", "errno", "PySide6", "pyqtgraph", "limeqt", "platform", "traceback", "os", "sys", "re", "csv", "html", "itertools", "zlib", "json", "gzip", "copy", "functools", "hashlib",
                   "time", "math", "wave", "struct", "queue", "threading", "dataclasses", "__future__",
                   "ast", "subopt", "glob", "tempfile", "random", "unittest", "collections", "warnings", "types", "concurrent"}


SAFE_SAVE = {os.path.join("limeqt", "hw.py"), os.path.join("limeqt", "main.py")}
HW_AUDIO = os.path.join("subopt", "audio_io.py")
HW_DSP = os.path.join("subopt", "minidsp_cli.py")
HW_USB = os.path.join("subopt", "minidsp_usb.py")
HW_DPI = os.path.join("subopt", "hidpi.py")
DPI_CALLS = {"SetProcessDpiAwareness", "SetProcessDPIAware"}


POOL = os.path.join("subopt", "pool.py")
POOL_NAMES = {"get_context", "parent_process"}          # nothing else of multiprocessing: no network listeners, no managers, no other executable
OPEN_URL = os.path.join("limeqt", "guide.py")


def _lazy_imports(tree):
    """Imports made inside functions."""
    out = set()
    for fn in ast.walk(tree):
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for n in ast.walk(fn):
                if isinstance(n, (ast.Import, ast.ImportFrom)):
                    out.add(id(n))
    return out


def _root(node):
    while isinstance(node, ast.Attribute):
        node = node.value
    return node.id if isinstance(node, ast.Name) else ""


def check_file(path, rel=""):
    problems, imports = [], set()
    tree = ast.parse(open(path, encoding="utf-8").read(), filename=path)
    lazy = _lazy_imports(tree)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            for n in names:
                top = n.split(".")[0]
                if node.__class__ is ast.ImportFrom and node.level:   # relative import inside the package
                    top = "subopt"
                imports.add(top)
                if top == "sounddevice":
                    if rel != HW_AUDIO:
                        problems.append(f"{path}:{node.lineno}: звуковая карта (sounddevice) вне audio_io.py")
                    elif id(node) not in lazy:
                        problems.append(f"{path}:{node.lineno}: sounddevice должен загружаться только внутри функции")
                    continue
                if top in ("hid", "select"):
                    if rel != HW_USB:
                        problems.append(f"{path}:{node.lineno}: доступ к USB ({top}) вне minidsp_usb.py")
                    elif id(node) not in lazy:
                        problems.append(f"{path}:{node.lineno}: {top} должен загружаться только внутри функции")
                    continue
                if top == "subprocess" and rel == HW_DSP and isinstance(node, ast.Import):
                    continue
                if top == "ctypes" and rel == HW_DPI and isinstance(node, ast.Import) and id(node) in lazy:
                    continue
                if top == "multiprocessing" and n == top and (rel == POOL and isinstance(node, ast.Import) or rel == "limealign_qt.py" and isinstance(node, ast.ImportFrom) and [a.name for a in node.names] == ["freeze_support"]):
                    continue
                if top == "concurrent" and rel != POOL and not (isinstance(node, ast.ImportFrom) and n == "concurrent.futures" and [a.name for a in node.names] == ["ThreadPoolExecutor"]):
                    problems.append(f"{path}:{node.lineno}: копии программы (concurrent) вне pool.py")
                if top in FORBIDDEN_MODULES:
                    problems.append(f"{path}:{node.lineno}: импорт запрещённого модуля {n}")
                elif top not in ALLOWED_IMPORTS:
                    problems.append(f"{path}:{node.lineno}: импорт неизвестного модуля {n} — проверьте вручную")
        elif isinstance(node, ast.Attribute) and _root(node) == "multiprocessing" and node.attr not in POOL_NAMES | {"join"}:
            problems.append(f"{path}:{node.lineno}: недопустимое обращение к multiprocessing: {node.attr}")
        elif isinstance(node, ast.Call):
            fn = node.func
            for kw in node.keywords:
                if kw.arg == "shell" and not (isinstance(kw.value, ast.Constant) and kw.value.value is False):
                    problems.append(f"{path}:{node.lineno}: запуск через командную оболочку (shell)")
            if rel == HW_DPI and isinstance(fn, ast.Attribute) and fn.attr not in DPI_CALLS and _root(fn) == "ctypes":
                problems.append(f"{path}:{node.lineno}: hidpi.py: недопустимый системный вызов {fn.attr}()")
            if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) and fn.value.id == "subprocess":
                if rel != HW_DSP or fn.attr != "run":
                    problems.append(f"{path}:{node.lineno}: запуск программы subprocess.{fn.attr}()")
                else:
                    shell = [k for k in node.keywords if k.arg == "shell"]
                    if not shell or not (isinstance(shell[0].value, ast.Constant) and shell[0].value.value is False):
                        problems.append(f"{path}:{node.lineno}: subprocess.run без явного shell=False")
                    if node.args and isinstance(node.args[0], (ast.Constant, ast.JoinedStr, ast.BinOp)):
                        problems.append(f"{path}:{node.lineno}: subprocess.run со строкой вместо списка аргументов")
            if isinstance(fn, ast.Name) and fn.id in FORBIDDEN_CALLS:
                problems.append(f"{path}:{node.lineno}: вызов {fn.id}()")
            if isinstance(fn, ast.Attribute):
                owner = fn.value.id if isinstance(fn.value, ast.Name) else "?"
                if fn.attr == "openUrl" and rel != OPEN_URL:
                    problems.append(f"{path}:{node.lineno}: открытие адреса {owner}.openUrl()")
                if fn.attr in ALWAYS_BAD_ATTRS and ast.unparse(fn) != "QtCore.QLocale.system":      # this is the language of the system, not a command being run
                    problems.append(f"{path}:{node.lineno}: вызов {owner}.{fn.attr}()")
                elif fn.attr == "replace" and rel in SAFE_SAVE:
                    pass                        # the file is first written next to the old one, then swapped: a failure does not spoil the old one
                elif fn.attr in FILE_ATTRS and owner in ("os", "shutil", "pathlib", "Path"):
                    problems.append(f"{path}:{node.lineno}: удаление/изменение файлов: {owner}.{fn.attr}()")
    return problems, imports


def russian_comments(path):
    """Comments and docstrings are written in English only; interface texts are not checked."""
    out = []
    with open(path, encoding="utf-8") as fh:
        src = fh.read()
    marks = [(t.start[0], t.string) for t in tokenize.generate_tokens(io.StringIO(src).readline) if t.type == tokenize.COMMENT]
    marks += [(n.lineno, ast.get_docstring(n) or "") for n in ast.walk(ast.parse(src)) if isinstance(n, (ast.FunctionDef, ast.ClassDef))] + [(1, ast.get_docstring(ast.parse(src)) or "")]
    for line, text in marks:
        if re.search("[\u0400-\u04ff]", text):
            out.append(f"{path}:{line}: комментарий не на английском")
    return out


def main():
    root = os.path.dirname(os.path.abspath(__file__))
    files = []
    for d, sub, fs in os.walk(root):
        # release holds build scripts that are not part of the program (except the hint where PortAudio is); the rest is foreign or built
        sub[:] = [x for x in sub if not x.startswith(".") and not (d == root and x in ("release", "build", "dist", "out", "venv"))]
        files += [os.path.join(d, f) for f in fs if f.endswith(".py")]
    all_problems, all_imports = [], set()
    for f in sorted(files):
        if os.path.basename(f) == "check_safety.py":
            continue
        pr, im = check_file(f, os.path.relpath(f, root))
        all_problems += pr + russian_comments(f); all_imports |= im
    print(f"Проверено файлов: {len(files) - 1}")
    print("Используемые модули:", ", ".join(sorted(all_imports)))
    if all_problems:
        print("\nНАЙДЕНО:")
        print("\n".join(all_problems))
        sys.exit(1)
    print("\nЧисто: нет сетевых модулей, eval/exec, удаления файлов.")
    print("Оборудование: звуковая карта — только в subopt/audio_io.py (по нажатию кнопки);")
    print("запуск программы — только minidsp-rs в subopt/minidsp_cli.py, списком аргументов, shell=False;")
    print("USB — только miniDSP 2x4 HD (2752:0011) в subopt/minidsp_usb.py;")
    print("копии самой программы для расчёта — только в subopt/pool.py.")


if __name__ == "__main__":
    main()
