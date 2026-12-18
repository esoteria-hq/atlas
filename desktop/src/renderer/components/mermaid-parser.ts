// Zero-dependency Mermaid syntax parser for flowchart, sequence, state, and pie diagrams.

export type FlowchartDirection = "TD" | "TB" | "LR" | "RL";
type FlowchartNodeShape = "rect" | "round" | "diamond" | "circle";
type FlowchartEdgeStyle = "solid" | "dashed" | "thick" | "open";

interface FlowchartNode {
  id: string;
  label: string;
  shape: FlowchartNodeShape;
}

interface FlowchartEdge {
  from: string;
  to: string;
  label: string | null;
  style: FlowchartEdgeStyle;
  directed: boolean;
}

export interface FlowchartDiagram {
  kind: "flowchart";
  direction: FlowchartDirection;
  nodes: FlowchartNode[];
  edges: FlowchartEdge[];
}

interface SequenceParticipant {
  id: string;
  label: string;
}

interface SequenceMessage {
  from: string;
  to: string;
  text: string;
  dashed: boolean;
  arrow: "filled" | "open";
}

export interface SequenceDiagram {
  kind: "sequence";
  participants: SequenceParticipant[];
  messages: SequenceMessage[];
}

interface StateNode {
  id: string;
  label: string;
  special: "start" | "end" | "none";
}

interface StateTransition {
  from: string;
  to: string;
  label: string | null;
}

export interface StateDiagram {
  kind: "state";
  states: StateNode[];
  transitions: StateTransition[];
}

export interface PieSlice {
  label: string;
  value: number;
}

export interface PieDiagram {
  kind: "pie";
  title: string | null;
  slices: PieSlice[];
}

type MermaidDiagram = FlowchartDiagram | SequenceDiagram | StateDiagram | PieDiagram;

function unquoteLabel(raw: string): string {
  const trimmed = raw.trim();
  if (
    trimmed.length >= 2 &&
    ((trimmed.startsWith('"') && trimmed.endsWith('"')) ||
      (trimmed.startsWith("'") && trimmed.endsWith("'")))
  ) {
    return trimmed.slice(1, -1).trim();
  }
  return trimmed;
}

function cleanSourceLines(source: string): string[] {
  return source
    .replace(/\r\n?/g, "\n")
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => line.length > 0 && !line.startsWith("%%"));
}

// ---- Flowchart parser ----

interface ConsumedNode {
  id: string;
  label: string;
  shape: FlowchartNodeShape;
  explicit: boolean;
  nextIndex: number;
}

interface ConsumedEdge {
  style: FlowchartEdgeStyle;
  directed: boolean;
  label: string | null;
  nextIndex: number;
}

const FLOWCHART_HEADER = /^(?:flowchart|graph)(?:\s+(TD|TB|LR|RL))?\s*;?$/i;
const FLOWCHART_IGNORED =
  /^(?:subgraph\b|end\s*;?$|classDef\b|class\b|style\b|linkStyle\b|click\b|direction\b)/i;

function findClosingDelimiter(text: string, start: number, close: string): number {
  let inDouble = false;
  let inSingle = false;
  for (let i = start; i <= text.length - close.length; i += 1) {
    const ch = text[i];
    if (ch === "\\" && (inDouble || inSingle)) {
      i += 1;
      continue;
    }
    if (ch === '"' && !inSingle) {
      inDouble = !inDouble;
      continue;
    }
    if (ch === "'" && !inDouble) {
      inSingle = !inSingle;
      continue;
    }
    if (!inDouble && !inSingle && text.startsWith(close, i)) {
      return i;
    }
  }
  return -1;
}

