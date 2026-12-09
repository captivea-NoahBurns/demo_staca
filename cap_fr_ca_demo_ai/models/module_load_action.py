from odoo import models

from odoo.addons.cap_fr_ca_demo.hooks import LANG

from .demo_data import PAYROLL_ACTION

# First letter of a Canadian postal code -> province code (Canada Post)
POSTAL_PROVINCES = {
    'A': 'NL', 'B': 'NS', 'C': 'PE', 'E': 'NB', 'G': 'QC', 'H': 'QC', 'J': 'QC', 'K': 'ON',
    'L': 'ON', 'M': 'ON', 'N': 'ON', 'P': 'ON', 'R': 'MB', 'S': 'SK', 'T': 'AB', 'V': 'BC',
    'X': 'NT', 'Y': 'YT',
}


class ModuleLoadAction(models.Model):
    _inherit = 'module.load.action'

    def _partner_lang(self, country, overwrite=True):
        """Generated Canadian contacts of a Canadian demo in Québec French (Demo Data AI gives every
        French-speaking country's contacts fr_FR)."""
        if country == 'Canada' and self.demo_data_id.country_id.code == 'CA':
            if LANG in dict(self.env['res.lang'].get_installed()):
                return LANG
        return super()._partner_lang(country, overwrite=overwrite)

    def load_data(self):
        if self.name != PAYROLL_ACTION:
            return super().load_data()
        company = self.demo_data_id.company_id
        # cap_l10n_ca_hr_payroll is installed by this demo (_install_modules), not a dependency
        self.env['hr.payslip.run'].with_company(company)._cap_ca_seed_demo_payroll(company)

    def exec_action(self):
        result = super().exec_action()
        if self.demo_data_id.country_id.code == 'CA':
            self._cap_set_canadian_provinces()
        return result

    def _cap_set_canadian_provinces(self):
        """Demo Data AI matches the generated province by name ("Quebec") while the AI writes its
        code ("QC"): Canadian contacts end up without a province, and their quotations get the
        international fiscal position instead of the TPS + TVQ. Set it from the postal code
        (Québec when there is none)."""
        canada = self.env.ref('base.ca')
        states = {s.code: s for s in self.env['res.country.state'].search([('country_id', '=', canada.id)])}
        partners = self.env['res.partner'].with_context(active_test=False).search([
            ('country_id', '=', canada.id), ('state_id', '=', False), ('parent_id', '=', False),
        ])
        for partner in partners:
            code = POSTAL_PROVINCES.get((partner.zip or ' ')[0].upper(), 'QC')
            partner.state_id = states.get(code) or states['QC']
        return partners
