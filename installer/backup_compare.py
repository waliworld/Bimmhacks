"""Local, read-only comparison of two backup files. No vehicle or network dependency."""
import os
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
from typing import NamedTuple

import srec


class Result(NamedTuple):
    headline: str
    detail: str
    matched: bool = False


def _load_ncd(path):
    limit = 8 * 1024 * 1024
    with path.open('rb') as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError('This NCD exceeds the 8 MiB inspection limit.')
    try:
        parsed = srec.parse_ncd(data.decode('ascii'))
    except (srec.SrecError, UnicodeError) as error:
        raise ValueError('Cannot validate %s. %s' % (path.name, error)) from error
    if not parsed['did_data'] or parsed['cafd_id'] in ('FFFFFFFF', '00000000'):
        raise ValueError('%s has no coding values or assigned CAFD.' % path.name)
    return parsed


def compare(original, current):
    """Compare supported NCD contents or compare the entire contents of two other files."""
    left, right = Path(original), Path(current)
    if not left.is_file() or not right.is_file():
        raise ValueError('Choose two existing files.')
    if left.samefile(right):
        raise ValueError('Choose two different files. You selected the same file twice.')
    if not left.stat().st_size or not right.stat().st_size:
        raise ValueError('One of the files is empty. Check the original exports.')
    if (left.suffix.lower() == '.ncd') != (right.suffix.lower() == '.ncd'):
        raise ValueError('Choose two NCD files from the same module. Extract zipped backups first.')
    if left.suffix.lower() != '.ncd':
        # Stream large archives. There is no firmware interpretation or modification.
        with left.open('rb') as a, right.open('rb') as b:
            while True:
                first, second = a.read(1024 * 1024), b.read(1024 * 1024)
                if first != second:
                    return Result('Files differ', 'The files contain different bytes. For ZIP archives, extract and compare the individual NCD files.')
                if not first:
                    return Result('Identical files', 'All bytes match. This does not establish compatibility with a vehicle.', True)

    a, b = _load_ncd(left), _load_ncd(right)
    labels = [srec.ncd_filename(x['cafd_id'], x['version'])[:-4] for x in (a, b)]
    if labels[0] != labels[1]:
        return Result('Different CAFD or version', 'Original  %s\nCurrent  %s' % tuple(labels))
    before, after = a['did_data'], b['did_data']
    missing = len(before.keys() - after.keys())
    extra = len(after.keys() - before.keys())
    changed = sum(before[i] != after[i] for i in before.keys() & after.keys())
    complete = a['record_count_verified'] and b['record_count_verified']
    if missing or extra or changed:
        return Result('Coding differs', '%s\n%d changed, %d missing and %d additional coding blocks in the current file.'
                      % (labels[0], changed, missing, extra))
    if not complete:
        return Result('Matching values, incomplete check',
                      '%s\nAt least one export lacks a record count. Completeness could not be verified.' % labels[0])
    return Result('Coding values match', '%s\nMatching coding blocks  %d\nBoth files passed checksum and record count checks.'
                  % (labels[0], len(before)), True)


DESCRIPTION = 'Check two NCD exports from the same module, or compare two other files byte for byte.'


