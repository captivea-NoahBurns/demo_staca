from odoo import models


class HrPayslipInput(models.Model):
    _inherit = 'hr.payslip.input'

    def _compute_name(self):
        super()._compute_name()
        # The input name of a rule is stored once, in English: a Canadian input takes the rule
        # name in the user's language unless the rule has its own input name.
        for line in self.filtered(lambda i: i.salary_rule_id.struct_ids.cap_state_id):
            rule = line.salary_rule_id
            if line.name == rule.with_context(lang='en_US').name:
                line.name = rule.name
