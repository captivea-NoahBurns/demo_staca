from datetime import date, datetime, timedelta

from odoo.tests import tagged

from .common import SUNDAY, CaPayrollCase

HOLIDAY = date(2026, 11, 23)  # a Monday of the period


class HourlyCase(CaPayrollCase):
    """Adds an hourly employee (25 $/h since 2026) and a timesheet project."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        admin_env = cls.env(su=True)
        cls.hourly = admin_env['hr.employee'].create({
            'name': 'Hourly Employee', 'company_id': cls.env.company.id,
            'resource_calendar_id': cls.resource_calendar.id,
            'structure_type_id': cls.structure.type_id.id,
            'contract_date_start': date(2026, 1, 1), 'date_version': date(2026, 1, 1),
            'wage_type': 'hourly', 'hourly_wage': 25.0, 'wage': 0.0,
            'schedule_pay': 'bi-weekly', 'cap_state_id': cls.quebec.id,
        })
        cls.project = admin_env['project.project'].create({'name': 'Internal', 'allow_timesheets': True})

    def _timesheets(self, employee, date_from, date_to, hours=8.0, skip=()):
        day = date_from
        while day <= date_to:
            if day.weekday() < 5 and day not in skip:
                self.env(su=True)['account.analytic.line'].create({
                    'name': 'Work', 'project_id': self.project.id, 'employee_id': employee.id,
                    'date': day, 'unit_amount': hours(day) if callable(hours) else hours})
            day += timedelta(days=1)

    def _hourly_slip(self):
        return self._generate_payslip(SUNDAY, SUNDAY + timedelta(days=13), employee_id=self.hourly.id,
                                      version_id=self.hourly.version_id.id)

    def _public_holiday(self, day, work_entry_type=None):
        self.env(su=True)['resource.calendar.leaves'].create(dict({
            'name': 'Holiday', 'company_id': self.env.company.id, 'calendar_id': False,
            'date_from': datetime.combine(day, datetime.min.time()) + timedelta(hours=5),
            'date_to': datetime.combine(day, datetime.max.time()) + timedelta(hours=5),
        }, **({'work_entry_type_id': work_entry_type.id} if work_entry_type else {})))


@tagged('post_install', '-at_install', 'cap_ca_payroll')
class TestHoursAndLeaves(HourlyCase):
    """Hourly pay from timesheets, overtime, holiday pay (1/20), paid sick days and vacation."""

    def test_hourly_employee_paid_from_timesheets_with_overtime(self):
        self._timesheets(self.hourly, SUNDAY, SUNDAY + timedelta(days=13),
                         hours=lambda day: 9.0 if day < SUNDAY + timedelta(days=7) else 8.0)
        slip = self._hourly_slip()
        worked = {wd.code: (wd.number_of_hours, wd.amount) for wd in slip.worked_days_line_ids}
        self.assertEqual(worked, {'002.00': (80.0, 2000.0), 'CAOT150': (5.0, 187.5)})
        overtime = slip.worked_days_line_ids.filtered(lambda wd: wd.code == 'CAOT150')
        self.assertEqual(overtime.name, 'Overtime (1.5x)', 'Overtime is not a partial day')
        lines = self._lines(slip)
        self.assertEqual((lines['BASIC'], lines['OT'], lines['GROSS']), (2000.0, 187.5, 2187.5))
        self.assertEqual(lines['VAC_ACC'], 87.5)  # 4 %: less than 3 years of service

    def test_hours_before_the_period_count_towards_the_weekly_threshold(self):
        # 32 h on Monday-Thursday before a period starting on Friday: the 10 h of that Friday
        # make 42 h in the week, 2 h of overtime
        friday = date(2026, 11, 20)
        self._timesheets(self.hourly, friday - timedelta(days=4), friday - timedelta(days=1))
        self._timesheets(self.hourly, friday, friday, hours=10.0)
        slip = self._generate_payslip(friday, friday + timedelta(days=13), employee_id=self.hourly.id,
                                      version_id=self.hourly.version_id.id)
        self.assertEqual(self._lines(slip)['OT'], 75.0)  # 2 h x 25 x 1.5

    def test_public_holiday_pays_one_twentieth_to_hourly_employees(self):
        self._public_holiday(HOLIDAY)
        # 4 complete weeks before the week of the holiday: 20 days x 8 h x 25 = 4,000 -> 200
        self._timesheets(self.hourly, date(2026, 10, 26), SUNDAY + timedelta(days=13), skip=(HOLIDAY,))
        lines = self._lines(self._hourly_slip())
        self.assertEqual((lines['BASIC'], lines['HOL']), (1800.0, 200.0))

    def test_holiday_created_before_the_module_is_paid_the_same(self):
        # Odoo's generic type, kept by the holidays loaded before the Canadian types existed
        self._public_holiday(HOLIDAY, self.env.ref('hr_work_entry.generic_work_entry_type_public_holiday'))
        self._timesheets(self.hourly, date(2026, 10, 26), SUNDAY + timedelta(days=13), skip=(HOLIDAY,))
        lines = self._lines(self._hourly_slip())
        self.assertEqual((lines['BASIC'], lines['HOL']), (1800.0, 200.0))

    def test_salaried_employee_keeps_the_salary_on_a_public_holiday(self):
        self._public_holiday(HOLIDAY)
        lines = self._lines(self._slip())
        self.assertEqual((lines['BASIC'], lines['HOL'], lines['GROSS']), (2007.69, 223.08, 2230.77))

    def test_paid_time_off_of_another_type_keeps_the_salary(self):
        other = self.env['hr.work.entry.type'].sudo().create({
            'name': 'Bereavement', 'code': 'CAPTEST', 'count_as': 'absence', 'time_off_selectable': True})
        self._generate_leave(self.employee, HOLIDAY, HOLIDAY, other)
        self.assertEqual(self._lines(self._slip())['GROSS'], 2230.77)

    def test_two_sick_days_paid_after_three_months(self):
        self._timesheets(self.hourly, date(2026, 10, 26), SUNDAY + timedelta(days=13),
                         skip=(date(2026, 11, 24), date(2026, 11, 25), date(2026, 11, 26)))
        sick = self.env.ref('cap_l10n_ca_hr_payroll.work_entry_type_sick')
        self._generate_leave(self.hourly, date(2026, 11, 24), date(2026, 11, 26), sick)
        slip = self._hourly_slip()
        sick_line = slip.line_ids.filtered(lambda line: line.code == 'SICK')
        self.assertEqual((sick_line.quantity, sick_line.total), (2.0, 400.0))  # the 3rd day is unpaid
        slip.action_payslip_done()
        self._generate_leave(self.hourly, date(2026, 12, 1), date(2026, 12, 1), sick)
        later = self._generate_payslip(date(2026, 11, 29), date(2026, 12, 12), employee_id=self.hourly.id,
                                       version_id=self.hourly.version_id.id)
        self.assertEqual(self._lines(later).get('SICK', 0.0), 0.0)  # both paid days used this year

    def test_vacation_is_paid_from_the_vacation_pay_accrued(self):
        january = self._slip(date_from=date(2026, 1, 4), validate=True)
        accrued = self._lines(january)['VAC_ACC']
        self.assertEqual(accrued, 133.85)  # 6 % after 3 years of service
        vacation = self.env.ref('cap_l10n_ca_hr_payroll.work_entry_type_vacation')
        self._generate_leave(self.employee, HOLIDAY, HOLIDAY, vacation)
        lines = self._lines(self._slip())
        # the day of vacation (223.08) is paid from the 133.85 accrued, the rest stays salary
        self.assertEqual((lines['VAC'], lines['BASIC'], lines['GROSS']), (133.85, 2096.92, 2230.77))

    def test_validation_does_not_flag_the_time_off_of_the_period_as_modified(self):
        vacation = self.env.ref('cap_l10n_ca_hr_payroll.work_entry_type_vacation')
        self._generate_leave(self.employee, HOLIDAY, HOLIDAY, vacation)
        leave = self.employee.sudo().leave_ids
        slip = self._slip(validate=True)
        self.env.flush_all()
        for delay, modified in ((timedelta(microseconds=500000), False), (timedelta(seconds=1), True)):
            # the validation writes the time off in the second of its validation time
            self.env.cr.execute('UPDATE hr_leave SET write_date = %s WHERE id = %s', (slip.done_date + delay, leave.id))
            self.env.invalidate_all()
            self.assertEqual(slip.has_wrong_leaves, modified)

    def test_input_description_in_the_language_of_the_user(self):
        self.env['res.lang'].sudo()._activate_lang('fr_CA')
        bonus = self.env.ref('cap_l10n_ca_hr_payroll.rule_qc_bonus')
        bonus.sudo().with_context(lang='fr_CA').name = 'Prime'
        Input = self.env['hr.payslip.input'].with_context(lang='fr_CA')
        line = Input.create({'payslip_id': self._slip().id, 'salary_rule_id': bonus.id, 'amount': 1000.0})
        self.assertEqual(line.name, 'Prime')
        bonus.sudo().input_name = 'Christmas bonus'  # a rule with its own input name keeps it
        self.assertEqual(Input.new({'salary_rule_id': bonus.id}).name, 'Christmas bonus')
