/** @odoo-module **/

/**
 * The tours are written for the tour runner of Odoo 18+. Odoo 17's runner
 * differs in three ways that matter here, and steps17() maps each step back:
 *
 * 1. A step without `run` is a CHECK in 18+, but Odoo 17 clicks its trigger:
 *    it must say `isCheck: true`.
 * 2. `run(helpers)` reaches the element as `this.anchor` in 18+ (or
 *    `helpers.anchor`); Odoo 17 gives `this.$anchor`, a jQuery object.
 * 3. With a modal open, Odoo 17 looks for the trigger INSIDE the top `.modal`,
 *    so a trigger starting with ".modal " would need a modal in the modal and
 *    never match: the prefix is dropped, the scope is the modal already.
 *
 * Same shim as the Odoo 17 port of Dynamic Dashboard Builder.
 */
export function steps17(steps) {
    return steps.map((step) => {
        if (typeof step.trigger === "string" && step.trigger.startsWith(".modal ")) {
            step = { ...step, trigger: step.trigger.slice(".modal ".length) };
        }
        if (step.run === undefined) {
            return { isCheck: true, ...step };
        }
        if (typeof step.run === "string") {
            return step;
        }
        const run = step.run;
        return {
            ...step,
            run(actions) {
                const anchor = this.$anchor[0];
                const helpers = Object.create(actions);
                helpers.anchor = anchor;
                return run.call({ anchor }, helpers);
            },
        };
    });
}
