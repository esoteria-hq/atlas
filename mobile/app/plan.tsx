import { useState } from "react";
import { Linking, View } from "react-native";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, CreditCard, Receipt } from "lucide-react-native";
import type {
  BillingCancelReason,
  PlanView,
} from "../../desktop/src/contract/generated";
import { cloud } from "../src/connection";
import { useAtlas } from "../src/runtime";
import { useColors } from "../src/theme";
import { Button, Card, Label, Page, Problem, Row, Section } from "../src/ui";
import { account, invoiceLink } from "../src/cloud/account";
import { day, SelfHosted, useAccountView } from "../src/cloud/common";
import { planStatus } from "../src/cloud/status";

type Change = { renew: true } | { renew: false; reason?: BillingCancelReason };
const reasons: [BillingCancelReason, string][] = [
  ["too_expensive", "Too expensive"],
  ["unused", "Not using it enough"],
  ["missing_features", "Missing something I need"],
  ["switched_service", "Switching to another tool"],
  ["other", "Other"],
];

export default function Plan() {
  return useAtlas().profile.kind === "cloud" ? (
    <Billing />
  ) : (
    <SelfHosted
      title="Plan and billing"
      detail="This Atlas runs on your own server. There’s no Atlas Cloud subscription attached to this connection."
    />
  );
}

function Billing() {
  const colors = useColors();
  const api = account(useAtlas().profile);
  const plans = useAccountView("plan", api.plan);
  const billing = useAccountView("billing", api.billing);
  const owner = useAccountView("devices", api.devices);
  const client = useQueryClient();
  const p = plans.data;
  const b = billing.data;
  const refresh = () => client.invalidateQueries({ queryKey: ["account"] });
  const [change, confirm] = useState<Change | null>(null);
  const payment = useMutation({
    mutationFn: async (
      request: "plan" | "card" | "invoices" | { invoice: string },
    ) => {
      const url =
        typeof request === "object"
          ? invoiceLink(request.invoice)
          : request === "plan"
            ? cloud + "/plan"
            : await api.portal(request, !!b?.card_box);
      if (!url) throw new Error("Open your invoice from Stripe.");
      await Linking.openURL(url);
    },
  });
  const renewal = useMutation({
    mutationFn: (choice: Change) =>
      api.renew(choice.renew, choice.renew ? undefined : choice.reason),
    onSuccess: (result) => {
      client.setQueryData<PlanView>(["account", "plan"], (old) =>
        old ? { ...old, ...result } : old,
      );
      confirm(null);
    },
    onSettled: () => refresh(),
  });
  const locked = payment.isPending || renewal.isPending;
  if (change && p && change.renew !== p.renews) {
    const keep = change.renew;
    return (
      <Page back title="Plan and billing">
        <Label strong size={23}>
          {keep ? "Resume automatic renewal?" : "Cancel your plan?"}
        </Label>
        <Label>
          {keep
            ? "Atlas will renew" +
              (p.until ? " on " + day(p.until) : "") +
              (p.price ? " at " + p.price : "") +
              "."
            : "Atlas stays available until " +
              (p.until ? day(p.until) : "the paid period ends") +
              ". You won’t be charged again."}
        </Label>
        {!change.renew && (
          <Section title="Why are you leaving? (optional)">
            <Card>
              {reasons.map(([key, label]) => (
                <Row
                  key={key}
                  title={label}
                  end={
                    key === change.reason ? (
                      <Check color={colors.ink} size={18} />
                    ) : (
                      <View />
                    )
                  }
                  onPress={() =>
                    confirm({
                      renew: false,
                      reason: key === change.reason ? undefined : key,
                    })
                  }
                />
              ))}
            </Card>
          </Section>
        )}
        <Problem error={renewal.error} />
        <Button
          title={keep ? "Confirm renewal" : "Confirm cancellation"}
          primary={keep}
          destructive={!keep}
          busy={renewal.isPending}
          onPress={() => renewal.mutate(change)}
        />
        <Button
          title="Go back"
          disabled={locked}
          onPress={() => confirm(null)}
        />
      </Page>
    );
  }
  return (
    <Page back title="Plan and billing" refresh={() => void refresh()}>
      {plans.status}
      {!!p && (
        <>
          <Card>
            <Label strong size={21}>
              {p.kind === "paid" && p.price ? p.price : "Atlas Cloud"}
            </Label>
            <Label tone={p.payment_failed ? "error" : "secondary"}>
              {planStatus(p)}
            </Label>
            {p.plan === "setting-up" && (
              <Label>Atlas is setting up your account.</Label>
            )}
            {!!owner.data?.email && (
              <Label tone="muted" size={14}>
                {owner.data.email}
              </Label>
            )}
            {p.kind === "paid" && !!p.since && (
              <Label tone="muted" size={14}>
                Paid since {day(p.since)}
              </Label>
            )}
            {(p.plan === "locked" ||
              p.plan === "no-plan" ||
              p.kind === "free") &&
              p.can_pay && (
                <Button
                  title="View plan options"
                  disabled={locked}
                  onPress={() => payment.mutate("plan")}
                />
              )}
            {p.kind === "paid" &&
              !p.renews &&
              p.plan !== "locked" &&
              !!p.until &&
              b?.can_manage && (
                <Button
                  title="Keep my plan"
                  primary
                  disabled={locked}
                  onPress={() => {
                    renewal.reset();
                    confirm({ renew: true });
                  }}
                />
              )}
          </Card>
        </>
      )}
      {billing.status}
      <Problem error={payment.error} />
      {b?.can_manage && (
        <>
          <Section title="Payment method">
            <Card>
              {b.card && (
                <Row
                  icon={CreditCard}
                  title={b.card.brand.toUpperCase() + "  •••• " + b.card.last4}
                />
              )}
              {!b.answered && (
                <Label tone="muted">
                  Stripe isn’t available right now. Pull down to refresh.
                </Label>
              )}
              <Button
                title="Update card"
                busy={payment.isPending && payment.variables === "card"}
                disabled={locked}
                onPress={() => payment.mutate("card")}
              />
            </Card>
          </Section>
          <Section title="Invoices">
            <Card>
              {b.answered && b.invoices.length === 0 && (
                <Label tone="muted">No invoices yet.</Label>
              )}
              {b.invoices.map((i) => {
                const url = invoiceLink(i.url);
                return (
                  <Row
                    key={i.id}
                    title={day(i.at)}
                    icon={Receipt}
                    detail={i.amount + (i.paid ? " · Paid" : " · Due")}
                    onPress={
                      url && !locked
                        ? () => payment.mutate({ invoice: url })
                        : undefined
                    }
                  />
                );
              })}
              <Button
                title="All invoices in Stripe"
                disabled={locked}
                busy={payment.isPending && payment.variables === "invoices"}
                onPress={() => payment.mutate("invoices")}
              />
            </Card>
          </Section>
          {p?.kind === "paid" && p.renews && (
            <Button
              destructive
              title="Cancel plan"
              disabled={locked}
              onPress={() => {
                renewal.reset();
                confirm({ renew: false });
              }}
            />
          )}
        </>
      )}
    </Page>
  );
}
