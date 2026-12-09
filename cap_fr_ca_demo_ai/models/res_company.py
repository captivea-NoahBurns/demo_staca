from odoo import api, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    @api.model_create_multi
    def create(self, vals_list):
        # the province chosen on Demo Data AI's company wizard (which does not set one itself)
        state_id = self.env.context.get('cap_demo_company_state_id')
        if state_id:
            for vals in vals_list:
                vals.setdefault('state_id', state_id)
        return super().create(vals_list)
