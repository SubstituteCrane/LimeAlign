""""Where to start", how everything works, about; the advice side panel is here too."""
from __future__ import annotations

import os

from PySide6 import QtCore, QtGui, QtWidgets as W
from PySide6.QtCore import Qt

from subopt import advisor, diagnostics
from subopt.i18n import tr
from . import base as B, hw as H
from .base import t, label, button, row, frame, Segments, DockPage, clear_layout
from .meas import prep_list
from .physics import PhysicsView
from .splash import Beside


def status(app):
    """What is already done of the workflow: a list of True/False/None (None: optional or unknown)."""
    p = app.project; cfg = app.cfg; st = cfg.state.get(cfg.key()) or {}; mlp = p.mlp_id(); pids = p.opt_inputs()[0]; auto = H.auto_dsp(app); side = [q["id"] for q in p.positions if q["id"] != mlp]
    sc = next((x for x in p.scenarios if x["name"] == p.selected and not x.get("pending")), None); ver = any(m.source == "verify" and not m.excluded for m in p.measurements)
    return [bool(cfg.flags.get("prep_ok")), bool(st) if auto else None, len(p.subs) < 2 or bool(p.matched) or auto and cfg.key() in cfg.zero, any(p.profiles.get(s["id"], {}).get("fb") or p.profiles.get(s["id"], {}).get("box") for s in p.subs) or None,
            all(x in pids for x in side) if side else None, mlp in pids, bool(sc) and (ver or sc.get("mode") == "feedback"), None]


def steps():
    return [(t("Подготовка", "Preparation"), " ".join(prep_list()), "prep", t("Готово", "Done")),
            (t("Очистить фильтры сабов", "Clear the sub filters"), t("Старые фильтры, задержки и сабсоник стираются, чтобы замеры были честными. До возврата сабсоника не играйте громко. Очистка включена галочкой в блоке «Общий уровень сабов».", "Old filters, delays and subsonic are erased so the measurements are honest. Do not play loud until the subsonic is back. Clearing is a check box in “Sub level matching”."), "meas", None),
            (t("Выровнять сабы по уровню", "Match the sub levels"), t("Программа замерит сабы по очереди и запишет gain. Это её «ноль»: он остаётся, когда фильтры меняются.", "The program measures the subs in turn and writes the gains. This is its zero: it stays while filters change."), "meas", None),
            (t("По желанию: возможности сабов", "Optional: what the subs can do"), t("Замер вплотную к диффузору и порту. Программа найдёт настройку порта и поставит безопасные пределы. У закрытого саба сначала поставьте галочку «Закрытый» на странице «Замеры»: тогда здесь доступен и Linkwitz transform. Если уровни равняли вблизи, сделайте это сразу.", "Measure close to the cone and the port. The program finds the port tuning and sets safe limits. For a sealed sub, first tick Sealed on Measurements: a Linkwitz transform is then available here too. If you matched levels in the near field, do it right away."), "near", None),
            (t("Сначала побочные места", "Side seats first"), t("Если мест несколько, замерьте все, кроме главного. Кнопка «Обойти все точки» ведёт в нужном порядке.", "With several seats, measure all but the main one. “Go through all positions” keeps the right order."), "mic", None),
            (t("Главное место — последним", "The main seat last"), t("После него не трогайте микрофон: он нужен там же для проверки.", "Leave the microphone there: it is needed in the same place for verification."), "mic", None),
            (t("Рассчитать, загрузить, проверить", "Run, upload, verify"), t("На «Оптимизации» выберите цель и целевую кривую, нажмите «Рассчитать», потом «Загрузить». Полоса вокруг целевой линии показывает допуск. «Фидбэк EQ» сделает контрольный замер и поправит расхождения.", "On Optimization choose the goal and the target curve, press Run, then Upload. The band around the target line shows the tolerance. Feedback EQ measures the result and corrects the differences."), "opt", None),
            (t("Колонки и ресивер", "Speakers and receiver"), t("Верните рабочую частоту раздела. На странице «Колонки» найдите середину сцены и сведите сабы с колонками: это нужно, если в ресивере нет коррекции комнаты или она сама этого не делает. Потом запустите коррекцию комнаты в ресивере, если она есть: теперь для неё сабы — один ровный саб. Кроссоверы на самих сабах оставьте на максимуме.", "Restore the working crossover frequency. On Speakers, find the stage center and blend the subs with the speakers: needed if the receiver has no room correction or it does not do this itself. Then run room correction on your AVR, if it has one: to it, the subs are now one even sub. Leave the crossovers on the subs at maximum."), "spk", None)]


def next_step(app):
    """Number of the first required step not done yet, or None."""
    return next((i for i, x in enumerate(status(app)) if x is False), None)


