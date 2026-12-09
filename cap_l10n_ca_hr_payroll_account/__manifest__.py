{
    'name': 'Canada - Payroll with Accounting',
    'version': '20.0.1.0.0',
    'category': 'Human Resources/Payroll',
    'summary': 'Journal entries of the Canadian payroll: salaries, source deductions per agency, employer contributions',
    'description': """
Accounting of the Canadian payroll (cap_l10n_ca_hr_payroll)
===========================================================

- On the Canadian chart of accounts, the payroll journal and the accounts of the salary rules are
  set up automatically (Odoo's standard payroll accounting).
- Salaries and the employer contributions are expenses; the source deductions and employer
  contributions are owed to the Canada Revenue Agency (federal tax, EI) or to Revenu Québec
  (Québec tax, QPP, QPIP), each on a line with the agency as partner; the net pay is owed to each
  employee; group RRSP, union dues and garnishments are owed to third parties.
""",
    'author': 'Captivea',
    'website': 'https://www.captivea.com',
    'license': 'LGPL-3',
    'countries': ['ca'],
    'depends': ['cap_l10n_ca_hr_payroll', 'hr_payroll_account', 'l10n_ca'],
    'data': [
        'data/res_partner_data.xml',
        'data/hr_salary_rule_data.xml',
        'data/account_chart_template_data.xml',
    ],
    'auto_install': True,
    'installable': True,
    'application': False,
}
