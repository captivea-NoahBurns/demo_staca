"""Payroll reports: the payroll register and the year to date (pivots of the payslip lines), the
register of a pay run (PDF, Excel), the comparison of two pay runs and the pay stub content."""
import io
from collections import defaultdict

import xlsxwriter

from odoo import api, fields, models

from .hr_salary_rule import SECTIONS

# sections listed on the pay stub and the register of a pay run, in this order
LISTED_SECTIONS = ('earnings', 'benefits', 'deductions', 'employer')


class HrPayslipLine(models.Model):
    _inherit = 'hr.payslip.line'

    cap_ca_section = fields.Selection(related='salary_rule_id.cap_ca_section', store=True, string='Section')
    cap_ca_paid_date = fields.Date(related='slip_id.paid_date', store=True, index='btree_not_null',
                                   string='Payment Date')
    cap_ca_amount = fields.Monetary(
        string='Amount', compute='_compute_cap_ca_amount', store=True,
        help='Total of the line as the pay stub shows it: deductions as positive amounts.')

    @api.depends('total', 'cap_ca_section')
    def _compute_cap_ca_amount(self):
        for line in self:
            line.cap_ca_amount = -line.total if line.cap_ca_section == 'deductions' else line.total


class HrPayslip(models.Model):
    _inherit = 'hr.payslip'

    def _cap_ca_stub(self):
        """Content of the pay stub: sections of lines (earnings, taxable benefits, deductions,
        employer contributions), each line with its amount of the period and of the year to date
        (codes paid earlier in the year included), the totals and the vacation pay."""
        self.ensure_one()
        before = self._cap_ca_totals(self._get_ytd_reference_date().replace(month=1, day=1))[0]
        rules = {rule.code: rule for rule in self.struct_id.rule_ids}
        rows = {}
        for line in self.line_ids:
            rows[line.code] = {'code': line.code, 'name': line.salary_rule_id.name, 'section': line.cap_ca_section,
                               'sequence': line.sequence, 'total': line.total}
        for code in set(before) - set(rows):
            if rule := rules.get(code):
                rows[code] = {'code': code, 'name': rule.name, 'section': rule.cap_ca_section,
                              'sequence': rule.sequence, 'total': 0.0}
        for row in rows.values():
            sign = -1 if row['section'] == 'deductions' else 1
            row['ytd'] = round(sign * (before.get(row['code'], 0.0) + row['total']), 2)
            row['total'] = round(sign * row['total'], 2)
        sections = []
        for key in LISTED_SECTIONS:
            lines = sorted((r for r in rows.values() if r['section'] == key and (r['total'] or r['ytd'])),
                           key=lambda r: (r['sequence'], r['code']))
            if lines:
                sections.append({'key': key, 'lines': lines,
                                 'total': round(sum(r['total'] for r in lines), 2),
                                 'ytd': round(sum(r['ytd'] for r in lines), 2)})

        def amounts(code):
            row = rows.get(code, {})
            return row.get('total', 0.0), row.get('ytd', 0.0)

        deductions = next((s for s in sections if s['key'] == 'deductions'), {'total': 0.0, 'ytd': 0.0})
        vacation = {'rate': self._cap_ca_vacation_rate(), 'accrued': amounts('VAC_ACC'),
                    'taken': amounts('VAC'), 'balance': amounts('VAC_BAL')[0]}
        bank_lines = lambda code: sum(self._cap_ca_lines(code).mapped('number_of_hours'))  # noqa: E731
        bank_balance = self._cap_ca_stub_bank_hours()
        banked = round(bank_lines('BANKED') * self._cap_ca_param('hour_bank_rate', True), 2)
        if bank_balance is not False and self.state == 'draft':
            # what the validation does: deposit the banked hours, or pay out the whole bank
            bank_balance = 0.0 if self._cap_ca_payout_reason() else bank_balance + banked
        return {
            'sections': sections,
            'gross': amounts('GROSS'),
            'deductions': (deductions['total'], deductions['ytd']),
            'net': amounts('NET'),
            'vacation': vacation if any(vacation['accrued'] + vacation['taken']) or vacation['balance'] else False,
            'hour_bank': {'banked': banked, 'taken': bank_lines('BANK'), 'balance': bank_balance}
            if bank_balance is not False else False,
        }