class HelpPage(DockPage):
    def __init__(self, app):
        super().__init__(app); c = W.QWidget(); c.setObjectName("page"); o = W.QVBoxLayout(c); o.setContentsMargins(12, 12, 12, 12); self.kind = Segments([("guide", t("С чего начать", "Where to start")), ("files", t("Файлы и REW", "Files and REW")), ("how", t("Как это работает", "How it works")), ("phys", t("Физика сабов", "Bass physics")), ("about", t("О программе", "About"))], "guide"); self.kind.changed.connect(lambda _k: self.refresh())
        self.demo = button(t("Открыть пример", "Open the example"), app.open_demo, tip=t("Готовый проект с замерами двух сабов", "A ready project with two measured subs")); o.addLayout(row(self.kind, None, self.demo)); sc = W.QScrollArea(); sc.setWidgetResizable(True); sc.setFrameShape(W.QFrame.Shape.NoFrame); sc.setStyleSheet(f"QScrollArea {{ background: {B.BG}; }}"); w = W.QWidget(); w.setObjectName("page"); sc.setWidget(w); o.addWidget(sc, 1); self.v = W.QVBoxLayout(w); self.v.setContentsMargins(0, 4, 6, 4); self.v.setSpacing(8); self.setCentralWidget(c); self.sc, self.lay, self.phys = sc, o, None

    def physics(self, article=None):
        """The physics section is a separate view with its own contents and scrolling. It is built when first opened."""
        if self.phys is None:
            self.phys = PhysicsView(self.go); self.lay.addWidget(self.phys, 1)
        self.sc.hide(); self.phys.show()
        if article:
            self.phys.open(article)

    def refresh(self):
        if self.kind.value == "phys":
            return self.physics()
        if self.phys is not None:
            self.phys.hide()
        self.sc.show(); clear_layout(self.v); {"guide": self.guide, "how": self.how, "files": self.files, "about": self.about}[self.kind.value](); self.v.addStretch(1)

    def go(self, k):
        if k == "places":
            return self.app.open_places()
        if k.startswith("help:"):
            self.kind.set(k[5:])
        elif k == "prep":
            self.app.cfg.flags["prep_ok"] = not self.app.cfg.flags.get("prep_ok"); self.app.cfg.save(); self.app.advice.refresh(); self.refresh()
        elif k == "near":
            self.app.pages["mic"].kind.set("near"); self.app.show_page("mic", True)
        else:
            if k == "mic":
                self.app.pages["mic"].kind.set("meas")
            self.app.show_page(k, True)

    def guide(self):
        self.v.addWidget(label(t("Порядок работы от начала до конца. Галочки ставятся сами по мере работы.", "The whole workflow, start to finish. Steps are ticked as you go."), "muted", True)); st = status(self.app); nx = next_step(self.app)
        for i, ((n, text, go, _b), ok) in enumerate(zip(steps(), st)):
            f, a = frame(None, (14, 10, 14, 10)); a.setSpacing(4); mark = label("✓" if ok else str(i), "big"); mark.setFixedWidth(34); mark.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter); mark.setStyleSheet(f"color: {B.GOOD if ok else B.ACC if i == nx else B.MUTED}; font-size: 18pt; font-weight: 700;"); tx = W.QVBoxLayout(); tx.setSpacing(4); tx.addWidget(label(n, "h"))
            if go == "prep":
                [tx.addWidget(label("•  " + x, "muted", True)) for x in prep_list()]
            else:
                tx.addWidget(label(text, "muted", True))
            h = W.QHBoxLayout(); h.setSpacing(12); h.addWidget(mark); h.addLayout(tx, 1)
            if go:
                b = button((t("Не сделано", "Not done") if ok else t("Готово", "Done")) if go == "prep" else t("Перейти", "Go"), lambda k=go: self.go(k), "go" if i == nx else None); h.addWidget(b, 0, Qt.AlignmentFlag.AlignVCenter)
            a.addLayout(h); self.v.addWidget(f)

    def cards(self, items):
        for n, xs in items:
            f, a = frame(n, (14, 10, 14, 12)); [a.addWidget(label("•  " + x, wrap=True)) for x in xs]; self.v.addWidget(f)

    def files(self):
        self.cards(((t("Что нужно программе", "What the program needs"), (t("Отдельный замер каждого саба в каждой точке. Остальные сабы и колонки в это время выключены.", "A separate measurement of each sub at each position, with the other subs and speakers off."), t("Частота, уровень и фаза. Без фазы сабы свести нельзя.", "Frequency, level and phase. Without phase the subs cannot be aligned."), t("Одна и та же опора времени и громкость во всех замерах.", "The same timing reference and volume in all measurements."), t("Диапазон примерно от 10 до 200 Гц.", "A range of about 10 to 200 Hz."))),
                    (t("Как мерить в REW", "How to measure in REW"), (t("В окне Measure включите Use acoustic timing reference и выберите одну и ту же колонку для опоры, например центр.", "In the Measure window turn on Use acoustic timing reference and choose the same speaker as the reference, for example the center."), t("Не меняйте громкость, пока не замерены все сабы во всех точках.", "Do not change the volume until all subs are measured at all positions."), t("Для вкладки «Анализ»: IR windows, правое окно 1500 мс. Иначе хвост гула обрежется.", "For the Analysis page: IR windows, right window 1500 ms. Otherwise the ringing tail is cut."))),
                    (t("Как экспортировать из REW", "How to export from REW"), (t("File → Export → Export measurement as text. Для каждого замера отдельный файл.", "File → Export → Export measurement as text. One file per measurement."), t("Без сглаживания (No smoothing), фаза включена, исходный шаг частоты.", "No smoothing, phase included, the measurement's own frequency spacing."), t("Называйте файлы вроде POS1-SUB2.txt, тогда точка и саб узнаются сами. Шаблон можно сменить на странице «Замеры».", "Name files like POS1-SUB2.txt and the position and sub are recognized. The template can be changed on the Measurements page."), t("Можно и импульс: Export impulse response as WAV, измеренный (measured), место t=0 одинаковое у всех файлов. Уровень в таком файле условный, поэтому не нормализуйте его и не смешивайте WAV с текстом.", "An impulse also works: Export impulse response as WAV, the measured one, with t=0 at the same index in all files. Its level is arbitrary, so do not normalise it and do not mix WAV with text files."))),
                    (t("Целевая кривая", "Target curve"), (t("«Оптимизация» → «Целевая кривая» → «Из файла». Или «Своя, по точкам»: кривую можно нарисовать мышью и сохранить в файл.", "Optimization → Target curve → From a file. Or Own, by points: draw the curve with the mouse and save it to a file."), t("«Сделать своей» превращает готовую кривую в точки, исходный файл не меняется.", "“Make it my own” turns a ready curve into points; the original file stays as it was."), t("Подходят .targetcurve и .txt из Dirac Live, текстовая кривая REW, .frd и .csv: строки «частота, дБ».", "Accepts .targetcurve and .txt from Dirac Live, a REW text curve, .frd and .csv: lines of “frequency, dB”."), t("Берётся форма баса, 0 дБ — на 200 Гц. Если после программы работает коррекция комнаты в ресивере, чаще удобнее ровная цель здесь, а кривая — там.", "The bass shape is used, with 0 dB at 200 Hz. If room correction on your AVR runs afterwards, a flat target here and the curve there is usually easier."))),
                    (t("Калибровка микрофона", "Microphone calibration"), (t("В «Оборудовании» два файла: 90° для замеров на местах, микрофон смотрит в потолок, и 0° для ближнего поля, микрофон смотрит на диффузор.", "Hardware has two files: 90° for the seats, with the microphone pointing at the ceiling, and 0° for the near field, pointing at the cone."), t("У UMIK это пара файлов с одним номером. Выберите один, второй из той же папки подставится сам.", "For a UMIK this is a pair of files with the same number. Choose one; the other from the same folder is filled in."), t("Нужный файл программа берёт сама. Если задан только один, он работает везде.", "The program picks the right one itself. If only one is set, it is used everywhere."))),
                    (t("Что программа сохраняет", "What the program saves"), (t("Проект .limealign: всё в одном файле. Старые .sublime и .subopt открываются.", "A .limealign project: everything in one file. Old .sublime and .subopt files open too."), t("«Экспорт»: биквады miniDSP, фильтры для REW и Equalizer APO, CSV, графики PNG и SVG.", "Export: miniDSP biquads, filters for REW and Equalizer APO, CSV, PNG and SVG charts."), t("Настройки программы и оборудования: файл .limealign_qt.json в домашней папке. Вернуть оборудование к началу можно кнопкой внизу страницы «Оборудование».", "Program and hardware settings: the file .limealign_qt.json in your home folder. The button at the bottom of the Hardware page returns the hardware settings to the start.")))))

    def how(self):
        for n, items in ((t("Что происходит при расчёте", "What happens during the run"), (t("Программа берёт замеры каждого саба с фазой и складывает их так же, как они складываются в комнате.", "The program takes each sub's measurement with phase and sums them as the room does."), t("Сотни вариантов задержки, полярности, all-pass, PEQ и gain оцениваются по ровности, разбросу между местами и гашению. Что важнее, решает цель расчёта.", "Hundreds of variants of delay, polarity, all-pass, PEQ and gain are scored on flatness, seat spread and cancellation. The run goal decides what matters more."), t("Лучшие варианты смешиваются и меняются. Один такой круг — поколение.", "The best variants are mixed and changed. One such round is a generation."), t("Метод называется дифференциальная эволюция. Одинаковые замеры и настройки дают одинаковый результат. В другой версии программы фильтры могут выйти немного другими.", "The method is called differential evolution. The same measurements and settings give the same result. Another version of the program may give slightly different filters."), t("Каждый перезапуск начинает поиск заново, и программа берёт лучший. Они считаются одновременно, каждый на своём ядре процессора. Чтобы выжать больше, прибавляйте перезапуски, а не поколения.", "Each restart begins the search afresh, and the program takes the best. They are computed side by side, each on its own processor core. To squeeze out more, add restarts rather than generations."), t("Для этого на время расчёта запускаются копии самой программы, и в диспетчере задач видно несколько Lime Align. После расчёта они закрываются. Если антивирус их не пустит, программа посчитает всё сама, только дольше.", "For this the program starts copies of itself while a run lasts, so the task manager shows several Lime Align. They close after the run. If an antivirus blocks them, the program computes everything by itself, only slower."), t("Потом идёт точная доводка: программа плавно двигает все числа сразу, пока становится лучше. Она занимает секунды и никогда не портит найденное.", "Then comes fine tuning: the program moves all numbers smoothly at once while things get better. It takes seconds and never spoils what was found."), t("Звук при этом не играет и в эквалайзер ничего не пишется.", "No sound is played and nothing is written to the equalizer."))),
                         (t("Что делает фидбэк", "What feedback does"), (t("Загружает фильтры, меряет каждый саб отдельно и все вместе.", "Uploads the filters, measures each sub alone and all together."), t("Сравнивает с прогнозом. Совпало в пределах допуска — работа закончена.", "Compares with the prediction. Within tolerance, the work is done."), t("Не совпало — уточняет модель, пересчитывает фильтры и повторяет.", "Otherwise it refines the model, recomputes the filters and repeats."))),
                         (t("Что пишется в miniDSP", "What is written to the miniDSP"), (t("Выходы сабов в выбранном пресете. Другие выходы и пресеты не трогаются, вход — только если вы включили общий PEQ.", "The sub outputs in the selected preset. Other outputs and presets are untouched; the input only if you turned the shared PEQ on."), t("Каждая запись спрашивает разрешения и показывает номер пресета.", "Every write asks first and shows the preset number."), t("Прочитать фильтры из miniDSP нельзя, поэтому свою прежнюю конфигурацию сохраняйте в программе miniDSP.", "Filters cannot be read back from the miniDSP, so save your old configuration in the miniDSP app."))),
                         (t("Что звучит при замере", "What plays during a measurement"), (t("Сначала низкий тон на сабе. Он будит ресивер и сабы, а программа проверяет, что саб играет с самого начала.", "First a low tone on the sub. It wakes the receiver and the subs, and the program checks that the sub plays from the very start."), t("Потом короткий писк на колонке опоры: по нему считается время прихода. Если писк не слышен, программа остановит замер.", "Then a short chirp on the reference speaker: the arrival time is counted from it. If the chirp is not heard, the program stops the measurement."), t("Потом сам свип. Если тон не услышан, замер повторится сам. Не помогло — включите сабы постоянно, а не Auto, или удлините «Тон перед замером» в «Оборудовании».", "Then the sweep itself. If the tone was not heard, the measurement is repeated. If that does not help, switch the subs to On instead of Auto, or make “Tone before measuring” on Hardware longer."), t("Все сабы обрываются снизу на одной частоте — значит, пропало начало свипа. Такие замеры нужно повторить.", "If all subs drop off at the same low frequency, the start of the sweep was lost. Such measurements must be repeated."))),
                         (t("Как сравниваются уровни сабов", "How sub levels are compared"), (t("На главном месте сабы сравниваются на каждой частоте от 20 до 80 Гц, и берётся типичная разница. Один пик комнаты её не меняет: с ним потом справится PEQ.", "At the main seat the subs are compared at every frequency from 20 to 80 Hz, and the typical difference is taken. One room peak does not change it: PEQ deals with that later."), t("Частоты, где какой-то саб почти не играет, пропускаются.", "Frequencies where one of the subs hardly plays are skipped."), t("В ближнем поле комнаты нет, там берётся средний уровень на 40–80 Гц.", "In the near field there is no room, so the mean level at 40–80 Hz is used."), t("Не согласны с результатом — «Свои значения…» задаёт gain каждого саба вручную.", "If you disagree with the result, “My own values…” sets the gain of every sub by hand."))),
                         (t("Общий PEQ и допуск", "Shared PEQ and tolerance"), (t("Свои фильтры сабов отвечают за то, чтобы сабы не гасили друг друга и места звучали похоже. Общий PEQ потом выравнивает сумму: он одинаково действует на все сабы и не сбивает фазу между ними.", "Each sub's own filters keep the subs from cancelling and the seats alike. The shared PEQ then evens out the sum: it acts on all subs equally and does not disturb the phase between them."), t("Включается в «Оборудовании». Прежние фильтры на этом входе miniDSP заменяются.", "It is turned on in Hardware. Old filters on that miniDSP input are replaced."), t("Полоса вокруг целевой кривой — допуск. «Удерживать в допуске» велит расчёту не гнаться за каждой десятой, а не выпускать кривую из полосы.", "The band around the target curve is the tolerance. “Keep within tolerance” tells the run to stay inside the band instead of chasing every tenth of a dB."))),
                         (t("Графики на «Оптимизации»", "The charts on Optimization"), (t("Пунктир — до фильтров, белая линия — прогноз после них. В подсказке у курсора у пунктирных линий квадратик с бледной половиной. Границы расчёта двигаются за ручки внизу графика.", "Dashed: before the filters; white: the prediction after them. In the hint at the cursor, dashed lines have a square with one pale half. Drag the range edges by the handles at the bottom of the chart."), t("«Фаза» открывает второй график. «Общая» — все сабы вместе, «Каждый саб» — по отдельности, «Разница» — помогают сабы друг другу или гасят.", "Phase opens a second chart. Sum shows all subs together, Each sub shows them separately, Difference shows whether they help or cancel each other."), t("На «Разнице» зелёное до 90°: сабы складываются. Красное от 120°: гасят. Бледный участок: один саб намного тише, разница фаз там почти не важна.", "In Difference, green up to 90°: the subs add up. Red from 120°: they cancel. A pale stretch: one sub is much quieter and the phase difference hardly matters there."), t("Пометка «другая цель» у сценария: он считался по другой целевой кривой.", "“Other target” at a scenario: it was computed for a different target curve."))),
                         (t("Куда поставить сабы", "Where to put the subs"), (t("«Замеры» → «Куда поставить сабы…». Ставите саб по очереди на все возможные места и мерите, а программа складывает замеры во всех сочетаниях и показывает лучшие.", "Measurements → Where to put the subs… Put a sub at each possible place in turn and measure; the program adds the measurements up in every combination and shows the best ones."), t("Если сабы одинаковые, хватит одного. Разные надо замерить каждый на каждом месте.", "If the subs are identical, one is enough. Different subs must each be measured at every place."), t("Микрофон возвращайте точно в ту же точку, проще всего оставить его на стойке. Нужен опорный сигнал времени.", "Return the microphone to exactly the same spot; the easiest way is to leave it on its stand. A timing reference is needed."), t("Это прогноз. Поставив сабы на выбранные места, замерьте их заново.", "This is a prediction. Once the subs are at the chosen places, measure them again."))),
                         (t("Важность мест и надёжность", "Importance of seats and reliability"), (t("На «Замерах» у каждой точки есть «Важность». 2 — вдвое важнее обычного, 0 — не учитывать. Она влияет на разброс между местами и гашение. Ровность всегда считается по главному месту.", "On Measurements every position has its Importance. 2 is twice the usual, 0 ignores the seat. It affects the seat-to-seat spread and cancellation. Flatness is always judged at the main seat."), t("Под графиком «Оптимизации» написано, что станет с ровностью, если микрофон сдвинется на 5–10 см. Программа 80 раз пересчитывает результат с небольшими случайными ошибками времени и уровня. Это оценка, а не замер.", "Under the chart on Optimization you see what happens to the flatness if the microphone moves by 5–10 cm. The program recomputes the result 80 times with small random errors of time and level. This is an estimate, not a measurement."), t("Если цифра сильно растёт, результат держится на мелочах: уменьшите число фильтров или верхний предел Q.", "If the number grows a lot, the result hangs on small details: reduce the number of filters or the upper limit of Q."))),
                         (t("Импульс и all-pass", "Impulse and all-pass"), (t("«Приход» на «Анализ» → «Импульс» — момент, к которому пришла половина энергии. Он отмечен треугольником цвета саба. Чем ближе треугольники, тем дружнее играют сабы.", "Arrival on Analysis → Impulse is the moment by which half of the energy has come. A triangle in the colour of the sub marks it. The closer the triangles, the better the subs play together."), t("Галочки над графиком скрывают лишние кривые. «При одинаковой громкости» убирает разницу в уровне: видно форму, а не то, что фильтры сделали тише.", "Check boxes above the chart hide curves. At equal loudness removes the difference in level: you see the shape, not that the filters made it quieter."), t("All-pass сводит сабы по фазе, но растягивает бас во времени. «Не растягивать во времени» на «Оптимизации» оставляет его, только если он заметно помогает.", "An all-pass aligns the subs in phase but stretches the bass in time. Do not smear in time on Optimization keeps it only if it clearly helps."))),
                         (t("Гармоники и THD: что видно", "Harmonics and THD: what is visible"), (t("Серая область — шум комнаты. Искажения под ней не видны, и программа пишет «меньше чем», а не ноль.", "The grey area is room noise. Distortion below it cannot be seen, and the program says “less than” rather than zero."), t("Чем тише замер, тем выше серая область. Мерьте на громкости, на которой слушаете, или ставьте микрофон у диффузора.", "The quieter the measurement, the higher the grey area. Measure at the volume you listen at, or put the microphone at the cone."), t("Самый низ, где саб почти не играет, не показан: проценты там ничего не значат.", "The very bottom, where the sub hardly plays, is not shown: percentages mean nothing there."))),
                         (t("Карта зоны и THD", "Zone map and THD"), (t("«Анализ» → «Карта зоны»: расставьте точки, как стоял микрофон, и увидите, как бас меняется между ними. Между точками это расчёт, а не замер.", "Analysis → Zone map: place the points as the microphone stood and see how the bass changes between them. Between the points it is a calculation, not a measurement."), t("Дополнительные точки нужны только карте. Чтобы расчёт ровнял и их, включите «Оптимизировать зону».", "Extra positions are for the map only. To make the run even them out too, turn on “Optimize the zone”."), t("«Гармоники» → THD: искажения по всем частотам. Берутся из встроенных свипов, в файлах REW их нет.", "Harmonics → THD: distortion over all frequencies. It comes from built-in sweeps; REW files do not have it."))),
                         (t("Linkwitz transform", "Linkwitz transform"), (t("Продлевает вниз закрытый саб ценой мощности и хода диффузора: вдвое ниже — это 12 дБ и в 16 раз больше мощности внизу.", "Extends a sealed sub lower at the cost of power and cone travel: an octave lower takes 12 dB, 16 times the power at the bottom."), t("Только для закрытого ящика. С фазоинвертором он опасен для динамика.", "Only for a sealed box. With a ported one it is dangerous for the driver."), t("Настраивается на странице «Микрофон» → «Профиль сабов». Пишется вместе с фильтрами сценария, а «Вернуть» убирает и его: без сабсоника такой подъём оставлять нельзя.", "Set up on Microphone → Sub profile. It is written with the scenario filters, and Roll back removes it too: such a boost must not stay without the subsonic."))),
                         (t("Как работает Equalizer APO", "How Equalizer APO works"), (t("Бас с одного канала, обычно LFE, копируется на каналы сабов и обрабатывается для каждого отдельно.", "Bass from one channel, usually LFE, is copied to the sub channels and processed separately for each."), t("Программа пишет свой файл LimeAlign.txt и один раз добавляет строку Include в конец config.txt. Прежний config.txt сохраняется рядом.", "The program writes its own LimeAlign.txt and once adds an Include line to the end of config.txt. The old config.txt is kept next to it."), t("Обрабатывается только звук, который идёт через Windows. ASIO и монопольный режим WASAPI проходят мимо Equalizer APO.", "Only sound that goes through Windows is processed. ASIO and WASAPI exclusive mode bypass Equalizer APO."), t("Монопольный режим в «Оборудовании» нужен только для замеров мимо «улучшений» Windows и вместе с Equalizer APO не работает.", "Exclusive mode in Hardware is only for measuring past the Windows enhancements and does not work together with Equalizer APO."), t("Другие фильтры из вашего config.txt продолжают действовать. На время замеров их лучше отключить.", "Other filters in your config.txt keep working. Better turn them off while measuring."))),
                         (t("Мышь и клавиши", "Mouse and keys"), (t("График: колесо — масштаб, перетаскивание — сдвиг, двойной щелчок — вернуть вид.", "Chart: wheel zooms, dragging pans, double-click resets."), t("Закрыли панель — её вернёт кнопка «Панели» справа внизу.", "Closed a panel? The Panels button at the bottom right brings it back."), t("«Оптимизация»: правый щелчок задаёт целевой уровень. У своей кривой щелчок по линии добавляет точку, правый по точке удаляет, Ctrl+Z отменяет.", "Optimization: right-click sets the target level. With your own curve, clicking the line adds a point, right-clicking a point deletes it, Ctrl+Z undoes."), t("Сценарии: двойной щелчок по имени или F2 — переименовать, Delete — удалить.", "Scenarios: double-click the name or press F2 to rename, Delete to delete."), t("Замеры: Delete удаляет, пробел включает и выключает на графике.", "Measurements: Delete removes, Space shows or hides."), t("Числа в полях меняются колесом только после щелчка по полю.", "The wheel changes a number only after you click its field."), t("Знак «?» на страницах открывает подходящую статью в «Физике сабов».", "The “?” sign on the pages opens the matching article in Bass physics."), t("Ctrl+1…7 — страницы, Ctrl+S — сохранить, F11 — во весь экран.", "Ctrl+1…7 pages, Ctrl+S save, F11 full screen.")))):
            f, a = frame(n, (14, 10, 14, 12)); [a.addWidget(label("•  " + x, wrap=True)) for x in items]; self.v.addWidget(f)

    def about(self):
        f, a = frame(f"{B.APP} {B.VERSION}", (14, 10, 14, 12)); self.v.addWidget(f)
        a.addWidget(Beside((t("Согласование нескольких сабвуферов по замерам.", "Aligns several subwoofers from measurements."), t("Работает без интернета и без прав администратора. Пишет только туда, куда вы сохраняете, в свой файл настроек и, если вы это включили, в настройки Equalizer APO.", "Works without the internet or administrator rights. Writes only where you save to its own settings file and, if you turned it on, to the Equalizer APO settings."), t("Использует Python, Qt for Python (PySide6, LGPL), pyqtgraph, numpy и sounddevice. miniDSP управляется через отдельную программу minidsp-rs, Equalizer APO — через его файл настроек.", "Uses Python, Qt for Python (PySide6, LGPL), pyqtgraph, numpy and sounddevice. The miniDSP is controlled through the separate minidsp-rs program, Equalizer APO through its settings file."),
                  t("miniDSP, REW, UMIK, Equalizer APO, Dirac Live, Audyssey, YPAO и другие названия — товарные знаки своих владельцев. Программа с ними не связана и ими не одобрена.", "miniDSP, REW, UMIK, Equalizer APO, Dirac Live, Audyssey, YPAO and other names are trademarks of their owners. This program is not affiliated with or endorsed by them."))))
        f, a = frame(t("Код и лицензия", "Code and license"), (14, 10, 14, 12)); self.v.addWidget(f); a.addWidget(label(t("Свободная программа, лицензия GNU GPL 3.0. Её можно использовать, изучать, менять и распространять. Изменённые версии распространяются с открытым кодом под той же лицензией. Гарантий нет.", "Free software under the GNU GPL 3.0. You may use, study, change and share it. Modified versions are shared with source code under the same license. No warranty."), wrap=True)); a.addWidget(label(B.REPO, "muted")); a.addLayout(row(button(t("Открыть на GitHub", "Open on GitHub"), lambda: open_page(B.REPO), tip=t("Откроется в браузере. Сама программа в интернет не выходит.", "Opens in your browser. The program itself does not go online.")),
                                                                      button(t("Проверить обновления", "Check for updates"), lambda: open_page(B.REPO + "/releases"), tip=t("Откроет в браузере страницу с версиями. Сравните её с вашей.", "Opens the releases page in your browser. Compare it with yours.")), button(t("Лицензии", "Licenses"), lambda: Licenses(self).exec(), tip=t("Тексты лицензий программы и всех её частей", "License texts of the program and all its parts")), label(t("У вас ", "You have ") + B.VERSION, "muted"), None))
        f, a = frame(t("Об авторе", "About the author"), (14, 10, 14, 12)); self.v.addWidget(f); a.addWidget(label(B.AUTHOR))
        if B.BEER:
            a.addWidget(label(B.BEER, "muted")); a.addLayout(row(button(t("Налить мне пиво", "Buy me a beer"), lambda: open_page(B.BEER), "go"), None))


