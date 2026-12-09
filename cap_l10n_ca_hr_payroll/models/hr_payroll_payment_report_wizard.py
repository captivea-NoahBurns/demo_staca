from odoo import api, models
from odoo.exceptions import UserError


class HrPayrollPaymentReportWizard(models.TransientModel):
    _inherit = 'hr.payroll.payment.report.wizard'

    @api.model
    def default_get(self, fields):
        res = super().default_get(fields)
        slips = self.env['hr.payslip'].browse(self.env.context.get('default_payslip_ids') or [])
        dates = set(slips._cap_ca_slips().mapped('paid_date'))
        if 'effective_date' in fields and len(dates) == 1 and None not in dates and False not in dates:
            res['effective_date'] = dates.pop()
        return res

    def _write_payment_date(self):
        # the payment date sets the year of the legal values and year-to-date totals of the payslips
        moved = self.payslip_ids._cap_ca_slips().filtered(
            lambda p: p.paid_date and p.paid_date.year != self.effective_date.year)
        if moved:
            raise UserError(self.env._(
                'These payslips were computed for a payment in %(year)s (legal values and year-to-date '
                'totals). Pay them in %(year)s, or set them back to draft and change the payment date '
                'of the pay run.', year=moved[0].paid_date.year))
        return super()._write_payment_date()
