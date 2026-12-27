"""Public BMW service information. No access to the car, saved VIN or credentials."""

TIS = 'https://bmwtechinfo.bmwgroup.com/tisUI/'
TIS_GUIDE = TIS + 'assets/site_information.pdf'
AOS = 'https://aos.bmwgroup.com/'
AOS_PRICES = AOS + 'price-list'

REGIONS = {
    'United States and Canada': (
        'BMW Technical Information System',
        'BMW passenger cars and SUVs require a BMW TIS account and subscription. MINI and Rolls-Royce '
        'have separate portals and subscriptions.',
        '$32 / 24 hours   ·   $270 / 30 days   ·   $2,700 / year',
        ('Open BMW TIS', TIS), ('Site guide', TIS_GUIDE)),
    'Other markets': (
        'BMW Aftersales Online System',
        'Eligible workshops register their business with BMW. Check local availability and select '
        'Electrical Diagnosis & Programming. Security-related work may require extra approval.',
        '€9 per hour   ·   €19 per day   ·   €99 per week   ·   €340 per month   ·   €3,305 per year',
        ('Open BMW AOS', AOS), ('Check prices', AOS_PRICES)),
}

SERIES = {
    'BMW F, G and newer series': 'ISTA provides diagnostics and factory programming for these vehicles.',
    'BMW E series': 'BMW lists ISTA/P for programming E-series vehicles. Older models may need an adapter.',
    'MINI R series': 'BMW lists ISTA/P for MINI R-series programming. In the US and Canada, use MINI TechInfo.',
    'Other or unknown': 'Ask a BMW service provider to check the model, production date and control unit by VIN.',
}


def service_panel(page, open_url):
    import tkinter as tk
    from tkinter import messagebox, ttk
    from desktop_ui import ACCENT, BG, CHIP_BG, INK, PANEL, card, font, two_up, wrapped

    def visit(url):
        if not open_url(url):
            messagebox.showinfo('Open in your browser', 'Open this BMW address in a browser.\n\n' + url)

    def selector(parent, label, options, value):
        wrapped(parent, label, 'Kicker.TLabel', pady=(16, 6))
        box = ttk.Combobox(parent, textvariable=value, values=list(options), state='readonly')
        box.pack(fill='x', padx=18, pady=(0, 6))
        return box

    status = card(page)
    wrapped(status, 'DME unlock is unavailable in Bimmhacks', 'Title.TLabel', pady=(14, 4))
    wrapped(status, 'BMW documents factory programming and control unit replacement. Neither service '
            'establishes that an engine computer can be unlocked. This page only opens public BMW information.',
            pady=(0, 16))
    left, right = two_up(page)
    offer = card(left)
    region = tk.StringVar(value=next(iter(REGIONS)))
    locations = selector(offer, 'Where are you servicing the car?', REGIONS, region)
    name = wrapped(offer, style='Title.TLabel', pady=(12, 4))
    licensing = wrapped(offer)
    rate = tk.Label(offer, bg=CHIP_BG, fg=ACCENT, anchor='w', justify='left', font=font(10, 'bold'),
                    padx=12, pady=10, wraplength=280)
    rate.pack(fill='x', padx=18, pady=(12, 4))
    rate.bind('<Configure>', lambda event: rate.configure(wraplength=max(50, event.width - 26)))
    wrapped(offer, 'BMW access fees only. Check prices and eligibility before paying. Bimmhacks is free.',
            'Small.TLabel')
    actions = tk.Frame(offer, bg=PANEL)
    actions.pack(fill='x', padx=18, pady=(10, 18))
    portal = ttk.Button(actions, style='Accent.TButton')
    portal.pack(side='left', padx=(0, 8))
    more = ttk.Button(actions)
    more.pack(side='left')

    def update_offer(*_):
        heading, condition, price, primary, secondary = REGIONS[region.get()]
        name.configure(text=heading)
        licensing.configure(text=condition)
        rate.configure(text=price)
        portal.configure(text=primary[0], command=lambda: visit(primary[1]))
        more.configure(text=secondary[0], command=lambda: visit(secondary[1]))

    locations.bind('<<ComboboxSelected>>', update_offer)
    update_offer()

    model = card(right)
    family = tk.StringVar(value=next(iter(SERIES)))
    models = selector(model, 'Which vehicle series?', SERIES, family)
    advice = wrapped(model, SERIES[family.get()], pady=(6, 12))
    models.bind('<<ComboboxSelected>>', lambda _: advice.configure(text=SERIES[family.get()]))
    wrapped(model, 'Before booking service', 'Title.TLabel', pady=(4, 5))
    for i, line in enumerate((
            'Ask the workshop to confirm the exact DME and the permitted repair by VIN.',
            'For a replacement, ask whether BMW requires ECU validation. A subscription alone cannot authorize a repair.',
            'Check the Windows PC, interface and network requirements with the workshop.'), 1):
        wrapped(model, '%d.  %s' % (i, line), 'TLabel', pady=(4, 5))
    ttk.Button(model, text='BMW system requirements',
               command=lambda: visit(AOS + 'technical-requirements')).pack(anchor='w', padx=18, pady=(8, 16))
    wrapped(page, 'Links open in your browser. Bimmhacks sends no VIN, reports or credentials to BMW.',
            foreground=INK, background=BG, padx=2)