class Licenses(W.QDialog):
    """License texts that come with the program: a list on the left, the text on the right."""

    def __init__(self, parent):
        super().__init__(parent); self.setObjectName("page"); self.setWindowTitle(t("Лицензии", "Licenses")); self.resize(860, 560); v = W.QVBoxLayout(self); sp = W.QSplitter(); v.addWidget(sp, 1); self.ls = W.QListWidget(); self.ls.setStyleSheet(f"background: {B.FIELD}; border: 1px solid {B.LINE}; border-radius: 6px;"); self.tx = B.LogBox(); self.tx.setMaximumBlockCount(0); sp.addWidget(self.ls); sp.addWidget(self.tx); sp.setSizes([230, 620]); self.files = license_files()
        self.ls.addItems([n for n, _f in self.files]); self.ls.currentRowChanged.connect(self.show_text); self.ls.setCurrentRow(0); v.addLayout(row(None, button(t("Закрыть", "Close"), self.accept, "go")))

    def show_text(self, i):
        if 0 <= i < len(self.files):
            with open(self.files[i][1], encoding="utf-8", errors="replace") as fh:
                self.tx.setPlainText(fh.read())
            self.tx.moveCursor(QtGui.QTextCursor.MoveOperation.Start)


def license_files():
    """(name, path): the program's own license, the list of parts, then the texts collected by the build."""
    d = os.path.join(B.HERE, "licenses"); out = [("Lime Align: GPL-3.0", os.path.join(B.HERE, "LICENSE"))] + [(t("Список компонентов", "List of components"), x) for x in (os.path.join(B.HERE, "THIRD_PARTY.md"), os.path.join(B.HERE, "release", "THIRD_PARTY.md"))]
    if os.path.isdir(d):
        out += [(os.path.splitext(x)[0], os.path.join(d, x)) for x in sorted(os.listdir(d), key=str.lower)]
    return [x for x in out if os.path.isfile(x[1])]


