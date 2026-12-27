"""Local JSON report viewer for saved diagnostic reports and Bimmhacks snapshots."""
import json
import re

FIELDS = ('vin', 'engine', 'chassis', 'generation', 'prg')
MAX_SIZE = 4 * 1024 * 1024


def _fields(items):
    result = {}
    for key, value in items:
        key = key.lower()
        if key in result:
            raise ValueError('Duplicate JSON field. Check the report export.')
        result[key] = value
    return result


def _text(value, label):
    if not isinstance(value, str) or len(value) > 150 or not value.isprintable():
        raise ValueError('Invalid %s in this report.' % label)
    return value.strip()


def load_report(path):
    with open(path, 'rb') as stream:
        data = stream.read(MAX_SIZE + 1)
    if len(data) > MAX_SIZE:
        raise ValueError('Choose a JSON report up to 4 MB.')
    report = json.loads(data.decode('utf-8-sig'), object_pairs_hook=_fields)
    if not isinstance(report, dict) or not isinstance(report.get('vehicle', {}), dict):
        raise ValueError('Choose a JSON report with vehicle details.')
    vehicle = report.get('vehicle', {})
    result = {}
    for field in FIELDS:
        values = {_text(source[field], field) for source in (report, vehicle)
                  if source.get(field) is not None}
        if field == 'vin':
            values = {value.upper() for value in values}
        if len(values) > 1:
            raise ValueError('Conflicting %s fields. Check the report.' % field.upper())
        result[field] = next(iter(values), '')
    if not re.fullmatch('[A-HJ-NPR-Z0-9]{17}', result['vin']):
        raise ValueError('The report needs a 17-character VIN without I, O or Q.')
    arrays = [report[key] for key in ('dtcs', 'faults', 'fault_codes') if key in report]
    if len(arrays) != 1 or not isinstance(arrays[0], list) or len(arrays[0]) > 5000:
        raise ValueError('Expected one list of up to 5,000 fault codes. Missing data cannot confirm zero faults.')
    codes = set()
    for item in arrays[0]:
        code = _text(item.get('code') if isinstance(item, dict) else item, 'fault code').upper()
        if not re.fullmatch('[A-Z0-9][A-Z0-9._:-]{0,31}', code):
            raise ValueError('Invalid fault code. Use a code string or an object with a code field.')
        codes.add(code)
    result['codes'] = codes
    return result


def compare_reports(first, second):
    if first['vin'] != second['vin']:
        raise ValueError('The VINs differ. Choose two reports from the same vehicle.')
    before, after = first['codes'], second['codes']
    return [('New', after - before), ('In both', before & after), ('Only in first', before - after)]


def report_panel(page, current_vin):
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    from pathlib import Path
    from desktop_ui import PANEL, card, two_up, wrapped

    reports, labels, details, paths = [None, None], [], [], [None, None]

    def select(index):
        filename = filedialog.askopenfilename(title='Choose a diagnostic report', filetypes=[('JSON report', '*.json')])
        if not filename:
            return
        try:
            report = load_report(filename)
            selected = current_vin().strip().upper()
            if selected and selected != report['vin']:
                raise ValueError('The VIN differs from Vehicle details. Check the vehicle on One-click.')
            if index:
                if paths[0].samefile(filename):
                    raise ValueError('Choose a different file for the second report.')
                compare_reports(reports[0], report)
        except (OSError, ValueError, RecursionError) as error:
            messagebox.showerror('OBD Reports', str(error))
            return
        if not index:
            clear()
        reports[index], paths[index] = report, Path(filename)
        labels[index].configure(text=paths[index].name)
        details[index].configure(text='\n'.join('%s    %s' % (
            key.upper() if key in ('vin', 'prg') else key.title(), report[key] or 'Unknown') for key in FIELDS))
        show()

    def clear():
        for i in (0, 1):
            reports[i] = paths[i] = None
            labels[i].configure(text='No report selected')
            details[i].configure(text='Select an earlier report to start.' if not i else
                                 'Optional. Compare a later scan of the same VIN.')
        show()

    def show():
        table.delete(*table.get_children())
        first, second = reports
        choose_second.state(['!disabled' if first else 'disabled'])
        if second:
            groups = compare_reports(first, second)
            text = 'Matching VIN   ·   ' + '   ·   '.join('%d %s' % (len(c), label.lower()) for label, c in groups)
        elif first:
            groups = [('First report', first['codes'])]
            text = '%d distinct codes in the first report' % len(first['codes'])
        else:
            groups = []
            text = 'Open a report to see its fault codes.'
        summary.configure(text=text)
        for label, codes in groups:
            for code in sorted(codes):
                table.insert('', 'end', values=(code, label))

    for i, parent in enumerate(two_up(page)):
        panel = card(parent)
        wrapped(panel, 'First report' if not i else 'Second report', 'Title.TLabel', pady=(14, 4))
        labels.append(wrapped(panel, style='Kicker.TLabel'))
        details.append(wrapped(panel, pady=(5, 8)))
        choose = ttk.Button(panel, text='Open first report…' if not i else 'Open second report…',
                            command=lambda i=i: select(i), style='TButton' if i else 'Accent.TButton')
        choose.pack(anchor='w', padx=18, pady=(6, 16))
    choose_second = choose
    panel = card(page)
    wrapped(panel, 'Fault codes', 'Title.TLabel', pady=(14, 3))
    summary = wrapped(panel, pady=(0, 8))
    frame = tk.Frame(panel, bg=PANEL)
    frame.pack(fill='x', padx=18)
    table = ttk.Treeview(frame, columns=('code', 'status'), show='headings', height=6)
    table.heading('code', text='Code', anchor='w')
    table.heading('status', text='Reported in', anchor='w')
    scroll = ttk.Scrollbar(frame, command=table.yview)
    table.configure(yscrollcommand=scroll.set)
    scroll.pack(side='right', fill='y')
    table.pack(side='left', fill='x', expand=True)
    wrapped(panel, 'A code missing from a later scan does not prove the issue is fixed.', 'Small.TLabel', pady=(8, 4))
    ttk.Button(panel, text='Clear reports', command=clear).pack(anchor='w', padx=18, pady=(6, 14))
    clear()
    return clear
