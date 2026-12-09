from odoo import fields, models
from odoo.tools.translate import html_translate


class HrRuleParameter(models.Model):
    _inherit = 'hr.rule.parameter'

    # The description gives the official source of each Canadian legal value: translatable, so a
    # French (CA) user reads it in French like the parameter's name.
    description = fields.Html(translate=html_translate)
