"""Hour bank (Québec LNT s. 55): an hourly employee banks overtime as paid time off, 1.5 h per
overtime hour, to take within 12 months. Each deposit is a Time Off allocation of the "Hour Bank"
type made when the payslip is validated; the hours taken are time off of that type, paid by the
payslip of their period. Hours left when a deposit ends are paid at the rate of when they were
worked, as are all the hours left at year end or at departure when the company chose so."""
from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import UserError

PRECISION = 0.005


class HrLeaveAllocation(models.Model):
    _inherit = 'hr.leave.allocation'

    cap_ca_payslip_id = fields.Many2one(
        'hr.payslip', string='Deposited by', readonly=True, index='btree_not_null', ondelete='set null',
        help='Payslip whose banked overtime made this hour bank deposit.')
    cap_ca_hourly_rate = fields.Float(
        string='Rate When Worked', readonly=True, digits=(12, 2), groups='hr_payroll.group_hr_payroll_user',
        help='Hourly rate when the overtime was worked: hours left at the end are paid at this rate.')
    cap_ca_payout_payslip_id = fields.Many2one(
        'hr.payslip', string='Paid Out by', readonly=True, index='btree_not_null', ondelete='set null',
        help='Payslip that paid the hours left of this deposit.')
    cap_ca_paid_out_hours = fields.Float(
        string='Hours Paid Out', readonly=True,
        help='Hours of a running deposit paid out at year end or departure, given back if that '
             'payslip is cancelled.')

    cap_ca_remaining_hours = fields.Float(string='Hours Left', compute='_compute_cap_ca_remaining')
    cap_ca_remaining_value = fields.Float(
        string='Value Left', compute='_compute_cap_ca_remaining', digits=(12, 2),
        groups='hr_payroll.group_hr_payroll_user', help='Hours left x the rate when worked.')

    def _compute_cap_ca_remaining(self):
        deposits = self.filtered(lambda a: a.id and a.work_entry_type_id.cap_ca_pay_code == 'BANK'
                                 and a.state == 'validate' and not a.cap_ca_payout_payslip_id)
        remaining = deposits._cap_ca_remaining_hours()
        for allocation in self:
            hours = round(remaining.get(allocation, 0.0), 2)
            allocation.cap_ca_remaining_hours = hours
            allocation.cap_ca_remaining_value = round(hours * allocation.sudo()._cap_ca_rate(), 2)

    def _cap_ca_rate(self):
        """Hourly rate of the hours of the deposit: when worked, else (deposit made by hand, e.g. an
        opening balance) the current one of the employee."""
        return self.cap_ca_hourly_rate or self.employee_id.version_id.hourly_wage

    def _cap_ca_remaining_hours(self):
        """``{deposit: hours left at its end date}``."""
        result = {}
        for deposit in self:
            employee, bank = deposit.employee_id.sudo(), deposit.work_entry_type_id
            consumed = employee._get_consumed_leaves(bank, deposit.date_to or fields.Date.context_today(self))[0]
            data = consumed[employee][bank].get(deposit)
            result[deposit] = data['hours_virtual_remaining_leaves'] if data else 0.0
        return result


