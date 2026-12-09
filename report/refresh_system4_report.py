"""Refresh a retained report from current solver evidence, preserving its design.

Usage: bundled-python report/refresh_system4_report.py --source saved-original.docx
The source is never overwritten. Equations remain editable Office Math.
"""
import argparse
import hashlib
from copy import deepcopy
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH as A
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from PIL import Image
from lxml import etree

from math_ooxml import el, run, sub, sup, frac, group, expression, math
from update_ui_report import replace_paragraph

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / 'report'
EVIDENCE = REPORT / 'evidence'
NAME = 'Практическая_работа_2_Химический_выброс'
fmt = lambda x: f'{x:.6g}'.replace('.', ',').replace('e-', '·10−').replace('e+', '·10+')
subscript = str.maketrans('0123456789', '₀₁₂₃₄₅₆₇₈₉')
code = lambda i: 'X' + str(i+1).translate(subscript)


def clean(p):
    for child in list(p._p):
        if child.tag != qn('w:pPr'): p._p.remove(child)


def set_math(p, nodes, size=13):
    clean(p); p.alignment = A.CENTER
    p.paragraph_format.first_line_indent = Cm(0)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1
    node = math(nodes)
    for value in node.iter(qn('w:sz')): value.set(qn('w:val'), str(round(size*2)))
    p._p.append(node)


def x(index, t=False):
    return [sub('X', index)] + ([group([run('t')])] if t else [])


def xmax(index): return sup(sub('X', index), run('max'))


def delimit(nodes, left='[', right=']'):
    pr = el('dPr')
    for tag, value in [('begChr', left), ('endChr', right)]:
        child = el(tag); child.set(qn('m:val'), value); pr.append(child)
    return el('d', pr, el('e', nodes))


def argument_nodes(names):
    args = []
    for j, name in enumerate(names):
        if j: args.append(run(','))
        args += expression(name, state_time=True, time_symbol='t')
    return args


def function(index, sign, names):
    return [sup(sub('f', index), run(sign)), group(argument_nodes(names.split()))]


def resize_rows(table, count):
    while len(table.rows) < count: table._tbl.append(deepcopy(table.rows[-1]._tr))
    while len(table.rows) > count: table._tbl.remove(table.rows[-1]._tr)


def plain_table(table, headers, rows, widths, size=11):
    resize_rows(table, len(rows)+1)
    table.autofit = False; table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for col, width in zip(table.columns, widths): col.width = Cm(width)
    for r, values in enumerate([headers, *rows]):
        row = table.rows[r]
        row.height = None
        for c, (cell, value, width) in enumerate(zip(row.cells, values, widths)):
            cell.width = Cm(width); cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            cell.text = str(value)
            p = cell.paragraphs[0]; p.alignment = A.LEFT if c == 1 and len(headers) == 4 else A.CENTER
            p.paragraph_format.first_line_indent = Cm(0)
            p.paragraph_format.space_before = Pt(3); p.paragraph_format.space_after = Pt(3)
            p.paragraph_format.line_spacing = 1; p.paragraph_format.keep_with_next = r == 0
            for item in p.runs:
                item.font.name = 'Times New Roman'; item.font.size = Pt(size); item.bold = r == 0
        props = row._tr.get_or_add_trPr()
        if r == 0 and props.find(qn('w:tblHeader')) is None: props.append(OxmlElement('w:tblHeader'))
        if props.find(qn('w:cantSplit')) is None: props.append(OxmlElement('w:cantSplit'))


