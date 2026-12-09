from odoo import fields, models
from odoo.tools import convert_file

DATA_FILE = 'data/hr_work_entry_type_data.xml'


class HrWorkEntryType(models.Model):
    _inherit = 'hr.work.entry.type'

    cap_ca_pay_code = fields.Selection(
        [('OT', 'Overtime'), ('BANKED', 'Overtime Banked'), ('BANK', 'Hour Bank Time Off'),
         ('HOL', 'Public Holiday'), ('VAC', 'Vacation'), ('SICK', 'Sick Leave')],
        string='Canadian Payroll Use',
        help='How the Canadian payroll pays this type. Overtime: at its rate. Public holiday: '
             '1/20 of the wages of the 4 weeks before (hourly employees). Vacation: from the '
             'vacation pay accrued. Sick leave: the paid sick days of the province. Overtime '
             'banked: added to the hour bank, not paid. Hour bank time off: paid hours.')

    def _get_data_files_to_update(self):
        return super()._get_data_files_to_update() + [('cap_l10n_ca_hr_payroll', [DATA_FILE])]

    def _update_payroll_related_fields(self, country_code=False):
        res = super()._update_payroll_related_fields(country_code)
        if country_code == 'CA':
            # Odoo reloads the files of the l10n_ca* modules only
            convert_file(self.env, 'cap_l10n_ca_hr_payroll', DATA_FILE, {})
        return res
