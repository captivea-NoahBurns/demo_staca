{
    'name': 'Québec French Demo Setup',
    'version': '20.0.1.0.5',
    'category': 'Hidden/Tools',
    'summary': 'Demo databases in Québec: Québec French, Québec contacts and products, a Québec company',
    'description': """
Québec French demo setup
========================

For demo databases only (databases loaded with demo data): activates French (CA), switches the
users and contacts that are in English to it, makes it the default language of new contacts and
users, and the default language of the websites. Apps installed afterwards follow the same default.
Users and records Odoo's demo data puts in Brussels time are moved to Montréal time, also
when apps installed later bring them back.
Odoo's demo contacts, products, employees, leads, projects and tickets get Québec names,
addresses and phone numbers (values someone changed are kept).
Runs when the module is installed on a demo database, or when demo data is loaded later.

While Accounting is not installed yet, the main company is also moved to Montréal (Québec,
Canada), so installing Accounting brings the Canadian localization instead of the US one; the
Canadian accounting demo setup then puts the main company on the Canadian chart of accounts.

Combined with *Québec French Terminology* (cap_fr_ca), a new demo database is in Québec French
from the first login. A database without demo data is left untouched.
""",
    'author': 'Captivea',
    'website': 'https://www.captivea.com',
    'license': 'LGPL-3',
    'depends': ['cap_fr_ca'],
    'data': [],
    'demo': ['demo/demo.xml'],
    'uninstall_hook': 'uninstall_hook',
    'auto_install': True,
    'installable': True,
    'application': False,
}
