from datetime import UTC
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta

from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    cap_payroll_state_ids = fields.Many2many(
        'res.country.state', 'cap_company_payroll_state_rel', 'company_id', 'state_id',
        string='Payroll Provinces',
        domain="[('country_id.code', '=', 'CA'), ('id', 'in', cap_available_payroll_state_ids)]",
        help='Provinces where the company employs people.')
    cap_available_payroll_state_ids = fields.Many2many(
        'res.country.state', string='Available Payroll Provinces',
        compute='_compute_cap_available_payroll_state_ids')
    cap_cra_payroll_account = fields.Char(
        string='CRA Payroll Account (RP)', help='Business number and payroll program account, '
        'e.g. 123456789RP0001.')
    cap_qc_rq_identification = fields.Char(
        string='Revenu Québec Identification Number', help='10-digit identification number.')
    cap_qc_rq_file = fields.Char(
        string='Revenu Québec File Number', help='File number of the source deductions (RS).')
    cap_qc_cnesst_number = fields.Char(string='CNESST Number')
    cap_qc_cnesst_rate = fields.Float(
        string='CNESST Rate (%)', digits=(6, 4),
        help='Contribution rate of the company per 100 $ of insurable payroll.')

    _check_cap_qc_cnesst_rate = models.Constraint(
        'CHECK(cap_qc_cnesst_rate >= 0 AND cap_qc_cnesst_rate < 100)',
        'The CNESST rate must be between 0 and 100.',
    )

    def _compute_cap_available_payroll_state_ids(self):
        states = self.env['hr.payroll.structure'].sudo().search([('cap_state_id', '!=', False)]).cap_state_id
        self.cap_available_payroll_state_ids = states

    def _cap_ca_payment_date(self, period_end, tz=None):
        """Payment date of a period ending on ``period_end``: the payment delay of the company
        later, moved back to the previous working day from a weekend or a public holiday."""
        self.ensure_one()
        day = period_end + relativedelta(days=self._get_payroll_config(period_end).cap_ca_payment_delay)
        tz = ZoneInfo(tz or self.partner_id.tz or 'UTC')
        holidays = self.env['resource.calendar.leaves'].sudo().search([
            ('resource_id', '=', False), ('company_id', 'in', (False, self.id)),
            ('calendar_id', 'in', (False, self.resource_calendar_id.id)),
            ('date_from', '<=', fields.Datetime.to_datetime(day) + relativedelta(days=2)),
            ('date_to', '>=', fields.Datetime.to_datetime(day) - relativedelta(days=10))])
        holiday_days = set()
        for leave in holidays:
            first = leave.date_from.replace(tzinfo=UTC).astimezone(tz).date()
            last = leave.date_to.replace(tzinfo=UTC).astimezone(tz).date()
            holiday_days.update(first + relativedelta(days=n) for n in range((last - first).days + 1))
        while day.weekday() >= 5 or day in holiday_days:
            day -= relativedelta(days=1)
        return day