function consumeFlowNode(line: string, start: number): ConsumedNode | null {
  let i = start;
  while (i < line.length && /\s/.test(line[i] ?? "")) i += 1;
  const idMatch = /^[A-Za-z_][A-Za-z0-9_-]*/.exec(line.slice(i));
  if (!idMatch) return null;
  const id = idMatch[0];
  i += id.length;

  const rest = line.slice(i);
  const delims: ReadonlyArray<{ open: string; close: string; shape: FlowchartNodeShape }> = [
    { open: "(((", close: ")))", shape: "circle" },
    { open: "((", close: "))", shape: "circle" },
    { open: "([", close: "])", shape: "round" },
    { open: "[[", close: "]]", shape: "rect" },
    { open: "{{", close: "}}", shape: "diamond" },
    { open: "[", close: "]", shape: "rect" },
    { open: "(", close: ")", shape: "round" },
    { open: "{", close: "}", shape: "diamond" },
  ];

  for (const delim of delims) {
    if (!rest.startsWith(delim.open)) continue;
    const contentStart = i + delim.open.length;
    const closeAt = findClosingDelimiter(line, contentStart, delim.close);
    if (closeAt === -1) return null;
    const rawLabel = line.slice(contentStart, closeAt);
    const label = unquoteLabel(rawLabel);
    if (!label) return null;
    return {
      id,
      label,
      shape: delim.shape,
      explicit: true,
      nextIndex: closeAt + delim.close.length,
    };
  }

  return { id, label: id, shape: "rect", explicit: false, nextIndex: i };
}

function consumeFlowEdge(line: string, start: number): ConsumedEdge | null {
  let i = start;
  while (i < line.length && /\s/.test(line[i] ?? "")) i += 1;
  const rest = line.slice(i);

  const inlinePatterns: ReadonlyArray<{
    regex: RegExp;
    style: FlowchartEdgeStyle;
    directed: boolean;
  }> = [
    { regex: /^-\.\s*([^.]+?)\s*\.->/, style: "dashed", directed: true },
    { regex: /^==\s*([^=]+?)\s*==>/, style: "thick", directed: true },
    { regex: /^--\s*([^-]+?)\s*-->/, style: "solid", directed: true },
    { regex: /^--\s*([^-]+?)\s*---/, style: "open", directed: false },
  ];

  for (const pattern of inlinePatterns) {
    const match = pattern.regex.exec(rest);
    if (match?.[1]) {
      return {
        style: pattern.style,
        directed: pattern.directed,
        label: unquoteLabel(match[1]),
        nextIndex: i + match[0].length,
      };
    }
  }

  const arrowPatterns: ReadonlyArray<{
    regex: RegExp;
    style: FlowchartEdgeStyle;
    directed: boolean;
  }> = [
    { regex: /^-\.->/, style: "dashed", directed: true },
    { regex: /^==+>/, style: "thick", directed: true },
    { regex: /^--+>/, style: "solid", directed: true },
    { regex: /^---+/, style: "open", directed: false },
  ];

  for (const pattern of arrowPatterns) {
    const match = pattern.regex.exec(rest);
    if (!match) continue;
    let next = i + match[0].length;
    let label: string | null = null;
    const afterArrow = line.slice(next);
    const pipeMatch = /^\s*\|([^|]+)\|/.exec(afterArrow);
    if (pipeMatch?.[1] !== undefined) {
      label = unquoteLabel(pipeMatch[1]);
      next += pipeMatch[0].length;
    }
    return {
      style: pattern.style,
      directed: pattern.directed,
      label: label && label.length > 0 ? label : null,
      nextIndex: next,
    };
  }

  return null;
}

