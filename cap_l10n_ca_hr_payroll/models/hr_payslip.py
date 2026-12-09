import math
from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import models
from odoo.exceptions import UserError
from odoo.fields import Domain
from odoo.tools import convert_file, float_round

from . import cap_ca_tax as tax

# Payroll data reloaded by Odoo's payroll data update (the time types: see hr_work_entry_type.py)
DATA_FILES = [
    'data/hr_salary_rule_category_data.xml',
    'data/hr_payroll_structure_type_data.xml',
    'data/hr_payroll_structure_data.xml',
    'data/hr_rule_parameters_data.xml',
    'data/hr_salary_rule_data.xml',
]


class HrPayslip(models.Model):
    _inherit = 'hr.payslip'

    # -- structure, payment date and year to date -----------------------------------------------
    def _compute_struct_id(self):
        for slip in self.filtered(lambda p: not p.struct_id and p.version_id.cap_state_id):
            slip.struct_id = slip.version_id._cap_ca_structure()
        super()._compute_struct_id()

    def _cap_ca_slips(self):
        return self.filtered(lambda p: p.struct_id.cap_state_id)

    def _cap_ca_payment_date(self, period_end):
        self.ensure_one()
        return self.company_id._cap_ca_payment_date(period_end, self.employee_id.sudo().tz)

    def _cap_ca_set_paid_date(self):
        """The payment date of the pay run, else the one of the period end. It sets the year of the
        legal values and of the year-to-date totals."""
        for run, slips in self._cap_ca_slips().grouped('payslip_run_id').items():
            if run.cap_ca_payment_date:
                slips.filtered(lambda p: p.paid_date != run.cap_ca_payment_date).paid_date = run.cap_ca_payment_date
                continue
            for payslip in slips.filtered(lambda p: not p.paid_date):
                payslip.paid_date = payslip._cap_ca_payment_date(payslip.date_to)

    def write(self, vals):
        res = super().write(vals)
        if 'date_to' in vals and 'paid_date' not in vals:
            # a new period of a payslip on its own: its payment date follows at the next compute
            self._cap_ca_slips().filtered(lambda p: p.state == 'draft' and not p.payslip_run_id).paid_date = False
        return res

    def compute_sheet(self):
        self.filtered(lambda p: p.state == 'draft')._cap_ca_set_paid_date()
        return super().compute_sheet()

    def action_payslip_done(self):
        slips = self._cap_ca_slips().filtered(lambda p: p.state == 'draft')
        slips._cap_ca_set_paid_date()
        # A refund undoes what its payslip did in the hour bank. Done before the validation, which
        # prints the pay stubs (with the hour bank balance) of small batches right away.
        slips.filtered('is_refund_payslip').origin_payslip_id._cap_ca_cancel_hour_bank()
        slips.filtered(lambda p: not p.is_refund_payslip)._cap_ca_post_hour_bank()
        return super().action_payslip_done()

    def action_payslip_draft(self):
        posted = self._cap_ca_slips().filtered(lambda p: p.state in ('validated', 'paid'))
        posted.filtered(lambda p: not p.is_refund_payslip)._cap_ca_cancel_hour_bank()
        posted.filtered('is_refund_payslip').origin_payslip_id._cap_ca_post_hour_bank()
        return super().action_payslip_draft()

    def action_payslip_cancel(self):
        posted = self._cap_ca_slips().filtered(lambda p: p.state in ('validated', 'paid'))
        res = super().action_payslip_cancel()
        cancelled = posted.filtered(lambda p: p.state == 'cancel')
        cancelled.filtered(lambda p: not p.is_refund_payslip)._cap_ca_cancel_hour_bank()
        cancelled.filtered('is_refund_payslip').origin_payslip_id._cap_ca_post_hour_bank()
        return res

    def _compute_has_wrong_leaves(self):
        super()._compute_has_wrong_leaves()
        # Odoo stores the validation time without its microseconds, then flags the time off of the
        # period with a write time in the same second: no change made after the validation.
        for slip in self._cap_ca_slips().filtered('has_wrong_leaves'):
            slip.has_wrong_leaves = any(
                leave.write_date.replace(microsecond=0) > slip.done_date
                for leave in slip.employee_id.leave_ids
                if leave.date_from.date() <= slip.date_to and leave.date_to.date() >= slip.date_from)

    def _get_ytd_reference_date(self):
        self.ensure_one()
        if self.struct_id.cap_state_id and self.paid_date:
            return self.paid_date
        return super()._get_ytd_reference_date()

    def _get_ytd_date_field(self):
        if self and all(payslip.struct_id.cap_state_id for payslip in self):
            return 'paid_date'
        return super()._get_ytd_date_field()

    def _get_data_files_to_update(self):
        return super()._get_data_files_to_update() + [('cap_l10n_ca_hr_payroll', DATA_FILES)]

    def _update_payroll_data(self, country_code=False):
        res = super()._update_payroll_data(country_code)
        if country_code == 'CA':
            # Odoo reloads the files of the l10n_ca* modules only (e.g. "Reset" of a legal value)
            for file in DATA_FILES:
                convert_file(self.env, 'cap_l10n_ca_hr_payroll', file, {})
        return res

    def _get_localdict(self, work_entries=None):
        localdict = super()._get_localdict(work_entries)
        if self.struct_id.cap_state_id:
            reference = self._get_ytd_reference_date()
            localdict['cap_ytd'], localdict['cap_ytd_qty'] = self._cap_ca_totals(reference.replace(month=1, day=1))
            localdict['cap_balance'] = self._cap_ca_totals()[0]
        return localdict

    def _cap_ca_totals(self, date_from=None):
        """``({code: total}, {code: quantity})`` of the employee's validated or paid payslips in
        this company paid up to this one (this payslip excluded), from ``date_from``: with the
        start of the year, what the yearly maximums are measured against."""
        self.ensure_one()
        posted = Domain([('slip_id.state', 'in', ('validated', 'paid')),
                         ('slip_id.paid_date', '<=', self._get_ytd_reference_date())])
        if date_from:
            posted &= Domain('slip_id.paid_date', '>=', date_from)
        domain = Domain([
            ('slip_id.employee_id', '=', self.employee_id.id),
            ('slip_id.company_id', '=', self.company_id.id),
            ('slip_id', '!=', self._origin.id or 0),
        ]) & (posted | self._cap_ca_earlier_slips_domain('slip_id.'))
        # sudo: the totals of the employee's other payslips, whatever the user's payslip rules
        groups = self.env['hr.payslip.line'].sudo()._read_group(domain, ['code'], ['total:sum', 'quantity:sum'])
        return {code: total for code, total, _qty in groups}, {code: qty for code, _total, qty in groups}

    def _cap_ca_earlier_slips_domain(self, prefix=''):
        """Draft payslips of the employee for the same period computed before this one (Odoo
        computes them by version start, e.g. after a raise during the period): they count in the
        yearly maximums of this one."""
        return Domain([
            (prefix + 'employee_id', '=', self.employee_id.id),
            (prefix + 'state', '=', 'draft'),
            (prefix + 'is_refund_payslip', '=', False),
            (prefix + 'date_from', '=', self.date_from),
            (prefix + 'date_to', '=', self.date_to),
            (prefix + 'version_id.date_version', '<', self.version_id.date_version),
        ])

    # -- parameters ---------------------------------------------------------------------------
    def _cap_ca_prefix(self):
        """Code prefix of the legal values of the payslip's province, e.g. ``cap_ca_qc_``."""
        self.ensure_one()
        state = self.struct_id.cap_state_id
        if not state:
            raise UserError(self.env._('The salary structure %s is not linked to a Canadian province.',
                                       self.struct_id.display_name))
        return 'cap_ca_%s_' % state.code.lower()

    def _cap_ca_param(self, name, province=False):
        return self._rule_parameter((self._cap_ca_prefix() if province else 'cap_ca_') + name)

    def _cap_ca_is_quebec(self):
        return self.struct_id.cap_state_id.code == 'QC'

    def _cap_ca_periods(self):
        """Pay periods of the year of the employee's pay schedule (52, 26, 24 or 12)."""
        self.ensure_one()
        return self.version_id._get_salary_costs_factor()

    # -- earnings bases -----------------------------------------------------------------------
    def _cap_ca_flagged_rules(self, base, periodic=None):
        """Rules of the structure counting in ``base``. ``periodic``: True for the regular pay
        only, False for the non-periodic payments only."""
        field = 'cap_' + base
        return self.struct_id.rule_ids.filtered(
            lambda r: r[field] and (periodic is None or periodic != r.cap_non_periodic))

    def _cap_ca_earnings(self, localdict, base, periodic=None):
        """Earnings of this pay counting in ``base``: deductions (negative lines) reduce them."""
        rules = localdict['result_rules']
        return round(sum(rules[r.code]['total'] for r in self._cap_ca_flagged_rules(base, periodic)), 2)

    def _cap_ca_ytd_earnings(self, localdict, base, periodic=None):
        ytd = localdict['cap_ytd']
        return sum(ytd.get(r.code, 0.0) for r in self._cap_ca_flagged_rules(base, periodic))

    def _cap_ca_withheld(self, localdict, code):
        """Amount withheld by the deduction ``code`` on this pay, as a positive number."""
        return -localdict['result_rules'][code]['total']

    # -- contributions ------------------------------------------------------------------------
    def _cap_ca_capped(self, localdict, amount, rate, maximum_earnings, code):
        """``amount`` within what is left of the yearly maximum contribution (rate x
        ``maximum_earnings``) once the payslips of the year withheld ``code``."""
        room = maximum_earnings * rate / 100.0 - abs(localdict['cap_ytd'].get(code, 0.0))
        # a third decimal of 5 or more rounds the cent up (CRA T4127, chapter 1)
        return float_round(max(min(amount, room), 0.0), 2, rounding_method='HALF-UP')

    def _cap_ca_pension_due(self):
        """QPP / CPP are due from the month after the 18th birthday, unless exempt."""
        self.ensure_one()
        if self.version_id.cap_exempt_pension:
            return False
        birthday = self.employee_id.sudo().birthday
        if not birthday:
            return True
        start = (birthday + relativedelta(years=18)).replace(day=1) + relativedelta(months=1)
        return self._get_ytd_reference_date() >= start

    def _cap_ca_pension_rates(self):
        """(total rate, base rate) of the province's pension plan (QPP in Québec, else CPP)."""
        if self._cap_ca_is_quebec():
            return self._cap_ca_param('qpp_rate', True), self._cap_ca_param('qpp_base_rate', True)
        return self._cap_ca_param('cpp_rate'), self._cap_ca_param('cpp_base_rate')

    def _cap_ca_pension_code(self):
        return 'QPP' if self._cap_ca_is_quebec() else 'CPP'

    def _cap_ca_pension(self, localdict):
        """QPP / CPP base and first additional contribution of the pay."""
        earnings = self._cap_ca_earnings(localdict, 'pensionable')
        periods = self._cap_ca_periods()
        if not self._cap_ca_pension_due() or not periods or earnings <= 0:
            return 0.0
        rate, base_rate = self._cap_ca_pension_rates()
        exemption = self._cap_ca_param('pension_exemption')
        amount = tax.pension_amount(earnings, rate, base_rate, exemption, periods,
                                    split=not self._cap_ca_is_quebec())
        return self._cap_ca_capped(localdict, amount, rate, self._cap_ca_param('ympe') - exemption,
                                   self._cap_ca_pension_code())

    def _cap_ca_pension2(self, localdict):
        """QPP2 / CPP2: the part of the year's pensionable earnings between the two ceilings that
        this pay adds."""
        if not self._cap_ca_pension_due():
            return 0.0
        code = self._cap_ca_pension_code() + '2'
        rate = self._cap_ca_param('qpp2_rate', True) if self._cap_ca_is_quebec() else self._cap_ca_param('cpp2_rate')
        ympe, yampe = self._cap_ca_param('ympe'), self._cap_ca_param('yampe')
        before = self._cap_ca_ytd_earnings(localdict, 'pensionable')
        above = min(before + self._cap_ca_earnings(localdict, 'pensionable'), yampe) - max(before, ympe)
        return self._cap_ca_capped(localdict, max(above, 0.0) * rate / 100.0, rate, yampe - ympe, code)

    def _cap_ca_ei_rate(self):
        return self._cap_ca_param('ei_rate', True) if self._cap_ca_is_quebec() else self._cap_ca_param('ei_rate')

    def _cap_ca_premium(self, localdict, base, rate, maximum, code, exempt):
        earnings = self._cap_ca_earnings(localdict, base)
        if exempt or earnings <= 0:
            return 0.0
        return self._cap_ca_capped(localdict, earnings * rate / 100.0, rate, maximum, code)

    def _cap_ca_ei(self, localdict):
        return self._cap_ca_premium(localdict, 'insurable_ei', self._cap_ca_ei_rate(),
                                    self._cap_ca_param('ei_max'), 'EI', self.version_id.cap_exempt_ei)

    def _cap_ca_ei_employer(self, localdict):
        return float_round(self._cap_ca_withheld(localdict, 'EI') * self._cap_ca_param('ei_employer_factor'), 2,
                           rounding_method='HALF-UP')

    def _cap_ca_qpip(self, localdict, employer=False):
        rate = self._cap_ca_param('qpip_employer_rate' if employer else 'qpip_rate', True)
        return self._cap_ca_premium(localdict, 'insurable_qpip', rate, self._cap_ca_param('qpip_max', True),
                                    'QPIP_ER' if employer else 'QPIP', self.version_id.cap_exempt_qpip)

    # -- income tax ---------------------------------------------------------------------------
    def _cap_ca_credits(self, localdict, bonus=False):
        """Yearly amounts giving the pension, EI and QPIP credits (K2): the regular pay's base
        contribution and premiums x the periods, plus with ``bonus`` those withheld on this pay's
        non-periodic payments, up to their yearly maximums."""
        quebec = self._cap_ca_is_quebec()
        periods = self._cap_ca_periods()
        total, base_rate = self._cap_ca_pension_rates()
        exemption, ympe = self._cap_ca_param('pension_exemption'), self._cap_ca_param('ympe')
        ei_rate, ei_max = self._cap_ca_ei_rate(), self._cap_ca_param('ei_max')
        # the contribution of the regular pay is the one on its earnings alone (PDOC); the rest
        # was withheld on the non-periodic payments
        withheld = self._cap_ca_withheld(localdict, self._cap_ca_pension_code())
        regular = min(tax.pension_amount(
            self._cap_ca_earnings(localdict, 'pensionable', periodic=True), total, base_rate,
            exemption, periods, not quebec), withheld)
        on_bonus = withheld - regular if bonus else 0.0
        pension = min((periods * regular + on_bonus) * base_rate / total if total else 0.0,
                      base_rate / 100.0 * (ympe - exemption))
        insurable = self._cap_ca_earnings(localdict, 'insurable_ei')
        ei_share = self._cap_ca_earnings(localdict, 'insurable_ei', periodic=True) / insurable if insurable else 0.0
        ei_pay = self._cap_ca_withheld(localdict, 'EI')
        ei = min(periods * ei_pay * ei_share + (ei_pay * (1 - ei_share) if bonus else 0.0),
                 ei_max * ei_rate / 100.0)
        # once the yearly maximum is reached (this pay included), the credit is the one of the
        # maximum for the rest of the year, not the nothing withheld (T4127, K2)
        ytd = localdict['cap_ytd']
        pension_max = base_rate / 100.0 * (ympe - exemption)
        if abs(ytd.get(self._cap_ca_pension_code(), 0.0)) + withheld >= total / 100.0 * (ympe - exemption) - 0.005:
            pension = pension_max
        if abs(ytd.get('EI', 0.0)) + ei_pay >= ei_max * ei_rate / 100.0 - 0.005:
            ei = ei_max * ei_rate / 100.0
        qpip = 0.0
        if quebec:
            qpip_rate, qpip_max = self._cap_ca_param('qpip_rate', True), self._cap_ca_param('qpip_max', True)
            insurable = self._cap_ca_earnings(localdict, 'insurable_qpip', periodic=True) * periods
            if bonus:
                insurable += self._cap_ca_earnings(localdict, 'insurable_qpip', periodic=False)
            qpip = min(insurable * qpip_rate / 100.0, qpip_max * qpip_rate / 100.0)
        return pension, ei, qpip

    def _cap_ca_enhanced_deduction(self, localdict):
        """F5: the first and second additional pension contributions of the pay (deducted from
        the income), split between the regular pay (F5A) and the non-periodic payments (F5B) by
        their pensionable earnings."""
        total, base_rate = self._cap_ca_pension_rates()
        code = self._cap_ca_pension_code()
        f5 = self._cap_ca_withheld(localdict, code) * ((total - base_rate) / total if total else 0.0) \
            + self._cap_ca_withheld(localdict, code + '2')
        pensionable = self._cap_ca_earnings(localdict, 'pensionable')
        regular = self._cap_ca_earnings(localdict, 'pensionable', periodic=True) / pensionable if pensionable else 1.0
        return f5 * regular, f5 * (1 - regular)

    def _cap_ca_incomes(self, localdict, base):
        """Yearly taxable income of the regular pay (A), and with the non-periodic payments of the
        year before (A_without) and of this pay (A_with)."""
        f5a, f5b = self._cap_ca_enhanced_deduction(localdict)
        regular = max(self._cap_ca_periods() * (self._cap_ca_earnings(localdict, base, periodic=True) - f5a), 0.0)
        before = max(self._cap_ca_ytd_earnings(localdict, base, periodic=False), 0.0)
        now = max(self._cap_ca_earnings(localdict, base, periodic=False) - f5b, 0.0)
        return regular, regular + before, regular + before + now

    def _cap_ca_federal_annual(self, localdict, income, bonus=False):
        """Yearly federal tax (T3 = R x A - K - K1 - K2 - K4), less the Québec abatement for an
        employee in Québec."""
        if income <= 0:
            return 0.0
        brackets = self._cap_ca_param('federal_brackets')
        rate = tax.lowest_rate(brackets)
        claim = self.version_id._cap_ca_claims(self)[0]
        if claim is None:
            bpaf = self._cap_ca_param('federal_personal_amount')
            claim = tax.federal_personal_amount(brackets, bpaf['max'], bpaf['min'], income)
        k2 = rate * sum(self._cap_ca_credits(localdict, bonus))
        k4 = min(rate * income, rate * self._cap_ca_param('canada_employment_amount'))
        t3 = max(tax.table_tax(brackets, income) - rate * claim - k2 - k4, 0.0)
        if self._cap_ca_is_quebec():
            return t3 * (1 - self._cap_ca_param('abatement', True) / 100.0)
        return t3

    def _cap_ca_federal_tax(self, localdict):
        """Federal income tax of the pay (CRA T4127 option 1, bonus method)."""
        periods = self._cap_ca_periods()
        regular, without, with_payment = self._cap_ca_incomes(localdict, 'taxable_federal')
        if not periods or with_payment <= 0:
            return 0.0
        bonus = with_payment > without
        # the tax of the regular pay and the tax of the bonus are each rounded to the cent
        amount = round(self._cap_ca_federal_annual(localdict, regular) / periods + 1e-9, 2) \
            + round(self._cap_ca_federal_annual(localdict, with_payment, bonus)
                    - self._cap_ca_federal_annual(localdict, without) + 1e-9, 2)
        return round(amount + (self.version_id.cap_extra_tax_federal or 0.0), 2)

    def _cap_ca_quebec_tax(self, localdict):
        """Québec income tax of the pay, Revenu Québec TP-1015.F: section 2.1.1 for the regular
        pay, 2.1.2 method 2 for the non-periodic payments."""
        periods = self._cap_ca_periods()
        if not periods:
            return 0.0
        param = lambda name: self._cap_ca_param(name, True)  # noqa: E731
        brackets = param('brackets')
        csa, csb = (round(amount, 2) for amount in self._cap_ca_enhanced_deduction(localdict))
        # D: gross salary of the regular pay, before deductions such as the RRSP
        rules = localdict['result_rules']
        gross = sum(rules[r.code]['total'] for r in self._cap_ca_flagged_rules('taxable_provincial', periodic=True)
                    if rules[r.code]['total'] > 0)
        worker = round(min(param('worker_deduction_rate') / 100.0 * gross,
                           param('worker_deduction_max') / periods), 2)  # H
        income = max(periods * (self._cap_ca_earnings(localdict, 'taxable_provincial', periodic=True)
                                - worker - csa), 0.0)  # I
        claim = math.floor(self.version_id._cap_ca_claims(self)[1] + 0.5)  # E
        rate, constant = tax.rate_and_constant(brackets, income)  # T, K
        amount = max(rate * income - constant - tax.lowest_rate(brackets) * claim, 0.0) / periods
        lump = self._cap_ca_earnings(localdict, 'taxable_provincial', periodic=False)  # B2
        if lump > 0:
            before = max(self._cap_ca_ytd_earnings(localdict, 'taxable_provincial', periodic=False), 0.0)  # B1
            if periods * gross + before + lump <= param('lump_sum_threshold'):
                amount += param('lump_sum_rate') / 100.0 * lump
            else:  # T x (B2 - CSB), T at I + B1 + B2 - CSB
                amount += tax.marginal_rate(brackets, income + before + lump - csb) * max(lump - csb, 0.0)
        return round(max(amount, 0.0) + (self.version_id.cap_extra_tax_provincial or 0.0), 2)

    # -- hours, holidays, sick days and vacation ----------------------------------------------
    def _cap_ca_timesheet_hours(self, date_from, date_to):
        """``{day: hours}`` of the employee's timesheets, without the ones Time Off writes."""
        self.ensure_one()
        groups = self.env['account.analytic.line'].sudo()._read_group([
            ('employee_id', '=', self.employee_id.id), ('project_id', '!=', False),
            ('holiday_id', '=', False), ('global_leave_id', '=', False),
            ('date', '>=', date_from), ('date', '<=', date_to),
        ], ['date:day'], ['unit_amount:sum'])
        return dict(groups)

    def _cap_ca_overtime_split(self, date_from, date_to):
        """``{day: (regular, overtime)}`` of the timesheets from ``date_from`` to ``date_to``: the
        hours past the weekly threshold of the province, in each week (Monday to Sunday), are
        overtime. The days of the first week before ``date_from`` count towards the threshold."""
        week_start = date_from - timedelta(days=date_from.weekday())
        split = tax.split_overtime_by_day(self._cap_ca_timesheet_hours(week_start, date_to),
                                          self._cap_ca_param('overtime_threshold', True))
        return {day: hours for day, hours in split.items() if day >= date_from}

    def _get_worked_day_lines_values(self, version, work_entries_vals):
        """Hourly employees in Canada are paid the hours of their timesheets (regular and
        overtime) instead of their working schedule; their time off and holidays are kept."""
        res = super()._get_worked_day_lines_values(version, work_entries_vals)
        if not self.struct_id.cap_state_id or version.wage_type != 'hourly':
            return res
        WorkEntryType = self.env['hr.work.entry.type']
        res = [vals for vals in res if WorkEntryType.browse(vals['work_entry_type_id']).count_as != 'working_time']
        date_from = max(version.date_start or self.date_from, self.date_from)
        date_to = min(version.date_end or self.date_to, self.date_to)
        split = self._cap_ca_overtime_split(date_from, date_to).values()
        hours_per_day = self._get_worked_day_lines_hours_per_day(version) or 8.0
        attendance = version.structure_type_id.default_work_entry_type_id \
            or self.env.ref('cap_l10n_ca_hr_payroll.work_entry_type_attendance')
        overtime = sum(ot for _regular, ot in split)
        banked = self._cap_ca_banked_hours(version, overtime)
        for work_entry_type, hours in (
                (attendance, sum(regular for regular, _ot in split)),
                (self.env.ref('cap_l10n_ca_hr_payroll.work_entry_type_overtime'), overtime - banked),
                (self.env.ref('cap_l10n_ca_hr_payroll.work_entry_type_overtime_banked'), banked)):
            if hours:
                res.append({
                    'version_id': version.id, 'sequence': work_entry_type.sequence,
                    'work_entry_type_id': work_entry_type.id, 'number_of_hours': hours,
                    'number_of_days': round(hours / hours_per_day, 2),
                    'category_options_ids': self.env['hr.salary.rule.category'],
                })
        return res

    def _cap_ca_service_start(self):
        versions = self.employee_id.sudo().with_context(active_test=False).version_ids
        starts = [day for day in versions.mapped('contract_date_start') if day]
        return min(starts) if starts else None

    def _cap_ca_lines(self, pay_code):
        """Worked days of the types paid as ``pay_code`` (see hr.work.entry.type)."""
        return self.worked_days_line_ids.filtered(lambda wd: wd.work_entry_type_id.cap_ca_pay_code == pay_code)

    def _cap_ca_days(self, localdict, pay_code):
        """Days of the period with a work entry of a type paid as ``pay_code``."""
        WorkEntryType = self.env['hr.work.entry.type']
        days = set()
        for vals in localdict['work_entries']:
            work_entry_type = vals['work_entry_type_id']
            if not isinstance(work_entry_type, models.BaseModel):
                work_entry_type = WorkEntryType.browse(work_entry_type)
            if work_entry_type.cap_ca_pay_code == pay_code and self.date_from <= vals['date'] <= self.date_to:
                days.add(vals['date'])
        return sorted(days)

    def _cap_ca_one_twentieth(self, day):
        """1/20 of the wages of the regular hours worked in the 4 complete weeks (Monday to Sunday)
        before the week of ``day``, overtime excluded, at the rate of each day (LNT s. 62)."""
        week_start = day - timedelta(days=day.weekday())
        weeks = int(self._cap_ca_param('holiday_pay_weeks', True))
        split = self._cap_ca_overtime_split(week_start - timedelta(weeks=weeks), week_start - timedelta(days=1))
        employee = self.employee_id.sudo()
        wages = sum(regular * employee._get_version(worked_on).hourly_wage
                    for worked_on, (regular, _ot) in split.items())
        return round(wages / self._cap_ca_param('holiday_pay_divisor', True), 2)

    def _cap_ca_holiday_pay(self, localdict):
        """Public holidays: salaried employees keep their salary, hourly ones get 1/20."""
        if self.version_id.wage_type != 'hourly':
            return sum(self._cap_ca_lines('HOL').mapped('amount'))
        return sum(self._cap_ca_one_twentieth(day) for day in self._cap_ca_days(localdict, 'HOL'))

    def _cap_ca_sick_pay(self, localdict):
        """``(paid days, amount)`` of the sick days: salaried employees keep their salary; hourly
        ones get 1/20 for the paid sick days of the year left, once they have the months of
        service required (LNT s. 79.7), the other days are unpaid."""
        lines = self._cap_ca_lines('SICK')
        if not lines:
            return 0, 0.0
        if self.version_id.wage_type != 'hourly':
            return sum(lines.mapped('number_of_days')), sum(lines.mapped('amount'))
        start = self._cap_ca_service_start()
        months = int(self._cap_ca_param('paid_sick_service_months', True))
        if not start or start + relativedelta(months=months) > self.date_to:
            return 0, 0.0
        left = int(self._cap_ca_param('paid_sick_days', True) - localdict['cap_ytd_qty'].get('SICK', 0))
        paid = self._cap_ca_days(localdict, 'SICK')[:max(left, 0)]
        return len(paid), sum(self._cap_ca_one_twentieth(day) for day in paid)

    def _cap_ca_vacation_rate(self):
        """Vacation pay rate: the version's, else the province's by years of service."""
        if self.version_id.cap_vacation_rate:
            return self.version_id.cap_vacation_rate
        start = self._cap_ca_service_start()
        if start and relativedelta(self.date_to, start).years >= self._cap_ca_param('vacation_senior_years', True):
            return self._cap_ca_param('vacation_rate_senior', True)
        return self._cap_ca_param('vacation_rate', True)

    def _cap_ca_vacation_pay(self, localdict):
        """Vacation taken in the period, paid from the vacation pay accrued and not taken yet."""
        amount = sum(self._cap_ca_lines('VAC').mapped('amount'))
        balance = localdict['cap_balance'].get('VAC_ACC', 0.0) - localdict['cap_balance'].get('VAC', 0.0)
        return round(min(amount, max(balance, 0.0)), 2)

    def _cap_ca_basic(self, localdict):
        """Pay of the hours worked. A salaried employee keeps their salary during a vacation not
        covered by the vacation pay accrued."""
        basic = localdict['categories']['BASIC']
        # paid types of other modules (no Canadian pay rule): paid as work, as Odoo's own rule does
        basic_category = self.env.ref('hr_payroll.BASIC')
        basic += sum(self.worked_days_line_ids.filtered(
            lambda wd: not wd.work_entry_type_id.cap_ca_pay_code
            and basic_category not in wd.work_entry_type_id.category_ids).mapped('amount'))
        if self.version_id.wage_type != 'hourly':
            basic += sum(self._cap_ca_lines('VAC').mapped('amount')) - self._cap_ca_vacation_pay(localdict)
        return basic
