from odoo import fields, models


class HrPayrollStructure(models.Model):
    _inherit = 'hr.payroll.structure'

    cap_state_id = fields.Many2one(
        'res.country.state', string='Canadian Province', index='btree_not_null',
        domain="[('country_id.code', '=', 'CA')]",
        help='Province whose employees are paid with this structure. A province can be enabled '
             'in the payroll settings once a structure exists for it.')
