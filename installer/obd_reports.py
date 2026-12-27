"""Read-only review of local, single-module diagnostic reports and MGU snapshots."""
import json
from pathlib import Path
import re

FIELDS = ('vin', 'engine', 'chassis', 'generation', 'prg')
MAX_SIZE = 4 * 1024 * 1024
MAX_CODES = 5000
VIN = re.compile(r'[A-HJ-NPR-Z0-9]{17}', re.ASCII | re.IGNORECASE)
CODE = re.compile(r'(?:[PCBU][0-3][0-9A-F]{3}(?:-[0-9A-F]{2})?|[0-9A-F]{6})')
ALIASES = {'enginecode': 'engine', 'chassiscode': 'chassis', 'dmegeneration': 'generation',
           'programid': 'prg', 'ecu': 'module', 'dtc': 'dtcs', 'faultcodes': 'fault_codes'}
CODE_KEYS = ('dtcs', 'faults', 'fault_codes')


def _label(key):
    key = re.sub(r'[ _-]', '', key.strip().lower())
    return ALIASES.get(key, key)


def _fields(items):
    result = {}
    for key, value in items:
        key = key.lower()
        if key in result:
            raise ValueError('Duplicate JSON field. Check the report export.')
        result[key] = value
    return result


def _normalise(fields):
    result = {}
    for label, value in fields.items():
        name = _label(label)
        if name in result:
            raise ValueError('Repeated field. Export a single module at a time.')
        result[name] = value
    return result


def _split_codes(value):
    if value.strip().lower() == 'none':
        return []
    return re.split(r'[,;\s]+', value.strip(), maxsplit=MAX_CODES)


def _plain_text(text):
    fields = {}
    repeated = False
    for line in text.splitlines():
        parts = re.split('[:=]', line, maxsplit=1)
        if len(parts) != 2:
            continue
        label, value = parts
        key = _label(label)
        if key not in FIELDS + CODE_KEYS + ('module', 'tool'):
            continue
        if key in fields and not (repeated and label.strip().lower() == 'dtc'):
            raise ValueError('Repeated field. Choose a single-module report.')
        if key in CODE_KEYS:
            codes = _split_codes(value)
            if key in fields and (not fields[key] or not codes):
                raise ValueError('Conflicting fault lists in this report.')
            fields.setdefault(key, []).extend(codes)
            if len(fields[key]) > MAX_CODES:
                raise ValueError('Choose a report with up to 5,000 codes.')
            repeated = label.strip().lower() == 'dtc'
        else:
            fields[key] = value.strip()
    return fields


def _text(value, label):
    if not isinstance(value, str) or not value.strip() or len(value) > 150 or not value.isprintable():
        raise ValueError('Invalid %s in this report.' % label)
    return value.strip()


def _identifier(report, vehicle, key):
    values = [_text(source[key], key) for source in (report, vehicle) if source.get(key) is not None]
    if key in ('vin', 'module'):
        values = [v.upper() for v in values]
    if len(set(values)) > 1:
        raise ValueError('Conflicting %s fields. Choose a single vehicle and module.' % key.upper())
    value = values[0] if values else ''
    if key == 'vin' and value and not VIN.fullmatch(value):
        raise ValueError('Check the 17-character VIN in the report.')
    if key != 'vin' and VIN.search(value):
        raise ValueError('Unexpected vehicle identifier outside the VIN field.')
    if key == 'module' and value in ('UNKNOWN', 'NONE', 'N/A', '-', 'ALL', 'MULTIPLE', 'VARIOUS'):
        return ''
    return value


def _faults(report, identity):
    keys = [key for key in CODE_KEYS if key in report]
    if len(keys) > 1:
        raise ValueError('Conflicting fault lists. Choose a single-module report.')
    if not keys or report[keys[0]] is None:
        return None  # Missing data must never be presented as an empty scan.
    items = report[keys[0]]
    if keys[0] == 'dtcs' and isinstance(items, str):
        items = _split_codes(items)
    if not isinstance(items, list) or len(items) > MAX_CODES:
        raise ValueError('Choose a list of up to 5,000 fault codes.')
    codes = set()
    for item in items:
        if isinstance(item, dict):
            record = _normalise(item)
            for key in ('vin', 'module'):
                if key in record and _identifier(record, {}, key) != identity[key]:
                    raise ValueError('A fault belongs to a different VIN or module. Export a single module.')
            item = record.get('code')
        code = _text(item, 'fault code').upper()
        if not CODE.fullmatch(code):
            raise ValueError('Expected a diagnostic code such as P0300 or 480A01. Check the export.')
        codes.add(code)
    return codes