def refresh(source):
    data = json.loads((EVIDENCE / 'system4-experiments.json').read_text('utf8'))
    b = data[0]; c = b['config']; indices = b['profile_indices']
    summary = json.loads((EVIDENCE / 'system4-summary.json').read_text('utf8'))
    comparison = json.loads((EVIDENCE / 'independent-cubic-comparison.json').read_text('utf8'))
    verification = json.loads((EVIDENCE / 'system4-verification.json').read_text('utf8'))
    tests = ET.parse(EVIDENCE / 'pytest.xml').getroot()
    assert not tests.findall('.//failure') and not tests.findall('.//error')
    test_count = len(tests.findall('.//testcase'))
    review = json.loads((EVIDENCE / 'review/checks.json').read_text('utf8'))
    assert all(v['passed'] for v in review['checks']) and not review['errors']
    document = Document(source)
    paragraphs = document.paragraphs[:]
    tables = document.tables[:]
    original_styles = etree.tostring(document.styles.element)
    bibliography = [p._p.xml for p in paragraphs[280:310]]
    values = {
      58: 'Приложение решает систему рисунка (4) с 13 характеристиками и восемью внешними факторами либо систему таблицы 1 с 11 характеристиками и семью факторами. Пользователь задаёт начальное состояние, функции и параметры решения. Общий график и лепестковые диаграммы показывают 11 показателей задания. Вычисления выполняет SciPy, интерфейс отвечает за ввод и визуализацию.',
      59: 'Основание работы – учебное задание «Моделирование последствий выброса химически опасных веществ на промышленном объекте». Система рисунка (4) сохраняет исходные индексы, аргументы, нормирование и знаки между частями. Сценарий «Частный случай» использует аналитические выражения таблицы 1 с её собственными индексами и точными коэффициентами.',
      67: 'Проект включает вычислительное ядро Python, интерфейс React и TypeScript, сервер FastAPI для локального запуска, автоматические тесты и средства воспроизведения экспериментов. Онлайн-версия исполняет то же ядро в браузере через Pyodide. Отчёт содержит полную структуру системы (4), численные параметры кубического примера, рассчитанные графики и скриншоты текущего интерфейса. Числа в таблицах подставлены из файлов результатов.',
      72: 'В работе Зальцано и соавторов причинные связи переводятся в динамическую модель устойчивости промышленной установки [3]. Валлеротонда и соавторы рассматривают системную динамику как средство обучения производственной безопасности [4]. В исследовании хранения водорода и аммиака отдельно представлены причинная диаграмма и количественная модель риска [5]. Поэтому схема связей ещё не определяет численный закон их действия. В настоящей работе структура взята с рисунка (4), а численные параметры кубического примера заданы явно и не заимствованы из перечисленных исследований.',
      78: 'Нумерация сохранена по рисунку (4). Госпитализированным соответствует X₈, эффективности оповещения – X₁₂. Дополнительные X₇ и X₁₃ участвуют в решении; их можно просмотреть отдельно и экспортировать. Основной набор из 11 графиков состоит из X₁–X₆ и X₈–X₁₂. F₈ характеризует площадь фонового загрязнения от транспорта.',
      79: 'В экспериментах Xᵢ и Fⱼ заданы в относительных единицах. Положительный Xᵢᵐᵃˣ стоит в знаменателе уравнения и регулирует скорость изменения Xᵢ. Предел Rᵢ используется в красном профиле диаграммы. В стартовом примере Rᵢ равен Xᵢᵐᵃˣ, а рассчитанные значения ниже этих пределов.',
      84: 'Все восемь внешних воздействий стартового примера имеют вид Fⱼ(t) = aⱼt³ + bⱼt² + cⱼt + dⱼ. В каждой формуле доступны четыре коэффициента. Для экспериментов меняется один коэффициент одного фактора, остальные условия сохраняются. Эти профили выбраны для учебного исследования нелинейного отклика и не являются измерениями промышленного объекта.',
      86: paragraphs[86].text.replace('одиннадцати агрегированных', 'тринадцати агрегированных'),
      88: paragraphs[88].text.replace('семи скалярных', 'восьми скалярных'),
      92: paragraphs[92].text.replace('характеристика длительности эвакуации', 'характеристика времени ликвидации'),
      96: 'Рисунок системы (4) содержит 13 состояний и 8 факторов. В каждой первой и вычитаемой части общего вида сохранён полный список X и F. Таблица 1 с её собственной нумерацией и 11 показателями доступна отдельным сценарием.',
      97: 'Каждая часть fᵢ⁺ или fᵢ⁻ складывается из вкладов своих аргументов. У аргумента zⱼ есть собственные коэффициенты aⱼ, bⱼ и cⱼ при третьей, второй и первой степенях. Свободный член d один на всю часть. Для n аргументов получается 3n + 1 коэффициент. Решатель подставляет текущие значения всех аргументов. Семь отсутствующих вычитаемых частей равны нулю.',
      98: 'Разность fᵢ⁺ − fᵢ⁻ вычисляется со знаками полученных значений. В строке X₃ изображённый индекс 31 у максимума прочитан как 3. В частном случае используются собственные уравнения таблицы 1. Дроби, произведения и степени составляют правые части этой 11-компонентной системы.',
      100: 'Машинное время t задано на единичном интервале 0…1. Это расчётный параметр из задания; перевода в часы не вводится. При положительных Xᵢᵐᵃˣ задача Коши имеет вид:',
      101: 'Все 13 начальных условий, положительные Xᵢᵐᵃˣ и профили Fⱼ(t) заданы явно. Xᵢᵐᵃˣ входит в расчёт производной. Rᵢ определяет положение красной вершины и используется при отображении решения.',
      103: '3.3 Полная система рисунка (4) и кубические функции',
      104: 'Ниже приведены все 13 строк рисунка (4) с полными списками аргументов. Обозначения Xᵢ(t), Fⱼ и Xᵢᵐᵃˣ соответствуют заданию.',
      105: 'В таблице 9 приведены независимые коэффициенты всех 19 частей кубического примера. Для каждого аргумента указаны a, b и c. Свободный член d приведён в первой строке каждой части.',
      106: f'Для X₄ используются X₁(0) = {fmt(c["initial"][0])}, F₁(0) = {fmt(b["factors"][0][0])}, F₃(0) = {fmt(b["factors"][0][2])} и F₄(0) = {fmt(b["factors"][0][3])}. При подстановке получены f₄⁺ = {fmt(b["plus"][0][3])} и f₄⁻ = {fmt(b["minus"][0][3])}. Их разность делится на X₄ᵐᵃˣ = {fmt(c["scales"][3])}. Начальная производная равна {fmt(b["derivatives"][0][3])}.',
      108: 'Дробные степени, квадратные корни и деление на переменные входят в выражения таблицы 1. При выходе за область определения приложение сообщает номер характеристики и момент времени.',
      109: 'Математически определённые отрицательные значения сохраняются с предупреждением. Для эффективности оповещения проверяется X₁₂ в системе (4) и X₁₁ в табличной редакции. Верхние пределы Rᵢ используются при построении лепестковых диаграмм. Таблицы и экспорт содержат точные значения решения.',
      112: 'В четырёх сценариях используются одни и те же уравнения, начальные условия состояний, делители и допуски решателя. В каждом опыте изменяется один профиль: температура F₄, задержка оповещения F₅ или объём выброса F₁. Выводы относятся к этим четырём сценариям. Методика глобального анализа чувствительности рассматривает совместное изменение входов [25].',
      113: 'Четыре эксперимента выполнены с кубическим примером системы (4). Кубический член есть у каждой из 19 частей и у всех восьми профилей Fⱼ(t). Начальные условия, полиномы и масштабы сохранены в экспортированных конфигурациях.',
      120: paragraphs[120].text.replace('(14)', '(16)'),
      125: '4.3 Общая шкала лепестковых диаграмм',
      126: 'На всех четырёх диаграммах используется единая радиальная шкала от нуля до M в относительных единицах. Доли полного радиуса для зелёной и красной вершин вычисляются по формуле (17).',
      127: 'Стартовый диапазон 0–1,5 расширяется до ближайшей подходящей отметки, если этого требуют значения срезов или пределы. При превышении Rᵢ зелёная вершина оказывается дальше от центра, чем красная. Подсказка показывает исходное число, предел и процент от него.',
      128: 'Предел Rᵢ задаётся для всех четырёх четвертей. При его изменении численные траектории и делители сохраняются. Для сравнения с эталоном используются временные графики и значения в таблице.',
      135: 'FastAPI обеспечивает HTTP-интерфейс локальной версии. React хранит конфигурацию и выполненный эксперимент; ECharts строит графики, KaTeX отображает формулы. Онлайн-версия выполняет тот же Python-код в отдельном Worker через Pyodide. На схеме показаны оба пути к общему вычислительному ядру.',
      136: 'NumPy обрабатывает массивы времени, состояний и результатов сопоставления [28]. Траектории передаются в интерфейс, таблицы и графики отчёта. По горизонтали графика отдельной функции отложен выбранный аргумент.',
      146: 'Для выражений с одним входом допустимы 400 символов и 120 узлов дерева. Для нескольких входов пределы составляют 512 символов и 200 узлов. Модуль показателя степени ограничен 32. Промежуточные и конечные значения проверяются на конечность и вещественность. Внешние факторы зависят от времени и констант.',
      147: 'Кубические части системы (4) используют X1…X13 и F1…F8 согласно спискам аргументов. В табличном сценарии используются X1…X11 и F1…F7, а степень обозначается **. Математическая запись строится из проверенного синтаксического дерева. Поля коэффициентов формируют исполняемый полином. Редактор аналитических выражений заменяет числовые литералы с сохранением исходных операций.',
      149: 'Класс Dynamics вычисляет Fⱼ(t), формирует окружение X и F, затем получает две алгебраические части каждой производной. Их разность делится на положительный параметр нормирования. Исходные знаки сохраняются. В конфигурации параметр называется scales, а в формулах системы (4) отображается как Xᵢᵐᵃˣ.',
      159: 'Схема Pydantic проверяет согласованные размерности: 13 начальных условий, параметров нормирования и пар выражений с 8 факторами либо 11 состояний с 7 факторами для таблицы 1. Неизвестные поля запрещены. Ограничены точность, число точек и машинный интервал. Локальный сервер ограничивает длительность и число вычислений правой стороны; одновременно выполняются не более двух операций.',
      162: 'CSV системы (4) содержит время, 13 Xᵢ и 8 Fⱼ: всего 22 столбца. Табличный вариант содержит 19 столбцов. Используются десятичная точка и разделитель «;». Полный JSON дополнительно сохраняет конфигурацию, производные, f⁺ и f⁻, четвертные срезы, предупреждения и диагностические данные.',
      165: f'Интерфейс собирается Vite после проверки TypeScript. JavaScript-зависимости зафиксированы в package-lock.json, библиотеки Python – в requirements.txt. Эксперименты текущего отчёта выполнены с Python {summary["python"]}, NumPy {summary["numpy"]} и SciPy {summary["scipy"]}. Онлайн-версия использует собственную зафиксированную среду WebAssembly; согласованность с локальным ядром проверяется отдельно.',
      167: paragraphs[167].text.replace('; последующие', '. Последующие'),
      171: 'При открытии выбран сценарий «Кубические зависимости». Над общим графиком с 11 характеристиками расположен переключатель на «Частный случай». Вместе со сценарием меняются уравнения, индексы, начальные условия, факторы и результаты. Слева задаются начальные условия и настройки решателя. Кнопка «Система (4)» открывает справочную запись общих уравнений и обозначений.',
      177: 'Все 11 траекторий показаны на одном графике. Линии отмечены индексами Xᵢ, названия приведены в интерактивной легенде. При прокрутке к формулам компактный график виден слева, а на узких экранах открывается кнопкой. Линии проходят через точки численного решения. В одиночном режиме можно просмотреть каждую из 13 характеристик.',
      179: 'На вкладке «Внешние факторы» все восемь функций расположены подряд. Слева находится Fⱼ(t) с четырьмя редактируемыми коэффициентами, справа – её график. Переключатель между факторами не нужен. После ввода полином фактора и связанная система пересчитываются. Под каждой формулой раскрывается численная подстановка.',
      180: 'Все уравнения идут подряд. Поля в кубической части образуют группы по степеням и переносятся целыми членами. У f₂⁺ 16 полей, у f₂⁻ семь, у f₄⁺ четыре, у f₄⁻ десять. Нажатие на X или F переносит к месту задания переменной. Во вкладке «Зависимости» доступен график выбранной части.',
      181: 'При переносе прежних общих коэффициентов одинаковые стартовые значения записаны в отдельные поля. Ручной ввод изменяет один коэффициент с округлением до сотых. Случайное заполнение подбирает близкий учебный пример. Коэффициенты характеризуют расчётные эксперименты в относительной шкале.',
      182: 'В подробном редакторе слева показана выбранная функция при фиксированных остальных аргументах, справа – решение уравнений по времени. Это разные графики: первый показывает зависимость от выбранного аргумента, второй – итог совместного расчёта всей системы. Подстановка исходных значений, вычисления f⁺ и f⁻, начальная производная и конечное значение доступны под формулами.',
      190: 'Лепестковые диаграммы показывают четыре четверти. Зелёный контур соединяет рассчитанные значения, красный – пределы. Значения Rᵢ подписаны у лучей. В разделе «Пределы показателей» доступны поля на пять символов. Точные значения срезов приведены в таблице.',
      197: 'Ошибки синтаксиса и области определения отображаются явно. Проверены нулевые знаменатели, изменение начального состояния и защита от выполнения постороннего кода. Формулы X₂ и X₄ проверены в Chrome при ширине 1366, 390 и 320 пикселей. Члены переносятся в пределах строки редактора.',
      204: paragraphs[204].text.replace('деление на S', 'нормирование'),
      213: f'Все пять численных критериев выполнены. Максимальная масштабированная разность трёх методов с уточнённым решением составляет {summary["verification_max_error"]:.3e} при пороге 10⁻⁵. Абсолютные ошибки двух аналитических эталонов меньше 10⁻⁸. Это проверка вычислений на перечисленных задачах, а не оценка достоверности прогноза аварии.',
      215: 'Тесты Python/API проверяют обе редакции системы, списки аргументов, все кубические части и факторы, округление коэффициентов перед решением, аналитические эталоны, четверти, API и ошибки области определения. Для стартового примера дополнительно проверены положительность, согласованные пределы и кривизна всех 11 основных траекторий.',
      217: f'Целевая проверка текущих исправлений содержит {len(review["checks"])} успешных браузерных критериев. Проверены закреплённый график при редактировании на окнах 1366 × 768, 1280 × 650 и 390 × 900, фактический пересчёт после ввода, все восемь факторов, четыре радара и пять численных проверок. Необработанных ошибок JavaScript не обнаружено.',
      218: 'Отдельные сценарии браузерной проверки проверяют локальную и статическую версии, редактирование обеих частей, незавершённые числа, запоздавшие ответы, сброс и экспорт. Статическая версия исполняет production-модули Python в WebAssembly и сравнивается с локальным Python на полной сетке четырёх исходных табличных сценариев. Протоколы хранят фактическую среду и измеренное расхождение; они не подменяют проверку модели по наблюдениям.',
      224: f'Начальные условия, нормирование и профили факторов приведены в таблицах 2, 3 и 9. Для t от 0 до 1 получены {len(b["t"])} точка и четыре четвертных среза. Все 13 характеристик положительны и ниже выбранных Xᵢᵐᵃˣ на полной сетке. Минимальное расстояние до верхней границы составляет {fmt(summary["minimum_limit_margin"])}.',
      225: f'Отпечаток конфигурации SHA-256: {b["fingerprint"]}. Выполнено {b["diagnostics"]["nfev"]} вычислений правой стороны при максимальном шаге 0,01. Отпечаток и полный набор параметров позволяют воспроизвести именно этот сценарий.',
      236: f'Площадь X₃ изменяется с {fmt(c["initial"][2])} до {fmt(b["y"][-1][2])}. Отклонение её траектории от прямой между началом и концом достигает {fmt(summary["state_departures"][2]*100)}% общего вертикального размаха основного графика. Поэтому изгиб виден в совместной шкале.',
      237: f'Для каждой из 11 совместно показанных траекторий измерено наибольшее отклонение от прямой между началом и концом. Наименьшее из этих отклонений составляет около {fmt(round(min(summary["state_departures"])*100, 1))}% общего размаха. На рассчитанных кривых видны участки ускорения, замедления и смены направления. Показатели остаются относительными величинами.',
      239: 'На четырёх срезах одинаковые порядок осей, радиальная шкала 0–1,5 и пределы Rᵢ из таблицы 2. Положение зелёной и красной вершин определяется значениями в одних и тех же относительных единицах.',
      243: 'Значения на зелёном профиле можно сверить с четвертными таблицами и временными графиками. Смысл радиуса зависит от показателя. Например, X₁₂ характеризует эффективность оповещения, а X₅ и X₆ описывают поражение.',
      245: 'В опыте с температурой a₄ увеличен с 0,10 до 0,12. Конечное значение F₄(1) растёт с 0,80 до 0,82. В опыте с задержкой d₅ увеличен с 0,50 до 0,52, поэтому весь профиль F₅(t) поднимается на 0,02.',
      256: f'После изменения температуры X₄(1) = {fmt(data[1]["y"][-1][3])} при базовом значении {fmt(b["y"][-1][3])}. Фактор F₄(t) входит в f₄⁻. Изменение X₄(t) передаётся второму облаку через f₆⁻.',
      257: f'После изменения задержки X₆(1) = {fmt(data[2]["y"][-1][5])} при базовом значении {fmt(b["y"][-1][5])}. Фактор F₅(t) входит в f₆⁺ и f₁₂⁻. В результате меняются траектории X₆ и X₁₂.',
      259: 'В четвёртом опыте коэффициент a₁ увеличен с 0,60 до 0,63. При F₁(0) = 0,40 конечное значение F₁(1) меняется с 1,10 до 1,13. Фактор F₁(t) определяет f₁⁺. Изменение X₁(t) передаётся через f₃⁺, f₄⁺ и f₅⁺.',
      263: f'При изменении объёма X₆(1) = {fmt(data[3]["y"][-1][5])} вместо {fmt(b["y"][-1][5])}; относительная разность по формуле (15) равна {fmt(100*(data[3]["y"][-1][5]/b["y"][-1][5]-1))}%. Для X₂ получено {fmt(data[3]["y"][-1][1])}, для X₃ – {fmt(data[3]["y"][-1][2])}. Все числа получены решением текущего кубического примера.',
      264: f'На всей сетке из {comparison["samples"]} точек наибольшая абсолютная разность с прежним кубическим примером составляет {fmt(comparison["cubic"]["y"])} для траекторий и {fmt(comparison["cubic"]["derivatives"])} для правых частей. Расхождения согласуются с изменившимся порядком вычислений. Коэффициенты предназначены для учебных траекторий. Для физической калибровки нужны наблюдения.',
      269: 'Для прикладного использования потребовались бы единицы и ограничения показателей, оценка параметров по наблюдениям и проверка на независимых данных. Структура рисунка и кубическая форма реализованы как учебная постановка. Успешное интегрирование само по себе не подтверждает пригодность выбранных коэффициентов для промышленного объекта.',
      273: 'Пределы Rᵢ заданы пользователем и не доказывают ограниченность решения между узлами. Встроенная проверка использует конечный набор эталонов и одну конфигурацию. Она не является доказательством для всех пользовательских формул. Онлайн-версия зависит от WebAssembly, памяти и скорости устройства; локальная версия сохраняет запуск с Python-сервером.',
      275: 'Приложение открывается общим графиком 11 основных характеристик. Под графиком показаны 13 строк рисунка (4) и кубические формулы каждой из 19 частей. Восемь факторов кубически зависят от времени. Доступны редактирование коэффициентов, численные подстановки, лепестковые срезы и экспорт.',
      276: 'Рассчитаны базовый пример и три опыта с изменением температуры, задержки и объёма. Для каждой четверти единичного интервала построены лепестковые диаграммы с общими заданными пределами. Таблицы, подстановки и графики получены из результатов вычислительного ядра.',
      277: f'Наборы тестов Python/API ({test_count}) и проверок интерфейса ({len(review["checks"])}) прошли успешно. Все пять встроенных численных критериев выполнены. В сценарии «Частный случай» решаются 11 уравнений таблицы 1. Их выражения сверены с заданием.',
    }
    for i, text in values.items(): replace_paragraph(paragraphs[i], text)
    # The new function table precedes the previous tables 4 through 8.
    for p in document.paragraphs:
        text = p.text
        if m := re.fullmatch(r'Таблица ([4-8])', text):
            text = 'Таблица ' + str(int(m.group(1))+1)
        else:
            text = re.sub(r'таблице ([4-8])(?=\D|$)', lambda m:'таблице '+str(int(m.group(1))+1), text)
        text = text.replace('В таблице 9 приведены', 'В таблице 4 приведены').replace('таблицах 2, 3 и 9', 'таблицах 2, 3 и 4')
        if text != p.text: replace_paragraph(p, text)
    # Renumber the six remaining general formulas after expanding 11 rows to 13.
    for table in tables[5:]:
        if len(table.rows) == 1 and len(table.columns) == 3:
            p = table.cell(0, 2).paragraphs[0]
            m = re.fullmatch(r'\((\d+)\)', p.text.strip())
            if m: replace_paragraph(p, f'({int(m.group(1))+2})')
    for i in [130]:
        replace_paragraph(paragraphs[i], paragraphs[i].text.replace('(16)', '(18)').replace('(17)', '(19)'))
    # Requirements table: retain the original cells and visual design.
    replacements = {'X₁…X₁₁': 'X₁…X₁₃', 'F₁…F₇': 'F₁…F₈', 'семи': 'восьми', 'Семь': 'Восемь', 'одиннадцати': 'тринадцати'}
    for row in tables[0].rows:
        for cell in row.cells:
            for p in cell.paragraphs:
                text = p.text
                for old, new in replacements.items(): text = text.replace(old, new)
                if text != p.text: replace_paragraph(p, text)
    requirements = [
        ('Ввод начальных условий','Экранная форма X₁(0)…X₁₃(0) и положительных Xᵢᵐᵃˣ'),
        ('Ввод fᵢ⁺ и fᵢ⁻','Все 13 строк рисунка (4), 19 присутствующих кубических частей'),
        ('Описание факторов среды','Восемь формул Fⱼ(t), редактируемых последовательно'),
        ('Численное решение на Python','scipy.integrate.solve_ivp: DOP853, RK45 и Radau'),
        ('Графики Xᵢ(t)','Один общий график 11 показателей; каждый из 13 доступен отдельно'),
        ('Лепестковые диаграммы','Четверти t = 0,25; 0,50; 0,75; 1,00, фиксированные пределы Rᵢ'),
        ('Вычислительные эксперименты','Кубический базовый пример, изменение температуры, задержки и объёма'),
        ('Выводы и отчёт','Подстановки, графики, таблицы, проверки и экспорт исходных чисел'),
    ]
    for row, cells in zip(tables[0].rows[1:],requirements):
        for cell, value in zip(row.cells,cells): replace_paragraph(cell.paragraphs[0],value)
    for row in tables[9].rows[1:]:
        if row.cells[0].text == 'backend/defaults.py':
            replace_paragraph(row.cells[1].paragraphs[0], 'Кубические зависимости рисунка (4) и аналитические выражения таблицы 1')
        if row.cells[0].text == 'scripts/reproduce.py':
            replace_paragraph(row.cells[0].paragraphs[0], 'scripts/reproduce_system4.py')
            replace_paragraph(row.cells[1].paragraphs[0], 'Текущие эксперименты, численные таблицы и научные графики отчёта')
    plain_table(tables[1], ['Код', 'Характеристика', 'Xᵢ(0)', 'Xᵢᵐᵃˣ = Rᵢ'],
                [[code(i), name, fmt(c['initial'][i]), fmt(c['scales'][i])] for i, name in enumerate(b['state_names'])], [1.2, 8.8, 2.2, 3.3])
    plain_table(tables[2], ['Код', 'Внешний фактор', 'Fⱼ(t)'],
                [[f'F{i+1}', name, ''] for i, name in enumerate(b['factor_names'])], [1, 5.5, 9])
    for i, factor_source in enumerate(c['factors']):
        set_math(tables[2].cell(i+1, 2).paragraphs[0], expression(factor_source, time_symbol='t'), 11)
    set_math(tables[3].cell(0, 1).paragraphs[0], [frac([run('d'), *x('i', True)], [run('dt')]), run('='),
        frac([sup(sub('f','i'),run('+')),run('−'),sup(sub('f','i'),run('−'))], [xmax('i')]), run(','),
        *x('i'), group([run('0')]), run('='), sup(sub('X','i'),run('0'))])
    arguments = json.loads((ROOT / 'backend/system4.json').read_text('utf8'))['arguments']
    resize_rows(tables[4], 13)
    for i, (plus, minus) in enumerate(arguments):
        rhs = function(i+1, '+', plus)
        if minus: rhs += [run('−'), *function(i+1, '−', minus)]
        nodes = [frac([run('d'), *x(i+1, True)], [run('dt')]), run('='), frac([run('1')], [xmax(i+1)]), delimit(rhs)]
        set_math(tables[4].cell(i,1).paragraphs[0], nodes, 11.5)
        replace_paragraph(tables[4].cell(i,2).paragraphs[0], f'({i+2})')
    set_math(tables[7].cell(0,1).paragraphs[0], [
        sub('r','i'), group([run('t')]), run('='), frac(x('i',True), [run('M')]), run(','),
        sup(sub('r','i'), run('R')), run('='), frac([sub('R','i')], [run('M')]), run(','), run('M>0'),
    ])
    for node in document._element.body.iter(qn('m:t')):
        if node.text: node.text=node.text.replace('τ','t')
    plain_table(tables[11], ['Проверка', 'Ошибка', 'Порог', 'Итог'],
        [[v['name'], f'{v["error"]:.3e}', f'{v["limit"]:.0e}', 'Пройдена'] for v in verification['checks']], [7,3,2,3.5])
    replace_paragraph(tables[12].cell(1,0).paragraphs[0], 'F₃ = 0 в частном случае')
    replace_paragraph(tables[12].cell(1,1).paragraphs[0], 'Отказ с указанием X₁: нулевой знаменатель, без искусственного ε')
    replace_paragraph(tables[12].cell(4,0).paragraphs[0], 'Нулевые начальные значения и функции в отдельном табличном тесте')
    replace_paragraph(tables[12].cell(7,0).paragraphs[0], 'Изменение только F₄')
    replace_paragraph(tables[12].cell(7,1).paragraphs[0], 'В опыте изменяется профиль температуры F₄(t)')
    plain_table(tables[13], ['Код','t = 0,25','t = 0,50','t = 0,75','t = 1,00'],
        [[code(i), *[fmt(q['values'][i]) for q in b['quarters']]] for i in indices], [2,3.375,3.375,3.375,3.375])
    plain_table(tables[14], ['Код','Базовый','Температура','Задержка','Объём'],
        [[code(i), *[fmt(r['y'][-1][i]) for r in data]] for i in indices], [2,3.375,3.375,3.375,3.375])
    replace_paragraph(paragraphs[254], 'Итоговые значения Xᵢ при t = 1 в четырёх экспериментах')
    # Add a complete coefficient table in the mathematical-model section.
    anchor = paragraphs[106]._p
    def insert_paragraph(text='', align=None):
        nonlocal anchor
        p = document.add_paragraph(text)
        if align is not None: p.alignment = align; p.paragraph_format.first_line_indent = Cm(0)
        anchor.addnext(p._p); anchor = p._p
        return p
    p = insert_paragraph('В вычитаемой части X₄ у каждого фактора свои a, b и c. Индексы коэффициентов в записи соответствуют номерам факторов.')
    p.paragraph_format.keep_with_next = True
    for letter, power in [('a', 3), ('b', 2), ('c', 1)]:
        nodes = [*function(4, '−', 'F1 F3 F4'), run('=')] if power == 3 else []
        for j in [1, 3, 4]:
            if power != 3 or j != 1: nodes.append(run('+'))
            factor = sub('F', j)
            nodes.extend([sub(letter, j), sup(factor, run(power)) if power > 1 else factor])
        if power == 1: nodes.extend([run('+'), run('d')])
        p = insert_paragraph()
        set_math(p, nodes, 11.5)
        p.paragraph_format.keep_with_next = power > 1
    p = insert_paragraph('Таблица 4', A.RIGHT); p.paragraph_format.keep_with_next = True
    p = insert_paragraph('Коэффициенты кубиков в расчётном примере', A.CENTER); p.paragraph_format.keep_with_next = True
    function_table = document.add_table(rows=1, cols=6)
    function_table.style = tables[1].style
    anchor.addnext(function_table._tbl); anchor = function_table._tbl
    records=[]
    for i, (_, minus) in enumerate(arguments):
        for kind, sign in [('plus','+'), ('minus','−')]:
            if kind == 'minus' and not minus: continue
            fields=b['equation_fields'][kind][i]
            assert fields['multiplier'] is None and fields['projection'] is None
            names = fields['additive_arguments']
            assert len(fields['coefficients']) == 3 * len(names) + 1
            records.append({'i':i+1, 'sign':sign, 'arguments':names,
                            'coefficients':fields['coefficients']})
    coefficient_rows = []
    for record in records:
        names, values = record['arguments'], record['coefficients']
        n = len(names)
        for j in range(n):
            coefficient_rows.append(['', '', *[f'{values[k*n+j]:.2f}'.replace('.', ',') for k in range(3)],
                                     f'{values[-1]:.2f}'.replace('.', ',') if j == 0 else ''])
    plain_table(function_table, ['Часть','Аргумент','a','b','c','d'],
        coefficient_rows, [2.4,4.1,2.5,2.5,2.5,2.5], 10.5)
    borders=deepcopy(tables[1]._tbl.tblPr.find(qn('w:tblBorders')))
    if borders is None:
        borders=OxmlElement('w:tblBorders')
        for side in ['top','left','bottom','right','insideH','insideV']:
            edge=OxmlElement('w:'+side)
            for key,value in [('val','single'),('sz','4'),('color','B8C2CC')]: edge.set(qn('w:'+key),value)
            borders.append(edge)
    if borders is not None: function_table._tbl.tblPr.append(borders)
    for cell in function_table.rows[0].cells:
        shading=OxmlElement('w:shd'); shading.set(qn('w:fill'),'E9ECEF')
        cell._tc.get_or_add_tcPr().append(shading)
    row_index = 1
    for record in records:
        set_math(function_table.cell(row_index, 0).paragraphs[0],
                 [sup(sub('f', record['i']), run(record['sign']))], 11)
        for j, name in enumerate(record['arguments']):
            row = function_table.rows[row_index]
            set_math(row.cells[1].paragraphs[0], argument_nodes([name]), 11)
            for cell in row.cells:
                cell.paragraphs[0].paragraph_format.keep_with_next = j < len(record['arguments']) - 1
            row_index += 1
    figures = [
      ('figures/system4-architecture.png','Два способа запуска общего вычислительного ядра'),
      ('evidence/review/overview.png','Общий график 11 характеристик на стартовом экране'),
      ('evidence/review/factors.png','Формулы и графики внешних факторов'),
      ('evidence/review/calculation.png','Кубические части X₄ и раскрытая численная подстановка'),
      ('evidence/review/radars.png','Лепестковые срезы с двумя профилями на общей шкале'),
      ('evidence/review/verification.png','Встроенная проверка текущего кубического решения'),
      ('figures/system4-verification.png','Ошибки аналитических и межметодных проверок'),
      ('figures/system4-states-1.png','Временные зависимости X₁–X₆ кубического примера'),
      ('figures/system4-states-2.png','Временные зависимости X₈–X₁₂ кубического примера'),
      ('figures/system4-radar-four.png','Состояния в четырёх четвертях при фиксированных пределах Rᵢ'),
      ('figures/system4-factors.png','Восемь кубических факторов и исследуемые возмущения'),
      ('figures/system4-comparison.png','Отклик на изменение температуры и задержки оповещения'),
      ('figures/system4-volume.png','Изменение объёма и отклик X₂, X₆, X₁₂'),
    ]
    crops=json.loads((EVIDENCE/'review/metrics.json').read_text('utf8')).get('crops',{})
    for i, (relative, caption) in enumerate(figures):
        cap=next(p for p in document.paragraphs if p.text.startswith(f'Рисунок {i+1} –'))
        replace_paragraph(cap, f'Рисунок {i+1} – {caption}')
        shape=document.inline_shapes[i]; image=REPORT/relative
        # Crop only the empty sidebar of viewport captures; preserve real pixels.
        if relative.startswith('evidence/review/'):
            with Image.open(image) as pixels:
                bounds=crops.get(Path(relative).stem)
                if bounds:
                    image=REPORT/'figures'/('report-ui-'+Path(relative).name)
                    pixels.crop(bounds).save(image)
        relationship=shape._inline.xpath('.//a:blip')[0].get(qn('r:embed'))
        document.part.related_parts[relationship]._blob=image.read_bytes()
        with Image.open(image) as pixels: shape.height=round(shape.width*pixels.height/pixels.width)
        shape._inline.docPr.set('descr',caption)
    # Keep the literature and design parts byte-identical before Word refreshes fields.
    assert [p._p.xml for p in document.paragraphs if re.match(r'^\d+\. ',p.text)] == bibliography
    assert etree.tostring(document.styles.element) == original_styles
    output=REPORT/(NAME+'.docx'); document.save(output)
    manifest={'source':source.name,'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
        'model':'system4_cubic','fingerprint':b['fingerprint'],
        'tests':test_count,'review_checks':len(review['checks']),'native_math':len(document._element.xpath('.//m:oMath')),
        'figures':figures,'functions':records,'arguments':arguments,
        'headings':[p.text for p in document.paragraphs if p.style.name.startswith('Heading')],
        'main_indices':indices,'coefficient_table_number':4}
    (EVIDENCE/'system4-report-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps({'output':str(output),'native_math':manifest['native_math'],'tables':len(document.tables),'figures':len(document.inline_shapes)},ensure_ascii=False))


if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--source',type=Path,required=True)
    refresh(parser.parse_args().source.resolve())
