"""Interface language (Russian / English) and tooltips.

Engine texts are written in Russian; in English they are translated on the fly:
first an exact match, then known fragments are replaced.
The chosen language is stored in a small settings file, ~/.subopt.json.
"""
from __future__ import annotations

import json
import os
import re

LANG = "ru"
CONFIG = os.path.join(os.path.expanduser("~"), ".subopt.json")


def load_lang():
    global LANG
    try:
        with open(CONFIG, encoding="utf-8") as fh:
            LANG = json.load(fh).get("lang", "ru")
    except (OSError, ValueError):
        LANG = "ru"
    return LANG


def load_cfg() -> dict:
    """Program settings on this computer (~/.subopt.json): language, hardware."""
    try:
        with open(CONFIG, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_cfg(**kw):
    d = load_cfg()
    d.update(kw)
    try:
        with open(CONFIG, "w", encoding="utf-8") as fh:
            json.dump(d, fh, ensure_ascii=False, indent=1)
    except OSError:
        pass


def save_lang(lang):
    global LANG
    LANG = lang
    save_cfg(lang=lang)


# ---------------------------------------------------------------- exact strings
EN = {
    "ШАГИ": "STEPS",
    "1  Замеры и разметка": "1  Measurements", "2  Профиль сабов": "2  Sub profile", "3  Диагностика": "3  Diagnostics",
    "4  Оптимизация": "4  Optimization", "5  Проверка замером": "5  Verification", "6  Экспорт": "6  Export",
    "без сети · только ваши файлы": "offline · your files only",
    "Новый": "New", "Открыть проект…": "Open project…", "Открыть проект": "Open project", "Сохранить": "Save",
    "Сохранить как…": "Save as…", "Сохранить проект": "Save project", "Проект Lime Align": "Lime Align project", "Все файлы": "All files",
    "+ Добавить файлы (.txt, .frd, .wav)": "+ Add files (.txt, .frd, .wav)", "   Шаблон имени:": "   Name template:",
    "Применить шаблон": "Apply template", "  {p} — номер точки, {s} — номер саба": "  {p} — point number, {s} — sub number",
    "Файлы замеров": "Measurement files", "Файл": "File", "Точка": "Point", "Источник": "Source", "Тайминг": "Timing",
    "Заметки": "Notes", "Для выбранных:": "For selected:", "Применить": "Apply", "Исключить / вернуть": "Exclude / restore",
    "Удалить": "Delete", "Сабы": "Subs", "+ Саб": "+ Sub", "Точки прослушивания": "Listening points", "+ Точка": "+ Point",
    "Поменять местами": "Swap", "Выбранные замеры": "Selected measurements",
    "Выберите замеры в таблице, чтобы посмотреть АЧХ": "Select measurements in the table to see the response",
    "Добавьте файлы REW": "Add REW files", "Замеры REW": "REW measurements", "да": "yes", "нет": "no",
    "Оба/все саба вместе": "All subs together", "Проверочный замер (свип или розовый шум)": "Verification (sweep or pink noise)",
    "Шум помещения (тишина)": "Room noise (silence)", "исключён": "excluded", "исправлено вручную": "edited manually",
    "распознано неуверенно": "uncertain match",
    "Профиль саба по замерам в ближнем поле": "Sub profile from near-field measurements",
    "   Разметьте файлы как «Ближнее поле · диффузор/порт» на вкладке «Замеры».":
        "   Label files as “Near field · cone/port” on the Measurements tab.",
    "Саб:": "Sub:", "Анализировать": "Analyze", "Применить к ограничениям": "Apply to limits", "Ближнее поле": "Near field",
    "Диффузор": "Cone", "Порт": "Port", "Для этого саба нет замеров ближнего поля.": "No near-field measurements for this sub.",
    "Нажмите «Анализировать».": "Press “Analyze”.",
    "Частоту настройки найти не удалось: нужен провал у диффузора или пик у порта в 12–70 Гц.":
        "Could not find the tuning frequency: need a cone dip or a port peak at 12–70 Hz.",
    "Диагностика замеров": "Measurement diagnostics", "Обновить": "Refresh",
    "Режим оптимизации": "Optimization mode", "Подбирать:": "Optimize:", "задержки": "delays", "полярность": "polarity",
    "«Только фаза» сам отключает PEQ и gain.": "“Phase only” turns off PEQ and gain by itself.",
    "Веса целей (режимы «Комплексный» и «Свой»)": "Goal weights (“Complete” and “Custom” modes)",
    "Ровность на главном месте": "Flatness at the main seat", "Разброс между местами (STSV)": "Seat-to-seat variation (STSV)",
    "Гашение сабов": "Sub cancellation", "Диапазон и цель": "Range and target", "От, Гц": "From, Hz", "до, Гц": "to, Hz",
    "Целевая кривая": "Target curve", "Ровная (house curve сделает Dirac)": "Flat (Dirac adds the house curve)",
    "House curve": "House curve", "House: подъём, дБ": "House: lift, dB", "центр, Гц": "center, Hz",
    "Ограничения по сабам": "Limits per sub", "Поиск": "Search", "Поколений": "Generations",
    "Размер популяции (× параметров)": "Population size (× parameters)", "Перезапусков": "Restarts",
    "Сглаживание, 1/N окт": "Smoothing, 1/N oct", "Имя сценария": "Scenario name", "Запустить": "Run", "Стоп": "Stop",
    "Идёт поиск…": "Searching…", "АЧХ: до и после": "Response: before and after", "Все точки": "All points",
    "Сценарии": "Scenarios", "Сценарий": "Scenario", "Режим": "Mode", "Ровность": "Flatness", "Гашение": "Cancellation",
    "Уровни сабов, дБ": "Sub levels, dB", "Переименовать": "Rename", "все значения в дБ · меньше — лучше": "all values in dB · lower is better",
    "Фильтры выбранного сценария": "Filters of the selected scenario", "До": "Before", "Сумма после": "Sum after",
    "Нет точки с замерами всех сабов": "No point has measurements of all subs",
    "Макс. подъём, дБ": "Max boost, dB", "Без подъёмов ниже, Гц": "No boost below, Hz", "Макс. срез, дБ": "Max cut, dB",
    "PEQ, шт": "PEQ, count", "All-pass, шт": "All-pass, count", "Gain от, дБ": "Gain from, dB", "Gain до, дБ": "Gain to, dB",
    "Задержка до, мс": "Delay up to, ms", "Сабсоник, Гц (0 — нет)": "Subsonic, Hz (0 — off)",
    "Новое имя сценария:": "New scenario name:",
    "Проверка: прогноз против реального замера": "Verification: prediction vs real measurement",
    "Сценарий:": "Scenario:", "   Сценарий:": "   Scenario:", "Контрольный замер:": "Check measurement:", "Сравнить": "Compare",
    "Контрольный замер: «Проверочный замер» — свип или RTA с розовым шумом, снятый с загруженными фильтрами (сравнивается только форма АЧХ, фаза не нужна), или «Оба/все саба вместе» без фильтров — проверка тайминга. Точку берём из разметки.":
        "Check measurement: a “Verification” file — a sweep or a pink-noise RTA taken with the filters loaded (only the response shape is compared, no phase needed) — or “All subs together” without filters, which checks timing. The point comes from the labels.",
    "Прогноз (с поправкой уровня)": "Prediction (level-matched)", "Замер": "Measurement",
    "совпадает с прогнозом.": "matches the prediction.",
    "не совпадает: проверьте, что загружено в miniDSP (задержки, полярность, gain, вход), и что условия замера не менялись.":
        "does not match: check what is loaded in the miniDSP (delays, polarity, gain, input) and that the measurement conditions did not change.",
    "Нет контрольных замеров. Разметьте файл как «Проверочный замер» или «Оба саба вместе».":
        "No check measurements. Label a file as “Verification” or “All subs together”.",
    "Для этой точки нет отдельных замеров всех сабов: прогноз построить нельзя.":
        "This point has no separate measurement of every sub, so no prediction can be made.",
    "Выберите сценарий, который был загружен в miniDSP при контрольном замере.":
        "Choose the scenario that was loaded in the miniDSP during the check measurement.",
    "Экспорт и сохранение": "Export and save", "Частота дискретизации:": "Sample rate:", "Фильтры в файлы": "Filters to files",
    "miniDSP biquad — по файлу на выход (.txt)": "miniDSP biquad — one file per output (.txt)",
    "Сводка для ручного ввода: задержки, полярность, gain (.txt)": "Summary for manual entry: delays, polarity, gain (.txt)",
    "Параметры фильтров: частота, усиление, Q (.csv)": "Filter parameters: frequency, gain, Q (.csv)",
    "REW — список фильтров EQ (.txt)": "REW — EQ filter list (.txt)", "Сохранить фильтры в папку…": "Save filters to folder…",
    "Графики и данные": "Charts and data", "АЧХ до/после по каждой точке": "Before/after response at each point",
    "АЧХ фильтров по выходам": "Filter response per output", "Расчётные АЧХ по точкам — данными (.csv)": "Predicted responses per point as data (.csv)",
    "Формат:": "Format:", "Сохранить графики…": "Save charts…", "Проект целиком": "Whole project",
    "Один файл: замеры и разметка, профили сабов, настройки, все сценарии и история версий. Автосохранение каждые 2 минуты, если у проекта уже есть файл.":
        "One file: measurements and labels, sub profiles, settings, all scenarios and version history. Autosave every 2 minutes once the project has a file.",
    "История версий": "Version history", "Вернуть выбранную версию": "Restore selected version",
    "Сначала запустите оптимизацию и выберите сценарий.": "Run an optimization and choose a scenario first.",
    "Папка для фильтров": "Folder for filters", "Папка для графиков": "Folder for charts",
    "Сохранить изменения в текущем проекте?": "Save changes to the current project?",
    "Удалить саб? Его замеры останутся без разметки.": "Delete the sub? Its measurements will lose their labels.",
    "Удалить точку? Её замеры останутся без разметки.": "Delete the point? Its measurements will lose their labels.",
    "проверьте диапазон частот": "check the frequency range", "gain «от» больше, чем «до»": "gain “from” is greater than “to”",
    "нет точки, где есть замеры всех сабов. Проверьте разметку на вкладке «Замеры».":
        "no point has measurements of all subs. Check the labels on the Measurements tab.",
    "Комплексный": "Complete", "Только STSV": "STSV only", "Только фаза": "Phase only", "Ровность MLP": "MLP flatness",
    "Макс. SPL": "Max SPL", "Свой": "Custom", "ещё не сохранён": "not saved yet", "Язык": "Language",
    # history
    "Выбор MLP": "MLP choice", "Новая точка": "New point", "Новый саб": "New sub", "Удаление замеров": "Measurements deleted",
    "Удаление саба": "Sub deleted", "Удаление точки": "Point deleted", "Удаление сценария": "Scenario deleted",
    "Исключение замеров": "Measurements excluded", "Перестановка точек": "Points swapped", "Разметка": "Labels",
    "Шаблон имени": "Name template", "Ограничения из профиля": "Limits from profile", "Профиль саба": "Sub profile",
    "Перед возвратом версии": "Before restoring a version",
    # diagnostics
    "Нет замеров": "No measurements", "Сделайте замеры на шаге «Замеры» или добавьте файлы.": "Measure on the Measurements step or add files.",
    "Нет акустического референса": "No acoustic timing reference", "Нет фазы": "No phase",
    "Разный уровень свипа": "Different sweep levels", "Замеры из разных сессий": "Measurements from different sessions",
    "Проблем не найдено": "No problems found", "Тайминг в порядке.": "Timing is fine.",
    "Расстояния до сабов (по задержкам REW)": "Distances to subs (from REW delays)",
    "Проверка шумами не выполнялась": "No noise check yet", "Проверка шумами": "Noise check",
    "Замер шума не перекрывает диапазон замеров.": "The noise measurement does not cover the measurement range.",
}

# ---------------------------------------------------------------- fragments (long ones first)
PHRASES = [
    ("сабсоник не помещается в кроссовер", "the subsonic does not fit into the crossover"), ("выход miniDSP должен быть от 1 до 4", "the miniDSP output must be 1 to 4"), ("неверная маршрутизация входов miniDSP", "wrong miniDSP input routing"),
    ("усиление выше +6 дБ не загружается", "gain above +6 dB cannot be written"), ("усиление на выходе должно быть от -60 до +6 дБ", "the output gain must be from -60 to +6 dB"),
    ("это не файл WAV", "this is not a WAV file"), ("неподдерживаемый формат WAV", "this WAV format is not supported"), ("в файле WAV нет данных", "the WAV file has no data"),
    ("Общее для всех сабов (вход miniDSP):", "Shared by all subs (miniDSP input):"), ("Общее для всех сабов", "Shared by all subs"),
    ("монопольный режим не включился: устройство занято другой программой или не поддерживает эту частоту и число каналов",
     "exclusive mode did not start: the device is used by another program or does not support this rate and channel count"),
    ("Продолжить в общем режиме? Звук пойдёт через микшер Windows, замеру это обычно не мешает.", "Continue in shared mode? The sound goes through the Windows mixer, which usually does not harm a measurement."), ("общий PEQ: диапазон слишком узкий", "shared PEQ: the range is too narrow"),
    ("общий PEQ: ", "shared PEQ: "), (" биквадов, а на входе miniDSP только ", " biquads, but a miniDSP input has only "), ("неверный вход miniDSP", "wrong miniDSP input"),
    (", feedback_Input.txt на вход сабов", ", feedback_Input.txt for the subs' input"), (" и задержки/полярность из feedback_settings.txt", " and the delays/polarity from feedback_settings.txt"),
    ("Добавьте замер тишины (RTA в REW без сигнала, экспорт в текст) и отметьте его как «Шум помещения»: программа посчитает запас сигнал/шум для каждого замера.",
     "Add a silence measurement (REW RTA with no signal, exported as text) and label it “Room noise”: the program will compute the signal-to-noise margin of every measurement."),
    ("Общий замер не совпадает с суммой отдельных: тайминг или условия замеров плавали. Оптимизация на таких данных промахнётся.",
     "The combined measurement does not match the sum of the separate ones: timing or conditions drifted. Optimization on this data will miss."),
    ("Фаза этих замеров не согласована по времени, для оптимизации задержек они не годятся: ",
     "These measurements have no common time base, so they cannot be used to optimize delays: "),
    (". Оптимизатор будет компенсировать это срезами; лучше выровнять уровни сабов до замеров (шаг «Уровни»).",
     ". The optimizer will compensate with cuts; better level-match the subs before measuring (“Sub level matching” on the first tab)."),
    (". Если между сессиями менялись громкость или ручки сабов, данные несовместимы.",
     ". If volume or sub knobs changed between sessions, the data is not compatible."),
    (". Поднимите уровень свипа, сделайте свип длиннее или повторите в тишине.",
     ". Raise the sweep level, use a longer sweep or measure again in silence."),
    (". Сверьте с подписями точек: если не совпадает, точки перепутаны.",
     ". Compare with the point names: if they disagree, the points are swapped."),
    (". Сравнение уровней между ними будет неверным.", ". Level comparison between them will be wrong."),
    ("Замеры сняты с разным уровнем: ", "Measurements were taken at different levels: "),
    ("большая разница уровней", "large level difference"), ("На главном месте ", "At the main seat "),
    ("Укажите точку и источник: ", "Set the point and source: "), ("Без разметки: ", "Unlabeled: "),
    ("В файлах нет колонки фазы: ", "No phase column in files: "), ("Даты: ", "Dates: "),
    ("Проверка суммы в ", "Sum check at "), (" Сдвиг уровня ", " Level offset "), ("Мало запаса над шумом", "Low margin above noise"),
    ("Запас над шумом в порядке: минимум ", "Margin above noise is fine: minimum "), ("Шум помещения: ", "Room noise: "),
    (": ближе всего ", ": closest is "), (" мс против ", " ms vs "),
    ("Вернуть проект к версии «", "Restore the project to version “"), ("»? Текущее состояние сохранится в истории.", "”? The current state is kept in history."),
    (" замер(ов) из проекта? Сами файлы на диске не трогаются.", " measurement(s) from the project? Files on disk are not touched."),
    ("Удалить сценарий «", "Delete scenario “"), ("Готово за ", "Done in "), (" с: ровность ", " s: flatness "),
    ("Поколение ", "Generation "), (" · целевая функция ", " · objective "), ("Расхождение формы: ", "Shape difference: "),
    (" дБ (макс. ", " dB (max "), (") · сдвиг уровня ", ") · level offset "),
    (").   Рекомендации: сабсоник ", ").   Recommended: subsonic "), (" Гц BW24, без подъёмов ниже ", " Hz BW24, no boost below "),
    (": сабсоник ", ": subsonic "), (" Гц, без подъёмов ниже ", " Hz, no boost below "),
    ("провал у диффузора", "cone dip"), ("пик у порта", "port peak"),
    ("Ближнее поле · диффузор · ", "Near field · cone · "), ("Ближнее поле · порт · ", "Near field · port · "),
    ("Не удалось открыть проект:", "Could not open the project:"), ("Не удалось сохранить:", "Could not save:"),
    ("Не удалось прочитать:", "Could not read:"), ("Нельзя запустить: ", "Cannot run: "), ("Ошибка оптимизации: ", "Optimization error: "),
    ("главное место (MLP) не выбрано или для него нет замеров всех сабов", "the main seat (MLP) is not set or lacks measurements of all subs"),
    ("не покрывает диапазон", "does not cover the range"), ("это не файл проекта Lime Align", "this is not a Lime Align project file"),
    ("Сохранено графиков и файлов: ", "Charts and files saved: "), ("Сохранено файлов: ", "Files saved: "), ("Сохранено:", "Saved:"),
    ("Сохранено ", "Saved "), ("Экспорт фильтров: ", "Filters exported: "), ("Оптимизация: ", "Optimization: "),
    ("Распознано ", "Recognized "), (" · без разметки: ", " · unlabeled: "), ("Добавлено ", "Added "), ("Открыт ", "Opened "),
    ("Импорт ", "Import "), (" файлов", " files"), ("Проект: ", "Project: "), (" саба · ", " subs · "), (" точки · ", " points · "),
    (" замеров", " measurements"), (" · не сохранён", " · not saved"), (" зам.", " meas."), ("Файл: ", "File: "),
    ("Фильтры · ", "Filters · "), ("  задержка ", "  delay "), (" мс · полярность ", " ms · polarity "),
    ("Частота дискретизации фильтров: ", "Filter sample rate: "), ("кГц", "kHz"), ("Неровность на MLP: ", "MLP unevenness: "),
    ("; гашение: ", "; cancellation: "), ("  Задержка: ", "  Delay: "), ("  Полярность: ", "  Polarity: "),
    ("ИНВЕРСИЯ (180°)", "INVERTED (180°)"), ("нормальная (0°)", "normal (0°)"), ("  Биквады (в порядке файла):", "  Biquads (file order):"),
    ("  Сабсоник (блок кроссовера, вручную): ", "  Subsonic (crossover block, manual): "),
    ("Gain, задержку, полярность и сабсоник вводят в miniDSP вручную: файлы biquad их не содержат.",
     "Enter gain, delay, polarity and subsonic in the miniDSP by hand: biquad files do not contain them."),
    ("Lime Align — сценарий «", "Lime Align — scenario “"), ("» (режим: ", "” (mode: "),
    ("ещё не сохранён", "not saved yet"),
    ("Комплексный", "Complete"), ("Только STSV", "STSV only"), ("Только фаза", "Phase only"), ("Ровность MLP", "MLP flatness"),
    ("Макс. SPL", "Max SPL"),
    ("Новый проект", "New project"), ("Сценарий ", "Scenario "), ("Саб ", "Sub "), (" из ", " of "), (" в ", " in "),
]
# ---------------------------------------------------------------- hardware and feedback
EN2 = {
    "2  Встроенный замер": "2  Built-in measurement", "3  Профиль сабов": "3  Sub profile", "4  Диагностика": "4  Diagnostics",
    "5  Оптимизация": "5  Optimization", "6  Оптимизация с фидбэком": "6  Feedback optimization",
    "7  Проверка замером": "7  Verify by measurement", "8  Экспорт": "8  Export", "⚙  Оборудование": "⚙  Hardware",
    "PEQ от, Гц (0 — авто)": "PEQ from, Hz (0 = auto)", "PEQ до, Гц (0 — авто)": "PEQ to, Hz (0 = auto)",
    "PEQ: Q от": "PEQ: Q from", "PEQ: Q до": "PEQ: Q to",
    "All-pass от, Гц (0 — авто)": "All-pass from, Hz (0 = auto)", "All-pass до, Гц (0 — авто)": "All-pass to, Hz (0 = auto)",
    "All-pass: Q от": "All-pass: Q from", "All-pass: Q до": "All-pass: Q to",
    "Оборудование": "Hardware", "Сохранить настройки": "Save settings",
    "Разрешить доступ к оборудованию: микрофон, звуковой выход, miniDSP через minidsp-rs":
        "Allow hardware access: microphone, audio output, miniDSP via minidsp-rs",
    "Выключено — программа работает только с файлами. Сеть не нужна в обоих режимах, права администратора — тоже.":
        "Off: the program works with files only. Neither mode needs the network or administrator rights.",
    "Звук": "Audio", "Свип": "Sweep", "Источник": "Source", "Звуковая карта": "Sound card", "Симулятор (демо)": "Simulator (demo)",
    "Вход (микрофон)": "Input (microphone)", "Канал входа": "Input channel", "Выход": "Output",
    "Каналов выхода": "Output channels", "Канал саба": "Sub channel", "Канал опоры (0 — без опоры)": "Reference channel (0 = none)",
    "Обновить список устройств": "Refresh device list", "Калибровка микрофона": "Microphone calibration",
    "Файл калибровки…": "Calibration file…", "Убрать": "Remove", "не выбрана": "not selected", "не выбран": "not selected",
    "Частота дискретизации, Гц": "Sample rate, Hz", "От, Гц": "From, Hz", "До, Гц": "To, Hz", "Длительность, с": "Length, s",
    "Уровень, dBFS": "Level, dBFS", "FFT (мин.), отсчётов": "FFT (min.), samples", "Хвост после свипа, с": "Tail after sweep, s",
    "Окно ИХ после пика, мс": "IR window after peak, ms",
    "Вручную: программа готовит файлы": "Manual: the program prepares files",
    "Вручную: программа сохраняет файлы фильтров и просит загрузить их в программе miniDSP.":
        "Manual: the program saves filter files and asks you to load them in the miniDSP plugin.",
    "Устройство №": "Device #", "Номер из «Найти устройство»; пусто — первое найденное": "Number from “Find device”; empty = first found",
    "Ровность: замер": "Flatness: measured", "Ровность: прогноз": "Flatness: predicted",
    "Сама через minidsp-rs (USB)": "Automatic via minidsp-rs (USB)", "Указать minidsp-rs…": "Select minidsp-rs…",
    "Номер устройства (пусто — первое)": "Device index (empty = first)", "Пресет miniDSP": "miniDSP preset",
    "Загружать сабсоник в кроссовер выхода": "Write the subsonic filter to the output crossover",
    "Найти устройство": "Find device", "Показать команды": "Show commands",
    "Перед первой загрузкой сохраните конфигурацию в программе miniDSP и закройте её: устройство работает только с одной программой. Выходы саба берутся из разметки сабов (Output 1…4) на вкладке «Замеры».":
        "Before the first upload, save the configuration in the miniDSP plugin and close it: the device works with one program at a time. Sub outputs come from the sub labels (Output 1…4) on the Measurements tab.",
    "HDMI на ресивер обычно 8 (7.1), USB miniDSP — 2": "HDMI to a receiver is usually 8 (7.1), miniDSP USB is 2",
    "Windows 7.1: 1 L, 2 R, 3 C, 4 LFE, 5–8 тылы/боковые": "Windows 7.1: 1 L, 2 R, 3 C, 4 LFE, 5–8 rears/sides",
    "Опорный сигнал тайминга, обычно центр (3). Без опоры задержки между замерами не сравнимы":
        "Timing reference signal, usually the centre (3). Without it, delays of separate measurements are not comparable",
    "Программа пишет только в этот пресет": "The program writes to this preset only",
    "Встроенный замер": "Built-in measurement", "Точка:": "Position:", "Новая точка": "New position",
    "Проверить уровень": "Check level", "Замер шума (тишина)": "Noise measurement (silence)",
    "Выходы miniDSP без фильтров": "miniDSP outputs without filters", "Стоп": "Stop", "Все вместе": "All together",
    "Ближнее поле:": "Near field:", "Идёт замер…": "Measuring…", "шум": "noise", "встроенный": "built-in",
    "Перед замером саба выключать остальные через miniDSP (minidsp-rs)": "Before measuring a sub, mute the others via miniDSP (minidsp-rs)",
    "Каждый саб замеряется своей кнопкой. Без minidsp-rs отключите остальные сабы сами, затем нажмите кнопку нужного саба. Замер сразу попадает в проект с разметкой точки и саба.":
        "Each sub has its own button. Without minidsp-rs, switch the other subs off yourself, then press the button of the sub you want. The measurement goes straight into the project, labeled with position and sub.",
    "Загрузить нейтральные настройки в выходы сабов: без PEQ, задержки, инверсии и сабсоника. Исходные замеры для оптимизации делают именно так":
        "Load neutral settings into the sub outputs: no PEQ, delay, inversion or subsonic. Initial measurements for optimization are taken like this",
    "Замеры в выбранной точке": "Measurements at the selected position",
    "Доступ к оборудованию выключен. Включите его на вкладке «Оборудование» — до этого программа не открывает микрофон, звуковой выход и miniDSP.":
        "Hardware access is off. Turn it on on the Hardware tab; until then the program does not open the microphone, audio output or miniDSP.",
    "Доступ к оборудованию выключен (вкладка «Оборудование»).": "Hardware access is off (Hardware tab).",
    "доступ к оборудованию выключен (вкладка «Оборудование»)": "hardware access is off (Hardware tab)",
    "доступ к оборудованию выключен": "hardware access is off",
    "Сначала разрешите доступ к оборудованию.": "Allow hardware access first.",
    "Выберите сценарий на вкладке «Оптимизация».": "Select a scenario on the Optimization tab.",
    "Без minidsp-rs сбросьте фильтры выходов сабов в программе miniDSP вручную.": "Without minidsp-rs, reset the sub output filters in the miniDSP plugin by hand.",
    "Выходы сабов сброшены в нейтраль.": "Sub outputs reset to neutral.",
    "Оптимизация с фидбэком": "Feedback optimization",
    "   загрузить → замерить → сравнить → поправить → пересчитать": "   upload → measure → compare → correct → recompute",
    "Начать с": "Start from", "Точки": "Positions", "Только главное место (микрофон стоит)": "Main position only (mic stays)",
    "Все точки (микрофон переставлять)": "All positions (move the mic)", "Итераций до": "Max. iterations",
    "Допуск, дБ": "Tolerance, dB", "Поколений пересчёта": "Re-optimization generations",
    "Переносить найденную разницу тракта (задержка, уровень, полярность) на остальные точки":
        "Apply the found signal-path difference (delay, level, polarity) to the other positions",
    "Папка для файлов (ручная загрузка):": "Folder for files (manual upload):", "Выбрать…": "Choose…", "Запустить": "Run",
    "Итерация": "Iteration", "Сабы, дБ": "Subs, dB", "Сумма, дБ": "Sum, dB", "Ровность замер": "Flatness measured",
    "Ровность прогноз": "Flatness predicted", "Новая оптимизация (текущие настройки)": "New optimization (current settings)",
    "Фидбэк": "Feedback", "С фидбэком": "With feedback", "Прогноз": "Prediction", "Замер": "Measurement",
    "Главное место: замер против прогноза": "Main position: measurement vs prediction",
    "Старт оптимизации с фидбэком": "Feedback optimization started", "Перед оптимизацией с фидбэком": "Before feedback optimization",
    "Начальная оптимизация…": "Initial optimization…", "Включите все сабы.": "Switch all subs on.",
    "остановлено пользователем": "stopped by the user", "Папка для файлов фильтров": "Folder for filter files",
    "Файл калибровки микрофона": "Microphone calibration file", "Программа minidsp-rs": "minidsp-rs program",
    "Калибровка": "Calibration", "Все файлы": "All files", "ответ пустой": "empty response",
    "Настройки оборудования сохранены · доступ включён": "Hardware settings saved · access on",
    "Настройки оборудования сохранены · доступ выключен": "Hardware settings saved · access off",
    "Достигнуто наибольшее число итераций: оставлены последние загруженные и замеренные фильтры.":
        "Maximum iterations reached: keeping the last uploaded and measured filters.",
    "Внимание: сумма отдельных замеров не совпадает с общим замером — тайминг плавает между замерами (проверьте опорный канал).":
        "Warning: the sum of the separate measurements does not match the combined one, so timing drifts between measurements (check the reference channel).",
    "Смешаны встроенные замеры и файлы REW": "Built-in measurements and REW files are mixed",
    "замер остановлен": "measurement stopped", "проверьте настройки свипа": "check the sweep settings",
    "номер канала больше числа каналов выхода": "channel number exceeds the number of output channels",
    "итераций должно быть от 1 до 10": "iterations must be 1 to 10",
    "для ручной загрузки выберите папку для файлов": "choose a folder for files for manual upload",
    "Язык интерфейса / Interface language": "Interface language / Язык интерфейса",
}
PHRASES2 = [
    ("Программа будет записывать фильтры в пресет ", "The program will write filters to preset "),
    (" miniDSP и выключать/включать выходы сабов на время замеров. Конфигурация miniDSP сохранена, программа miniDSP закрыта, громкость ресивера умеренная?",
     " of the miniDSP and mute/unmute the sub outputs during measurements. Is the miniDSP configuration saved, the miniDSP plugin closed and the receiver volume moderate?"),
    ("Записать в пресет ", "Write to preset "),
    (" нейтральные настройки выходов сабов (без PEQ, задержки, инверсии и сабсоника)?", " neutral sub output settings (no PEQ, delay, inversion or subsonic)?"),
    ("Загрузите в miniDSP (пресет ", "Load into the miniDSP (preset "), (") файлы из папки", ") the files from the folder"),
    ("и задержки/полярность из feedback_settings.txt.", "and the delays/polarity from feedback_settings.txt."), ("Готово?", "Done?"),
    ("Оставьте включённым только «", "Leave only “"), ("», остальные сабы выключите.", "” on, switch the other subs off."),
    ("Поставьте микрофон в точку «", "Place the microphone at position “"),
    ("Фильтры загружены в miniDSP, пресет ", "Filters uploaded to miniDSP, preset "),
    ("Сохранён замер шума «", "Noise measurement saved “"), ("» — проверка шумами на вкладке «Диагностика».", "”: see the noise check on the Diagnostics tab."),
    ("Сохранён замер «", "Measurement saved “"), ("»: запас над шумом ", "”: noise margin "), (" дБ, пик входа ", " dB, input peak "),
    (" · без опоры тайминга", " · no timing reference"),
    ("Уровень: пик входа ", "Level: input peak "), (" dBFS, сигнал ", " dBFS, signal "), (" dBFS, шум ", " dBFS, noise "),
    (" dBFS, запас ", " dBFS, margin "), ("перегруз! убавьте громкость", "overload! turn the volume down"),
    ("мало, прибавьте громкость", "too low, turn the volume up"), (" дБ — хорошо", " dB: good"),
    ("Итерация ", "Iteration "), (": загрузка фильтров", ": uploading filters"), (": пересчёт фильтров", ": recomputing filters"),
    (": точка ", ": position "), (", саб ", ", sub "), (": форма ", ": shape "), (" дБ, уровень ", " dB, level "),
    (" дБ, комплексная ошибка ", " dB, complex error "), (" · все вместе: ровность замер ", " · all together: flatness measured "),
    (" дБ / прогноз ", " dB / predicted "), (" дБ, расхождение формы ", " dB, shape difference "),
    (": замер совпадает с прогнозом — готово.", ": the measurement matches the prediction; done."),
    (": отличие тракта — задержка ", ": signal-path difference: delay "), (" мс, уровень ", " ms, level "),
    (", полярность обратная", ", polarity inverted"), ("Готово: ", "Done: "), ("замер совпал с прогнозом", "measurement matched the prediction"),
    ("допуск не достигнут, оставлены последние замеренные фильтры", "tolerance not reached, keeping the last measured filters"),
    (" · сценарий «", " · scenario “"), ("Команды для сценария «", "Commands for scenario “"), ("» (ничего не отправлено):", "” (nothing sent):"),
    ("Калибровка: ", "Calibration: "), (" точек, ", " points, "), ("Замер: ", "Measure: "), (" · диффузор", " · cone"), (" · порт", " · port"),
    ("симулятор · miniDSP: ", "simulator · miniDSP: "), ("вход по умолчанию · miniDSP: ", "default input · miniDSP: "),
    (" · miniDSP: вручную", " · miniDSP: manual"), ("Нельзя запустить: ", "Cannot start: "), ("Ошибка: ", "Error: "),
    ("Настройки не сохранены: ", "Settings not saved: "), ("Файл калибровки не прочитан: ", "Calibration file not read: "),
    ("Встроенный замер: ", "Built-in measurement: "), ("Замер шума: ", "Noise measurement: "),
    ("Оптимизация с фидбэком: ", "Feedback optimization: "), ("Уровень ограничен ", "Level is limited to "),
    (" dBFS. Перед первым замером убавьте громкость ресивера и проверьте уровень на вкладке «Встроенный замер».",
     " dBFS. Before the first measurement turn the receiver down and check the level on the Built-in measurement tab."),
    ("без сети · оборудование вкл.", "offline · hardware on"), ("без сети · оборудование выкл.", "offline · hardware off"),
    ("перегруз входа: пик записи выше −1 dBFS — уменьшите уровень", "input overload: recording peak above −1 dBFS, lower the level"),
    ("опорный сигнал не найден — проверьте канал опоры", "timing reference not found, check the reference channel"),
    ("низкий запас над шумом (", "low noise margin ("), (" дБ) — увеличьте уровень или уберите шум", " dB): raise the level or reduce noise"),
    ("в файле калибровки не найдено строк «частота дБ»", "no “frequency dB” lines found in the calibration file"),
    ("не найден файл minidsp-rs (minidsp.exe) — укажите путь в настройках оборудования", "minidsp-rs (minidsp.exe) not found: set its path in the hardware settings"),
    ("файл должен называться minidsp или minidsp.exe", "the file must be named minidsp or minidsp.exe"),
    ("minidsp-rs не ответил — устройство подключено? программа miniDSP закрыта?", "minidsp-rs did not respond: is the device connected and the miniDSP plugin closed?"),
    ("встроенная связь работает только с miniDSP 2x4 HD: частота DSP должна быть 96000", "the built-in link works only with a miniDSP 2x4 HD: the DSP rate must be 96000"),
    ("встроенная связь не знает команду: ", "the built-in link does not know the command: "), ("встроенная связь с miniDSP: ", "built-in miniDSP link: "),
    (". Проверьте USB и питание, закройте программу miniDSP и minidsp-rs", ". Check USB and power, close the miniDSP app and minidsp-rs"),
    ("задержка вне допустимого диапазона", "the delay is out of range"), ("недопустимое число в команде", "invalid number in a command"),
    ("miniDSP 2x4 HD не найден", "no miniDSP 2x4 HD found"), ("устройство не ответило", "the device did not answer"), ("пресет не переключился", "the preset did not change"),
    ("не удалось открыть устройство: ", "could not open the device: "), ("сбой USB: ", "USB failure: "), ("не удалось прочитать файл с биквадами", "could not read the biquad file"),
    ("нет прав на USB-устройство miniDSP. Скопируйте файл ", "no access to the miniDSP USB device. Copy the file "),
    (" из папки программы в /etc/udev/rules.d и подключите miniDSP заново", " from the program folder to /etc/udev/rules.d and plug the miniDSP in again"),
    ("не установлен модуль hidapi (pip install hidapi)", "the hidapi module is not installed (pip install hidapi)"),
    ("это не miniDSP 2x4 HD (код устройства ", "this is not a miniDSP 2x4 HD (device code "), ("). Выберите связь через minidsp-rs", "). Choose the link through minidsp-rs"),
    ("нет устройства № ", "no device no. "), (": найдено miniDSP 2x4 HD: ", ": miniDSP 2x4 HD found: "),
    ("minidsp-rs вернул ошибку: ", "minidsp-rs returned an error: "), ("не удалось запустить minidsp-rs: ", "could not start minidsp-rs: "),
    (" биквадов, а в miniDSP только ", " biquads, but the miniDSP has only "), ("пресет должен быть от 1 до 4", "preset must be 1 to 4"),
    ("не установлен модуль sounddevice (pip install sounddevice) или в системе нет PortAudio: ", "the sounddevice module is not installed (pip install sounddevice) or PortAudio is missing: "),
    ("ошибка звуковой карты: ", "sound card error: "), ("переполнение входного буфера (пропущены отсчёты)", "input buffer overflow (samples lost)"),
    ("недогрузка выходного буфера (щелчки в сигнале)", "output buffer underflow (clicks in the signal)"),
    (" — повторите замер, закройте другие аудиопрограммы", ": repeat the measurement and close other audio programs"),
    ("нет замеров всех сабов на главном месте (MLP): сначала сделайте замеры", "no measurements of all subs at the main position (MLP): measure first"),
    ("Встроенные: ", "Built-in: "), ("; файлы: ", "; files: "),
    (". У них разные единицы уровня и разная опора тайминга, поэтому сравнение точек (STSV) неверно. Замерьте все точки одним способом.",
     ". They use different level units and timing references, so comparing positions (STSV) is wrong. Measure all positions the same way."),
    ("устройство «", "device “"), ("» не найдено — обновите список на вкладке «Оборудование»", "” not found: refresh the list on the Hardware tab"),
    (" [фидбэк-поправка]", " [feedback-corrected]"), ("Оба/все саба вместе", "Both/all subs together"),
]
EN2.update({"Целевой уровень на MLP, дБ": "Target level at MLP, dB", "Поднимать уровень не больше, дБ": "Raise level by at most, dB",
            "Цель": "Target", "подъём уровня — от 0 до 6 дБ": "level boost must be 0 to 6 dB"})
PHRASES2 += [("Уровень на MLP сейчас (без фильтров): ", "Level at MLP now (no filters): "), (", в сценарии: ", ", in scenario: "),
             (". Единицы — как у замеров: REW — дБ SPL, встроенные — дБ отн.", ". Units follow the measurements: REW is dB SPL, built-in is relative dB."),
             ("; уровень на MLP ", "; level at MLP "), (" (цель ", " (target "),
             (" — не хватает ", ": short by "), ("Цель: ", "Target: "), (", уровень замера на MLP ", ", measured level at MLP "),
             (" (задано ", " (set "), ("ровная", "flat"), (" дБ: прибавьте громкость ресивера или разрешите подъём", " dB, turn the receiver up or allow a boost")]
EN.update(EN2)
PHRASES += PHRASES2

EN3 = {
    "Режим оптимизации — чего добиваемся.\n• Комплексный: ровность на главном месте, малый разброс между местами и без гашения сабов (веса ниже).\n• Только STSV: одинаковый бас на всех местах, ровность вторична.\n• Только фаза: подбираются только задержки, полярность и all-pass; АЧХ сабов не трогается (PEQ и gain выключены).\n• Ровность MLP: только главное место.\n• Макс. SPL: наибольший суммарный уровень (наименьшее гашение).\n• Свой: веса задаёте сами.":
        "Optimization mode: what to aim for.\n• Complex: flat response at the main position, low spread between positions and no sub cancellation (weights below).\n• STSV only: the same bass at every seat; flatness is secondary.\n• Phase only: only delays, polarity and all-pass are tuned; sub responses are left alone (PEQ and gain off).\n• MLP flatness: the main position only.\n• Max. SPL: the highest combined level (least cancellation).\n• Custom: you set the weights.",
    "Что программе разрешено менять на каждом сабе: задержку, полярность, all-pass (фазовые фильтры, АЧХ не меняют), PEQ (подъёмы и срезы) и gain (общий уровень саба). Снятая галочка — параметр остаётся нулевым.":
        "What the program may change on each sub: delay, polarity, all-pass (phase filters, they do not change the magnitude), PEQ (boosts and cuts) and gain (overall sub level). Unchecked means the parameter stays at zero.",
    "Веса — насколько важна каждая цель: 0 — не учитывать, 1 — обычно, больше — важнее.\n• Ровность на главном месте: СКО отклонения суммы от целевой кривой на MLP, дБ.\n• Разброс между местами (STSV): насколько отличается бас между точками, дБ.\n• Гашение сабов: сколько дБ сумма теряет из-за противофазы по сравнению с идеальным сложением. Меньше — сабы лучше помогают друг другу.\n• Меньше задержки: штраф за разницу задержек между сабами. 0 — без штрафа; 1 — каждая миллисекунда «стоит» как 0,1 дБ неровности; 3 и больше — задержка берётся, только если без неё заметно хуже. Действует во всех режимах.\nОстальные веса работают в режимах «Комплексный» и «Свой».":
        "Weights: how important each goal is (0 = ignore, 1 = normal, more = more important).\n• Flatness at the main position: RMS deviation of the sum from the target curve at the MLP, dB.\n• Spread between positions (STSV): how much the bass differs between positions, dB.\n• Sub cancellation: how many dB the sum loses to phase cancellation compared with ideal summing. Less means the subs help each other more.\n• Less delay: a penalty on the delay difference between subs. 0 = none; 1 = each millisecond costs as much as 0.1 dB of unevenness; 3 or more = delay is used only when the result is clearly worse without it. Applies in all modes.\nThe other weights apply in the Complex and Custom modes.",
    "Диапазон — полоса частот, в которой считаются цели: обычно от 20 Гц до частоты кроссовера с запасом. Границы можно двигать мышкой на графике за треугольники.\nЦелевая кривая — к какой форме приводить сумму: ровная или house curve (подъём к низу: «подъём» в дБ и «центр» — частота середины подъёма).\nЦелевой уровень — на какой уровень поставить сумму на главном месте. Программа сдвигает gain всех сабов одинаково, форма не меняется. Задать можно правым кликом по графику. «Поднимать не больше» — запас цифрового подъёма (0 — только срезать, чтобы не было перегруза).":
        "Range: the frequency band in which the goals are evaluated, usually from 20 Hz to the crossover frequency plus a margin. Drag the triangles on the chart to move the limits.\nTarget curve: the shape the sum is brought to, flat or a house curve (a bass rise: “rise” in dB and “centre” is the mid frequency of the rise).\nTarget level: the level of the sum at the main position. The program shifts the gain of all subs equally; the shape does not change. Right-click the chart to set it. “Raise by at most” is the digital boost headroom (0 = cuts only, no clipping risk).",
    "Ограничения для каждого саба отдельно:\n• Макс. подъём — суммарный подъём фильтров на любой частоте, дБ.\n• Без подъёмов ниже — ниже этой частоты фильтры не поднимают (для порта — ниже частоты настройки).\n• Макс. срез — глубина одного PEQ.\n• PEQ, шт и All-pass, шт — сколько фильтров можно использовать (в miniDSP 10 на выход, сабсоник — отдельно).\n• Gain от/до — диапазон уровня саба (если включён «gain»).\n• Задержка до — наибольшая задержка, мс.\n• Сабсоник — фильтр ВЧ 4-го порядка на этой частоте (0 — нет), учитывается в расчёте.\n• PEQ и All-pass от–до, Гц и Q от–до — где и насколько узкими могут быть фильтры (0 — автоматически по диапазону).":
        "Limits for each sub separately:\n• Max. boost: total filter boost at any frequency, dB.\n• No boosts below: filters do not boost below this frequency (for a ported box, below the tuning).\n• Max. cut: depth of a single PEQ.\n• PEQ, pcs and All-pass, pcs: how many filters may be used (the miniDSP has 10 per output; the subsonic is separate).\n• Gain from/to: the sub level range (if “gain” is on).\n• Delay up to: the largest delay, ms.\n• Subsonic: a 4th-order high-pass at this frequency (0 = none), included in the model.\n• PEQ and All-pass from–to, Hz and Q from–to: where filters may sit and how narrow they may be (0 = automatic from the range).",
    "Параметры поиска (дифференциальная эволюция):\n• Поколений — сколько шагов поиска; больше — точнее и дольше.\n• Размер популяции — сколько вариантов на шаг (× число параметров).\n• Перезапусков — независимые запуски с разной случайностью, берётся лучший.\n• Сглаживание — 1/N октавы, с которым оценивается АЧХ (12 — обычно для баса).":
        "Search parameters (differential evolution):\n• Generations: number of search steps; more is more accurate and slower.\n• Population size: candidates per step (× number of parameters).\n• Restarts: independent runs with different randomness; the best is kept.\n• Smoothing: 1/N octave used to evaluate the response (12 is typical for bass).",
    "Показывать уровень микрофона и без замера. Звук никуда не записывается": "Show the microphone level outside measurements too. Nothing is recorded",
    "Веса целей": "Goal weights", "Монитор": "Monitor", "Монитор: вкл.": "Monitor: on", "Микрофон": "Microphone",
    "Перед удалением всех замеров": "Before deleting all measurements", "Сохранить сценарий без расчёта": "Save scenario without running",
    "Сохранить текущие настройки как сценарий, не запуская расчёт, — например, чтобы сразу взять их в оптимизацию с фидбэком":
        "Save the current settings as a scenario without running the calculation, for example to use them in feedback optimization",
    "Шкала уровня: SPL или относительно цели (0 дБ — целевой уровень)": "Level scale: SPL or relative to the target (0 dB = target level)",
    "Фаза": "Phase", "развёрнутая": "unwrapped", "в нижней трети": "in the lower third", "Кривые ▾": "Curves ▾",
    "ПКМ — уровень · ▼ — границы": "Right-click: level · ▼: limits",
    "Правый клик по графику задаёт целевой уровень в этой точке. Треугольники ▼ на краях подсвеченного диапазона можно тянуть мышкой — так меняются границы оптимизации.":
        "Right-click the chart to set the target level there. Drag the ▼ triangles at the edges of the highlighted range to change the optimization limits.",
    "Сабы по отдельности": "Individual subs", "отн.": "rel.", "дБ отн.": "dB rel.", "дБ SPL": "dB SPL", "дБ (dBFS)": "dB (dBFS)",
    "Сохранить шаблон настроек": "Save settings template", "Загрузить шаблон настроек": "Load settings template",
    "Монитор работает со звуковой картой при включённом доступе к оборудованию.": "The monitor works with a sound card when hardware access is on.",
    "В проекте нет замеров.": "The project has no measurements.",
    "▲  выше ещё настройки": "▲  more settings above", "▼  прокрутите — ниже ещё настройки": "▼  scroll: more settings below",
    "Сценарий без расчёта: сохранены настройки и ограничения.\nЕго можно взять в «Оптимизацию с фидбэком» или запустить здесь.":
        "Scenario without a run: settings and limits are saved.\nUse it in Feedback optimization or run it here.",
    "без расчёта": "not run", "Перед загрузкой шаблона": "Before loading a template",
    "Применить и настройки оборудования из шаблона?": "Also apply the hardware settings from the template?",
    "Удалить все замеры": "Delete all measurements", "Фильтры сценария": "Scenario filters", "Графики": "Charts", "Текст": "Text",
    "Сохранить шаблон настроек…": "Save settings template…", "Загрузить шаблон…": "Load template…",
    "Шаблон — вся конфигурация без замеров: сабы и их выходы, точки, ограничения, настройки оптимизации и оборудования. Его можно применить к новому проекту.":
        "A template is the whole configuration without measurements: subs and their outputs, positions, limits, optimization and hardware settings. Apply it to a new project.",
    "Шаблон Lime Align": "Lime Align template", "Сумма": "Sum", "Вход 1": "Input 1", "Вход 2": "Input 2", "Входы 1 и 2": "Inputs 1 and 2",
    "Стереть фильтры на выходах сабов в miniDSP: PEQ, задержки, инверсию и сабсоник. Исходные замеры для оптимизации делают именно так. Спросит подтверждение":
        "Erase the filters on the sub outputs in the miniDSP: PEQ, delays, inversion and subsonic. Initial measurements for optimization are taken this way. Asks for confirmation",
    "симулятор": "simulator",
    "С какого входа miniDSP берёт сигнал выход каждого саба. Записывается вместе с фильтрами командой input N routing OUT enable on/off; другие выходы не трогаются":
        "Which miniDSP input feeds each sub output. Written together with the filters (input N routing OUT enable on/off); other outputs are not touched",
    "длительность замера шума — от 1 до 30 с": "noise measurement length must be 1 to 30 s",
    "Сбросить фильтры miniDSP": "Reset miniDSP filters", "подготовка": "preparing", "Замер шума, с": "Noise measurement, s",
    "Поправка уровня микрофона, дБ": "Microphone level correction, dB", "▶ Последовательно": "▶ Sequence",
    "Замерить по очереди каждый саб (остальные выключаются через miniDSP), затем все вместе. Вам остаётся только переставлять микрофон":
        "Measure each sub in turn (the others are muted via the miniDSP), then all together. You only move the microphone",
    "Сколько показал шумомер (дБ SPL, взвешивание C или Z, медленно)?\nМикрофон и шумомер — рядом, в одной точке.":
        "What does the SPL meter read (dB SPL, C or Z weighting, slow)?\nKeep the microphone and the meter together at one spot.",
    "Прогноз суммы": "Predicted sum", "Прогноз (уровень выровнен)": "Prediction (level aligned)",
    "Задавать маршрутизацию входов miniDSP": "Set miniDSP input routing", "Калибровка по шумомеру": "Calibrate with SPL meter",
    "Сейчас": "Now", "осталось": "remaining", "с": "s", "вручную": "manual", "хорошо": "good", "все вместе": "all together",
    "Расчёт отклика": "Computing the response", "Замер фонового шума": "Measuring background noise", "Проверка уровня": "Level check",
    "Включение всех сабов": "Unmuting all subs",
    "последовательный замер работает только с автоматическим управлением miniDSP": "sequence measurement needs automatic miniDSP control",
    "это не файл шаблона Lime Align": "this is not a Lime Align template file",
}
PHRASES3 = [
    ("Удалить все замеры из проекта (", "Delete all measurements from the project ("),
    (" шт.)?\n\nСценарии, сабы и точки останутся. Файлы на диске не трогаются. Вернуть можно через «Историю версий» на вкладке «Импорт и экспорт».",
     ")?\n\nScenarios, subs and positions stay. Files on disk are not touched. You can undo it in Version history on the Import and export tab."),
    ("Удалено замеров: ", "Measurements deleted: "), ("Шаблон сохранён: ", "Template saved: "), ("Шаблон загружен: ", "Template loaded: "),
    ("Не удалось загрузить шаблон:\n", "Could not load the template:\n"), ("» сохранён без расчёта.", "” saved without running."),
    ("Сценарий без расчёта: ", "Scenario without run: "), ("Целевой уровень: ", "Target level: "),
    (" дБ — запустите оптимизацию", " dB: run the optimization"),
    ("Последовательный замер в точке ", "Sequence at position "), (" завершён: ", " finished: "), (" замера.", " measurements."),
    ("Последовательный замер: ", "Sequence: "), (" готово", " done"),
    ("Поправка уровня микрофона: ", "Microphone level correction: "), (" дБ. Новые замеры будут в дБ SPL по шумомеру.", " dB. New measurements will be in dB SPL per the meter."),
    (": фильтры пересчитаны, загружаю новые", ": filters recomputed, uploading the new ones"),
    (": замер (сплошная) и прогноз (пунктир)", ": measured (solid) and predicted (dashed)"), (" · точка ", " · position "),
    ("Будут стёрты фильтры на выходах сабов в пресете ", "This erases the filters on the sub outputs in preset "),
    (" miniDSP: PEQ, задержки, инверсия, кроссовер (в нём и сабсоник), FIR и компрессор. Выравнивание уровней останется. Замеры в программе не пострадают.\n\nПродолжить?",
     " of the miniDSP: PEQ, delays, inversion, crossover (including subsonic), FIR and compressor. Level matching stays. Measurements in the program are not affected.\n\nContinue?"),
    ("Загрузка фильтров в miniDSP, пресет ", "Uploading filters to the miniDSP, preset "),
    ("Выключение всех сабов, кроме «", "Muting all subs except “"), ("Замер: ", "Measuring: "), (", точка ", ", position "),
    (": пересчёт фильтров, поколение ", ": recomputing filters, generation "),
    ("Настройки оборудования сохранены", "Hardware settings saved"), (" · доступ включён", " · access on"), (" · доступ выключен", " · access off"),
    ("без сети · оборудование ", "offline · hardware "), ("вкл.", "on"), ("выкл.", "off"),
]
EN.update(EN3)
PHRASES += PHRASES3

EN4 = {"Нет замеров": "No measurements", "Сделайте замеры на шаге «Замеры» или добавьте файлы.": "Measure on the Measurements step or add files.",
       "Нет акустического референса": "No acoustic timing reference", "Нет фазы": "No phase",
       "Разный уровень свипа": "Different sweep levels", "Замеры из разных сессий": "Measurements from different sessions",
       "Расстояния до сабов (по задержкам REW)": "Distances to subs (from REW delays)", "Проблем не найдено": "No problems found",
       "Проверка шумами не выполнялась": "Noise check not done", "Проверка шумами": "Noise check",
       "Замер шума не перекрывает диапазон замеров.": "The noise measurement does not cover the measurement range.",
       "Тайминг в порядке.": "Timing is fine."}
PHRASES4 = [("Без разметки: ", "Unlabeled: "), (": большая разница уровней", ": large level difference"), ("Проверка суммы в ", "Sum check at "),
            ("Мало запаса над шумом (< ", "Low noise margin (< "), ("Запас над шумом в порядке: минимум ", "Noise margin is fine: at least "),
            ("Шум помещения: ", "Room noise: "), ("Даты: ", "Dates: "), ("Замеры сняты с разным уровнем: ", "Measured at different levels: "),
            ("В файлах нет колонки фазы: ", "No phase column in: "), ("Укажите точку и источник: ", "Set the position and source: "),
            ("На главном месте ", "At the main position "), (" дек. ", " Dec "), ("Встроенные: ", "Built-in: ")]
EN.update(EN4)
PHRASES4 += [(" — цель на ", ": the target is "), (" дБ ниже, чем можно срезать (−20 дБ). ", " dB lower than can be cut (−20 dB). "),
             ("Похоже, уровень задан в других единицах: замеры сейчас в дБ SPL", "The level seems to be in other units: measurements are now in dB SPL"),
             ("Внимание: замер на MLP ", "Warning: measured at MLP "), (" дБ, а цель ", " dB, but the target is "),
             (" дБ. Если разница в десятки дБ — цель задана в других единицах (замеры сейчас в дБ SPL): задайте её заново правым кликом по графику на вкладке «Оптимизация».",
              " dB. If they differ by tens of dB, the target is in other units (measurements are now in dB SPL): set it again by right-clicking the chart on the Optimization tab.")]
PHRASES4 += [("miniDSP не принял команду (", "The miniDSP did not accept the command ("), (") и после повторной попытки.", ") even after a retry."),
             ("Проверьте USB и что программа miniDSP закрыта. Повторить с того же места?", "Check the USB cable and that the miniDSP plugin is closed. Retry from the same step?"),
             ("miniDSP: сбой (", "miniDSP: failure ("), ("Повтор: ", "Retry: "), ("остановлено: miniDSP не принял команду (", "stopped: the miniDSP did not accept the command ("),
             ("загрузка фильтров", "uploading filters"), ("включение сабов", "unmuting subs"), ("выключение лишних сабов", "muting the other subs")]
PHRASES4 += [("Уровень: ", "Level: "), ("сигнал ", "signal "), (" dBFS, пик ", " dBFS, peak "), (" dBFS, шум ", " dBFS, noise "),
             ("запас ", "margin "), (" дБ SPL · ", " dB SPL · "), ("Последний замер: ", "Last measurement: "),
             (" — запас над шумом ", ": noise margin "),
             ("SPL не показан: нет Sens Factor в файле калибровки (вкладка «Оборудование») или калибровки по шумомеру.",
              "SPL not shown: no Sens Factor in the calibration file (Hardware tab) and no SPL meter calibration.")]
PHRASES4 += [("Проверка: ", "Check: "), (" · запас ", " · margin "), (" дБ — ок", " dB: OK"), (" дБ — мало", " dB: too low"),
             (" дБ — перегруз", " dB: overload")]
PHRASES4 += [("Оптимизация остановлена досрочно.", "Optimization stopped early."),
             ("Оставить фильтры, найденные к этому моменту? Ровность ", "Keep the filters found so far? Flatness "),
             ("Остановлено, фильтры не сохранены.", "Stopped, filters not saved."), ("поколение ", "generation ")]
PHRASES += PHRASES4

EN5 = {"1 Замеры и разметка": "1 Measurements", "2 Встроенный замер": "2 Built-in measurement", "3 Профиль сабов": "3 Sub profile",
       "4 Диагностика": "4 Diagnostics", "5 Оптимизация": "5 Optimization", "6 Фидбэк": "6 Feedback", "7 Проверка": "7 Verify",
       "8 Импорт и экспорт": "8 Import and export", "⚙ Оборудование": "⚙ Hardware", "Помощь": "Help", "Импорт и экспорт": "Import and export",
       "при запуске": "at startup", "Во весь экран (F11)": "Full screen (F11)", "Сохранить без расчёта": "Save without running",
       "Меньше задержки (штраф)": "Less delay (penalty)", "Ровная (house — в Dirac)": "Flat (house in Dirac)",
       "Монитор: показывать уровень микрофона и без замера. Звук никуда не записывается": "Monitor: show the microphone level outside measurements too. Nothing is recorded"}
PHRASES5 = [("оборудование ", "hardware "), (" · осталось примерно ", " · about "), (" мин", " min left"), (" сек", " s left"),
            ("Идёт расчёт · поколение ", "Running · generation "), (" · ровность ", " · flatness "),
            ("График не обновлён: ", "Chart not updated: "), (" · перегруз", " · overload"), (" · мало", " · too low"), (" · ок", " · OK"),
            ("Внимание: не удалось включить сабы обратно (", "Warning: could not unmute the subs ("),
            ("). Проверьте mute на выходах miniDSP.", "). Check the mutes on the miniDSP outputs.")]
EN.update(EN5)
PHRASES += PHRASES5

EN6 = {
    "Затухание": "Decay", "Эквалайзер": "Equalizer", "Generic EQ (не miniDSP)": "Generic EQ (not miniDSP)", "Параметры…": "Settings…", "Эквалайзер: miniDSP": "Equalizer: miniDSP",
    "Полос PEQ на саб": "PEQ bands per sub", "Частота, Гц: от / до / шаг": "Frequency, Hz: from / to / step",
    "Усиление, дБ: от / до / шаг": "Gain, dB: from / to / step", "Добротность или ширина: от / до / шаг": "Q or width: from / to / step",
    "Задержка, мс: до / шаг": "Delay, ms: up to / step", "Уровень саба, дБ: от / до / шаг": "Sub level, dB: from / to / step",
    "Заготовка": "Preset", "Название": "Name", "Q задаётся как": "Q is set as", "добротность Q": "Q factor", "ширина в октавах": "width in octaves",
    "Фиксированные частоты (если есть)": "Fixed frequencies (if any)", "Есть переключатель полярности": "Has a polarity switch",
    "Есть сабсоник (фильтр ВЧ)": "Has a subsonic (high-pass) filter", "Отмена": "Cancel",
    "Шаг 0 — плавная регулировка. Значения есть в инструкции или в самом приложении устройства.": "Step 0 means continuous. The values are in the manual or in the device app.",
    "Параметрический, 5 полос": "Parametric, 5 bands", "Параметрический, 10 полос": "Parametric, 10 bands",
    "Графический, 1/3 октавы": "Graphic, 1/3 octave", "Только задержка и полярность": "Delay and polarity only",
    "По умолчанию фильтры считаются для miniDSP. Если у вас другой эквалайзер — приложение сабвуфера, ресивер, процессор, — включите Generic EQ и опишите его: сколько полос, пределы и шаги частоты, усиления, добротности, задержки.\nПрограмма ищет сразу по этим шагам, поэтому результат можно набрать точно. Из ваших ограничений по сабам и возможностей устройства берётся меньшее. Если у саба эквалайзера нет, поставьте ему PEQ, шт = 0.\nГотовые настройки — в сводке на вкладке «Импорт и экспорт». В фидбэке программа покажет, что ввести, и подождёт.":
        "By default filters are computed for a miniDSP. If you have another equalizer (a subwoofer app, a receiver, a processor), turn on Generic EQ and describe it: number of bands, limits and steps of frequency, gain, Q and delay.\nThe search runs on those steps, so the result can be dialed in exactly. The smaller of your per-sub limits and the device limits applies. If a sub has no equalizer, set its PEQ count to 0.\nThe final settings are in the summary on the Import and export tab. In feedback the program shows what to enter and waits.",
    "Проверка данных": "Data check", "Советчик: что сделать дальше": "Advisor: what to do next",
    "Советы следуют из ваших замеров и результата. Настройки меняются только по кнопке, в miniDSP ничего не пишется": "Advice follows from your measurements and result. Settings change only when you press a button; nothing is written to the miniDSP",
    "Применено: ": "Applied: ", "Перед советом: ": "Before advice: ", ". Теперь пересчитайте на вкладке «Оптимизация»": ". Now run the optimization again",
    "Начните с замеров": "Start with measurements",
    "Замерьте каждый саб отдельно и все вместе на главном месте, затем ещё в 1–2 точках. Или добавьте файлы REW: «Замеры» → «Файлы и кривые».": "Measure each sub alone and all together at the main position, then at 1–2 more positions. Or add REW files: Measurements → Files and curves.",
    "Не хватает замеров на главном месте": "Measurements missing at the main position", "Замеры слишком тихие": "Measurements are too quiet",
    "Замерена только одна точка": "Only one position measured",
    "Разброс между местами (STSV) по одной точке не считается. Добавьте хотя бы ещё одну рядом с главным местом.": "Seat spread (STSV) cannot be computed from one position. Add at least one more near the main position.",
    "Можно считать": "Ready to run", "Данных для расчёта достаточно. Запустите «Расчёт» или сразу «Фидбэк EQ» на шаге «Проверка».": "There is enough data. Start the run, or go straight to Feedback EQ on the Verification step.",
    "Больше устройство не умеет. Помогает перестановка саба или полярность.": "The device cannot do more. Moving the sub or flipping polarity helps.",
    "Возможно, лучший вариант лежит дальше. Стоит расширить предел и пересчитать.": "A better result may lie further. Widen the limit and run again.",
    "Пики выше, чем разрешено срезать одним фильтром. Срезать безопасно, предел можно увеличить.": "The peaks are higher than one filter may cut. Cutting is safe, so the limit can be raised.",
    "Разрешить до 15 дБ": "Allow up to 15 dB", "Поставить вес 1": "Set weight 1", "Поставить 600": "Set 600", "Проверьте результат замером": "Verify the result by measurement",
    "Провал есть только на главном месте, в других точках его нет. Это отражение в комнате: подъём сожжёт мощность и почти не поможет. Сдвиньте кресло или саб на 20–40 см.":
        "The dip exists only at the main position. It is a room reflection: boosting burns power and barely helps. Move the seat or the sub by 20–40 cm.",
    "Поднимать узкий провал фильтром не стоит: он съедает мощность. Помогает перестановка саба или кресла.": "Do not boost a narrow dip: it eats power. Moving the sub or the seat helps.",
    "В среднем по точкам они заметно мешают друг другу. Поднимите вес «Гашение сабов» и пересчитайте.": "On average they clearly work against each other. Raise the “Sub cancellation” weight and run again.",
    "Обычно почти весь результат появляется за первые сотни поколений. Начните с 600, а долгий поиск оставьте на финал.": "Most of the result usually appears in the first few hundred generations. Start with 600 and keep the long search for the final run.",
    "Q — по формулам RBJ, как «Generic» в REW. Если устройство считает Q иначе, ориентируйтесь на ширину в октавах.": "Q follows the RBJ formulas, like Generic in REW. If your device defines Q differently, go by the width in octaves.",
}
PHRASES6 = [
    (" (в том числе выравнивание уровней ", " (including level matching "),
    ("Очистка выходов сабов, пресет ", "Clearing sub outputs, preset "), ("Запись уровней, пресет ", "Writing levels, preset "),
    ("очистка пресета", "clearing the preset"), ("запись уровней", "writing levels"),
    ("исправлено вручную", "edited manually"), ("распознано неуверенно", "uncertain match"), ("исключён", "excluded"),
    ("Для расчёта нужен отдельный замер каждого саба на MLP. Нет: ", "The run needs a separate measurement of each sub at the MLP. Missing: "),
    ("Наименьший запас над шумом — ", "The smallest noise margin is "),
    (". Прибавьте громкость ресивера, чтобы было хотя бы 30 дБ, и повторите: иначе программа подстраивается под шум.", ". Turn the receiver up to get at least 30 dB and repeat; otherwise the program fits the noise."),
    ("Верхняя граница высоковата: ", "Upper limit is too high: "), ("Нижняя граница низковата: ", "Lower limit is too low: "),
    (" уровень уже на 10 дБ ниже остального: сабы там почти не играют. Программа тратит фильтры на спад и опускает из-за него всё остальное.", " the level is already 10 dB below the rest: the subs barely play there. The program spends filters on the roll-off and lowers everything else because of it."),
    (" уровень на 10 дБ ниже остального. Вытянуть его нельзя, только перегрузить сабы.", " the level is 10 dB below the rest. It cannot be pulled up, only the subs overloaded."),
    ("Выше ", "Above "), ("Ниже ", "Below "), ("Поставить ", "Set "), ("Задать ", "Set "), ("Разрешить до ", "Allow up to "),
    ("Целевой уровень ", "Target level "), (" не подходит", " does not fit"), ("Сейчас без фильтров на главном месте ", "Without filters the main position is now at "),
    (". Цель выше, чем сабы дают без фильтров", ". The target is higher than the subs produce without filters"),
    (". Цель намного ниже — программа срежет сабы и потеряет запас над шумом", ". The target is far lower: the program would cut the subs and lose noise margin"),
    (". Фильтры в основном срезают, поэтому разумно поставить чуть ниже текущего уровня.", ". Filters mostly cut, so set it slightly below the current level."),
    ("» тише на ", "” is quieter by "), ("При такой разнице он почти не помогает сгладить провалы «", "With such a difference it barely helps to fill the dips of “"),
    ("». Если у «", "”. If “"), ("» есть запас, прибавьте его собственную громкость и замерьте заново.", "” has headroom, raise its own volume and measure again."),
    ("»: порт найден, сабсоник не задан", "”: port found, subsonic not set"), ("Настройка порта ", "Port tuning is "),
    (". Ниже неё динамик ничем не нагружен и легко выходит за ход.", ". Below it the driver is unloaded and easily exceeds its excursion."),
    ("»: задержка упёрлась в предел устройства (", "”: delay hit the device limit ("), ("»: задержка упёрлась в предел ", "”: delay hit the limit of "),
    (" среза на пределе ", " cuts at the limit of "), ("Сабы здесь гасят друг друга: теряется ", "The subs cancel each other here: the loss is "),
    (". Лечится фазой, а не подъёмом: разрешите all-pass, полярность и задержку или увеличьте вес «Гашение сабов».", ". Fix it with phase, not boost: allow all-pass, polarity and delay, or raise the “Sub cancellation” weight."),
    ("Провал ", "Dip "), (" дБ на ", " dB at "), (" на гашении", " to cancellation"), ("Сабы теряют ", "The subs lose "), ("Очень долгий поиск: ", "Very long search: "), (" поколений", " generations"),
    ("Сам расчёт ничего не загружает: ", "The calculation itself uploads nothing: "), ("введите настройки в ваш эквалайзер", "enter the settings into your equalizer"),
    ("загрузите фильтры через «Фидбэк EQ» или из файлов", "upload the filters with Feedback EQ or from files"), (", затем сделайте контрольный замер.", ", then take a verification measurement."),
    ("Советчик не смог разобрать данные: ", "The advisor could not read the data: "),
    (" фиксированных частот", " fixed frequencies"), (" шаг ", " step "), (", задержка до ", ", delay up to "),
    ("  Задержка: ", "  Delay: "), (" мс · полярность: ", " ms · polarity: "), (" · уровень: ", " · level: "), ("  Сабсоник: ", "  Subsonic: "), (" окт.)", " oct)"), ("  PEQ: не нужен", "  PEQ: not needed"),
    ("Настройки для ввода:", "Settings to enter:"), ("Введите настройки в «", "Enter the settings into “"), ("Lime Align — сценарий «", "Lime Align: scenario “"),
    ("Generic EQ: полос PEQ — от 0 до 20, all-pass — от 0 до 4", "Generic EQ: 0 to 20 PEQ bands, 0 to 4 all-pass"), (": «от» больше, чем «до»", ": “from” is greater than “to”"),
    ("Generic EQ, частота", "Generic EQ, frequency"), ("Generic EQ, добротность или ширина", "Generic EQ, Q or width"), ("Generic EQ, усиление", "Generic EQ, gain"), ("Generic EQ, уровень саба", "Generic EQ, sub level"),
    ("Generic EQ: частота и добротность должны быть больше нуля", "Generic EQ: frequency and Q must be above zero"), ("Generic EQ: шаг и задержка не могут быть отрицательными", "Generic EQ: step and delay cannot be negative"),
    ("Generic EQ: усиление должно включать 0 дБ", "Generic EQ: the gain range must include 0 dB"), ("Generic EQ: в списке частот должны быть только числа", "Generic EQ: the frequency list must contain only numbers"),
    ("Generic EQ: ни одна из фиксированных частот не попадает в диапазон", "Generic EQ: none of the fixed frequencies is inside the range"), ("Generic EQ: это не число: ", "Generic EQ: not a number: "),
]
EN.update(EN6)
PHRASES += PHRASES6

UNITS = [(re.compile(r"(?<![А-Яа-яЁё])Гц(?![А-Яа-яЁё])"), "Hz"), (re.compile(r"(?<![А-Яа-яЁё])дБ(?![А-Яа-яЁё])"), "dB"),
         (re.compile(r"(?<![А-Яа-яЁё])мс(?![А-Яа-яЁё])"), "ms"), (re.compile(r"(?<![А-Яа-яЁё])шт(?![А-Яа-яЁё])"), "pcs")]
_PHRASES = sorted(PHRASES, key=lambda x: -len(x[0]))


def tr(s):
    if LANG != "en" or not isinstance(s, str) or not s:
        return s
    if s in EN:
        return EN[s]
    out = s
    for ru, en in _PHRASES:
        if ru in out:
            out = out.replace(ru, en)
    for rx, en in UNITS:
        out = rx.sub(en, out)
    return out


def t2(ru, en):
    """Explicit choice of a string where translation by fragments is awkward."""
    return en if LANG == "en" else ru


# ---------------------------------------------------------------- hints
TIPS = {
    "+ Добавить файлы (.txt, .frd, .wav)": ("Импорт замеров из REW: File → Export → Measurement as text (с фазой) или импульс WAV.",
                                            "Import REW measurements: File → Export → Measurement as text (with phase) or a WAV impulse."),
    "Применить шаблон": ("Заново распознать точки и сабы по шаблону имени. Ручные исправления не трогаются.",
                         "Re-detect points and subs from the name template. Manual edits are kept."),
    "Применить": ("Назначить выбранным файлам точку и источник из списков слева.", "Set the point and source from the lists for the selected files."),
    "Исключить / вернуть": ("Временно не использовать файл в расчётах, не удаляя его.", "Temporarily leave the file out of calculations without deleting it."),
    "Поменять местами": ("Переставить все замеры между двумя точками, если они перепутаны.", "Move all measurements between two points if they were swapped."),
    "+ Саб": ("Добавить ещё один саб. На miniDSP 2x4 HD — до четырёх выходов.", "Add another sub. A miniDSP 2x4 HD has up to four outputs."),
    "+ Точка": ("Добавить точку прослушивания.", "Add a listening point."),
    "Анализировать": ("Найти частоту настройки порта по провалу у диффузора или пику у порта.", "Find the port tuning from the cone dip or port peak."),
    "Применить к ограничениям": ("Поставить сабсоник 0,8 × Fb и запрет подъёмов ниже 1,25 × Fb для этого саба.",
                                 "Set a subsonic at 0.8 × Fb and no boost below 1.25 × Fb for this sub."),
    "Комплексный": ("Все цели сразу, по весам ниже.", "All goals at once, using the weights below."),
    "Только STSV": ("Главное — одинаковый бас на всех местах.", "Main goal: the same bass at every seat."),
    "Только фаза": ("Только задержки, полярность и all-pass, без эквалайзера.", "Only delays, polarity and all-pass, no EQ."),
    "Ровность MLP": ("Главное — ровная АЧХ на главном месте.", "Main goal: a flat response at the main seat."),
    "Макс. SPL": ("Главное — чтобы сабы складывались, а не гасили друг друга.", "Main goal: subs add up instead of cancelling."),
    "Свой": ("Ваши веса и переключатели как есть.", "Your own weights and switches."),
    "задержки": ("Разрешить подбор задержек выходов.", "Allow optimizing output delays."),
    "полярность": ("Разрешить инверсию полярности выходов.", "Allow inverting output polarity."),
    "all-pass": ("Фазовые фильтры: сдвигают фазу, не меняя уровень.", "Phase filters: shift phase without changing level."),
    "PEQ": ("Параметрический эквалайзер на каждом выходе.", "Parametric EQ on each output."),
    "gain": ("Разрешить менять уровень выходов в пределах «Gain от/до».", "Allow output level changes within “Gain from/to”."),
    "Макс. подъём, дБ": ("Предел подъёма всех PEQ вместе на этом выходе.", "Limit for the total boost of all PEQs on this output."),
    "Без подъёмов ниже, Гц": ("Ниже этой частоты фильтры не поднимают уровень: защита диффузора.", "No boost below this frequency: protects the cone."),
    "Макс. срез, дБ": ("Глубина одного среза PEQ.", "Depth of a single PEQ cut."),
    "Задержка до, мс": ("Максимальная задержка выхода.", "Maximum output delay."),
    "Сабсоник, Гц (0 — нет)": ("Учитывается в расчёте. В miniDSP ставится вручную в блоке кроссовера.",
                               "Included in the model. Set it manually in the miniDSP crossover block."),
    "Поколений": ("Больше — дольше и точнее.", "More is slower and more precise."),
    "Перезапусков": ("Несколько независимых поисков, берётся лучший.", "Several independent searches; the best one wins."),
    "Сглаживание, 1/N окт": ("Сглаживание АЧХ при оценке. 12 — обычный выбор.", "Response smoothing for scoring. 12 is typical."),
    "Запустить": ("Запустить оптимизацию. Результат станет новым сценарием.", "Run the optimization. The result becomes a new scenario."),
    "Стоп": ("Остановить поиск и сохранить лучший результат на этот момент.", "Stop and keep the best result so far."),
    "Сравнить": ("Сравнить контрольный замер с прогнозом выбранного сценария.", "Compare the check measurement with the selected scenario's prediction."),
    "Сохранить фильтры в папку…": ("Записать отмеченные файлы фильтров. В miniDSP ничего не отправляется.",
                                   "Write the checked filter files. Nothing is sent to the miniDSP."),
    "Сохранить графики…": ("Сохранить графики выбранного сценария.", "Save charts of the selected scenario."),
    "Вернуть выбранную версию": ("Вернуть проект к сохранённой версии. Текущая тоже останется в истории.",
                                 "Restore the project to a saved version. The current one stays in history."),
    "Обновить": ("Перепроверить замеры.", "Re-check the measurements."),
}
