from odoo import api, fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    cap_payroll_state_ids = fields.Many2many(related='company_id.cap_payroll_state_ids', readonly=False)
    cap_available_payroll_state_ids = fields.Many2many(related='company_id.cap_available_payroll_state_ids')
    cap_cra_payroll_account = fields.Char(related='company_id.cap_cra_payroll_account', readonly=False)
    cap_qc_rq_identification = fields.Char(related='company_id.cap_qc_rq_identification', readonly=False)
    cap_qc_rq_file = fields.Char(related='company_id.cap_qc_rq_file', readonly=False)
    cap_qc_cnesst_number = fields.Char(related='company_id.cap_qc_cnesst_number', readonly=False)
    cap_qc_cnesst_rate = fields.Float(related='company_id.cap_qc_cnesst_rate', readonly=False)
    cap_payroll_quebec = fields.Boolean(string='Québec Payroll', compute='_compute_cap_payroll_quebec')

    @api.depends('cap_payroll_state_ids')
    def _compute_cap_payroll_quebec(self):
        quebec = self.env.ref('base.state_ca_qc')
        for settings in self:
            settings.cap_payroll_quebec = quebec in settings.cap_payroll_state_ids
