from odoo import http
from odoo.http import request
from odoo.http.stream import content_disposition


class PayrollRegisterController(http.Controller):

    @http.route('/cap_l10n_ca_hr_payroll/register/<int:run_id>.xlsx', type='http', auth='user')
    def payroll_register_xlsx(self, run_id):
        run = request.env['hr.payslip.run'].browse(run_id)
        run.check_access('read')
        filename = '%s - %s.xlsx' % (request.env._('Payroll Register'), run.name)
        return request.make_response(run._cap_ca_register_xlsx(), headers=[
            ('Content-Type', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
            ('Content-Disposition', content_disposition(filename)),
        ])
