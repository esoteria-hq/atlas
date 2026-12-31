// Atlas OpenUI Lang 1.0 component catalog and lazy parser (@openuidev/lang-core, MIT).
import {
  createLibrary,
  createParser,
  defineComponent,
  type Parser,
  type ParseResult,
} from "@openuidev/lang-core";
import { z } from "zod";

let cachedParser: Parser | null = null;

function buildParser(): Parser {
  const Header = defineComponent({
    name: "Header",
    description: "Heading and optional subtitle for an inline card or section.",
    component: null,
    props: z.object({
      title: z.string(),
      subtitle: z.string().optional(),
    }),
  });

  const Text = defineComponent({
    name: "Text",
    description: "Short plain note inside a card or tab.",
    component: null,
    props: z.object({
      content: z.string(),
    }),
  });

  const Badge = defineComponent({
    name: "Badge",
    description: "Compact status or count pill.",
    component: null,
    props: z.object({
      label: z.string(),
      emphasis: z.enum(["subtle", "solid"]).optional(),
    }),
  });

  const Metric = defineComponent({
    name: "Metric",
    description: "Single key figure with label and optional comparison note.",
    component: null,
    props: z.object({
      label: z.string(),
      value: z.union([z.string(), z.number()]),
      delta: z.string().optional(),
    }),
  });

  const Series = defineComponent({
    name: "Series",
    description: "One named numeric data series for LineChart or BarChart.",
    component: null,
    props: z.object({
      name: z.string(),
      values: z.array(z.number()),
    }),
  });

  const LineChart = defineComponent({
    name: "LineChart",
    description: "Trend line chart over ordered labels with 1 to 3 Series.",
    component: null,
    props: z.object({
      labels: z.array(z.string()),
      series: z.array(Series.ref),
      unit: z.string().optional(),
      note: z.string().optional(),
    }),
  });

  const BarChart = defineComponent({
    name: "BarChart",
    description: "Grouped horizontal comparison bars with 1 to 3 Series.",
    component: null,
    props: z.object({
      labels: z.array(z.string()),
      series: z.array(Series.ref),
      unit: z.string().optional(),
      note: z.string().optional(),
    }),
  });

  const Table = defineComponent({
    name: "Table",
    description: "Compact structured table with column headers and string or number cells.",
    component: null,
    props: z.object({
      columns: z.array(z.string()),
      rows: z.array(z.array(z.union([z.string(), z.number()]))),
    }),
  });

  const TimelineItem = defineComponent({
    name: "TimelineItem",
    description: "One timestamped stop or milestone inside Timeline.",
    component: null,
    props: z.object({
      time: z.string(),
      title: z.string(),
      detail: z.string().optional(),
    }),
  });

  const Timeline = defineComponent({
    name: "Timeline",
    description: "Ordered schedule, itinerary, or milestone list.",
    component: null,
    props: z.object({
      items: z.array(TimelineItem.ref),
    }),
  });

  const Callout = defineComponent({
    name: "Callout",
    description: "Quiet inset note highlighting one takeaway or caveat.",
    component: null,
    props: z.object({
      text: z.string(),
      title: z.string().optional(),
    }),
  });

  const Checklist = defineComponent({
    name: "Checklist",
    description: "Interactive checklist of short action items.",
    component: null,
    props: z.object({
      items: z.array(z.string()),
    }),
  });

  const LeafChild = z.union([
    Header.ref,
    Text.ref,
    Badge.ref,
    Metric.ref,
    LineChart.ref,
    BarChart.ref,
    Table.ref,
    Timeline.ref,
    Callout.ref,
    Checklist.ref,
  ]);

  const Row = defineComponent({
    name: "Row",
    description: "Responsive horizontal grid of Metrics, Badges, or leaf blocks.",
    component: null,
    props: z.object({
      children: z.array(LeafChild),
    }),
  });

  const Stack = defineComponent({
    name: "Stack",
    description: "Vertical stack of components.",
    component: null,
    props: z.object({
      children: z.array(z.union([LeafChild, Row.ref])),
    }),
  });

  const Tab = defineComponent({
    name: "Tab",
    description: "One named tab panel inside Tabs.",
    component: null,
    props: z.object({
      label: z.string(),
      children: z.array(z.union([LeafChild, Row.ref, Stack.ref])),
    }),
  });

  const Tabs = defineComponent({
    name: "Tabs",
    description: "Client-side segmented tab switcher.",
    component: null,
    props: z.object({
      tabs: z.array(Tab.ref),
    }),
  });

  const Card = defineComponent({
    name: "Card",
    description: "Root inline visual card container.",
    component: null,
    props: z.object({
      children: z.array(z.union([LeafChild, Row.ref, Stack.ref, Tabs.ref])),
      title: z.string().optional(),
      subtitle: z.string().optional(),
    }),
  });

  const library = createLibrary({
    root: "Card",
    components: [
      Card,
      Header,
      Text,
      Badge,
      Metric,
      Series,
      LineChart,
      BarChart,
      Table,
      Timeline,
      TimelineItem,
      Callout,
      Checklist,
      Row,
      Stack,
      Tabs,
      Tab,
    ],
  });

  return createParser(library.toJSONSchema());
}

function getParser(): Parser {
  cachedParser ??= buildParser();
  return cachedParser;
}

export function parseOpenUi(source: string): ParseResult {
  try {
    return getParser().parse(source);
  } catch {
    return {
      root: null,
      meta: {
        incomplete: false,
        unresolved: [],
        orphaned: [],
        statementCount: 0,
        errors: [],
      },
      stateDeclarations: {},
      queryStatements: [],
      mutationStatements: [],
    };
  }
}
