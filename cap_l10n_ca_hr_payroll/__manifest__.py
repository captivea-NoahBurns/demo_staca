{
    'name': 'Canada - Payroll',
    'version': '20.0.1.2.1',
    'category': 'Human Resources/Payroll',
    'summary': 'Canadian payroll on Odoo Payroll: provinces enabled from the settings, '
               'Québec income tax, QPP, EI and QPIP',
    'description': """
Canadian payroll rules for Odoo Payroll (Québec first).

- Provinces: the standard Canadian states, enabled per company in Payroll settings once a salary
  structure exists for them; each employee version has a province of employment.
- Legal values (brackets, rates, maximums, personal amounts) are dated rule parameters shipped
  from the official sources (CRA T4127, Revenu Québec TP-1015.F, Retraite Québec, ESDC, QPIP),
  editable in Payroll > Configuration > Rule Parameters; a changed value is kept by the updates
  and can be reset to the official one.
- Québec structure: federal tax with the Québec abatement, Québec tax, QPP and QPP2, EI at the
  Québec rate, QPIP, employer shares, bonus method, year-to-date maximums by payment date.
- Hourly employees are paid the hours of their timesheets, overtime past the weekly threshold at
  1.5; public holidays and the paid sick days at 1/20 of the 4 weeks before; vacation pay accrued
  on each pay (4 % or 6 %) and paid when the employee takes vacation.
- Hour bank (company option): overtime banked as Time Off allocations (1.5 h per hour, 12
  months), taken as time off, paid out when a deposit ends, at year end or at departure.
- Payment date: the payment delay of the company after the period, before weekends and holidays.
- Pay calendar: the pay periods of a year for a pay frequency with their payment dates; a pay run
  is created from its period.
- Reports: pay stub by section with the year to date, vacation pay and hour bank; payroll register
  and year to date (pivots by payment date); register of a pay run (PDF, Excel); comparison of
  two pay runs; hour bank balances and deposits.
""",
    'author': 'Captivea',
    'website': 'https://www.captivea.com',
    'license': 'LGPL-3',
    'countries': ['ca'],
    'depends': ['hr_payroll', 'hr_timesheet', 'hr_holidays', 'project_timesheet_holidays', 'l10n_ca'],
    'data': [
        'security/ir.access.csv',
        'data/hr_salary_rule_category_data.xml',
        'data/hr_work_entry_type_data.xml',
        'data/hr_payroll_structure_type_data.xml',
        'data/hr_payroll_structure_data.xml',
        'data/hr_rule_parameters_data.xml',
        'data/hr_salary_rule_data.xml',
        'data/hr_payroll_warning_data.xml',
        'data/mail_activity_type_data.xml',
        'views/hr_employee_views.xml',
        'views/hr_payslip_run_views.xml',
        'views/report_payslip_templates.xml',
        'views/res_config_settings_views.xml',
        'views/payroll_config_settings_views.xml',
        'views/pay_calendar_views.xml',
        'views/hour_bank_views.xml',
        'views/payroll_report_views.xml',
        'views/report_payroll_register.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'cap_l10n_ca_hr_payroll/static/src/**/*',
        ],
    },
    'uninstall_hook': 'uninstall_hook',
    'installable': True,
    'application': False,
}
