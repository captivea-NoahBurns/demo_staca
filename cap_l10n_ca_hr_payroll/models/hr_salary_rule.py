from odoo import fields, models


class HrSalaryRule(models.Model):
    _inherit = 'hr.salary.rule'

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