function parseFlowchart(lines: readonly string[]): FlowchartDiagram | null {
  const header = FLOWCHART_HEADER.exec(lines[0] ?? "");
  if (!header) return null;
  const rawDir = (header[1] ?? "TD").toUpperCase();
  const direction: FlowchartDirection =
    rawDir === "LR" || rawDir === "RL" || rawDir === "TB" ? rawDir : "TD";

  const nodeMap = new Map<string, FlowchartNode & { explicit: boolean }>();
  const edges: FlowchartEdge[] = [];

  const register = (node: ConsumedNode) => {
    const existing = nodeMap.get(node.id);
    if (!existing || (!existing.explicit && node.explicit)) {
      nodeMap.set(node.id, {
        id: node.id,
        label: node.label,
        shape: node.shape,
        explicit: node.explicit,
      });
    }
  };

  for (const rawLine of lines.slice(1)) {
    const line = rawLine.replace(/;\s*$/, "").trim();
    if (!line || FLOWCHART_IGNORED.test(line)) continue;

    let current = consumeFlowNode(line, 0);
    if (!current) return null;
    register(current);

    let cursor = current.nextIndex;
    while (cursor < line.length) {
      while (cursor < line.length && /\s/.test(line[cursor] ?? "")) cursor += 1;
      if (cursor >= line.length) break;

      const edge = consumeFlowEdge(line, cursor);
      if (!edge) return null;
      const target = consumeFlowNode(line, edge.nextIndex);
      if (!target) return null;
      register(target);
      edges.push({
        from: current.id,
        to: target.id,
        label: edge.label,
        style: edge.style,
        directed: edge.directed,
      });
      current = target;
      cursor = target.nextIndex;
    }
  }

  if (nodeMap.size === 0) return null;
  const nodes: FlowchartNode[] = Array.from(nodeMap.values(), ({ id, label, shape }) => ({
    id,
    label,
    shape,
  }));
  return { kind: "flowchart", direction, nodes, edges };
}

// ---- Sequence diagram parser ----

const SEQUENCE_HEADER = /^sequenceDiagram\s*;?$/i;
const SEQUENCE_PARTICIPANT = /^(?:participant|actor)\s+([A-Za-z0-9_-]+)(?:\s+as\s+(.+))?$/i;
const SEQUENCE_MESSAGE =
  /^([A-Za-z0-9_-]+)\s*(-->>|->>|-->|->)\s*[+-]?\s*([A-Za-z0-9_-]+)\s*:\s*(.+)$/;
const SEQUENCE_IGNORED =
  /^(?:note\b|autonumber\b|activate\b|deactivate\b|loop\b|alt\b|else\b|opt\b|par\b|and\b|rect\b|end\s*$)/i;

function parseSequenceDiagram(lines: readonly string[]): SequenceDiagram | null {
  if (!SEQUENCE_HEADER.test(lines[0] ?? "")) return null;

  const participantMap = new Map<string, SequenceParticipant>();
  const messages: SequenceMessage[] = [];

  const ensureParticipant = (id: string, label?: string) => {
    const existing = participantMap.get(id);
    if (!existing) {
      participantMap.set(id, { id, label: label ?? id });
    } else if (label && existing.label === existing.id) {
      participantMap.set(id, { id, label });
    }
  };

  for (const rawLine of lines.slice(1)) {
    const line = rawLine.replace(/;\s*$/, "").trim();
    if (!line || SEQUENCE_IGNORED.test(line)) continue;

    const part = SEQUENCE_PARTICIPANT.exec(line);
    if (part?.[1]) {
      ensureParticipant(part[1], part[2] ? unquoteLabel(part[2]) : undefined);
      continue;
    }

    const msg = SEQUENCE_MESSAGE.exec(line);
    if (msg?.[1] && msg[2] && msg[3] && msg[4]) {
      const from = msg[1];
      const op = msg[2];
      const to = msg[3];
      const text = msg[4].trim();
      ensureParticipant(from);
      ensureParticipant(to);
      messages.push({
        from,
        to,
        text,
        dashed: op.startsWith("--"),
        arrow: op.endsWith(">>") ? "filled" : "open",
      });
      continue;
    }

    return null;
  }

  if (participantMap.size === 0 || (messages.length === 0 && participantMap.size < 2)) return null;
  return {
    kind: "sequence",
    participants: Array.from(participantMap.values()),
    messages,
  };
}

// ---- State diagram parser ----

const STATE_HEADER = /^stateDiagram(?:-v2)?\s*;?$/i;
const STATE_ALIAS = /^state\s+"([^"]+)"\s+as\s+([A-Za-z_][A-Za-z0-9_-]*)$/i;
const STATE_TRANSITION =
  /^(\[\*\]|[A-Za-z_][A-Za-z0-9_-]*)\s*-->\s*(\[\*\]|[A-Za-z_][A-Za-z0-9_-]*)(?:\s*:\s*(.+))?$/;
