"""Native desktop styles and responsive layout shared by the installer pages."""
import sys
import tkinter as tk
from tkinter import font as tkfont, ttk

BG = '#f3f6fb'
PANEL = '#ffffff'
LINE = '#dae2ee'
INK = '#102443'
MUTED = '#52647d'
ACCENT = '#114fc8'
GOOD, GOOD_SOFT = '#056955', '#def8ee'
WARN, WARN_SOFT = '#885507', '#fff2d5'
DANGER = '#9c293b'
CHIP_BG = '#eef3fa'
MONO = 'Consolas' if sys.platform == 'win32' else 'DejaVu Sans Mono'


def font(size=10, weight='normal'):
    family = {'win32': 'Segoe UI', 'darwin': 'Helvetica Neue'}.get(sys.platform, 'DejaVu Sans')
    return family, size, weight


def _tile(root, radius, face, border, outside):
    """Draw just the corners and edges. ttk stretches the middle to fit each control."""
    # ttk tiles the center pixel by pixel if the center is only 1px wide.
    # A broad center avoids hundreds of thousands of paint calls on a large card.
    size = 2 * radius + (64 if radius > 8 else 16)
    image = tk.PhotoImage(master=root, width=size, height=size)
    rows = []
    for y in range(size):
        row = []
        for x in range(size):
            dx = max(radius - x, x - (size - radius - 1), 0)
            dy = max(radius - y, y - (size - radius - 1), 0)
            distance = (dx**2 + dy**2)**0.5
            row.append(face if distance <= radius - 0.65 else border if distance <= radius + 0.35 else outside)
        rows.append('{' + ' '.join(row) + '}')
    image.put(' '.join(rows))
    root.theme_images.append(image)
    return image


def theme(root):
    s = ttk.Style(root)
    s.theme_use('clam')
    root.theme_images = []
    s.configure('.', background=PANEL, foreground=INK, font=font(), borderwidth=0)
    s.configure('TLabel', background=PANEL, foreground=INK)
    s.configure('Muted.TLabel', foreground=MUTED)
    s.configure('Small.TLabel', foreground=MUTED, font=font(9))
    s.configure('Title.TLabel', font=font(14, 'bold'))
    s.configure('Kicker.TLabel', foreground=INK, font=font(11, 'bold'))
    s.configure('Warn.TLabel', background=WARN_SOFT, foreground=WARN)
    s.configure('TCheckbutton', background=PANEL, focuscolor=ACCENT, padding=(0, 2),
                indicatorsize=15, indicatormargin=(0, 0, 7, 0), indicatorbackground=PANEL,
                indicatorforeground=ACCENT, lightcolor='#abbcd7', darkcolor='#abbcd7')
    s.map('TCheckbutton', background=[('active', PANEL)], foreground=[('disabled', MUTED)])
    for name in ('TEntry', 'TCombobox'):
        s.configure(name, fieldbackground=PANEL, bordercolor='#bccadd', lightcolor=PANEL,
                    darkcolor=PANEL, padding=6, arrowcolor=MUTED, selectbackground=ACCENT)
        s.map(name, fieldbackground=[('readonly', PANEL)], bordercolor=[('focus', ACCENT)])
    root.option_add('*TCombobox*Listbox.font', font())
    s.configure('TProgressbar', background=ACCENT, troughcolor=LINE, borderwidth=0, thickness=4)
    s.configure('Treeview', rowheight=tkfont.Font(font=font(9)).metrics('linespace') + 12,
                font=font(9), fieldbackground=PANEL, borderwidth=0)
    s.configure('Treeview.Heading', background=CHIP_BG, foreground=MUTED, font=font(9, 'bold'),
                padding=(5, 6), relief='flat')
    s.map('Treeview', background=[('selected', '#e2edff')], foreground=[('selected', '#103984')])
    s.configure('Vertical.TScrollbar', background='#cad6e6', troughcolor=BG, arrowsize=12)

    s.element_create('Card.surface', 'image', _tile(root, 16, PANEL, LINE, BG),
                     border=16, padding=6, sticky='nsew')
    s.layout('Card.TFrame', [('Card.surface', {'sticky': 'nsew'})])
    for name, color, face, edge, hover in (
            ('TButton', INK, PANEL, '#bccadd', '#eef4ff'),
            ('Accent.TButton', PANEL, ACCENT, ACCENT, '#113f97'),
            ('Danger.TButton', DANGER, '#fff4f5', '#eabdc4', '#ffe4e7')):
        element = name + '.surface'
        primary = name == 'Accent.TButton'
        off = '#adbee0' if primary else '#f5f7fa'
        s.element_create(element, 'image', _tile(root, 8, face, edge, PANEL),
                         ('disabled', _tile(root, 8, off, off if primary else LINE, PANEL)),
                         ('active', _tile(root, 8, hover, hover if primary else ACCENT, PANEL)),
                         border=8, padding=0, sticky='nsew')
        s.layout(name, [(element, {'sticky': 'nsew', 'children': [
            ('Button.padding', {'sticky': 'nsew', 'children': [
                ('Button.focus', {'sticky': 'nsew', 'children': [
                    ('Button.label', {'sticky': 'nsew'})]})]})]})])
        s.configure(name, width=0, foreground=color, background=face, padding=(13, 9),
                    font=font(10, 'bold' if primary else 'normal'), focuscolor=color)
        s.map(name, foreground=[('disabled', PANEL if primary else '#74849c')],
              background=[('disabled', off), ('active', hover)])


