from odoo import api, fields, models


class DemoDataWizard(models.TransientModel):
    _inherit = 'demo.data.wizard'

    state_id = fields.Many2one(
        'res.country.state', string='State', compute='_compute_state_id', store=True, readonly=False,
        domain="[('country_id', '=', country_id)]",
        help='Province of the company created; Québec by default for Canada (Québec taxes).')

    @api.depends('country_id')
    def _compute_state_id(self):
        quebec = self.env.ref('base.state_ca_qc')
        for wizard in self:
            if wizard.state_id.country_id == wizard.country_id:
                continue
            wizard.state_id = quebec if wizard.country_id == quebec.country_id else False

    def create_company(self):
        return super(DemoDataWizard, self.with_context(cap_demo_company_state_id=self.state_id.id)).create_company()