def load_report(path):
    path = Path(path)
    kind = path.suffix.lower()
    if kind not in ('.txt', '.json') or not path.is_file():
        raise ValueError('Choose a single-module TXT scan, JSON report or Bimmhacks backup JSON.')
    with path.open('rb') as stream:
        data = stream.read(MAX_SIZE + 1)
    if len(data) > MAX_SIZE:
        raise ValueError('Choose a report up to 4 MiB.')
    try:
        text = data.decode('utf-8-sig')
        if '\0' in text:
            raise ValueError('Choose a UTF-8 text export.')
        report = _plain_text(text) if kind == '.txt' else json.loads(text, object_pairs_hook=_fields)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise ValueError('Check the report format and UTF-8 encoding.') from error
    if not isinstance(report, dict):
        raise ValueError('Choose a single JSON report with vehicle details.')
    report = _normalise(report)
    if not isinstance(report.get('vehicle', {}), dict):
        raise ValueError('Expected one vehicle record.')
    vehicle = _normalise(report.get('vehicle', {}))
    if any(k in vehicle for k in CODE_KEYS):
        raise ValueError('Put a single fault list at the top level of the report.')
    result = {field: _identifier(report, vehicle, field) for field in FIELDS + ('module',)}
    if isinstance(report.get('tool'), str) and report['tool'].strip().lower() == 'bimmhacks coding backup':
        if result['module'] and result['module'] != 'MGU':
            raise ValueError('This Bimmhacks head-unit backup has a conflicting module label.')
        result['module'] = 'MGU'
    result['codes'] = _faults(report, result)
    if result['codes'] is None and not any(result[k] for k in ('module', 'engine', 'chassis', 'generation', 'prg')):
        raise ValueError('No diagnostic details found. Check the report format.')
    return result


def missing_data(report):
    if report['codes'] is None:
        return 'Fault data was not recorded. The fault count is unknown.'
    if not report['vin'] or not report['module']:
        return 'Comparison requires a VIN and a module in both reports.'
    return ''


def compare_reports(first, second):
    if first['vin'] != second['vin']:
        raise ValueError('The VINs differ. Choose reports from the same vehicle.')
    for report in (first, second):
        issue = missing_data(report)
        if issue:
            raise ValueError(issue)
    if first['module'] != second['module']:
        raise ValueError('The modules differ. Compare two scans of the same control unit.')
    before, after = first['codes'], second['codes']
    return [('New', after - before), ('In both', before & after), ('Only in first', before - after)]


def report_panel(page, current_vin):
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    from desktop_ui import PANEL, card, two_up, wrapped

    reports, labels, details, paths = [None, None], [], [], [None, None]
    window = page.winfo_toplevel()

    def select(index, filename=None):
        if filename is None:
            filename = filedialog.askopenfilename(parent=window, title='Choose a diagnostic report',
                                                   filetypes=[('Diagnostic reports', ('*.json', '*.txt'))])
        if not filename:
            return
        # Replacing either report invalidates the previous comparison, even on a read error.
        clear(index)
        try:
            report = load_report(filename)
            selected = current_vin().strip().upper()
            if selected and report['vin'] and selected != report['vin']:
                raise ValueError('The VIN differs from Vehicle details. Check the vehicle on One-click.')
            if index:
                if paths[0].samefile(filename):
                    raise ValueError('Choose a different file for the second report.')
                compare_reports(reports[0], report)
        except (OSError, ValueError) as error:
            messagebox.showerror('OBD Reports', 'Could not open the file.' if isinstance(error, OSError)
                                 else str(error), parent=window)
            return
        reports[index], paths[index] = report, Path(filename)
        labels[index].configure(text=VIN.sub('[VIN]', paths[index].name))
        rows = ['Module    ' + (report['module'] or 'Unknown')]
        rows.extend('%s    %s' % (key.upper() if key == 'prg' else key.title(), report[key])
                    for key in FIELDS if key != 'vin' and report[key])
        rows.append('VIN supplied' if report['vin'] else 'VIN missing')
        details[index].configure(text='\n'.join(rows))
        show()

    def clear(start=0):
        for i in range(start, 2):
            reports[i] = paths[i] = None
            labels[i].configure(text='No report selected')
            details[i].configure(text='Open a TXT or JSON scan, or select View faults on a One-click backup.'
                                 if not i else 'Optional. Compare a later scan of the same VIN and module.')
        show()

    def show():
        table.delete(*table.get_children())
        first, second = reports
        choose_second.state(['!disabled' if first and not missing_data(first) else 'disabled'])
        if second:
            groups = compare_reports(first, second)
            text = 'VIN and module match   ·   ' + '   ·   '.join('%d %s' % (len(c), label.lower()) for label, c in groups)
        elif first:
            groups = [('First report', first['codes'] or ())]
            text = '' if first['codes'] is None else '%d distinct codes. ' % len(first['codes'])
            text += missing_data(first)
        else:
            groups = []
            text = 'Open a saved report to see its fault codes.'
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
    return clear, lambda path: select(0, path)