const STATE_DESC = /^([A-Za-z_][A-Za-z0-9_-]*)\s*:\s*(.+)$/;
const STATE_IGNORED = /^(?:direction\b|note\b|end\s+note\b)/i;

function parseStateDiagram(lines: readonly string[]): StateDiagram | null {
  if (!STATE_HEADER.test(lines[0] ?? "")) return null;

  const stateMap = new Map<string, StateNode>();
  const transitions: StateTransition[] = [];

  const ensureState = (rawId: string, role: "from" | "to", label?: string): string => {
    if (rawId === "[*]") {
      const id = role === "from" ? "__start__" : "__end__";
      if (!stateMap.has(id)) {
        stateMap.set(id, {
          id,
          label: role === "from" ? "Start" : "End",
          special: role === "from" ? "start" : "end",
        });
      }
      return id;
    }
    const existing = stateMap.get(rawId);
    if (!existing) {
      stateMap.set(rawId, { id: rawId, label: label ?? rawId, special: "none" });
    } else if (label && existing.label === existing.id) {
      stateMap.set(rawId, { ...existing, label });
    }
    return rawId;
  };

  for (const rawLine of lines.slice(1)) {
    const line = rawLine.replace(/;\s*$/, "").trim();
    if (!line || STATE_IGNORED.test(line)) continue;

    const alias = STATE_ALIAS.exec(line);
    if (alias?.[1] && alias[2]) {
      ensureState(alias[2], "from", alias[1].trim());
      continue;
    }

    const trans = STATE_TRANSITION.exec(line);
    if (trans?.[1] && trans[2]) {
      const from = ensureState(trans[1], "from");
      const to = ensureState(trans[2], "to");
      transitions.push({
        from,
        to,
        label: trans[3] ? trans[3].trim() : null,
      });
      continue;
    }

    const desc = STATE_DESC.exec(line);
    if (desc?.[1] && desc[2]) {
      ensureState(desc[1], "from", desc[2].trim());
      continue;
    }

    return null;
  }

  if (stateMap.size === 0) return null;
  return {
    kind: "state",
    states: Array.from(stateMap.values()),
    transitions,
  };
}

// ---- Pie diagram parser ----

const PIE_HEADER = /^pie(?:\s+showData)?(?:\s+title\s+(.+))?\s*$/i;
const PIE_TITLE = /^title\s+(.+)$/i;
const PIE_SLICE = /^"([^"]+)"\s*:\s*([0-9]+(?:\.[0-9]+)?)$/;

function parsePieDiagram(lines: readonly string[]): PieDiagram | null {
  const header = PIE_HEADER.exec(lines[0] ?? "");
  if (!header) return null;

  let title: string | null = header[1] ? header[1].trim() : null;
  const slices: PieSlice[] = [];

  for (const line of lines.slice(1)) {
    const titleMatch = PIE_TITLE.exec(line);
    if (titleMatch?.[1]) {
      title = titleMatch[1].trim();
      continue;
    }

    const sliceMatch = PIE_SLICE.exec(line);
    if (sliceMatch?.[1] && sliceMatch[2]) {
      const value = Number.parseFloat(sliceMatch[2]);
      if (!Number.isFinite(value) || value <= 0) return null;
      slices.push({ label: sliceMatch[1].trim(), value });
      continue;
    }

    return null;
  }

  if (slices.length === 0) return null;
  return { kind: "pie", title, slices };
}

/** Parses supported Mermaid diagram syntax (`flowchart`/`graph`, `sequenceDiagram`,
 * `stateDiagram`, `pie`) into a typed AST, or `null` for unsupported/incomplete input. */
export function parseMermaidDiagram(source: string): MermaidDiagram | null {
  const lines = cleanSourceLines(source);
  if (lines.length === 0) return null;
  const first = lines[0] ?? "";

  if (FLOWCHART_HEADER.test(first)) return parseFlowchart(lines);
  if (SEQUENCE_HEADER.test(first)) return parseSequenceDiagram(lines);
  if (STATE_HEADER.test(first)) return parseStateDiagram(lines);
  if (PIE_HEADER.test(first)) return parsePieDiagram(lines);
  return null;
}
