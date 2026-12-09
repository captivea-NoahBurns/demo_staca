import { patch } from "@web/core/utils/patch";
import { user } from "@web/core/user";
import { PayRunControlPanel } from "@hr_payroll/search/payrun_control_panel";

// The pay run card calls its buttons with the context of the control panel, which has no
// language: the server then answers in English (notifications, dialogs, chatter messages).
patch(PayRunControlPanel.prototype, {
    get payrunRecordComponentProps() {
        const props = super.payrunRecordComponentProps;
        return { ...props, context: { ...user.context, ...props.context } };
    },
});