class HrPayslip(models.Model):
    _inherit = 'hr.payslip'

    def _cap_ca_config(self):
        """Dated payroll settings of the company for this payslip."""
        return self.payroll_config_id or self.company_id._get_payroll_config(self.date_from)

    def _cap_ca_bank_type(self):
        return self.env.ref('cap_l10n_ca_hr_payroll.work_entry_type_hour_bank')

    def _cap_ca_bank_available(self):
        """Hours in the employee's hour bank at the end of the period, before this payslip."""
        employee = self.employee_id.sudo()
        data = self._cap_ca_bank_type().get_allocation_data(employee, self.date_to)
        return max(data[employee][0][1]['virtual_remaining_leaves'], 0.0) if data[employee] else 0.0

    def _cap_ca_payout_reason(self):
        """Why this payslip pays out the whole hour bank: 'departure', 'year_end' or False."""
        self.ensure_one()
        config = self._cap_ca_config()
        if not config.cap_ca_hour_bank:
            return False
        leaving = self.employee_id.sudo().departure_date or self.version_id.contract_date_end
        if config.cap_ca_hour_bank_payout_departure and leaving and leaving <= self.date_to:
            return 'departure'
        if config.cap_ca_hour_bank_payout_year_end:
            next_end = self.date_to + (self.date_to - self.date_from) + relativedelta(days=1)
            if self._cap_ca_payment_date(next_end).year > self._get_ytd_reference_date().year:
                return 'year_end'
        return False

    def _cap_ca_banked_hours(self, version, overtime):
        """Overtime hours of ``version`` banked instead of paid on this payslip."""
        config = self._cap_ca_config()
        if not config.cap_ca_hour_bank or not overtime or self._cap_ca_payout_reason():
            return 0.0
        share = {'bank': 100.0, 'split': version.cap_bank_percent}.get(version.cap_overtime_choice, 0.0)
        banked = round(overtime * share / 100.0, 2)
        if banked and config.cap_ca_hour_bank_max_hours:
            room = max(config.cap_ca_hour_bank_max_hours - self._cap_ca_bank_available(), 0.0) \
                / self._cap_ca_param('hour_bank_rate', True)
            banked = round(min(banked, room), 2)
        return banked

    def _cap_ca_expired_deposits(self):
        """``{deposit: hours}`` to pay out on this payslip: the deposits ended before the period,
        or all of them when the payslip pays out the whole bank. Only the first payslip of the
        employee for the period pays them out."""
        if self.env['hr.payslip'].search_count(self._cap_ca_earlier_slips_domain(), limit=1):
            return {}
        domain = [('employee_id', '=', self.employee_id.id), ('state', '=', 'validate'),
                  ('work_entry_type_id', '=', self._cap_ca_bank_type().id),
                  ('cap_ca_payout_payslip_id', 'in', (False, self._origin.id or False))]
        if not self._cap_ca_payout_reason():
            domain += [('date_to', '!=', False), ('date_to', '<', self.date_from)]
        remaining = self.env['hr.leave.allocation'].sudo().search(domain)._cap_ca_remaining_hours()
        return {deposit: round(hours, 2) for deposit, hours in remaining.items() if hours > PRECISION}

    def _cap_ca_bank_payout(self):
        """``(hours, amount)`` of the hour bank paid out, each deposit at its rate when worked."""
        expired = self._cap_ca_expired_deposits()
        hours = sum(expired.values())
        amount = sum(h * (deposit.sudo().cap_ca_hourly_rate or self.version_id.hourly_wage)
                     for deposit, h in expired.items())
        return hours, round(amount, 2)

    def _cap_ca_post_hour_bank(self):
        """Record the validated payslips in the hour bank: the deposit of their banked overtime
        and the deposits they paid out."""
        # sudo: payroll users record the hour bank of the employees, without Time Off rights
        Allocation = self.env['hr.leave.allocation'].sudo()
        bank = self._cap_ca_bank_type()
        for slip in self:
            banked = sum(slip._cap_ca_lines('BANKED').mapped('number_of_hours'))
            deposited = Allocation.search_count([('cap_ca_payslip_id', '=', slip.id), ('state', '=', 'validate')], limit=1)
            if banked > PRECISION and not deposited:
                deposit = Allocation.create({
                    'name': self.env._('Banked overtime, %(start)s to %(end)s', start=slip.date_from, end=slip.date_to),
                    'employee_id': slip.employee_id.id, 'work_entry_type_id': bank.id,
                    'date_from': slip.date_from,
                    'date_to': slip.date_from + relativedelta(
                        months=int(slip._cap_ca_param('hour_bank_months', True)), days=-1),
                    'number_of_hours': round(banked * slip._cap_ca_param('hour_bank_rate', True), 2),
                    'cap_ca_payslip_id': slip.id, 'cap_ca_hourly_rate': slip.version_id.hourly_wage,
                })
                if deposit.state != 'validate':
                    deposit.action_approve()
            payout = slip.line_ids.filtered(lambda line: line.code == 'BANK_EXP' and line.total)
            if payout:
                expired = slip._cap_ca_expired_deposits()
                if abs(sum(expired.values()) - sum(payout.mapped('quantity'))) > PRECISION:
                    # another payslip paid these hours out since this one was computed
                    raise UserError(self.env._(
                        'The hour bank of %(employee)s changed since the payslip %(payslip)s was computed: '
                        'compute it again.', employee=slip.employee_id.name, payslip=slip.name))
                for deposit, hours in expired.items():
                    if deposit.cap_ca_payout_payslip_id == slip:  # already recorded
                        continue
                    vals = {'cap_ca_payout_payslip_id': slip.id}
                    if not deposit.date_to or deposit.date_to >= slip.date_from:
                        vals.update(cap_ca_paid_out_hours=hours,
                                    number_of_hours=round(deposit.number_of_hours - hours, 2))
                    deposit.write(vals)

    def _cap_ca_cancel_hour_bank(self):
        """Undo what the payslips did in the hour bank, unless their deposit was used since."""
        # sudo: see _cap_ca_post_hour_bank
        Allocation = self.env['hr.leave.allocation'].sudo()
        for slip in self:
            deposits = Allocation.search([('cap_ca_payslip_id', '=', slip.id), ('state', '=', 'validate')])
            remaining = deposits._cap_ca_remaining_hours()
            if any(remaining[d] < d.number_of_hours - PRECISION for d in deposits):
                raise UserError(self.env._(
                    'Hours banked by the payslip %s were already taken from the hour bank: cancel '
                    'that time off first.', slip.name))
            deposits.action_refuse()
            for deposit in Allocation.search([('cap_ca_payout_payslip_id', '=', slip.id)]):
                vals = {'cap_ca_payout_payslip_id': False, 'cap_ca_paid_out_hours': 0.0}
                if deposit.cap_ca_paid_out_hours:
                    vals['number_of_hours'] = round(deposit.number_of_hours + deposit.cap_ca_paid_out_hours, 2)
                deposit.write(vals)

    def _cap_ca_stub_bank_hours(self):
        """Hours in the hour bank printed on the pay stub, or False if the employee has no bank."""
        self.ensure_one()
        if not (self.struct_id.cap_state_id and self.version_id.wage_type == 'hourly'
                and self._cap_ca_config().cap_ca_hour_bank):
            return False
        return self._cap_ca_bank_available()


