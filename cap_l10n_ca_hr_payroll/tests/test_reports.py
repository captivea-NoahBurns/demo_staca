import ast
import io
from datetime import date, timedelta

import openpyxl

from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, tagged

from odoo.addons.mail.tests.common import mail_new_test_user

from .common import SUNDAY, CaPayrollCase

NEXT = SUNDAY + timedelta(days=14)


class ReportCase(CaPayrollCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.assistant = mail_new_test_user(
            cls.env, login='cap_payroll_assistant', company_id=cls.env.company.id,
            groups='base.group_user,hr_payroll.group_hr_payroll_user')
        cls.hr_officer = mail_new_test_user(
            cls.env, login='cap_hr_officer', company_id=cls.env.company.id,
            groups='base.group_user,hr.group_hr_user')

    def _run(self, date_start=SUNDAY):
        run = self.env['hr.payslip.run'].create({
            'structure_id': self.structure.id, 'company_id': self.env.company.id,
            'date_start': date_start, 'date_end': date_start + timedelta(days=13)})
        run.action_open_payslips()
        run.slip_ids.compute_sheet()
        return run


@tagged('post_install', '-at_install', 'cap_ca_payroll')
class TestReports(ReportCase):

    def test_pay_stub_sections_and_year_to_date(self):
        self._slip(validate=True)
        slip = self._slip(date_from=NEXT, validate=True)
        stub = slip._cap_ca_stub()
        sections = {section['key']: {line['code']: line for line in section['lines']} for section in stub['sections']}
        self.assertEqual(list(sections), ['earnings', 'deductions', 'employer'])
        basic = sections['earnings']['BASIC']
        self.assertEqual((basic['total'], basic['ytd']), (2230.77, 4461.54))
        fed = sections['deductions']['FED_TAX']
        self.assertGreater(fed['total'], 0.0, 'Deductions are shown as positive amounts')
        self.assertEqual(fed['ytd'], round(2 * fed['total'], 2))
        self.assertEqual(stub['gross'], (2230.77, 4461.54))
        self.assertAlmostEqual(stub['net'][0], slip.net_wage, places=2)
        self.assertAlmostEqual(stub['gross'][0] - stub['deductions'][0], stub['net'][0], places=2)
        self.assertEqual(stub['vacation']['accrued'][1], round(2 * stub['vacation']['accrued'][0], 2))

        html = self.env['ir.actions.report']._render_qweb_html('hr_payroll.action_report_payslip', slip.ids)[0].decode()
        self.assertIn('o_cap_ca_stub_lines', html)
        self.assertIn('Year to Date', html)
        self.assertNotIn('id="payslip_lines_table"', html, 'The Canadian sections replace the native lines table')
        self.assertNotIn('Additional Information', html, 'The vacation box replaces the extra information')

    def test_register_of_a_pay_run(self):
        self.env = self.env(user=self.assistant)
        run = self._run()
        cancelled = self._slip(date_from=SUNDAY)
        cancelled.sudo().write({'payslip_run_id': run.id})
        cancelled.sudo().action_payslip_cancel()
        register = run._cap_ca_register()
        keys = [column['key'] for column in register['columns']]
        self.assertEqual(keys[0], 'BASIC')
        self.assertLess(keys.index('_earnings'), keys.index('FED_TAX'))
        self.assertEqual(keys[-1], '_net')
        self.assertEqual(len(register['rows']), len(run.slip_ids) - 1, 'Cancelled payslips are left out')
        slips = run.slip_ids - cancelled
        self.assertAlmostEqual(register['totals']['_net'], sum(slips.mapped('net_wage')), places=2)
        self.assertAlmostEqual(register['totals']['_earnings'] - register['totals']['_deductions'],
                               register['totals']['_net'], places=2)

        html = self.env['ir.actions.report']._render_qweb_html(
            'cap_l10n_ca_hr_payroll.action_report_payroll_register', run.ids)[0].decode()
        self.assertIn(self.employee.name, html)

        sheet = openpyxl.load_workbook(io.BytesIO(run._cap_ca_register_xlsx())).active
        headers = [cell.value for cell in sheet[6]]
        self.assertEqual(headers[:3], ['Employee', 'Payslip', 'Basic Salary'])
        self.assertEqual(sheet.cell(7, 1).value, self.employee.name)
        self.assertAlmostEqual(sheet.cell(7, len(headers)).value, slips.filtered(
            lambda s: s.employee_id == self.employee).net_wage, places=2)

    def test_payroll_lines_for_the_pivots(self):
        slip = self._slip(validate=True)
        lines = {line.code: line for line in slip.line_ids}
        self.assertEqual((lines['BASIC'].cap_ca_section, lines['FED_TAX'].cap_ca_section,
                          lines['QPP_ER'].cap_ca_section, lines['NET'].cap_ca_section),
                         ('earnings', 'deductions', 'employer', 'totals'))
        self.assertEqual(lines['FED_TAX'].cap_ca_amount, -lines['FED_TAX'].total)
        self.assertEqual(lines['BASIC'].cap_ca_paid_date, slip.paid_date)
        domain = ast.literal_eval(self.env.ref('cap_l10n_ca_hr_payroll.action_payroll_register').sudo().domain)
        found = self.env['hr.payslip.line'].search(domain + [('slip_id', '=', slip.id)])
        self.assertIn('FED_TAX', found.mapped('code'))
        self.assertNotIn('VAC_BAL', found.mapped('code'))

    def test_compare_with_the_previous_pay_run(self):
        self.env = self.env(user=self.assistant)
        first = self._run()
        first.slip_ids.with_user(self.officer).action_payslip_done()
        self.version.sudo().wage = 2500.0
        second = self._run(NEXT)
        comparison = self.env['cap.ca.payrun.comparison'].browse(second.action_cap_ca_compare()['res_id'])
        self.assertEqual(comparison.run_a_id, first)
        self.assertEqual(comparison.display_name, '%s → %s' % (first.name, second.name))
        basic = comparison.line_ids.filtered(lambda line: line.employee_id == self.employee and line.code == 'BASIC')
        self.assertEqual((basic.amount_a, basic.amount_b, basic.difference), (2230.77, 2500.0, 269.23))
        self.assertEqual(basic.difference_percent, 12.1)
        self.assertNotIn('VAC_BAL', comparison.line_ids.mapped('code'))
        comparison.run_b_id = first
        self.assertFalse(comparison.line_ids, 'Only the differences by default')
        comparison.only_differences = False
        self.assertTrue(comparison.line_ids)

    def test_reports_need_a_payroll_group(self):
        run = self._run()
        with self.assertRaises(AccessError):
            run.with_user(self.hr_officer).action_cap_ca_compare()
        with self.assertRaises(AccessError):
            self.env['cap.ca.hour.bank.balance'].with_user(self.hr_officer).action_cap_ca_open()
        with self.assertRaises(AccessError):
            self.env['cap.ca.pay.period'].with_user(self.hr_officer).search([])


@tagged('post_install', '-at_install', 'cap_ca_payroll')
class TestPayCalendar(ReportCase):

    def setUp(self):
        super().setUp()
        self.env = self.env(user=self.assistant)
        self.Period = self.env['cap.ca.pay.period']

    def _generate(self, year=2027):
        wizard = self.env['cap.ca.pay.calendar.wizard'].create({'schedule_pay': 'bi-weekly', 'year': year})
        return self.Period.search(wizard.action_generate()['domain'])

    def test_generate_a_year(self):
        self._run()  # bi-weekly periods follow the last pay run: 15 November 2026
        periods = self._generate()
        self.assertEqual(len(periods), 26)
        self.assertEqual((periods[0].date_start, periods[0].date_end), (date(2026, 12, 27), date(2027, 1, 9)))
        self.assertEqual(periods[0].payment_date, date(2027, 1, 14))
        self.assertTrue(all(p.date_start == q.date_end + timedelta(days=1) for q, p in zip(periods, periods[1:])))
        self.assertTrue(all(p.payment_date.year == 2027 for p in periods))
        self.assertEqual(self._generate(), periods, 'Generating again adds nothing')

    def test_pay_run_from_a_period(self):
        self._run()
        period = self._generate(2026).filtered(lambda p: p.date_start == NEXT)
        period.payment_date = date(2026, 12, 16)
        action = period.action_cap_ca_create_run()
        self.assertEqual(action['res_model'], 'hr.payslip.run')
        context = {key[8:]: value for key, value in action['context'].items() if key.startswith('default_')}
        run = self.env['hr.payslip.run'].create(context)
        self.assertEqual((run.cap_ca_period_id, run.date_start, run.cap_ca_payment_date), (period, NEXT, date(2026, 12, 16)))
        self.assertEqual((period.run_id, period.state), (run, 'open'))
        with self.assertRaises(UserError):
            period.payment_date = date(2026, 12, 15)
        with self.assertRaises(UserError):
            period.action_cap_ca_create_run()

    def test_pay_run_made_outside_the_calendar_takes_its_period(self):
        self._run()
        period = self._generate(2026).filtered(lambda p: p.date_start == NEXT)
        period.payment_date = date(2026, 12, 16)
        run = self._run(NEXT)
        self.assertEqual((run.cap_ca_period_id, run.cap_ca_payment_date), (period, date(2026, 12, 16)))
        run.cap_ca_payment_date = date(2026, 12, 15)
        self.assertEqual(period.payment_date, date(2026, 12, 15), 'The calendar follows the pay run')
        run.slip_ids.sudo().action_payslip_cancel()
        self.assertEqual(run.state, '04_cancel')
        self.assertEqual(period.state, 'planned', 'A cancelled pay run frees its period')
        again = self._run(NEXT)
        self.assertEqual((again.cap_ca_period_id, period.run_id), (period, again), 'The new pay run takes the period')


@tagged('post_install', '-at_install', 'cap_ca_payroll')
class TestRegisterDownload(ReportCase, HttpCase):

    def test_download_the_register(self):
        run = self._run()
        url = '/cap_l10n_ca_hr_payroll/register/%s.xlsx' % run.id
        self.authenticate('cap_payroll_assistant', 'cap_payroll_assistant')
        response = self.url_open(url)
        self.assertEqual(response.status_code, 200)
        self.assertIn('spreadsheetml', response.headers['Content-Type'])
        self.authenticate('cap_hr_officer', 'cap_hr_officer')
        with self.assertLogs('odoo.http', 'WARNING'):  # the refused access is logged
            self.assertEqual(self.url_open(url).status_code, 403)
