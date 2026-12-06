// A view that follows live work keeps what it last read while its reads fail, and says it may be
// out of date only once they have failed three times in a row over 30 s; the next read that
// succeeds takes the note away.
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { OutOfDateNote, useOutOfDate } from "../../src/renderer/components/out-of-date";

let failing = false;
let reads = 0;

function Followed({ every }: { every: number }) {
  const read = useQuery({
    queryKey: ["followed"],
    queryFn: async () => {
      reads += 1;
      if (failing) throw new Error("Atlas didn't answer.");
      return `read ${reads}`;
    },
    refetchInterval: every,
  });
  const outOfDate = useOutOfDate([read]);
  return (
    <>
      <p>{read.data ?? "nothing yet"}</p>
      {outOfDate && <OutOfDateNote />}
    </>
  );
}

function show(every: number) {
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queries}>
      <Followed every={every} />
    </QueryClientProvider>,
  );
}

const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
const note = () => screen.queryByRole("status", { name: "Out of date" });

beforeEach(() => {
  vi.useFakeTimers();
  failing = false;
  reads = 0;
});
afterEach(() => vi.useRealTimers());

it("says nothing while the reads have failed for less than 30 s", async () => {
  show(1000);
  await pass(0);
  expect(screen.getByText("read 1")).toBeInTheDocument();
  failing = true;
  await pass(29_000);
  expect(note()).not.toBeInTheDocument();
  expect(screen.getByText("read 1")).toBeInTheDocument();
});

it("says it may be out of date after 30 s of failed reads, keeping what it read", async () => {
  show(1000);
  await pass(0);
  failing = true;
  await pass(31_000);
  expect(note()).toHaveTextContent("This may be out of date. Atlas will refresh it when it can.");
  expect(screen.getByText("read 1")).toBeInTheDocument();
});

it("waits for three failed reads in a row when they come less often than every 10 s", async () => {
  show(20_000);
  await pass(0);
  failing = true;
  // Failed at 20 s and 40 s: two reads, 20 s apart, past 30 s of the first failing.
  await pass(55_000);
  expect(note()).not.toBeInTheDocument();
  await pass(10_000);
  expect(note()).toBeInTheDocument();
});

it("goes as soon as a read succeeds", async () => {
  show(1000);
  await pass(0);
  failing = true;
  await pass(31_000);
  expect(note()).toBeInTheDocument();
  failing = false;
  await pass(1500);
  expect(note()).not.toBeInTheDocument();
  expect(screen.getByText(/^read \d+$/)).not.toHaveTextContent("read 1");
});

it("says nothing over a view that has nothing read yet", async () => {
  failing = true;
  show(1000);
  await pass(40_000);
  expect(screen.getByText("nothing yet")).toBeInTheDocument();
  expect(note()).not.toBeInTheDocument();
});
