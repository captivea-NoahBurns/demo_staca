{
    'name': 'Québec French Demo Setup - Canadian Accounting',
    'version': '20.0.1.0.2',
    'category': 'Hidden/Tools',
    'summary': 'Demo databases: the main company on the Canadian chart, with Québec taxes',
    'description': """
Québec French demo setup, Canadian accounting
=============================================

Installs itself with the Canadian accounting localization on demo databases. Odoo's accounting
demo puts the main company on the generic chart of accounts in US dollars: this module reloads it on
the Canadian chart (a company in Québec gets the TPS + TVQ taxes, in Canadian dollars) with Odoo's
accounting demo for it, then archives the separate "CA Company" of the Canadian demo data.

Install Accounting (or Invoicing) right after loading the demo data, before the other apps: once
their demo data uses the generic chart (Point of Sale payments…), the main company cannot be
reloaded. It then stays on the generic chart and "CA Company", moved from the Yukon to Québec, is
the company to demo Québec taxes with.
""",
    'author': 'Captivea',
    'website': 'https://www.captivea.com',
    'license': 'LGPL-3',
    'depends': ['cap_fr_ca_demo', 'l10n_ca'],
    'data': [],
    'demo': ['demo/demo.xml'],
    'auto_install': True,
    'installable': True,
    'application': False,
}
