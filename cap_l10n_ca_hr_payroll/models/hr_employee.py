from stdnum.ca import sin

from odoo import api, fields, models
from odoo.exceptions import ValidationError


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    cap_sin = fields.Char(
        string='Social Insurance Number', groups='hr_payroll.group_hr_payroll_user', copy=False,
        help='9-digit number given by Service Canada. Printed on the T4 and RL-1 slips, never on the pay stub.')

    @api.constrains('cap_sin')
    def _check_cap_sin(self):
        for employee in self.filtered('cap_sin'):
            if not sin.is_valid(employee.cap_sin):
                raise ValidationError(self.env._('%s is not a valid social insurance number.', employee.cap_sin))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('cap_sin'):
                vals['cap_sin'] = sin.compact(vals['cap_sin'])
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('cap_sin'):
            vals['cap_sin'] = sin.compact(vals['cap_sin'])
        return super().write(vals)