class HrPayslipRun(models.Model):
    _inherit = 'hr.payslip.run'

    def _cap_ca_register(self):
        """Grid of the payroll register: one row per payslip of the pay run (cancelled ones left
        out), one column per code paid in the run (not zero) by section (earnings, taxable benefits,
        deductions, employer contributions) with the section total, and the net pay.

        :return: ``{'columns': [{'key', 'label', 'total'}], 'rows': [{'slip', 'values'}],
            'totals': {key: amount}}``, names in the language of the environment
        """
        self.ensure_one()
        slips = self.slip_ids.filtered(lambda s: s.state != 'cancel').sorted(lambda s: (s.employee_id.name or '', s.id))
        lines = slips.line_ids.filtered(lambda line: line.cap_ca_section in LISTED_SECTIONS and line.total)
        section_totals = {'earnings': self.env._('Gross Pay'), 'deductions': self.env._('Total Deductions'),
                          'employer': self.env._('Total Employer Contributions')}
        columns = []
        for key in LISTED_SECTIONS:
            codes = {}
            for line in lines.filtered(lambda line: line.cap_ca_section == key).sorted(lambda line: (line.sequence, line.code)):
                codes.setdefault(line.code, line.salary_rule_id.name)
            columns += [{'key': code, 'label': label, 'total': False} for code, label in codes.items()]
            if codes and key in section_totals:
                columns.append({'key': '_' + key, 'label': section_totals[key], 'total': True})
        columns.append({'key': '_net', 'label': self.env._('Net Pay'), 'total': True})
        rows, totals = [], defaultdict(float)
        for slip in slips:
            values = defaultdict(float)
            for line in slip.line_ids & lines:
                values[line.code] += line.cap_ca_amount
                values['_' + line.cap_ca_section] += line.cap_ca_amount
            values['_net'] = slip.net_wage
            for key, amount in values.items():
                totals[key] += amount
            rows.append({'slip': slip, 'values': {key: round(amount, 2) for key, amount in values.items()}})
        return {'columns': columns, 'rows': rows, 'totals': {key: round(amount, 2) for key, amount in totals.items()}}

    def action_cap_ca_print_register(self):
        return self.env.ref('cap_l10n_ca_hr_payroll.action_report_payroll_register').report_action(self)

    def action_cap_ca_register_xlsx(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_url', 'target': 'download',
                'url': '/cap_l10n_ca_hr_payroll/register/%s.xlsx' % self.id}

    def _cap_ca_register_xlsx(self):
        """The payroll register as an Excel workbook (bytes)."""
        self.ensure_one()
        register = self._cap_ca_register()
        output = io.BytesIO()
        book = xlsxwriter.Workbook(output, {'in_memory': True})
        sheet = book.add_worksheet(self.env._('Payroll Register')[:31])
        bold = book.add_format({'bold': True})
        head = book.add_format({'bold': True, 'text_wrap': True, 'valign': 'top', 'bottom': 1})
        money = book.add_format({'num_format': '#,##0.00'})
        money_bold = book.add_format({'num_format': '#,##0.00', 'bold': True})
        date_format = book.add_format({'num_format': 'yyyy-mm-dd'})
        sheet.write(0, 0, '%s - %s' % (self.company_id.name, self.env._('Payroll Register')), bold)
        sheet.write(1, 0, self.env._('Pay Run'))
        sheet.write(1, 1, self.name)
        sheet.write(2, 0, self.env._('Period'))
        sheet.write_datetime(2, 1, fields.Datetime.to_datetime(self.date_start), date_format)
        sheet.write_datetime(2, 2, fields.Datetime.to_datetime(self.date_end), date_format)
        if self.cap_ca_payment_date:
            sheet.write(3, 0, self.env._('Payment Date'))
            sheet.write_datetime(3, 1, fields.Datetime.to_datetime(self.cap_ca_payment_date), date_format)
        row = 5
        headers = [self.env._('Employee'), self.env._('Payslip')] + [c['label'] for c in register['columns']]
        for col, label in enumerate(headers):
            sheet.write(row, col, label, head)
        for line in register['rows']:
            row += 1
            sheet.write(row, 0, line['slip'].employee_id.name)
            sheet.write(row, 1, line['slip'].name)
            for col, column in enumerate(register['columns'], start=2):
                sheet.write_number(row, col, line['values'].get(column['key'], 0.0), money_bold if column['total'] else money)
        row += 1
        sheet.write(row, 0, self.env._('Total'), bold)
        for col, column in enumerate(register['columns'], start=2):
            sheet.write_number(row, col, register['totals'].get(column['key'], 0.0), money_bold)
        sheet.set_column(0, 1, 22)
        sheet.set_column(2, len(headers), 14)
        sheet.freeze_panes(6, 2)
        book.close()
        return output.getvalue()

    def _cap_ca_previous_run(self):
        """The last pay run before this one of its company, structure and pay frequency."""
        self.ensure_one()
        return self.search([
            ('company_id', '=', self.company_id.id), ('structure_id', '=', self.structure_id.id),
            ('cap_ca_schedule_pay', '=', self.cap_ca_schedule_pay), ('state', '!=', '04_cancel'),
            ('date_end', '<', self.date_start), ('id', '!=', self.id),
        ], order='date_end desc', limit=1)

    def action_cap_ca_compare(self):
        self.ensure_one()
        comparison = self.env['cap.ca.payrun.comparison'].create({
            'run_a_id': self._cap_ca_previous_run().id, 'run_b_id': self.id})
        return comparison._cap_ca_action()


