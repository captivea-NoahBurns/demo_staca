import random
from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Domain

DEMO_MINIMUM_RATE = 18.0


class HrPayslipRun(models.Model):
    _inherit = 'hr.payslip.run'

    cap_state_id = fields.Many2one(related='structure_id.cap_state_id', string='Province')
    cap_ca_schedule_pay = fields.Selection(
        selection=lambda self: self.env['hr.payroll.structure.type']._get_selection_schedule_pay(),
        string='Pay Frequency', compute='_compute_cap_ca_schedule_pay', store=True, readonly=False,
        precompute=True,
        help='Only the employees paid at this frequency are added to the pay run. '
             'The period must be exactly one period of this frequency.')
    cap_ca_payment_date = fields.Date(
        string='Payment Date', compute='_compute_cap_ca_payment_date', store=True, readonly=False,
        precompute=True,
        help='Day the employees receive their pay. It sets the year of the legal values and of '
             'the year-to-date totals. By default: the end of the period plus the payment delay '
             'of the company, moved back before a weekend or a public holiday.')

    @api.depends('structure_id')
    def _compute_cap_ca_schedule_pay(self):
        for run in self:
            run.cap_ca_schedule_pay = run.structure_id.type_id.default_schedule_pay if run.structure_id.cap_state_id else False

    @api.depends('cap_ca_schedule_pay')
    def _compute_date_start(self):
        canadian = self.filtered('cap_ca_schedule_pay')
        super(HrPayslipRun, self - canadian)._compute_date_start()
        Payslip = self.env['hr.payslip']
        for run in canadian:
            last = self.search([
                ('id', '!=', run._origin.id or 0),
                ('structure_id', '=', run.structure_id.id),
                ('company_id', '=', run.company_id.id),
                ('cap_ca_schedule_pay', '=', run.cap_ca_schedule_pay),
                ('state', 'in', ['02_close', '03_paid']),
                ('slip_ids', 'any', [('is_refund_payslip', '=', False)]),
            ], order='date_end desc', limit=1)
            run.date_start = (last.date_end + relativedelta(days=1) if last else
                              Payslip._schedule_period_start(run.cap_ca_schedule_pay, fields.Date.context_today(run), 'CA'))

    @api.depends('cap_ca_schedule_pay')
    def _compute_date_end(self):
        canadian = self.filtered('cap_ca_schedule_pay')
        super(HrPayslipRun, self - canadian)._compute_date_end()
        for run in canadian:
            run.date_end = run.date_start and run.date_start + self.env['hr.payslip']._schedule_timedelta(
                run.cap_ca_schedule_pay, run.date_start, 'CA')

    @api.depends('date_end', 'company_id', 'cap_ca_schedule_pay')
    def _compute_cap_ca_payment_date(self):
        for run in self:
            run.cap_ca_payment_date = (run.company_id._cap_ca_payment_date(run.date_end)
                                       if run.cap_ca_schedule_pay and run.date_end else False)

    @api.constrains('date_start', 'date_end', 'cap_ca_schedule_pay')
    def _check_cap_ca_period(self):
        frequencies = dict(self._fields['cap_ca_schedule_pay']._description_selection(self.env))
        for run in self.filtered(lambda r: r.cap_ca_schedule_pay and r.date_start and r.date_end):
            date_end = run.date_start + self.env['hr.payslip']._schedule_timedelta(
                run.cap_ca_schedule_pay, run.date_start, 'CA')
            if run.date_end != date_end:
                raise ValidationError(self.env._(
                    'A pay run paid every %(frequency)s starting on %(start)s must end on %(end)s.',
                    frequency=frequencies[run.cap_ca_schedule_pay], start=run.date_start, end=date_end))

    def write(self, vals):
        res = super().write(vals)
        if vals.get('cap_ca_payment_date'):
            # the payment date sets the year of the legal values and year-to-date totals: recompute
            drafts = self.slip_ids.filtered(lambda p: p.state == 'draft')
            drafts.paid_date = vals['cap_ca_payment_date']
            drafts.filtered('line_ids').compute_sheet()
        return res

    def action_correct(self):
        # the correction pay run keeps the frequency (else the structure default, refused for its period)
        return super(HrPayslipRun, self.with_context(default_cap_ca_schedule_pay=self.cap_ca_schedule_pay)).action_correct()

    def _get_valid_versions_domain_payrun(self, date_start=None, date_end=None, structure_id=None, company_id=None, employee_type_ids=None):
        domain = super()._get_valid_versions_domain_payrun(date_start, date_end, structure_id, company_id, employee_type_ids)
        structure = self.env['hr.payroll.structure'].browse(structure_id) if structure_id else self.structure_id
        if not structure.cap_state_id:
            return domain
        # Employees of another province go to the pay run of their province. Those with no province
        # stay, so that the warnings block them instead of forgetting them.
        domain &= Domain('cap_state_id', 'in', [structure.cap_state_id.id, False])
        schedule = self.cap_ca_schedule_pay or self.env.context.get('cap_ca_schedule_pay')
        if schedule:
            domain &= Domain('schedule_pay', '=', schedule)
        return domain

    def action_payroll_hr_version_list_view_payrun(self, date_start=None, date_end=None, structure_id=None,
                                                   company_id=None, employee_type_ids=None):
        # The employee picker of a new pay run gets its period, not its frequency: the frequency is
        # the one of the period (a Canadian pay run is exactly one period of its frequency).
        run = self
        if self.env['hr.payroll.structure'].browse(structure_id).cap_state_id and date_start and date_end:
            start, end = fields.Date.to_date(date_start), fields.Date.to_date(date_end)
            Payslip = self.env['hr.payslip']
            schedule = next((s for s, _label in self._fields['cap_ca_schedule_pay']._description_selection(self.env)
                             if start + Payslip._schedule_timedelta(s, start, 'CA') == end), False)
            run = self.with_context(cap_ca_schedule_pay=schedule)
        return super(HrPayslipRun, run).action_payroll_hr_version_list_view_payrun(
            date_start, date_end, structure_id, company_id, employee_type_ids)

    @api.model
    def action_start_payrun_with_warnings(self, vals):
        return super(HrPayslipRun, self.with_context(cap_ca_schedule_pay=vals.get('cap_ca_schedule_pay'))
                     ).action_start_payrun_with_warnings(vals)

    def _get_start_payrun_warnings(self, versions, date_start, date_end):
        warnings = super()._get_start_payrun_warnings(versions, date_start, date_end)
        canadian = versions.filtered(lambda v: v.structure_type_id.country_id.code == 'CA')
        if not canadian:
            return warnings
        incomplete = canadian.employee_id.filtered(
            lambda e: not e.cap_sin or e.cap_state_id not in e.company_id.cap_payroll_state_ids)
        if incomplete:
            warnings.append({
                'title': self.env._('Employees to Complete'),
                'body': self.env._('Some employees have no social insurance number, or no province '
                                   'enabled in the payroll settings. Their payslips cannot be validated.'),
                'reviewLabel': self.env._('Complete Employees'),
                'reviewAction': {
                    'name': self.env._('Employees'),
                    'type': 'ir.actions.act_window',
                    'res_model': 'hr.employee',
                    'views': [(False, 'list'), (False, 'form')],
                    'domain': [('id', 'in', incomplete.ids)],
                },
            })
        hourly = canadian.filtered(lambda v: v.wage_type == 'hourly').employee_id
        # only counts the timesheets: payroll users may have no Timesheets access
        with_hours = self.env['account.analytic.line'].sudo()._read_group([
            ('employee_id', 'in', hourly.ids), ('project_id', '!=', False),
            ('date', '>=', date_start), ('date', '<=', date_end),
        ], ['employee_id'])
        without_hours = hourly - self.env['hr.employee'].union(*(employee for employee, in with_hours))
        if without_hours:
            warnings.append({
                'title': self.env._('Hourly Employees Without Hours'),
                'body': self.env._('%(employees)s recorded no timesheet in the period. '
                                   'They will be paid 0 hours.', employees=', '.join(without_hours.mapped('name'))),
                'reviewLabel': self.env._('Record Timesheets'),
                'reviewAction': {
                    'name': self.env._('Timesheets'),
                    'type': 'ir.actions.act_window',
                    'res_model': 'account.analytic.line',
                    'views': [(False, 'list')],
                    'domain': [('employee_id', 'in', hourly.ids), ('project_id', '!=', False)],
                    'context': {'search_default_week': 1},
                },
            })
        return warnings

    # -- approval -------------------------------------------------------------------------------
    def action_cap_ca_submit(self):
        """Ask the payroll officers of the company to validate the pay run."""
        activity_type = self.env.ref('cap_l10n_ca_hr_payroll.mail_activity_type_payrun_validation')
        # sudo: the members of the officer group, which an assistant cannot read
        officers = self.env.ref('hr_payroll.group_hr_payroll_officer').sudo().all_user_ids
        asked_users = self.env['res.users']
        for run in self:
            if run.state != '01_ready':
                raise UserError(self.env._('Only a computed pay run can be submitted for validation.'))
            users = officers.filtered(lambda u: run.company_id in u.company_ids and not u.share) - self.env.user
            asked = run.activity_ids.filtered(lambda a: a.activity_type_id == activity_type).user_id
            if to_ask := (users or self.env.user) - asked:
                for user in to_ask:
                    run.activity_schedule(activity_type_id=activity_type.id, user_id=user.id)
                run.message_post(body=self.env._('Submitted for validation.'))
                asked_users |= to_ask
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success' if asked_users else 'info',
                'message': (self.env._('Sent for validation to %s.', asked_users.mapped('name'))
                            if asked_users else self.env._('This pay run is already waiting for validation.')),
                'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'},
            },
        }

    def action_validate(self):
        res = super().action_validate()
        # the validation may stop on a wizard instead (e.g. data missing to compute a payslip)
        self.filtered(lambda run: run.state in ('02_close', '03_paid')).activity_feedback(
            ['cap_l10n_ca_hr_payroll.mail_activity_type_payrun_validation'])
        return res

    # -- demo data (cap_fr_ca_demo_ai) -----------------------------------------------------------
    @api.model
    def _cap_ca_seed_demo_payroll(self, company, today=None, nb_periods=3):
        """Payroll history for a generated demo company: every employee paid bi-weekly in Québec
        (salaried when they manage someone, hourly otherwise, from their hourly cost), timesheets
        for the hourly ones, and the last ``nb_periods`` pay runs: all validated and paid but the
        last one, computed, to validate during the demo. Up to two hourly employees bank their
        overtime in the hour bank."""
        today = today or fields.Date.context_today(self)
        quebec = self.env.ref('base.state_ca_qc')
        structure = self.env.ref('cap_l10n_ca_hr_payroll.structure_quebec')
        company.cap_payroll_state_ids |= quebec
        last_end = today - timedelta(days=(today.weekday() - 5) % 7)  # last Saturday
        periods = [(last_end - timedelta(days=14 * n + 13), last_end - timedelta(days=14 * n))
                   for n in reversed(range(nb_periods))]
        employees = self.env['hr.employee'].search([('company_id', '=', company.id)])
        for employee in employees:
            rate = max(employee.hourly_cost or 0.0, DEMO_MINIMUM_RATE)
            vals = {'structure_type_id': structure.type_id.id, 'schedule_pay': 'bi-weekly', 'cap_state_id': quebec.id}
            if employee.child_ids:
                vals.update(wage_type='monthly', wage=round(rate * 80, 2))
            else:
                vals.update(wage_type='hourly', hourly_wage=rate, wage=0.0)
            # the generated employees start the day they were created, after the history
            if not employee.contract_date_start or employee.contract_date_start > periods[0][0]:
                vals.update(contract_date_start=periods[0][0], date_version=periods[0][0])
            employee.write(vals)
        hourly = employees.filtered(lambda e: e.wage_type == 'hourly')
        seasonal = hourly[:min(2, len(hourly) - 1)]  # keep at least one paid overtime
        if seasonal and (config := company._get_payroll_config(periods[0][0])):
            config.cap_ca_hour_bank = True
            seasonal.cap_overtime_choice = 'bank'
        self._cap_ca_seed_timesheets(company, hourly, periods[0][0], periods[-1][1], seasonal)
        runs = self.browse()
        for date_start, date_end in periods:
            run = self.with_company(company).create({
                'structure_id': structure.id, 'company_id': company.id,
                'date_start': date_start, 'date_end': date_end, 'cap_ca_schedule_pay': 'bi-weekly',
            })
            run.action_open_payslips()
            if date_end != periods[-1][1]:
                run.action_validate()
                run.action_paid()
            runs |= run
        return runs

    @api.model
    def _cap_ca_seed_timesheets(self, company, employees, date_from, date_to, seasonal):
        """Weekday timesheets for the employees without any in the period: 8 h a day, and one week
        out of two a few longer days, so some payslips show overtime; the ``seasonal`` employees
        work 9.5 h a day (47.5 h a week)."""
        Line = self.env['account.analytic.line'].with_company(company)
        busy = Line.search([('employee_id', 'in', employees.ids), ('project_id', '!=', False),
                            ('date', '>=', date_from), ('date', '<=', date_to)]).employee_id
        Project = self.env['project.project'].with_company(company)
        project = Project.search([('company_id', '=', company.id), ('allow_timesheets', '=', True)], limit=1) \
            or Project.create({'name': self.env._('Internal'), 'company_id': company.id, 'allow_timesheets': True})
        vals = []
        for employee in employees - busy:
            rnd = random.Random(employee.id)
            parity = rnd.randint(0, 1)  # which weeks are longer for this employee
            day = date_from
            while day <= date_to:
                if day.weekday() < 5:
                    if employee in seasonal:
                        hours = 9.5
                    else:
                        hours = 8 + (rnd.choice([0, 0, 1, 1.5, 2]) if day.isocalendar()[1] % 2 == parity else 0)
                    vals.append({'name': self.env._('Worked hours'), 'project_id': project.id,
                                 'employee_id': employee.id, 'date': day, 'unit_amount': hours,
                                 'company_id': company.id})
                day += timedelta(days=1)
        return Line.create(vals)
