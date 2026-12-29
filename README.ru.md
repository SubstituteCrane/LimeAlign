[English](README.md)

# Lime Align 1.0 beta 11

Согласование нескольких сабвуферов по замерам: уровни, задержки, полярность, all-pass, PEQ. Работает без интернета и без прав администратора.

Готовые сборки для Windows и Ubuntu, которым Python не нужен, лежат в [Releases](https://github.com/SubstituteCrane/LimeAlign/releases). Ниже описан запуск из исходного кода.

## Запуск

Windows (Python 3.10 или новее), в папке программы:

    py -m pip install -r requirements.txt
    py limealign_qt.py

Linux:

    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt
    .venv/bin/python limealign_qt.py

Если окно на Ubuntu/Debian не открывается: `sudo apt install libxcb-cursor0`. Для микрофона: `sudo apt install libportaudio2`.

## С чего начать

Знак вопроса справа вверху: порядок работы, экспорт из REW, как всё устроено. Попробовать без железа: «Открыть пример», затем шестерёнка → «Симулятор».

Перед первой записью в miniDSP сохраните свою конфигурацию в программе miniDSP: прочитать фильтры обратно нельзя. Для записи нужна отдельная бесплатная программа minidsp-rs.

Настройки лежат в файле `.limealign_qt.json` в домашней папке. Проверка кода на сеть и опасные вызовы: `py check_safety.py`.

miniDSP, REW, UMIK, Equalizer APO, Dirac Live, Audyssey, YPAO и другие названия — товарные знаки своих владельцев. Программа с ними не связана.

## Готовая программа без Python

`.github/workflows/build.yml` собирает её на GitHub: установщик и zip для Windows, `.deb` и `.tar.gz` для Ubuntu 22.04 и новее. Кнопка Actions → Build → Run workflow собирает в любой момент. Тег с номером версии (например, `v1.0-beta11`) ещё и готовит черновик релиза.

Собрать у себя: `pip install -r requirements.txt pyinstaller`, затем `pyinstaller --noconfirm release/limealign.spec`. Готовая программа появится в `dist/LimeAlign`.

## Лицензия

[GNU GPL 3.0](LICENSE). Автор: SubstituteCrane. Код написан с помощью ИИ (Claude).