class CapCaPayrunComparison(models.TransientModel):
    _name = 'cap.ca.payrun.comparison'
    _description = 'Comparison of Two Pay Runs'

    run_a_id = fields.Many2one('hr.payslip.run', string='Pay Run A', help='The earlier pay run, usually.')
    run_b_id = fields.Many2one('hr.payslip.run', string='Pay Run B', required=True)
    only_differences = fields.Boolean(
        string='Only Differences', default=True, help='Leave out the lines with the same amount in both pay runs.')
    line_ids = fields.One2many('cap.ca.payrun.comparison.line', 'comparison_id', string='Lines',
                               compute='_compute_line_ids', store=True, readonly=True)

    @api.depends('run_a_id', 'run_b_id')
    def _compute_display_name(self):
        for comparison in self:
            comparison.display_name = '%s → %s' % (comparison.run_a_id.name or '-', comparison.run_b_id.name or '-')

    @api.depends('run_a_id', 'run_b_id', 'only_differences')
    def _compute_line_ids(self):
        """One line per employee and code paid in either pay run: the amount in each and the
        difference (B - A). Cancelled payslips are left out."""
        for comparison in self:
            amounts = defaultdict(lambda: [0.0, 0.0])
            names = {}
            for index, run in enumerate((comparison.run_a_id, comparison.run_b_id)):
                for line in run.slip_ids.filtered(lambda s: s.state != 'cancel').line_ids:
                    if line.cap_ca_section == 'other':
                        continue
                    key = (line.employee_id.id, line.code)
                    amounts[key][index] += line.cap_ca_amount
                    names.setdefault(key, (line.salary_rule_id.name, line.sequence, line.cap_ca_section))
            commands = [fields.Command.clear()]
            for key, (amount_a, amount_b) in sorted(amounts.items(), key=lambda item: (item[0][0], names[item[0]][1], item[0][1])):
                amount_a, amount_b = round(amount_a, 2), round(amount_b, 2)
                if not (amount_a or amount_b) or (comparison.only_differences and amount_a == amount_b):
                    continue
                name, sequence, section = names[key]
                commands.append(fields.Command.create({
                    'employee_id': key[0], 'code': key[1], 'name': name, 'sequence': sequence,
                    'section': section, 'amount_a': amount_a, 'amount_b': amount_b,
                }))
            comparison.line_ids = commands

    def _cap_ca_action(self):
        return {'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': self.id,
                'view_mode': 'form', 'target': 'current', 'name': self.env._('Compare Pay Runs')}


class CapCaPayrunComparisonLine(models.TransientModel):
    _name = 'cap.ca.payrun.comparison.line'
    _description = 'Line of a Comparison of Two Pay Runs'
    _order = 'employee_id, sequence, code'

    comparison_id = fields.Many2one('cap.ca.payrun.comparison', required=True, ondelete='cascade')
    employee_id = fields.Many2one('hr.employee', string='Employee', readonly=True)
    code = fields.Char(readonly=True)
    name = fields.Char(string='Line', readonly=True)
    sequence = fields.Integer(readonly=True)
    section = fields.Selection(SECTIONS, string='Section', readonly=True)
    amount_a = fields.Float(string='Pay Run A', digits=(16, 2), readonly=True)
    amount_b = fields.Float(string='Pay Run B', digits=(16, 2), readonly=True)
    difference = fields.Float(string='Difference', digits=(16, 2), compute='_compute_difference', store=True)
    difference_percent = fields.Float(string='Difference (%)', digits=(16, 1), compute='_compute_difference', store=True)

    @api.depends('amount_a', 'amount_b')
    def _compute_difference(self):
        for line in self:
            line.difference = round(line.amount_b - line.amount_a, 2)
            line.difference_percent = line.difference / line.amount_a * 100.0 if line.amount_a else 0.0
