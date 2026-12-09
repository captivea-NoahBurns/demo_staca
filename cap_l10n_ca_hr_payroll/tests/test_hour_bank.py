from datetime import date, timedelta

from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import SUNDAY
from .test_hours_and_leaves import HourlyCase


@tagged('post_install', '-at_install', 'cap_ca_payroll')
class TestHourBank(HourlyCase):
    """Overtime banked as time off (LNT s. 55): 45 h then 40 h worked, 5 h of overtime."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.config = cls.env.company.sudo()._get_payroll_config()
        cls.config.cap_ca_hour_bank = True
        cls.hourly.version_id.sudo().cap_overtime_choice = 'bank'

    def _overtime_slip(self):
        self._timesheets(self.hourly, SUNDAY, SUNDAY + timedelta(days=13),
                         hours=lambda day: 9.0 if day < SUNDAY + timedelta(days=7) else 8.0)
        return self._hourly_slip()

    def _deposits(self):
        return self.env(su=True)['hr.leave.allocation'].search([
            ('employee_id', '=', self.hourly.id),
            ('work_entry_type_id', '=', self.env.ref('cap_l10n_ca_hr_payroll.work_entry_type_hour_bank').id)])

    def test_banked_overtime_is_deposited_when_the_payslip_is_validated(self):
        slip = self._overtime_slip()
        self.assertEqual(self._lines(slip).get('OT', 0.0), 0.0)
        self.assertFalse(self._deposits())  # nothing before validation
        slip.action_payslip_done()
        deposit = self._deposits()
        self.assertEqual((deposit.number_of_hours, deposit.state, deposit.sudo().cap_ca_hourly_rate), (7.5, 'validate', 25.0))
        self.assertEqual(deposit.date_to, SUNDAY + timedelta(days=364))  # 12 months

    def test_split_and_cap(self):
        self.hourly.version_id.sudo().write({'cap_overtime_choice': 'split', 'cap_bank_percent': 40.0})
        self.assertEqual(self._lines(self._overtime_slip())['OT'], 112.5)  # 3 h of 5 paid
        self.config.cap_ca_hour_bank_max_hours = 1.5  # room for 1 h of overtime
        slip = self._hourly_slip()
        self.assertEqual(self._lines(slip)['OT'], 150.0)  # 4 h paid
        slip.action_payslip_done()
        self.assertEqual(self._deposits().number_of_hours, 1.5)

    def test_bank_off_pays_all_overtime(self):
        self.config.cap_ca_hour_bank = False
        self.assertEqual(self._lines(self._overtime_slip())['OT'], 187.5)

    def test_hours_left_are_paid_when_the_deposit_ends(self):
        self._overtime_slip().action_payslip_done()
        later = self._generate_payslip(date(2027, 11, 21), date(2027, 12, 4), employee_id=self.hourly.id,
                                       version_id=self.hourly.version_id.id)
        exp = later.line_ids.filtered(lambda line: line.code == 'BANK_EXP')
        self.assertEqual((exp.quantity, exp.total), (7.5, 187.5))  # at the rate when worked
        later.action_payslip_done()
        self.assertEqual(self._deposits().cap_ca_payout_payslip_id, later)

    def test_cancelling_the_payslip_takes_the_deposit_back(self):
        slip = self._overtime_slip()
        slip.action_payslip_done()
        slip.action_payslip_cancel()
        self.assertEqual(self._deposits().state, 'refuse')

    def test_reset_to_draft_and_validate_again_deposits_once(self):
        slip = self._overtime_slip()
        slip.action_payslip_done()
        slip.action_payslip_draft()
        self.assertEqual(self._deposits().mapped('state'), ['refuse'])
        slip.compute_sheet()
        slip.action_payslip_done()
        self.assertEqual(self._deposits().filtered(lambda d: d.state == 'validate').number_of_hours, 7.5)

    def test_refund_takes_the_deposit_back(self):
        slip = self._overtime_slip()
        slip.action_payslip_done()
        refund = slip._action_refund_payslips()
        self.assertEqual(refund.state, 'validated')
        self.assertEqual(self._deposits().mapped('state'), ['refuse'], 'No deposit by the refund, the original one taken back')

    def test_cancelling_the_refund_gives_the_deposit_back(self):
        slip = self._overtime_slip()
        slip.action_payslip_done()
        slip._action_refund_payslips().action_payslip_cancel()
        self.assertEqual(self._deposits().filtered(lambda d: d.state == 'validate').number_of_hours, 7.5)

    def test_draft_stub_of_the_last_pay_shows_an_empty_bank(self):
        self._overtime_slip().action_payslip_done()
        self.config.cap_ca_hour_bank_payout_departure = True
        self.hourly.version_id.sudo().contract_date_end = SUNDAY + timedelta(days=27)
        last = self._generate_payslip(SUNDAY + timedelta(days=14), SUNDAY + timedelta(days=27),
                                      employee_id=self.hourly.id, version_id=self.hourly.version_id.id)
        self.assertEqual(last.line_ids.filtered(lambda line: line.code == 'BANK_EXP').quantity, 7.5)
        self.assertEqual(last._cap_ca_stub()['hour_bank']['balance'], 0.0, 'Paid out on this pay')

    def test_expired_hours_are_paid_out_once(self):
        self._overtime_slip().action_payslip_done()
        first, second = (self._generate_payslip(start, start + timedelta(days=13), employee_id=self.hourly.id,
                                                version_id=self.hourly.version_id.id)
                         for start in (date(2027, 11, 21), date(2027, 12, 5)))
        self.assertEqual([s.line_ids.filtered(lambda line: line.code == 'BANK_EXP').quantity for s in (first, second)],
                         [7.5, 7.5])  # both computed before any is validated
        first.action_payslip_done()
        with self.assertRaises(UserError):
            second.action_payslip_done()
        second.compute_sheet()
        self.assertEqual(self._lines(second).get('BANK_EXP', 0.0), 0.0)
        second.action_payslip_done()

    def test_balances_and_deposits(self):
        self._overtime_slip().action_payslip_done()
        Balance = self.env['cap.ca.hour.bank.balance']
        action = Balance.action_cap_ca_open(today=date(2026, 12, 1))
        balance = Balance.search(action['domain'])
        self.assertEqual((balance.employee_id, balance.deposit_count, balance.hours, balance.value, balance.expiring_hours),
                         (self.hourly, 1, 7.5, 187.5, 0.0))
        self.config.cap_ca_hour_bank_max_hours = 10.0
        soon = Balance.search(Balance.action_cap_ca_open(today=date(2027, 11, 1))['domain'])
        self.assertEqual((soon.expiring_hours, soon.cap_hours, soon.cap_percent), (7.5, 10.0, 75.0))
        deposits = self.env['hr.leave.allocation'].search(balance.action_cap_ca_open_deposits()['domain'])
        self.assertEqual(deposits, self._deposits())
        self.assertEqual((deposits.cap_ca_remaining_hours, deposits.cap_ca_remaining_value), (7.5, 187.5))
        # an opening balance entered by hand counts everywhere, at the current rate
        opening = self.env(su=True)['hr.leave.allocation'].create({
            'name': 'Opening balance', 'employee_id': self.hourly.id,
            'work_entry_type_id': self.env.ref('cap_l10n_ca_hr_payroll.work_entry_type_hour_bank').id,
            'number_of_days': 2.5, 'date_from': date(2026, 11, 1), 'date_to': date(2027, 10, 31)})
        opening.action_approve()
        balance = Balance.search(Balance.action_cap_ca_open(today=date(2026, 12, 1))['domain'])
        self.assertEqual((balance.deposit_count, balance.hours, balance.value), (2, 27.5, 687.5))
        deposits = self.env['hr.leave.allocation'].search(balance.action_cap_ca_open_deposits()['domain'])
        self.assertEqual(deposits, self._deposits() | opening)
        self.assertEqual(sum(deposits.mapped('cap_ca_remaining_hours')), 27.5)

    def test_stub_shows_the_hour_bank(self):
        slip = self._overtime_slip()
        self.assertEqual(slip._cap_ca_stub()['hour_bank']['balance'], 7.5, 'A draft shows the balance after this pay')
        slip.action_payslip_done()
        stub = slip._cap_ca_stub()
        self.assertEqual(stub['hour_bank']['banked'], 7.5)
        self.assertEqual(stub['hour_bank']['balance'], 7.5)