def open_page(url):
    """Only on a click and only addresses from base.py: the page is opened by the person's browser."""
    if url in (B.REPO, B.REPO + "/releases", B.BEER) and url.startswith("https://"):
        QtGui.QDesktopServices.openUrl(QtCore.QUrl(url))


class AdvicePanel(W.QFrame):
    """Advice and measurement checks: one side panel, visible on every page."""
    counted = QtCore.Signal(int, bool)

    def __init__(self, app):
        super().__init__(); self.app = app; self.setObjectName("card"); self.setMinimumWidth(290); o = W.QVBoxLayout(self); o.setContentsMargins(12, 10, 6, 10); o.addLayout(row(label(t("Советы", "Advice"), "h"), None, button("✕", lambda: app.toggle_advice(False), tip=t("Скрыть панель", "Hide the panel"))))
        sc = W.QScrollArea(); sc.setWidgetResizable(True); sc.setFrameShape(W.QFrame.Shape.NoFrame); sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff); w = W.QWidget(); sc.setWidget(w); sc.setStyleSheet(f"QScrollArea, QScrollArea > QWidget > QWidget#adv {{ background: {B.PANEL}; }}"); w.setObjectName("adv"); o.addWidget(sc, 1); self.v = W.QVBoxLayout(w); self.v.setContentsMargins(0, 0, 8, 0); self.v.setSpacing(8)

    def refresh(self):
        clear_layout(self.v); p = self.app.project; i = next_step(self.app); bad = 0; err = False
        if i is not None:
            n, _x, go, _b = steps()[i]; self.card("next", t("Следующий шаг", "Next step"), n, t("Показать в «Помощи»", "Show in Help"), lambda: self.app.show_guide())
        try:
            A = [x for x in advisor.advise(p) if not (x["level"] == "todo" and i is not None)]; Dg = diagnostics.run(p) if p.measurements else []
        except Exception as e:                  # noqa: BLE001 — advice must not get in the way of work
            A, Dg = [], [dict(level="warn", title=t("Советы недоступны", "Advice unavailable"), text=str(e))]
        for x in A:
            act, go = x.get("action"), x.get("go"); fn = (lambda a=act: self.apply(a)) if act else self.app.open_places if go == "places" else (lambda g=go: self.app.show_page(g, True)) if go else None; self.card(x["level"], tr(x["title"]), tr(x["text"]), tr(x["label"]) if x.get("label") else None, fn); bad += x["level"] in ("warn", "error"); err |= x["level"] == "error"
        if Dg:
            self.v.addWidget(label(t("Проверка замеров", "Measurement check"), "h"))
        for x in sorted(Dg, key=lambda q: ("error", "warn", "ok").index(q["level"])):
            self.card(x["level"], tr(x["title"]), tr(x["text"])); bad += x["level"] in ("warn", "error"); err |= x["level"] == "error"
        self.v.addStretch(1); self.counted.emit(bad, err)

    def card(self, lvl, title, text, lab=None, fn=None):
        c = {"next": B.ACC, "todo": B.ACC, "warn": B.WARN, "error": B.BAD, "ok": B.GOOD, "info": B.CURVES[0]}.get(lvl, B.MUTED); f = W.QFrame(); f.setObjectName("advc"); f.setStyleSheet(f"QFrame#advc {{ background: {B.FIELD}; border-left: 3px solid {c}; border-radius: 4px; }}"); a = W.QVBoxLayout(f); a.setContentsMargins(10, 8, 10, 8); a.setSpacing(5); x = label(title, None, True); x.setStyleSheet("font-weight: 600;"); a.addWidget(x)
        if text:
            a.addWidget(label(text, "muted", True))
        if lab and fn:
            b = button(lab, fn); b.setMinimumWidth(0); b.setSizePolicy(W.QSizePolicy.Policy.Ignored, W.QSizePolicy.Policy.Fixed); b.setToolTip(lab); a.addWidget(b)
        self.v.addWidget(f)

    def apply(self, act):
        self.app.project.snapshot(t("Перед советом", "Before applying advice")); act(self.app.project); QtCore.QTimer.singleShot(0, self.app.changed)
