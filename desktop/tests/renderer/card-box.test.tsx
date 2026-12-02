// The website's card box: the gateway's SetupIntent, Stripe's script mounting its Payment Element
// on Atlas's page, and the finished SetupIntent handed back to the gateway, which makes its card
// the Plan's. Stripe itself is faked (window.Stripe), as the page would have it once loaded.
import { afterEach, describe, expect, it, vi } from "vitest";
import { openCardBox } from "../../web/card-box";

type Answer = { error?: { message: string }; setupIntent?: { id: string } };

function fakeStripe(confirmed: Answer) {
  const element = { mount: vi.fn(), destroy: vi.fn() };
  const elements = { create: vi.fn(() => element) };
  const stripe = {
    elements: vi.fn(() => elements),
    confirmSetup: vi.fn(async () => confirmed),
  };
  const Stripe = vi.fn(() => stripe);
  vi.stubGlobal("Stripe", Stripe);
  return { Stripe, stripe, elements, element };
}

const gateway = (save: Response = Response.json({ card: { brand: "visa", last4: "4242" } })) =>
  vi.fn(async (url: string) =>
    url === "/account/billing/card/start"
      ? Response.json({ client_secret: "seti_1_secret_x", publishable_key: "pk_test_atlas" })
      : save,
  );

afterEach(() => vi.unstubAllGlobals());

describe("the website's card box", () => {
  it("mounts Stripe's Payment Element with the gateway's SetupIntent", async () => {
    const fake = fakeStripe({ setupIntent: { id: "seti_1" } });
    vi.stubGlobal("fetch", gateway());
    const host = document.createElement("div");

    const box = await openCardBox(host);

    expect(typeof box).not.toBe("string");
    expect(fake.Stripe).toHaveBeenCalledWith("pk_test_atlas");
    expect(fake.stripe.elements).toHaveBeenCalledWith(
      expect.objectContaining({ clientSecret: "seti_1_secret_x" }),
    );
    expect(fake.elements.create).toHaveBeenCalledWith("payment", expect.anything());
    expect(fake.element.mount).toHaveBeenCalledWith(host);
  });

  it("saves by confirming with Stripe, then handing the gateway the SetupIntent", async () => {
    const fake = fakeStripe({ setupIntent: { id: "seti_1" } });
    const fetch = gateway();
    vi.stubGlobal("fetch", fetch);
    const box = await openCardBox(document.createElement("div"));
    if (typeof box === "string") throw new Error(box);

    expect(await box.save()).toBeNull();
    expect(fake.stripe.confirmSetup).toHaveBeenCalledWith(
      expect.objectContaining({ redirect: "if_required" }),
    );
    expect(fetch).toHaveBeenLastCalledWith("/account/billing/card", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ setup_intent: "seti_1" }),
    });
  });

  it("says what Stripe refused, and hands the gateway nothing", async () => {
    fakeStripe({ error: { message: "Your card was declined." } });
    const fetch = gateway();
    vi.stubGlobal("fetch", fetch);
    const box = await openCardBox(document.createElement("div"));
    if (typeof box === "string") throw new Error(box);

    expect(await box.save()).toBe("Your card was declined.");
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("says why when the gateway won't start one", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        Response.json({ error: "The card can't be changed here." }, { status: 409 }),
      ),
    );

    expect(await openCardBox(document.createElement("div"))).toBe(
      "The card can't be changed here.",
    );
  });
});
