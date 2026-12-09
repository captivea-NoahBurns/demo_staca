from datetime import date, timedelta
from unittest.mock import patch

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import tagged

from odoo.addons.hr_payroll.models.hr_payslip_run import HrPayslipRun
from odoo.addons.mail.tests.common import mail_new_test_user

from .common import SUNDAY, CaPayrollCase


@tagged('post_install', '-at_install')
class TestPayrunAndSecurity(CaPayrollCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.employee.sudo().cap_sin = '123 456 782'
        admin_env = cls.env(su=True)
        cls.weekly = admin_env['hr.employee'].create({
            'name': 'Weekly Employee', 'company_id': cls.env.company.id,
            'resource_calendar_id': cls.resource_calendar.id,
            'structure_type_id': cls.structure.type_id.id,
            'contract_date_start': date(2026, 1, 1), 'date_version': date(2026, 1, 1),
            'wage': 1000.0, 'schedule_pay': 'weekly', 'cap_state_id': cls.quebec.id, 'cap_sin': '130692544',
        })
        cls.assistant = mail_new_test_user(
            cls.env, login='cap_payroll_assistant', company_id=cls.env.company.id,
            groups='base.group_user,hr_payroll.group_hr_payroll_user')
        cls.hr_officer = mail_new_test_user(
            cls.env, login='cap_hr_officer', company_id=cls.env.company.id,
            groups='base.group_user,hr.group_hr_user')

    def _run(self, **vals):
        return self.env['hr.payslip.run'].create(dict({
            'structure_id': self.structure.id, 'company_id': self.env.company.id,
            'date_start': SUNDAY, 'date_end': SUNDAY + timedelta(days=13),
        }, **vals))

    def test_payrun_frequency_and_payment_date(self):
        run = self._run()
        self.assertEqual(run.cap_ca_schedule_pay, 'bi-weekly')
        self.assertEqual(run.date_end, SUNDAY + timedelta(days=13))
        # Saturday 28 November + 5 days = Thursday 3 December
        self.assertEqual(run.cap_ca_payment_date, date(2026, 12, 3))
        self.assertEqual(run.version_ids.employee_id, self.employee, 'Only the bi-weekly employees')
        run.action_open_payslips()
        self.assertEqual(run.slip_ids.paid_date, date(2026, 12, 3))
        run.cap_ca_payment_date = date(2026, 12, 2)
        self.assertEqual(run.slip_ids.paid_date, date(2026, 12, 2), 'Draft payslips follow the pay run')

        weekly = self._run(cap_ca_schedule_pay='weekly', date_start=date(2026, 11, 16), date_end=date(2026, 11, 22))
        self.assertEqual(weekly.version_ids.employee_id, self.weekly)

    def test_payrun_period_must_match_frequency(self):
        run = self._run()
        with self.assertRaises(ValidationError):
            run.date_end = SUNDAY + timedelta(days=15)
        with self.assertRaises(ValidationError):
            self._run(cap_ca_schedule_pay='semi-monthly', date_start=date(2026, 11, 1), date_end=date(2026, 11, 30))

    def test_province_blocks_validation(self):
        self.version.sudo().cap_state_id = False
        slip = self._slip()
        with self.assertRaisesRegex(ValidationError, 'Payroll Province'):
            slip.action_payslip_done()
        # a province the company has not enabled
        self.version.sudo().cap_state_id = self.quebec
        self.env.company.sudo().cap_payroll_state_ids = False
        with self.assertRaisesRegex(ValidationError, 'Payroll Province'):
            slip.action_payslip_done()
        self.env.company.sudo().cap_payroll_state_ids = self.quebec
        slip.action_payslip_done()
        self.assertEqual(slip.state, 'validated')

    def test_other_province_not_in_payrun(self):
        self.version.sudo().cap_state_id = self.env.ref('base.state_ca_on')
        self.assertNotIn(self.employee, self._run().version_ids.employee_id)

    def test_start_warnings(self):
        self.employee.sudo().cap_sin = False
        Run = self.env['hr.payslip.run']
        versions = Run._get_valid_versions(SUNDAY, SUNDAY + timedelta(days=13), self.structure.id, self.env.company.id)
        titles = [w['title'] for w in Run._get_start_payrun_warnings(versions, SUNDAY, SUNDAY + timedelta(days=13))]
        self.assertIn('Employees to Complete', titles)

    def test_sin(self):
        self.assertEqual(self.employee.cap_sin, '123456782', 'Stored without spaces')
        with self.assertRaises(ValidationError):
            self.employee.cap_sin = '123456789'
        employee = self.employee.with_user(self.hr_officer)
        with self.assertRaises(AccessError):
            employee.cap_sin  # noqa: B018
        with self.assertRaises(AccessError):
            employee.cap_federal_claim  # noqa: B018

    def test_submit_for_validation(self):
        run = self._run()
        run.action_open_payslips()
        run.with_user(self.assistant).action_cap_ca_submit()
        activity_type = self.env.ref('cap_l10n_ca_hr_payroll.mail_activity_type_payrun_validation')
        activities = run.activity_ids.filtered(lambda a: a.activity_type_id == activity_type)
        self.assertIn(self.officer, activities.user_id)
        self.assertNotIn(self.assistant, activities.user_id)
        # a second click asks nobody again and posts nothing
        nb_messages = len(run.message_ids)
        run.with_user(self.assistant).action_cap_ca_submit()
        self.assertEqual(run.activity_ids.filtered(lambda a: a.activity_type_id == activity_type), activities)
        self.assertEqual(len(run.message_ids), nb_messages)
        with self.assertRaises(ValidationError):
            run.with_user(self.assistant).slip_ids.action_payslip_done()
        # the validation stops on a wizard (e.g. data missing): the officer is still asked
        with patch.object(HrPayslipRun, 'action_validate', return_value={'type': 'ir.actions.act_window'}):
            run.action_validate()
        self.assertEqual(run.activity_ids.filtered(lambda a: a.activity_type_id == activity_type), activities)
        run.action_validate()
        self.assertFalse(run.activity_ids.filtered(lambda a: a.activity_type_id == activity_type))

    def test_pay_stub(self):
        slip = self._slip(validate=True)
        html = self.env['ir.actions.report'].sudo()._render_qweb_html(
            'hr_payroll.action_report_payslip', slip.ids)[0].decode()
        self.assertIn('Payment Date', html)
        self.assertIn('Vacation Pay Balance', html)
        self.assertNotIn('123456782', html)
        self.assertNotIn('No ID number', html)

    def test_dashboard_warnings(self):
        self.employee.sudo().cap_sin = False
        self.version.sudo().cap_state_id = False
        warnings = self.env.ref('cap_l10n_ca_hr_payroll.hr_payroll_warning_ca_province') \
            | self.env.ref('cap_l10n_ca_hr_payroll.hr_payroll_warning_ca_sin') \
            | self.env.ref('cap_l10n_ca_hr_payroll.hr_payroll_warning_ca_next_year') \
            | self.env.ref('cap_l10n_ca_hr_payroll.hr_payroll_warning_ca_hour_bank')
        cards = self.env['hr.payroll.warning'].get_payroll_dashboard_warning_cards(warnings.ids)
        by_name = {card['name']: card['warning_records'] for card in cards}
        self.assertIn(self.employee, by_name['Employees Without a Payroll Province'])
        self.assertIn(self.employee, by_name['Employees Without a Social Insurance Number'])

    def test_payrun_of_another_country(self):
        """Pay runs of a structure with no province (another localization, Odoo's demo data) are left alone."""
        other = self.env['hr.payroll.structure'].sudo().create({
            'name': 'Other', 'type_id': self.env['hr.payroll.structure.type'].sudo().create({'name': 'Other'}).id})
        run = self.env['hr.payslip.run'].create({
            'structure_id': other.id, 'company_id': self.env.company.id,
            'date_start': date(2026, 11, 1), 'date_end': date(2026, 11, 30)})
        self.assertFalse(run.cap_ca_schedule_pay)
        self.assertFalse(run.cap_ca_payment_date)

    def test_correct_a_monthly_payrun(self):
        self.version.sudo().schedule_pay = 'monthly'
        run = self._run(cap_ca_schedule_pay='monthly', date_start=date(2026, 11, 1), date_end=date(2026, 11, 30))
        run.action_open_payslips()
        run.action_validate()
        run.action_correct()
        correction = self.env['hr.payslip.run'].search([('id', '!=', run.id), ('structure_id', '=', self.structure.id)])
        self.assertEqual(correction.cap_ca_schedule_pay, 'monthly')

    def test_new_payment_date_recomputes_the_payslips(self):
        run = self._run(date_start=date(2026, 12, 13), date_end=date(2026, 12, 26))
        run.action_open_payslips()
        lines = run.slip_ids.line_ids
        run.cap_ca_payment_date = date(2027, 1, 4)
        self.assertEqual(run.slip_ids.paid_date, date(2027, 1, 4))
        self.assertTrue(run.slip_ids.line_ids and not (run.slip_ids.line_ids & lines), 'Lines computed again')

    def test_payslip_period_change_moves_the_payment_date(self):
        slip = self._slip()
        self.assertEqual(slip.paid_date, date(2026, 12, 3))
        slip.write({'date_from': date(2026, 12, 13), 'date_to': date(2026, 12, 26)})
        slip.compute_sheet()
        self.assertEqual(slip.paid_date, date(2026, 12, 31))

    def test_second_payslip_of_the_period_counts_the_first(self):
        """Two payslips of one period (a new version during the period): the yearly maximums of
        the second one count the first one."""
        first = self._slip()
        second_version = self.version.sudo().copy({'date_version': SUNDAY + timedelta(days=7)})
        second = self._generate_payslip(SUNDAY, SUNDAY + timedelta(days=13), version_id=second_version.id)
        ytd = second._cap_ca_totals()[0]
        self.assertAlmostEqual(ytd.get('GROSS', 0.0), first.line_ids.filtered(lambda l: l.code == 'GROSS').total, places=2)
        self.assertFalse(first._cap_ca_totals()[0].get('GROSS'), 'The first one does not count the second')

    def test_reset_legal_value_reloads_the_official_one(self):
        admin = self.env['hr.rule.parameter'].sudo()
        parameter = admin.search([('code', '=', 'cap_ca_qc_qpp_rate')])
        value = parameter.parameter_version_ids[-1:]
        value.parameter_value = '7.0'
        parameter.action_reset_rule_parameter()
        self.assertEqual(admin._get_parameter_from_code('cap_ca_qc_qpp_rate', date(2026, 6, 1)), 6.3)