def brand(parent):
    """Draw the support portal mark without a runtime image dependency."""
    mark = tk.Canvas(parent, width=36, height=36, bg=PANEL, bd=0, highlightthickness=0)
    mark.pack(side='left')
    mark.create_rectangle(10, 0, 26, 36, fill='#124cc8', outline='')
    mark.create_rectangle(0, 10, 36, 26, fill='#124cc8', outline='')
    for x in (0, 16):
        for y in (0, 16):
            mark.create_oval(x, y, x+20, y+20, fill='#124cc8', outline='')
    for y in (8, 16, 24):
        start = {8: 12, 16: 9, 24: 6}[y]
        stop = 21 if y == 24 else 25
        mark.create_polygon(start, y, stop, y, stop - 2, y + 5, start - 2, y + 5, fill=PANEL)
    mark.create_polygon(26, 16, 31, 16, 26, 29, 21, 29, fill='#7cf1de')
    tk.Label(parent, text='Bimmhacks', font=font(16, 'bold'), fg=INK, bg=PANEL).pack(side='left', padx=(10, 0))


def card(parent, fill='x', expand=False, pady=(0, 14), padx=0):
    frame = ttk.Frame(parent, style='Card.TFrame', padding=2)
    frame.pack(fill=fill, expand=expand, padx=padx, pady=pady)
    return frame


def two_up(page, weights=(1, 1)):
    """Use a single column when the controls would crowd each other."""
    cols = tk.Frame(page, bg=BG)
    cols.pack(fill='x')
    left, right = tk.Frame(cols, bg=BG), tk.Frame(cols, bg=BG)
    threshold = max(955, tkfont.Font(font=font()).measure('M') * 83)
    stacked = None

    def arrange(event):
        nonlocal stacked
        if stacked == (event.width < threshold):
            return
        stacked = event.width < threshold
        cols.columnconfigure(0, weight=weights[0], uniform='two')
        cols.columnconfigure(1, weight=0 if stacked else weights[1], uniform='' if stacked else 'two')
        left.grid(row=0, column=0, sticky='nsew', padx=(0, 0 if stacked else 9))
        right.grid(row=int(stacked), column=int(not stacked), sticky='nsew', padx=(0 if stacked else 9, 0))

    cols.bind('<Configure>', arrange)
    return left, right


def wrap_to_width(label, inset=4):
    """Wrap to allocated space without letting the last line resize its column."""
    # A natural-width label passes its new line length back to the grid. At some
    # font sizes this toggles a pair of column widths forever during Tk startup.
    label.configure(width=1)

    def reflow(event):
        length = max(50, event.width - inset)
        if label.winfo_pixels(label.cget('wraplength') or 0) != length:
            label.configure(wraplength=length)
    label.bind('<Configure>', reflow, add='+')


def wrapped(parent, text='', style='Muted.TLabel', padx=18, pady=(3, 3), **kwargs):
    label = ttk.Label(parent, text=text, style=style, justify='left', anchor='w', wraplength=320, **kwargs)
    label.pack(fill='x', padx=padx, pady=pady)
    wrap_to_width(label, 3)
    return label


