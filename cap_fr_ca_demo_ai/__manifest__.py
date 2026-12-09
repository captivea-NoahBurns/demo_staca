{
    'name': 'Québec French Demo Setup - AI Demo Data',
    'version': '20.0.1.0.3',
    'category': 'Hidden/Tools',
    'summary': 'AI demo data (Demo Data AI) for Québec prospects: Québec French, Québec taxes, '
               'facts from the prospect website',
    'description': """
Québec French demo setup, AI demo data
======================================

Installs itself with Demo Data AI (cap_DemoDataAI). When the demo company is in Canada:

- the company is created in Québec (province field on the company wizard) and gets the Canadian
  chart of accounts with the TPS + TVQ taxes, in Canadian dollars;
- French (CA) is activated and becomes the language of the users, new contacts and the generated
  Canadian contacts, on Montréal time;
- the AI is asked for Québec French text, Québec addresses, postal codes and phone numbers.

With "Payroll (Québec)" checked (Canadian demos), the Québec payroll (cap_l10n_ca_hr_payroll) is
installed and the last step gives every generated employee a pay type and rate, timesheets to
the hourly ones and the last three bi-weekly pay runs.

For every demo, the text of the prospect's website (home page and a few pages such as "about" or
"services") is given to the AI, so the generated company, products and customers match what the
prospect actually does.
""",
    'author': 'Captivea',
    'website': 'https://www.captivea.com',
    'license': 'LGPL-3',
    'depends': ['cap_DemoDataAI', 'cap_fr_ca_demo'],
    'data': ['views/demo_data_views.xml', 'views/demo_data_wizard_views.xml'],
    'auto_install': True,
    'installable': True,
    'application': False,
}