def comparison_panel(body, back=None):
    """Mount the same read-only checker in the main app or the optional standalone viewer."""
    import tkinter as tk
    from tkinter import filedialog, ttk
    from desktop_ui import ACCENT, BG, GOOD, INK, MUTED, PANEL, WARN, card, font, wrapped

    window = body.winfo_toplevel()
    files = card(body)
    paths = [None, None]
    selectors = []
    generation = 0

    def reset():
        nonlocal generation
        generation += 1
        paths[:] = [None, None]
        for field in info:
            field.configure(text='No file selected', foreground=MUTED)
        for button in selectors:
            button.state(['!disabled'])
        run.state(['disabled'])
        headline.configure(text='Waiting for two files', foreground=INK)
        detail.configure(text='Files stay on this computer. No changes are made.')

    def select(index):
        path = filedialog.askopenfilename(parent=window, title=('Choose original backup', 'Choose current backup')[index],
                                          filetypes=[('All files', '*'), ('Coding data', '*.ncd')])
        if not path:
            return
        paths[index] = Path(path)
        info[index].configure(text=os.path.join(paths[index].parent.name, paths[index].name), foreground=INK)
        headline.configure(text='Ready to compare' if all(paths) else 'Choose another file', foreground=MUTED)
        detail.configure(text='Files stay on this computer. No changes are made.')
        if all(paths):
            run.state(['!disabled'])

    info = []
    for index, label in enumerate(('Original backup', 'Current backup')):
        group = tk.Frame(files, bg=PANEL)
        group.pack(fill='x', padx=18, pady=12)
        choose = ttk.Button(group, text='Choose file…', command=lambda i=index: select(i))
        choose.pack(side='right', padx=(16, 0))
        selectors.append(choose)
        ttk.Label(group, text=label, style='Kicker.TLabel').pack(anchor='w')
        info.append(wrapped(group, 'No file selected', padx=0))

    def start():
        chosen = tuple(paths)
        job = generation
        output = Queue()
        for button in selectors + [run]:
            button.state(['disabled'])
        headline.configure(text='Checking files…', foreground=ACCENT)
        detail.configure(text='')

        def worker():
            try:
                output.put(compare(*chosen))
            except (ValueError, OSError) as error:
                output.put(Result('Check the selected files', str(error)))
            except Exception:
                output.put(Result('Comparison stopped', 'Could not finish reading these files.'))

        def finish():
            if job != generation:
                return
            try:
                result = output.get_nowait()
            except Empty:
                window.after(60, finish)
                return
            for button in selectors + [run]:
                button.state(['!disabled'])
            headline.configure(text=result.headline, foreground=GOOD if result.matched else WARN)
            detail.configure(text=result.detail)

        Thread(target=worker, daemon=True).start()
        finish()

    actions = tk.Frame(files, bg=PANEL)
    actions.pack(fill='x', padx=18, pady=(6, 16))
    run = ttk.Button(actions, text='Compare files', command=start, style='Accent.TButton', state='disabled')
    run.pack(side='left')
    ttk.Button(actions, text='Clear files', command=reset).pack(side='left', padx=8)
    if back:
        ttk.Button(actions, text='Back to One-click', command=back).pack(side='right')
    results = card(body)
    headline = wrapped(results, 'Waiting for two files', 'Title.TLabel', pady=(14, 4))
    detail = wrapped(results, 'Files stay on this computer. No changes are made.', pady=(0, 16))
    note = tk.Label(body, text='For a manual restore, use your original backup and a fresh export taken after restart. '
                    'NCD files do not identify the VIN. This checks the selected files only.',
                    fg=MUTED, bg=BG, justify='left', font=font(), anchor='w')
    note.pack(fill='x', pady=(0, 16))
    note.bind('<Configure>', lambda e: note.configure(wraplength=max(50, e.width - 4)))
    return reset


def open_compare(parent=None):
    """Keep the original standalone entry point for offline inspection."""
    import tkinter as tk
    from desktop_ui import GOOD, PANEL, Workspace, font, theme

    window = tk.Toplevel(parent) if parent else tk.Tk()
    if not parent:
        theme(window)
    window.title('Bimmhacks  ·  Compare files')
    view = Workspace(window)
    window.geometry('%dx%d' % (min(850, window.winfo_screenwidth() - 36),
                               min(770, window.winfo_screenheight() - 94)))
    view.eyebrow.configure(text='BACKUP CHECK')
    view.heading.configure(text='Compare files')
    view.description.configure(text=DESCRIPTION)
    tk.Label(view.strip, text='Offline  ·  Read only', font=font(10, 'bold'), bg=PANEL, fg=GOOD).grid()
    comparison_panel(view.body)
    if parent:
        window.transient(parent)
        return window
    window.mainloop()


if __name__ == '__main__':
    open_compare()
