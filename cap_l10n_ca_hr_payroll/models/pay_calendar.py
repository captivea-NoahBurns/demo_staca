"""Pay calendar: the pay periods of a year for a pay frequency, each with its payment date; a pay
run created from a period takes its dates and payment date."""
from datetime import date, timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import format_date

FIXED_LENGTH = {'weekly': 7, 'bi-weekly': 14}


def _schedule_pay_selection(model):
    return model.env['hr.payroll.structure.type']._get_selection_schedule_pay()


class CapCaPayPeriod(models.Model):
    _name = 'cap.ca.pay.period'
    _description = 'Pay Period'
    _order = 'date_start, schedule_pay, id'

    company_id = fields.Many2one('res.company', required=True, index=True, default=lambda self: self.env.company)
    schedule_pay = fields.Selection(_schedule_pay_selection, string='Pay Frequency', required=True)
    date_start = fields.Date(string='Start', required=True)
    date_end = fields.Date(string='End', required=True)
    payment_date = fields.Date(
        string='Payment Date', required=True,
        help='Day the employees are paid: the end of the period plus the payment delay of the company, '
             'moved back to the business day before when it falls on a weekend or a public holiday. '
             'It can be changed until the pay run of the period is created.')
    run_ids = fields.One2many('hr.payslip.run', 'cap_ca_period_id', string='Pay Runs')
    run_id = fields.Many2one('hr.payslip.run', string='Pay Run', compute='_compute_run', store=True)
    state = fields.Selection(
        [('planned', 'Planned'), ('open', 'In Progress'), ('paid', 'Paid')],
        string='Status', compute='_compute_run', store=True)

    _unique_period = models.Constraint(
        'unique(company_id, schedule_pay, date_start)',
        'A pay period of this frequency already starts that day in this company.')

    @api.depends('schedule_pay', 'date_start', 'date_end')
    @api.depends_context('lang')
    def _compute_display_name(self):
        frequencies = dict(self._fields['schedule_pay']._description_selection(self.env))
        for period in self:
            period.display_name = '%s: %s - %s' % (
                frequencies.get(period.schedule_pay, ''), format_date(self.env, period.date_start),
                format_date(self.env, period.date_end))

    @api.depends('run_ids.state')
    def _compute_run(self):
        for period in self:
            run = period.run_ids.filtered(lambda r: r.state != '04_cancel').sorted('id')[-1:]
            period.run_id = run
            period.state = ('paid' if run.state == '03_paid' else 'open') if run else 'planned'

    def write(self, vals):
        if 'payment_date' in vals and any(p.run_id.cap_ca_payment_date not in (False, fields.Date.to_date(vals['payment_date']))
                                          for p in self):
            raise UserError(self.env._('The payment date of a period is changed on its pay run once the pay run exists.'))
        return super().write(vals)

    @api.model
    def _cap_ca_starts(self, company, schedule_pay, year):
        """First days of the pay periods of ``schedule_pay`` paid in ``year`` (the payment date sets
        the payroll year). Weekly and bi-weekly periods follow the last pay period (or pay run) of
        the company at that frequency."""
        Payslip = self.env['hr.payslip']
        first, last = date(year - 1, 12, 1), date(year, 12, 31)
        anchor = False
        if schedule_pay in FIXED_LENGTH:
            # the periods already planned first: a pay run can be irregular (e.g. off-cycle)
            anchor = self.search([
                ('company_id', '=', company.id), ('schedule_pay', '=', schedule_pay),
            ], order='date_start desc', limit=1).date_start or self.env['hr.payslip.run'].search([
                ('company_id', '=', company.id), ('cap_ca_schedule_pay', '=', schedule_pay), ('state', '!=', '04_cancel'),
            ], order='date_start desc', limit=1).date_start
        if anchor:
            length = FIXED_LENGTH[schedule_pay]
            start = anchor + timedelta(days=length * ((first - anchor).days // length))
        else:
            start = Payslip._schedule_period_start(schedule_pay, first, 'CA')
        starts = []
        while start <= last:
            end = start + Payslip._schedule_timedelta(schedule_pay, start, 'CA')
            if company._cap_ca_payment_date(end).year == year:
                starts.append((start, end))
            start = end + timedelta(days=1)
        return starts

    @api.model
    def _cap_ca_generate(self, company, schedule_pay, year):
        """Create the missing pay periods of ``schedule_pay`` paid in ``year``; return all of them."""
        domain = [('company_id', '=', company.id), ('schedule_pay', '=', schedule_pay)]
        known = set(self.search(domain).mapped('date_start'))
        periods = self.create([{
            'company_id': company.id, 'schedule_pay': schedule_pay, 'date_start': start, 'date_end': end,
            'payment_date': company._cap_ca_payment_date(end),
        } for start, end in self._cap_ca_starts(company, schedule_pay, year) if start not in known])
        # link the pay runs already made for these periods
        runs = self.env['hr.payslip.run'].search([
            ('company_id', '=', company.id), ('cap_ca_schedule_pay', '=', schedule_pay),
            ('cap_ca_period_id', '=', False), ('state', '!=', '04_cancel'),
            ('date_start', 'in', periods.mapped('date_start'))])
        for run in runs:
            run.cap_ca_period_id = periods.filtered(lambda p: p.date_start == run.date_start)[:1]
        return self.search(domain + [('payment_date', '>=', date(year, 1, 1)), ('payment_date', '<=', date(year, 12, 31))])

    def action_cap_ca_create_run(self):
        """Open the pay run of the period, filled with its dates and payment date."""
        self.ensure_one()
        if self.run_id:
            raise UserError(self.env._('The pay period %s already has its pay run.', self.display_name))
        structure = self.env['hr.payroll.structure'].search([
            ('cap_state_id', 'in', self.company_id.cap_payroll_state_ids.ids)], limit=1)
        action = self.env['ir.actions.actions']._for_xml_id('hr_payroll.action_hr_payslip_run_create')
        action['context'] = {
            'dialog_size': 'medium', 'default_company_id': self.company_id.id,
            'default_structure_id': structure.id, 'default_cap_ca_schedule_pay': self.schedule_pay,
            'default_date_start': self.date_start, 'default_date_end': self.date_end,
            'default_cap_ca_payment_date': self.payment_date, 'default_cap_ca_period_id': self.id,
        }
        return action


class CapCaPayCalendarWizard(models.TransientModel):
    _name = 'cap.ca.pay.calendar.wizard'
    _description = 'Generate the Pay Calendar'

    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    schedule_pay = fields.Selection(_schedule_pay_selection, string='Pay Frequency', required=True, default='bi-weekly')
    year = fields.Integer(
        required=True,
        default=lambda self: fields.Date.context_today(self).year + (fields.Date.context_today(self).month >= 10),
        help='Payroll year: the periods whose payment date falls in it.')

    def action_generate(self):
        self.ensure_one()
        periods = self.env['cap.ca.pay.period']._cap_ca_generate(self.company_id, self.schedule_pay, self.year)
        action = self.env['ir.actions.actions']._for_xml_id('cap_l10n_ca_hr_payroll.action_pay_period')
        action['domain'] = [('id', 'in', periods.ids)]
        return action


class HrPayslipRun(models.Model):
    _inherit = 'hr.payslip.run'

    cap_ca_period_id = fields.Many2one(
        'cap.ca.pay.period', string='Pay Period', index='btree_not_null', ondelete='set null', copy=False,
        domain="[('company_id', '=', company_id), ('schedule_pay', '=', cap_ca_schedule_pay)]")

    @api.model_create_multi
    def create(self, vals_list):
        runs = super().create(vals_list)
        # a pay run made outside the calendar takes the period starting the same day, and its
        # payment date unless one was given
        for run, vals in zip(runs, vals_list):
            if run.cap_ca_period_id or not run.cap_ca_schedule_pay:
                continue
            period = self.env['cap.ca.pay.period'].search([
                ('company_id', '=', run.company_id.id), ('schedule_pay', '=', run.cap_ca_schedule_pay),
                ('date_start', '=', run.date_start), ('run_id', '=', False)], limit=1)
            if period:
                run.write({'cap_ca_period_id': period.id, 'cap_ca_payment_date': vals.get('cap_ca_payment_date') or period.payment_date})
        return runs

    def write(self, vals):
        res = super().write(vals)
        if vals.get('cap_ca_payment_date'):
            # the calendar shows the payment date of the pay run of the period
            for run in self:
                run.cap_ca_period_id.filtered(lambda p: p.run_id == run).payment_date = run.cap_ca_payment_date
        return res
