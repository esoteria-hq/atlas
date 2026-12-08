// Settings › Language's My own model card and sheet: the user's own model server (Ollama, LM
// Studio, llama.cpp or vLLM) by its address, a model and a key only if the server asks for one,
// kept for another model only at the same address; what Atlas can't do on the model said in Runs
// on; Test tries the saved server again from its card.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import {
  CLAUDE_KEY,
  card,
  openLanguage,
  pasteKey,
  saves,
  sheetOf,
  typeModel,
} from "./settings-language-page";

const NO_PICTURES =
  "qwen3:4b can't take pictures, so Atlas can't look at web pages or pictures you send it.";

describe("Settings › Language › My own model", () => {
  const openServer = (
    user: Parameters<typeof sheetOf>[0],
    section: Parameters<typeof sheetOf>[1],
    key = "Set up",
  ) => sheetOf(user, section, "My own model", { key, title: "My own model" });

  it("asks for the server's address, a model and a key only if it asks for one", async () => {
    const { user, section } = await openLanguage();
    const sheet = await openServer(user, section);

    expect(sheet.getByRole("textbox", { name: "Address" })).toHaveAttribute(
      "placeholder",
      "http://localhost:11434",
    );
    expect(sheet.getByRole("combobox", { name: "Model" })).toHaveValue("qwen3:4b");
    expect(
      sheet.getByText("One your server has that can call tools. Atlas tries it before saving."),
    ).toBeVisible();
    expect(sheet.getByLabelText("Key")).toHaveAttribute("type", "password");
    expect(sheet.getByText("Only if your server asks for one.")).toBeVisible();
    expect(sheet.queryByRole("link")).toBeNull();
    expect(sheet.getByRole("button", { name: "Save" })).toBeDisabled();
  });

  it("saves with no key once the server answers, and says what Atlas can't do on the model", async () => {
    const engine = new FakeEngine();
    engine.modelKey.servers.set("http://localhost:11434", ["qwen3:4b", "qwen3:8b"]);
    engine.modelKey.serverNotes = [NO_PICTURES];
    const { user, section } = await openLanguage(engine);
    const sheet = await openServer(user, section);

    await user.type(sheet.getByRole("textbox", { name: "Address" }), "http://localhost:11434");
    await user.click(sheet.getByRole("button", { name: "Save" }));

    const runsOn = within(section.getByRole("region", { name: "Runs on" }));
    expect(await runsOn.findByText("Your own model")).toBeInTheDocument();
    expect(runsOn.getByText(/qwen3:4b at http:\/\/localhost:11434\. Saved/)).toBeInTheDocument();
    expect(runsOn.getByText(NO_PICTURES)).toBeInTheDocument();
    expect(runsOn.getByRole("button", { name: "Remove" })).toBeInTheDocument();
    expect(card(section, "My own model").getByText("In use")).toBeVisible();
    expect(
      card(section, "My own model").getByText(/qwen3:4b at http:\/\/localhost:11434/),
    ).toBeVisible();
    expect(await screen.findByText("Atlas now runs on your own model.")).toBeInTheDocument();
    expect(saves(engine)).toEqual([
      { provider: "model-server", model: "qwen3:4b", address: "http://localhost:11434", key: "" },
    ]);
  });

  it("keeps the server's key for another model at the same address, never for another", async () => {
    const engine = new FakeEngine();
    engine.modelKey.servers.set("http://localhost:11434", ["qwen3:4b", "qwen3:8b"]);
    engine.modelKey.servers.set("http://192.168.1.20:11434", ["qwen3:8b"]);
    const { user, section } = await openLanguage(engine);
    const runsOn = within(section.getByRole("region", { name: "Runs on" }));
    const first = await openServer(user, section);
    await user.type(first.getByRole("textbox", { name: "Address" }), "http://localhost:11434");
    await user.type(first.getByLabelText("Key"), "vllm-token");
    await user.click(first.getByRole("button", { name: "Save" }));
    expect(await runsOn.findByText(/qwen3:4b at http:\/\/localhost:11434/)).toBeInTheDocument();

    const second = await openServer(user, section, "Change");
    await typeModel(user, second, "qwen3:8b");
    await user.click(second.getByRole("button", { name: "Save" }));
    expect(await runsOn.findByText(/qwen3:8b at http:\/\/localhost:11434/)).toBeInTheDocument();

    const third = await openServer(user, section, "Change");
    await user.clear(third.getByRole("textbox", { name: "Address" }));
    await user.type(third.getByRole("textbox", { name: "Address" }), "http://192.168.1.20:11434");
    await user.click(third.getByRole("button", { name: "Save" }));
    expect(await runsOn.findByText(/qwen3:8b at http:\/\/192\.168\.1\.20/)).toBeInTheDocument();
    expect(card(section, "My own model").getByText(/Sent to 192\.168\.1\.20/)).toBeVisible();

    expect(saves(engine).map((each) => each.key)).toEqual(["vllm-token", null, ""]);
  });

  it("says while it checks that a model without a graphics card can take minutes", async () => {
    const engine = new FakeEngine();
    const { user, section } = await openLanguage(engine);
    engine.handlers["model_key.save"] = () => undefined;
    const sheet = await openServer(user, section);

    await user.type(sheet.getByRole("textbox", { name: "Address" }), "localhost:11434");
    await user.click(sheet.getByRole("button", { name: "Save" }));

    expect(
      await sheet.findByRole("button", { name: "Checking your model server…" }),
    ).toBeDisabled();
    expect(
      sheet.getByText(/A model on a computer without a graphics card can take a few minutes/),
    ).toBeVisible();
  });

  it("says plainly when the server has no such model, the command set as code, and keeps nothing", async () => {
    const engine = new FakeEngine();
    engine.modelKey.servers.set("http://localhost:11434", ["llama3.1:8b"]);
    const { user, section } = await openLanguage(engine);
    const sheet = await openServer(user, section);

    await user.type(sheet.getByRole("textbox", { name: "Address" }), "http://localhost:11434");
    await user.click(sheet.getByRole("button", { name: "Save" }));

    const alert = await sheet.findByRole("alert");
    expect(alert).toHaveTextContent(
      "Your model server has no model named qwen3:4b. It has llama3.1:8b.",
    );
    expect(alert.querySelector("code")?.textContent).toBe("ollama pull qwen3:4b");
    expect(engine.modelKey.saved).toBeNull();
    expect(section.getByText("Atlas's AI")).toBeInTheDocument();
  });

  it("says plainly when nothing answers at the address", async () => {
    const { user, section } = await openLanguage();
    const sheet = await openServer(user, section);

    await user.type(sheet.getByRole("textbox", { name: "Address" }), "http://localhost:1234");
    await user.click(sheet.getByRole("button", { name: "Save" }));

    expect(await sheet.findByRole("alert")).toHaveTextContent(
      "Atlas couldn't reach a model server at http://localhost:1234. Check it's running, and that the address and port are the ones it prints.",
    );
    expect(section.getByText("Atlas's AI")).toBeInTheDocument();
  });

  it("sends no address with another provider's key", async () => {
    const engine = new FakeEngine();
    engine.modelKey.takes.add(CLAUDE_KEY);
    const { user, section } = await openLanguage(engine);
    const server = await openServer(user, section);
    await user.type(server.getByRole("textbox", { name: "Address" }), "http://localhost:11434");
    await user.click(server.getByRole("button", { name: "Close" }));

    const sheet = await sheetOf(user, section, "Anthropic");
    expect(sheet.queryByRole("textbox", { name: "Address" })).toBeNull();
    await pasteKey(user, sheet, "Anthropic key", CLAUDE_KEY);
    await user.click(sheet.getByRole("button", { name: "Save" }));

    expect(await section.findByText(/Anthropic · claude-sonnet-5-5/)).toBeInTheDocument();
    expect(saves(engine)).toEqual([
      { provider: "anthropic", model: "claude-sonnet-5-5", key: CLAUDE_KEY },
    ]);
  });

  it("tests the saved server again from its card", async () => {
    const engine = new FakeEngine();
    engine.modelKey.servers.set("http://localhost:11434", ["qwen3:4b"]);
    const { user, section } = await openLanguage(engine);
    const sheet = await openServer(user, section);
    await user.type(sheet.getByRole("textbox", { name: "Address" }), "http://localhost:11434");
    await user.click(sheet.getByRole("button", { name: "Save" }));
    await card(section, "My own model").findByText("In use");

    await user.click(section.getByRole("button", { name: "Test My own model" }));

    expect(
      await card(section, "My own model").findByText("Your model server answered with qwen3:4b."),
    ).toBeVisible();
  });
});
