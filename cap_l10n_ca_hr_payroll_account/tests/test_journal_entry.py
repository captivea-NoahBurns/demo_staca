from collections import defaultdict
from datetime import date

from odoo.tests import tagged

from odoo.addons.hr_payroll_account.tests.common import TestPayslipValidationCommon
from odoo.addons.mail.tests.common import mail_new_test_user


@tagged('post_install', 'post_install_l10n', '-at_install')
class TestCaPayrollJournalEntry(TestPayslipValidationCommon):

    @classmethod
    @TestPayslipValidationCommon.setup_country('ca')
    def setUpClass(cls):
        super().setUpClass()
        quebec = cls.env.ref('base.state_ca_qc')
        cls.env.company.write({'state_id': quebec.id, 'cap_payroll_state_ids': [(6, 0, quebec.ids)]})
        cls._setup_common(
            country=cls.env.ref('base.ca'),
            structure=cls.env.ref('cap_l10n_ca_hr_payroll.structure_quebec'),
            structure_type=cls.env.ref('cap_l10n_ca_hr_payroll.structure_type_employee_ca'),
            tz='America/Toronto',
            version_fields={'wage': 58000 / 26, 'schedule_pay': 'bi-weekly', 'cap_state_id': quebec.id},
        )
        cls.officer = mail_new_test_user(
            cls.env, login='cap_payroll_officer_account', company_id=cls.env.company.id,
            groups='base.group_user,hr_payroll.group_hr_payroll_officer')

    def test_journal_entry(self):
        """The validated case of the Québec tests: each agency is owed its source deductions and
        the employer contributions, on lines with the agency as partner."""
        slip = self._generate_payslip(date(2026, 11, 15), date(2026, 11, 28))
        slip.with_user(self.officer).action_payslip_done()
        move = slip.move_id
        self.assertTrue(move)
        balances = defaultdict(float)
        for line in move.line_ids:
            balances[(line.account_id, line.partner_id)] += line.balance
        self.assertAlmostEqual(sum(balances.values()), 0.0, places=2)

        def account(xmlid):
            return self.env['account.chart.template'].ref(xmlid)

        cra = self.env.ref('cap_l10n_ca_hr_payroll_account.res_partner_cra')
        revenu_quebec = self.env.ref('cap_l10n_ca_hr_payroll_account.res_partner_revenu_quebec')
        employee = self.employee.work_contact_id
        vacation = slip.line_ids.filtered(lambda line: line.code == 'VAC_ACC').total
        self.assertAlmostEqual(vacation, 133.85, places=2, msg='6 % of the gross: hired in 2016')
        expected = {
            (account('l10n_ca_salaries_and_wages'), self.env['res.partner']): 2230.77 + vacation,
            (account('l10n_ca_vacation_pay_payable'), self.env['res.partner']): -vacation,
            (account('l10n_ca_payroll_tax'), cra): 40.60,
            (account('l10n_ca_payroll_tax'), revenu_quebec): 132.06 + 13.43,
            # federal tax 160.11 + EI 29.00 + employer EI 40.60
            (account('l10n_ca_das_federal_payable'), cra): -229.71,
            # Québec tax 202.72 + QPP 132.06 + QPIP 9.59 + employer QPP 132.06 + QPIP 13.43
            (account('l10n_ca_das_provincial_payable'), revenu_quebec): -489.86,
            (account('l10n_ca_salary_payable'), employee): -1697.29,
        }
        for key, amount in expected.items():
            self.assertAlmostEqual(balances.pop(key, 0.0), amount, places=2, msg=key)
        self.assertFalse({key: b for key, b in balances.items() if round(b, 2)}, 'No other journal item')
