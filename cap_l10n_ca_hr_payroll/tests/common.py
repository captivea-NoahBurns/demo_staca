from datetime import date, timedelta

from odoo.addons.hr_payroll.tests.common import TestPayrollBase
from odoo.addons.mail.tests.common import mail_new_test_user

SUNDAY = date(2026, 11, 15)  # first day of a bi-weekly period (Sunday to Saturday)


class CaPayrollCase(TestPayrollBase):
    """A Québec company paying a salaried employee 58,000 $ a year, bi-weekly; the payslips are
    computed by a payroll officer (not an administrator)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.quebec = cls.env.ref('base.state_ca_qc')
        cls.env.company.write({'state_id': cls.quebec.id, 'cap_payroll_state_ids': [(6, 0, cls.quebec.ids)]})
        cls._setup_common(
            country=cls.env.ref('base.ca'),
            structure=cls.env.ref('cap_l10n_ca_hr_payroll.structure_quebec'),
            structure_type=cls.env.ref('cap_l10n_ca_hr_payroll.structure_type_employee_ca'),
            tz='America/Toronto',
            version_fields={'wage': 58000 / 26, 'schedule_pay': 'bi-weekly', 'cap_state_id': cls.quebec.id},
        )
        cls.officer = mail_new_test_user(
            cls.env, login='cap_payroll_officer', company_id=cls.env.company.id,
            groups='base.group_user,hr_payroll.group_hr_payroll_officer')
        cls.env = cls.env(user=cls.officer)

    def _slip(self, inputs=None, date_from=SUNDAY, date_to=None, validate=False):
        slip = self._generate_payslip(date_from, date_to or date_from + timedelta(days=13), input_values=inputs)
        if validate:
            slip.action_payslip_done()
        return slip

    def _lines(self, slip):
        """``{code: amount}`` with the deductions as positive amounts withheld."""
        return {line.code: abs(line.total) for line in slip.line_ids}

    def _pay(self, wage, schedule='bi-weekly', inputs=None, **version):
        self.version.sudo().write(dict({'wage': wage, 'schedule_pay': schedule}, **version))
        if schedule == 'monthly':
            return self._lines(self._slip(inputs, SUNDAY.replace(day=1), SUNDAY.replace(day=30)))
        return self._lines(self._slip(inputs))
