from collections import defaultdict

from odoo import models

SALARIES = 'l10n_ca_salaries_and_wages'
PAYROLL_TAX = 'l10n_ca_payroll_tax'
NET_PAYABLE = 'l10n_ca_salary_payable'
CRA = 'l10n_ca_das_federal_payable'
REVENU_QUEBEC = 'l10n_ca_das_provincial_payable'
THIRD_PARTIES = 'l10n_ca_accrued_payroll'  # RRSP provider, union, garnishment creditor
VACATION = 'l10n_ca_vacation_pay_payable'

# Accounts per rule code of the Québec structure. The deductions are negative lines: their payable
# account is a "debit" account (a negative debit is a credit), as in Odoo's other localizations.
# Revenu Québec collects the Québec tax, QPP and QPIP; the CRA the federal tax and EI. A pay advance
# recovered reduces the net owed to the employee. Taxable benefits are not paid: no journal item.
# Vacation pay is an expense when accrued (VAC_ACC) and owed until paid: the vacation pay paid
# (VAC, in the gross) comes out of the liability instead of the salaries.
QUEBEC = {
    'GROSS': {'debit': SALARIES},
    'VAC_ACC': {'debit': SALARIES, 'credit': VACATION},
    'VAC': {'debit': VACATION, 'credit': SALARIES},
    'NET': {'credit': NET_PAYABLE},
    'FED_TAX': {'debit': CRA},
    'EI': {'debit': CRA},
    'PROV_TAX': {'debit': REVENU_QUEBEC},
    'QPP': {'debit': REVENU_QUEBEC},
    'QPP2': {'debit': REVENU_QUEBEC},
    'QPIP': {'debit': REVENU_QUEBEC},
    'RRSP': {'debit': THIRD_PARTIES},
    'UNION': {'debit': THIRD_PARTIES},
    'GARNISH': {'debit': THIRD_PARTIES},
    'ADVANCE': {'debit': NET_PAYABLE},
    'QPP_ER': {'debit': PAYROLL_TAX, 'credit': REVENU_QUEBEC},
    'QPIP_ER': {'debit': PAYROLL_TAX, 'credit': REVENU_QUEBEC},
    'EI_ER': {'debit': PAYROLL_TAX, 'credit': CRA},
}


class AccountChartTemplate(models.AbstractModel):
    _inherit = 'account.chart.template'

    def _configure_payroll_account_ca_2023(self, companies):
        rules_mapping = defaultdict(dict)
        structure = self.env.ref('cap_l10n_ca_hr_payroll.structure_quebec')
        for rule in structure.rule_ids:
            if rule.code in QUEBEC:
                rules_mapping[rule] = QUEBEC[rule.code]
        self._configure_payroll_account(
            companies, 'CA',
            account_refs=[SALARIES, PAYROLL_TAX, NET_PAYABLE, CRA, REVENU_QUEBEC, THIRD_PARTIES, VACATION],
            rules_mapping=rules_mapping,
            default_account=SALARIES,
        )