class Workspace:
    """Keep navigation fixed and all page controls reachable on shorter displays."""
    def __init__(self, root, version=None):
        width = min(1170, root.winfo_screenwidth() - 36)
        height = min(960, root.winfo_screenheight() - 94)
        root.geometry('%dx%d' % (width, height))
        root.minsize(min(720, width), min(520, height))
        header = tk.Frame(root, bg=PANEL)
        header.pack(fill='x')
        bar = tk.Frame(header, bg=PANEL)
        bar.pack(padx=26, pady=(0, 0), fill='x')
        identity = tk.Frame(bar, bg=PANEL)
        identity.pack(side='left', pady=14)
        brand(identity)
        if version:
            tk.Label(identity, text='v' + version, font=font(9, 'bold'), fg=ACCENT, bg=CHIP_BG,
                     padx=8, pady=3).pack(side='left', padx=(10, 0))
        self.strip = tk.Frame(bar, bg=PANEL)
        self.strip.pack(side='right')
        tk.Frame(root, bg=LINE, height=1).pack(fill='x')
        canvas = self.canvas = tk.Canvas(root, bg=BG, bd=0, highlightthickness=0, yscrollincrement=1)
        scroll = ttk.Scrollbar(root, command=canvas.yview)
        scroll.pack(side='right', fill='y')
        canvas.configure(yscrollcommand=scroll.set)
        canvas.pack(fill='both', expand=True)
        self.body = tk.Frame(canvas, bg=BG)
        # Give wrapping labels a finite width before the first canvas Configure.
        # Otherwise their requested width can keep changing the size of their
        # own parent and prevent Tk from ever mapping the window.
        window = canvas.create_window(0, 0, anchor='n', window=self.body, width=min(1140, width - 64))
        self.body.bind('<Configure>', lambda e: canvas.configure(scrollregion=(0, 0, canvas.winfo_width(), e.height)))

        def resize(event):
            canvas.coords(window, event.width // 2, 0)
            canvas.itemconfig(window, width=min(1140, event.width - (64 if event.width > 980 else 36)))
            cells = self.strip.winfo_children()
            tabs_width = sum(w.winfo_reqwidth() for w in cells)
            columns = len(cells)
            for count in range(min(4, len(cells) - 1), 0, -1):
                if event.width >= tabs_width + 65:
                    break
                columns = count
                tabs_width = sum(max(w.winfo_reqwidth() for w in cells[i::count]) for i in range(count))
            for i, cell in enumerate(cells):
                cell.grid(row=i // columns, column=i % columns, sticky='w')
            side = 'top' if columns < len(cells) or event.width < identity.winfo_reqwidth() + tabs_width + 65 else 'right'
            if self.strip.pack_info()['side'] != side:
                identity.pack_configure(side='top' if side == 'top' else 'left', anchor='w', pady=8 if side == 'top' else 14)
                self.strip.pack_configure(side=side, anchor='w')

        canvas.bind('<Configure>', resize)
        self.eyebrow = tk.Label(self.body, bg=BG, fg=ACCENT, font=font(9, 'bold'))
        self.eyebrow.pack(anchor='w', pady=(22, 2))
        self.heading = tk.Label(self.body, bg=BG, fg=INK, font=font(25, 'bold'), anchor='w', justify='left')
        self.heading.pack(fill='x')
        wrap_to_width(self.heading)
        self.description = tk.Label(self.body, bg=BG, fg=MUTED, font=font(11), justify='left', anchor='w')
        self.description.pack(fill='x', pady=(3, 19))
        wrap_to_width(self.description)
        for event in ('<MouseWheel>', '<Button-4>', '<Button-5>'):
            root.bind(event, self._wheel, add='+')
            # Scrolling the page should never change a head-unit choice.
            root.bind_class('TCombobox', event, lambda e: None)
        root.bind('<FocusIn>', self._reveal, add='+')

    def _wheel(self, event):
        direction = -1 if event.num == 4 or event.delta > 0 else 1
        if isinstance(event.widget, (tk.Text, ttk.Treeview)):
            top, bottom = event.widget.yview()
            if (direction < 0 and top > 0) or (direction > 0 and bottom < 1):
                return
        self.canvas.yview_scroll(direction * 48, 'units')

    def _reveal(self, event):
        widget = event.widget
        if not str(widget).startswith(str(self.body) + '.') or not widget.winfo_viewable():
            return
        top = widget.winfo_rooty() - self.canvas.winfo_rooty()
        bottom = top + widget.winfo_height() - self.canvas.winfo_height()
        if top < 0 or bottom > 0:
            self.canvas.yview_scroll(top - 12 if top < 0 else bottom + 12, 'units')
