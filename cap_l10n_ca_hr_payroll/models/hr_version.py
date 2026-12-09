import math
from datetime import date

from odoo import api, fields, models

PAYROLL_USER = 'hr_payroll.group_hr_payroll_user'


class HrVersion(models.Model):
    _inherit = 'hr.version'

    # A new version (e.g. a raise) is a copy of the previous one: it must not join the pay runs of
    # the previous one, which would give the employee a second payslip for the period.
    payslip_run_ids = fields.Many2many(copy=False)

    cap_state_id = fields.Many2one(
        'res.country.state', string='Province of Employment', groups=PAYROLL_USER, tracking=True,
        compute='_compute_cap_state_id', store=True, readonly=False,
        domain="[('id', 'in', company_cap_payroll_state_ids)]",
        help='Province whose income tax and contributions apply (usually the province of the '
             'work address). Only the provinces enabled in the payroll settings can be chosen.')
    cap_state_code = fields.Char(related='cap_state_id.code', groups=PAYROLL_USER)
    company_cap_payroll_state_ids = fields.Many2many(
        related='company_id.cap_payroll_state_ids', groups=PAYROLL_USER)
    cap_federal_claim = fields.Monetary(
        string='Federal Claim (TD1)', groups=PAYROLL_USER, tracking=True,
        help='Total claim amount of the federal TD1 form. Leave empty to use the basic personal '
             'amount of the year.')
    cap_provincial_claim = fields.Monetary(
        string='Provincial Claim', groups=PAYROLL_USER, tracking=True,
        help='Total claim amount of the provincial form (Québec: TP-1015.3-V). Leave empty to use '
             'the basic personal amount of the year.')
    cap_claim_year = fields.Integer(
        string='Claim Forms Year', groups=PAYROLL_USER, tracking=True,
        help='Year of the forms the claim amounts come from, filled when they are entered. In a '
             'later year, the claim amounts are indexed until new forms are received.')
    cap_no_claim = fields.Boolean(
        string='No Personal Amounts', groups=PAYROLL_USER, tracking=True,
        help='The employee claims their personal amounts with another employer (claim code 0): '
             'tax is withheld from the first dollar.')
    cap_extra_tax_federal = fields.Monetary(
        string='Additional Federal Tax per Pay', groups=PAYROLL_USER, tracking=True,
        help='Extra federal tax the employee asked to withhold on each pay (TD1).')
    cap_extra_tax_provincial = fields.Monetary(
        string='Additional Provincial Tax per Pay', groups=PAYROLL_USER, tracking=True,
        help='Extra provincial tax the employee asked to withhold on each pay '
             '(Québec: TP-1015.3-V).')
    cap_exempt_pension = fields.Boolean(
        string='Exempt from QPP / CPP', groups=PAYROLL_USER, tracking=True,
        help='No pension plan contribution, employee or employer (e.g. disability pension).')
    cap_exempt_ei = fields.Boolean(
        string='Exempt from EI', groups=PAYROLL_USER, tracking=True,
        help='No employment insurance premium, employee or employer (e.g. a related person).')
    cap_exempt_qpip = fields.Boolean(
        string='Exempt from QPIP', groups=PAYROLL_USER, tracking=True,
        help='No Québec parental insurance premium, employee or employer.')

    cap_vacation_rate = fields.Float(
        string='Vacation Pay Rate (%)', groups=PAYROLL_USER, tracking=True,
        help='Share of the earnings accrued as vacation pay on each pay. Leave empty to use the '
             'legal minimum of the province by years of service (Québec: 4 %, 6 % after 3 years).')

    cap_overtime_choice = fields.Selection(
        [('pay', 'Pay it'), ('bank', 'Bank it'), ('split', 'Bank part of it')],
        string='Overtime', default='pay', groups=PAYROLL_USER, tracking=True,
        help='What the employee chose for their overtime when the company offers an hour bank: '
             'paid at 1.5, or banked as paid time off (1.5 h per overtime hour in Québec).')
    cap_bank_percent = fields.Float(
        string='Share Banked (%)', default=50.0, groups=PAYROLL_USER, tracking=True,
        help='Share of the overtime banked when the employee banks part of it.')

    _check_cap_claims = models.Constraint(
        'CHECK(cap_federal_claim >= 0 AND cap_provincial_claim >= 0 '
        'AND cap_extra_tax_federal >= 0 AND cap_extra_tax_provincial >= 0 '
        'AND cap_vacation_rate >= 0 AND cap_vacation_rate <= 100 '
        'AND cap_bank_percent >= 0 AND cap_bank_percent <= 100)',
        'Claim amounts and additional taxes cannot be negative, and a rate is between 0 and 100.',
    )

    @api.depends('address_id.state_id', 'company_id.cap_payroll_state_ids')
    def _compute_cap_state_id(self):
        for version in self.filtered(lambda v: not v.cap_state_id):
            state = version.address_id.state_id or version.company_id.state_id
            if state in version.company_id.cap_payroll_state_ids:
                version.cap_state_id = state

    @api.model_create_multi
    def create(self, vals_list):
        year = fields.Date.context_today(self).year
        for vals in vals_list:
            if (vals.get('cap_federal_claim') or vals.get('cap_provincial_claim')) and not vals.get('cap_claim_year'):
                vals['cap_claim_year'] = year
        versions = super().create(vals_list)
        # a version starting during a computed draft payslip (e.g. a raise): pay each version its days
        for version in versions.filtered('employee_id'):
            # sudo: HR officers create versions without payroll access
            self.env['hr.payslip'].sudo().search([
                ('employee_id', '=', version.employee_id.id), ('state', '=', 'draft'), ('edited', '=', False),
                ('date_from', '<', version.date_version), ('date_to', '>=', version.date_version),
            ])._cap_ca_slips().filtered('line_ids').action_refresh_from_work_entries()
        return versions

    def write(self, vals):
        if {'cap_federal_claim', 'cap_provincial_claim'} & vals.keys() and 'cap_claim_year' not in vals:
            vals = dict(vals, cap_claim_year=fields.Date.context_today(self).year)
        return super().write(vals)

    def _get_missing_payrun_by_version(self):
        # a Canadian pay run takes only the employees paid at its pay frequency
        result = {}
        for version, payruns in super()._get_missing_payrun_by_version().items():
            payruns = payruns.filtered(lambda r: r.cap_ca_schedule_pay in (False, version.schedule_pay))
            if payruns:
                result[version] = payruns
        return result

    def _cap_ca_structure(self):
        """Salary structure of the province of employment, for the version's structure type."""
        self.ensure_one()
        if not self.cap_state_id:
            return self.env['hr.payroll.structure']
        return self.env['hr.payroll.structure'].search([
            ('type_id', '=', self.structure_type_id.id),
            ('cap_state_id', '=', self.cap_state_id.id),
        ], limit=1)

    def _cap_ca_claims(self, payslip):
        """``(federal, provincial)`` claim amounts for the year of ``payslip``: the amounts of the
        forms, indexed when they come from an earlier year (to the dollar), or the basic personal
        amounts. The federal one is None when it is the basic personal amount, which depends on
        the income (BPAF)."""
        self.ensure_one()
        if self.cap_no_claim:
            return 0.0, 0.0
        year = payslip._get_ytd_reference_date().year

        def indexed(amount, prefix):
            if not self.cap_claim_year or self.cap_claim_year >= year:
                return amount
            factor = 1.0
            for indexed_year in range(self.cap_claim_year + 1, year + 1):
                rate = self.env['hr.rule.parameter']._get_parameter_from_code(
                    prefix + 'indexation', date(indexed_year, 1, 1), raise_if_not_found=False)
                factor *= 1 + (rate or 0.0) / 100.0
            return float(math.floor(amount * factor + 0.5))

        province = payslip._cap_ca_prefix()
        federal = indexed(self.cap_federal_claim, 'cap_ca_') if self.cap_federal_claim else None
        provincial = indexed(self.cap_provincial_claim, province) if self.cap_provincial_claim \
            else payslip._rule_parameter(province + 'personal_amount')
        return federal, provincial
