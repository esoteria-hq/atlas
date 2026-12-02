# Xquik remote monitors require a provider total charge cap

Remote account/keyword monitor activation remains unavailable. Dedicated one-page public reads are independently supported through Xquik REST; connecting a key starts no monitor.

The [account monitor](https://docs.xquik.com/api-reference/monitors/create) and [keyword monitor](https://docs.xquik.com/api-reference/monitors/create-keyword) contracts describe activation and recurring hourly billing, but no enforced total allocation or expiry. The [free account check](https://docs.xquik.com/api-reference/account/get) reports balance, auto-top-up and plan state. Those observations do not prove that replenishment, plan credits or another account user cannot extend recurring burn.

This is a feasibility result from the published contracts checked on 2026-10-11, not a claim that the provider can never offer a cap. Local timers and remote deletion attempts cannot bound charges if shutdown fails. Atlas must first obtain a documented provider-enforced spend/expiry guarantee or an exclusive finite prepaid allocation with replenishment disabled and enforceable. Then ticket 11 can implement activation reservations, signed event bindings, replay protection and cleanup reconciliation. No remote activation or webhook coverage is claimed today.
