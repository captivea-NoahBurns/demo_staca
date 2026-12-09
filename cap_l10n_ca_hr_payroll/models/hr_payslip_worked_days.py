from odoo import models


class HrPayslipWorkedDays(models.Model):
    _inherit = 'hr.payslip.worked_days'

    def _is_incomplete_day(self):
        # overtime is extra time on top of a day: never a partial day ("Custom Hours")
        return self.work_entry_type_id.cap_ca_pay_code not in ('OT', 'BANKED') and super()._is_incomplete_day()
