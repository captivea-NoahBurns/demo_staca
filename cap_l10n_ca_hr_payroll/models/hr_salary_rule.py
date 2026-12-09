from odoo import api, fields, models

# sections of the pay stub and of the payroll reports, by category code (and their parents)
SECTIONS = [
    ('earnings', 'Earnings'),
    ('benefits', 'Taxable Benefits'),
    ('deductions', 'Deductions'),
    ('employer', 'Employer Contributions'),
    ('totals', 'Gross and Net'),
    ('other', 'Other'),
]
SECTION_OF_CATEGORY = {'BASIC': 'earnings', 'ALW': 'earnings', 'BEN': 'benefits', 'DED': 'deductions',
                       'COMP': 'employer', 'GROSS': 'totals', 'NET': 'totals'}


class HrSalaryRule(models.Model):
    _inherit = 'hr.salary.rule'

    cap_ca_section = fields.Selection(
        SECTIONS, string='Report Section', compute='_compute_cap_ca_section', store=True,
        help='Section of the pay stub and of the payroll register the rule is shown in, from its '
             'category.')

    @api.depends('code', 'category_ids.code', 'category_ids.parent_id.code')
    def _compute_cap_ca_section(self):
        for rule in self:
            categories = rule.category_ids | rule.category_ids.parent_id
            codes = set(categories.mapped('code')) | {rule.code}
            rule.cap_ca_section = next(
                (section for code, section in SECTION_OF_CATEGORY.items() if code in codes), 'other')

    cap_taxable_federal = fields.Boolean(
        string='Federal Taxable', help='Counts in the federal taxable income (deductions reduce it).')
    cap_taxable_provincial = fields.Boolean(
        string='Provincial Taxable', help='Counts in the provincial taxable income (deductions reduce it).')
    cap_pensionable = fields.Boolean(
        string='Pensionable', help='Counts in the QPP / CPP pensionable earnings.')
    cap_insurable_ei = fields.Boolean(
        string='EI Insurable', help='Counts in the employment insurance insurable earnings.')
    cap_insurable_qpip = fields.Boolean(
        string='QPIP Insurable', help='Counts in the Québec parental insurance insurable earnings.')
    cap_non_periodic = fields.Boolean(
        string='Non-periodic Payment',
        help='Bonus, retroactive pay or other lump sum: taxed with the bonus method instead of '
             'as if paid every pay.')
    cap_vacation_base = fields.Boolean(
        string='Vacation Pay Base', help='Counts in the earnings that accrue vacation pay.')
    cap_t4_box = fields.Char(string='T4 Box', help='Box of the T4 slip where the amount is reported.')
    cap_rl1_box = fields.Char(string='RL-1 Box', help='Box of the RL-1 slip where the amount is reported.')
