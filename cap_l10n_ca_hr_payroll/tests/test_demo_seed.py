from datetime import date

from odoo.tests import tagged

from .common import CaPayrollCase


@tagged('post_install', '-at_install')
class TestDemoSeed(CaPayrollCase):

    def test_seed_demo_payroll(self):
        """The demo step of cap_fr_ca_demo_ai: three bi-weekly pay runs, the last one left to validate."""
        Employee = self.env['hr.employee'].sudo()
        manager = Employee.create({'name': 'Manager', 'company_id': self.env.company.id, 'hourly_cost': 40.0})
        workers = Employee.create([
            {'name': f'Worker {n}', 'company_id': self.env.company.id, 'hourly_cost': 25.0, 'parent_id': manager.id}
            for n in range(3)])
        runs = self.env['hr.payslip.run'].sudo()._cap_ca_seed_demo_payroll(self.env.company.sudo(), today=date(2026, 12, 7))
        self.assertEqual(runs.mapped('date_end'), [date(2026, 11, 7), date(2026, 11, 21), date(2026, 12, 5)])
        self.assertEqual(runs.mapped('state'), ['03_paid', '03_paid', '01_ready'])
        slips = runs[-1].slip_ids
        self.assertEqual(slips.employee_id, manager | workers | self.employee)
        self.assertEqual(manager.wage_type, 'monthly')
        self.assertTrue(all(net > 0 for net in slips.mapped('net_wage')))
        banked = slips.filtered(lambda s: s.employee_id == workers[0]).worked_days_line_ids.filtered(
            lambda w: w.code == 'CAOTBANK')
        self.assertAlmostEqual(banked.number_of_hours, 15.0, msg='9.5 h a day banks 7.5 h a week')