class CapCaHourBankBalance(models.TransientModel):
    """Hour bank balances: one row per employee with hours left, built when opened (the hours left
    depend on the time off taken and requested, they are not stored)."""
    _name = 'cap.ca.hour.bank.balance'
    _description = 'Hour Bank Balance'
    _order = 'employee_id'

    employee_id = fields.Many2one('hr.employee', string='Employee', readonly=True)
    department_id = fields.Many2one('hr.department', string='Department', readonly=True)
    company_id = fields.Many2one('res.company', string='Company', readonly=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    deposit_count = fields.Integer(string='Deposits', readonly=True)
    hours = fields.Float(string='Hours Left', readonly=True)
    value = fields.Monetary(string='Value Left', readonly=True,
                            help='Hours left x the rate of each deposit: what the hours cost if paid.')
    expiring_hours = fields.Float(
        string='Hours Ending Soon', readonly=True,
        help='Hours left in deposits ending within 30 days, or already ended and to be paid on the next payslip.')
    next_date_to = fields.Date(string='Next End Date', readonly=True, help='End date of the first deposit with hours left.')
    cap_hours = fields.Float(string='Cap (h)', readonly=True, help='Most hours the company keeps in the bank (0: no cap).')
    cap_percent = fields.Float(string='Share of the Cap (%)', readonly=True)

    @api.model
    def _cap_ca_rows(self, today=None):
        """Balance of each employee of the allowed companies with hours left in the bank."""
        today = today or fields.Date.context_today(self)
        deposits = self.env['hr.leave.allocation'].sudo().search([
            ('work_entry_type_id', '=', self.env.ref('cap_l10n_ca_hr_payroll.work_entry_type_hour_bank').id),
            ('state', '=', 'validate'), ('cap_ca_payout_payslip_id', '=', False),
            ('employee_id.company_id', 'in', self.env.companies.ids)])
        remaining = deposits._cap_ca_remaining_hours()
        rows = {}
        for deposit in deposits.sorted(lambda d: d.date_to or today):
            hours = remaining.get(deposit, 0.0)
            if hours <= PRECISION:
                continue
            employee = deposit.employee_id
            config = employee.company_id._get_payroll_config(today)
            row = rows.setdefault(employee, {
                'employee_id': employee.id, 'department_id': employee.department_id.id,
                'company_id': employee.company_id.id, 'deposit_count': 0, 'hours': 0.0, 'value': 0.0,
                'expiring_hours': 0.0, 'next_date_to': deposit.date_to,
                'cap_hours': config.cap_ca_hour_bank_max_hours if config else 0.0})
            row['deposit_count'] += 1
            row['hours'] += hours
            row['value'] += hours * deposit._cap_ca_rate()
            if deposit.date_to and deposit.date_to <= today + relativedelta(days=30):
                row['expiring_hours'] += hours
        for row in rows.values():
            row.update(hours=round(row['hours'], 2), value=round(row['value'], 2),
                       expiring_hours=round(row['expiring_hours'], 2),
                       cap_percent=round(100.0 * row['hours'] / row['cap_hours'], 1) if row['cap_hours'] else 0.0)
        return list(rows.values())

    @api.model
    def action_cap_ca_open(self, today=None):
        self.check_access('create')  # payroll users only, even when there is no row to create
        balances = self.create(self._cap_ca_rows(today))
        return {
            'type': 'ir.actions.act_window', 'name': self.env._('Hour Bank Balances'),
            'res_model': self._name, 'view_mode': 'list', 'target': 'current',
            'views': [(self.env.ref('cap_l10n_ca_hr_payroll.view_hour_bank_balance_list').id, 'list')],
            'domain': [('id', 'in', balances.ids)],
            'help': self.env._('<p class="o_view_nocontent_smiling_face">No hours in the hour bank</p>'),
        }

    def action_cap_ca_open_deposits(self):
        self.ensure_one()
        action = self.env['ir.actions.actions']._for_xml_id('cap_l10n_ca_hr_payroll.action_hour_bank')
        action['domain'] = [('work_entry_type_id.cap_ca_pay_code', '=', 'BANK'), ('employee_id', '=', self.employee_id.id)]
        return action
