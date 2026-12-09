from odoo import fields, models


class PayrollConfigSettings(models.Model):
    _inherit = 'payroll.config.settings'

    cap_ca_payment_delay = fields.Integer(
        string='Payment Delay (days)', default=5,
        help='Days between the end of a pay period and the payment date. A payment date on a '
             'weekend or a public holiday moves to the working day before. The year of the '
             'payment date sets the legal values and the year-to-date totals.')
    cap_ca_hour_bank = fields.Boolean(
        string='Hour Bank', help='Employees can bank their overtime as paid time off instead of '
                                 'being paid for it (Québec: LNT s. 55).')
    cap_ca_hour_bank_max_hours = fields.Float(
        string='Hour Bank Cap (h)', help='Most hours an employee may have in the hour bank: the '
                                         'overtime beyond it is paid. 0: no cap.')
    cap_ca_hour_bank_payout_year_end = fields.Boolean(
        string='Pay Out at Year End', help="The year's last payslip pays the hours left in the bank.")
    cap_ca_hour_bank_payout_departure = fields.Boolean(
        string='Pay Out at Departure', default=True,
        help='The payslip of the period the employee leaves in pays the hours left in the bank.')

    _check_cap_ca_values = models.Constraint(
        'CHECK(cap_ca_payment_delay >= 0 AND cap_ca_hour_bank_max_hours >= 0)',
        'The payment delay and the hour bank cap cannot be negative.',
    )
