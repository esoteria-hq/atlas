# atlas/canvas kit reference (generated from the served declarations)
Import everything from `atlas/canvas`. Components are listed as `<Name> { props }`; `?` marks an optional prop. A note after `—` is a rule for using that component. Shared types follow the components that use them.
React re-exports: types ChangeEvent, CSSProperties, FocusEvent, FormEvent, KeyboardEvent, MouseEvent, PointerEvent, ReactNode, RefObject, SyntheticEvent; Fragment, useCallback, useEffect, useMemo, useReducer, useRef, useState.

## Page, text, lists, table, links
<Callout> { lead?: string; tone?: CalloutTone; children?: ReactNode }
<Checklist> { items: ChecklistItem[] } — Shows recorded status (`done`), as of when the page was written; the viewer cannot tick an item. Say so in copy ("status as of…"), and update the page when a status changes.
<Page> { title: string; summary?: string; sources?: string[]; width?: PageWidth; children?: ReactNode }
<Rows> { rows: Row[] }
<Section> { heading?: string; id?: string; caption?: string; actions?: ReactNode; collapsible?: boolean; defaultOpen?: boolean; children?: ReactNode }
<Table> { columns: string[]; rows: (TableCell[])[]; emphasis?: number; align?: ("auto" | "start" | "end")[] }
<Text> { children?: ReactNode }
<TableOfContents> { items: TableOfContentsItem[]; title?: string }
CalloutTone = "info" | Tone
ChecklistItem { text: string; done?: boolean; meta?: string }
Row { lead?: string; title: string; detail?: string; meta?: string; status?: { label: string; tone?: Tone } }
TableCell = string | { text: string; tone?: Tone } | ReactNode
Tone = "success" | "warning" | "danger"
TableOfContentsItem { label: string; id?: string; depth?: number }
PageWidth = "column" | "wide" | "full"

## Quote, divider, properties, pros and cons, status
<Quote> { children?: ReactNode; cite?: string }
<Divider> {}
<Properties> { items: PropertyItem[] }
<ProsCons> { pros: ListItem[]; cons: ListItem[]; prosHeading?: string; consHeading?: string }
<Status> { tone?: StatusTone; children: ReactNode }
PropertyItem { label: string; value: ReactNode }
StatusTone = "success" | "warning" | "danger" | "accent" | "neutral"

## People
<Avatar> { name: string; size?: AvatarSize; neutral?: boolean } — Alone on a card or in a cell; several people are an `AvatarStack`.
<AvatarStack> { people: AvatarPerson[]; max?: number; size?: AvatarSize; label?: string } — Also a `Table` cell; one person is an `Avatar`.
AvatarPerson { name: string }
AvatarSize = 24 | 28 | 32

## Layout, view switching, headline figures
<Grid> { columns?: GridColumns; joined?: boolean; plain?: boolean; children?: ReactNode }
<Metrics> { metrics: Metric[] }
<Segmented<T extends string = string>> { options: (T | SegmentedOption<T>)[]; value: T; onChange: (value: T) => void }
GridColumns = 2 | 3 | 4 | 5 | 6 | 7
Metric { value: string; label: string; detail?: string; tone?: Tone }
SegmentedOption<T extends string = string> { value: T; label: string; count?: number }

## Controls
<Button> { label: string; onClick: () => void; variant?: ButtonVariant; disabled?: boolean } — `variant="primary"` fills the one action a row leads with; the rest stay on the quiet default.
<ReplyButton> { label: string; text: string; variant?: ButtonVariant } — Sends `text`, up to 300 characters, into the chat as the user's next message.
<RoutineButton> { routineId: string; label: string; variant?: ButtonVariant } — Runs the linked routine when clicked in Atlas; hidden automatically on shared web views.
<ActionButton> { label: string; action: string; prompt: string; summary?: string; variant?: ButtonVariant } — Proposes an action for user approval with `prompt` and optional `summary`; hidden automatically on shared web views.
<Checkbox> { label?: string; value: boolean; disabled?: boolean } — Shows recorded status; the viewer cannot tick it. Phrase copy as status ("as of…"), and edit the page when it changes.
<Input> { label?: string; value: string; onChange: (value: string) => void; placeholder?: string; type?: "text" | "number" }
<Select<T extends string = string>> { label?: string; options: (T | SelectOption<T>)[]; value: T; onChange: (value: T) => void; placeholder?: string; disabled?: boolean }
<Toggle> { label?: string; value: boolean; onChange: (value: boolean) => void; disabled?: boolean }
ButtonVariant = "primary" | "quiet"
SelectOption<T extends string = string> { value: T; label: string }

## Charts
<Bars> { bars: Bar[]; emphasis?: number | "none" }
<Columns> { points: ColumnPoint[]; emphasis?: number | "none" }
<LineChart> { points: LinePoint[]; ceiling: number; floor?: number; unit?: string; format?: (value: number) => string; lines?: LineSeries[]; secondary?: { label: string; values: number[] }; labels?: [string, string?]; annotations?: LineAnnotation[]; legend?: boolean } — Draws its own legend from `labels` and `lines`; add no `Legend` to it (`legend={false}` turns it off).
<Pie> { parts: PiePart[]; total?: boolean | number | string; label?: string }
<StackedBars> { series: string[]; bars: StackedBar[] }
<CalendarHeatmap> { days: CalendarDay[]; from?: string; to?: string; max?: number; note?: string } — Pass `from` and `to` to draw a whole year; without them the calendar spans the days given.
<Heatmap> { rows: string[]; columns: string[]; values: number[][]; max?: number } — `Heatmap` is a matrix; a row of day squares across a year is `CalendarHeatmap`.
Bar { label: string; value: number; display: string; meta?: string }
ColumnPoint { label: string; value: number; display?: string }
LineAnnotation { at: number | "zero"; label: string; line?: number; value?: number }
LinePoint { label: string; value: number }
LineSeries { label: string; values: number[] }
PiePart { label: string; value: number; display?: string }
StackedBar { label: string; values: number[]; display?: string }
CalendarDay { date: string; value: number }

## Series charts and legend
<ColumnSeries> { labels: string[]; series: ColumnSeriesEntry[]; stacked?: boolean; ceiling?: number; unit?: string; format?: (value: number) => string; reference?: ReferenceLine; legend?: boolean } — Draws its own legend; add no `Legend` to it (`legend={false}` turns it off).
<Legend> { names: string[]; comparison?: number[]; dots?: boolean } — Only above a custom visual; `ColumnSeries`, `LineChart`, and `Pie` draw their own.
ColumnSeriesEntry { name: string; values: number[] }
ReferenceLine { value: number; label: string }

## Scatter
<Scatter> { points: ScatterPoint[]; x?: ScatterAxis; y?: ScatterAxis; size?: ScatterMeasure; trend?: boolean; legend?: boolean } — Draws its own legend from the dots' `series`; add no `Legend` to it (`legend={false}` turns it off).
ScatterAxis extends ScatterMeasure { floor?: number; ceiling?: number }
ScatterMeasure { name?: string; unit?: string; format?: (value: number) => string }
ScatterPoint { x: number; y: number; label?: string; size?: number; series?: string }

## Calendar
<DayView> { start: number; end: number; events: DayEvent[]; mark?: { at: number; label: string } }
<MonthView> { month: string; events: MonthEvent[]; today?: string }
DayEvent { start: number; end: number; title: string; flag?: boolean; free?: boolean; selected?: boolean }
MonthEvent { date: string; title: string }

## Diagram, matrix, Venn, and flow / dependency layout
<Diagram> { nodes: DiagramNode[]; edges: DiagramEdge[]; direction?: "horizontal" | "vertical" }
<Matrix2x2> { axes: MatrixAxes; quadrants?: [string, string, string, string]; points: MatrixPoint[] }
<Venn> { sets: VennSet[]; overlap?: number | string }
computeDAGLayout(options: DAGLayoutOptions): DAGLayoutResult
DiagramEdge { from: string; to: string; label?: string; detail?: string; dashed?: boolean }
DiagramNode { id: string; label: string; detail?: string; kind?: DiagramNodeKind; avatar?: string; series?: number }
DiagramNodeKind = "box" | "decision" | "terminal" | "person"
MatrixAxes { x: [string, string]; y?: [string, string] }
MatrixPoint { label: string; x: number; y: number }
VennSet { label: string; count?: number | string; items?: string[] }
DAGLayoutEdge { from: string; to: string; sourceX: number; sourceY: number; targetX: number; targetY: number; isBackEdge: boolean }
DAGLayoutNode { id: string; x: number; y: number; rank: number; order: number }
DAGLayoutOptions { nodes: Array<{ id: string }>; edges: Array<{ from: string; to: string }>; direction?: "vertical" | "horizontal"; nodeWidth?: number; nodeHeight?: number; rankGap?: number; nodeGap?: number; padding?: number }
DAGLayoutRank { rank: number; x: number; y: number; width: number; height: number; nodeIds: string[] }
DAGLayoutResult { nodes: DAGLayoutNode[]; edges: DAGLayoutEdge[]; ranks: DAGLayoutRank[]; direction: "vertical" | "horizontal"; width: number; height: number }

## Display math
<Equation> { label?: string; children?: ReactNode } — Display math only; a formula inside a sentence stays Unicode in `Text`. `label` is an equation number such as `"(1)"`, only when the text cites it; never a name. `Paren` around a fraction, root, or sum; plain `(` `)` in a string otherwise.
<Frac> { num: ReactNode; den: ReactNode }
<Paren> { open?: string; close?: string; children?: ReactNode }
<Pow> { base: ReactNode; exp: ReactNode }
<Sqrt> { children?: ReactNode }
<Sum> { from?: ReactNode; to?: ReactNode; sign?: string }

## Theme
useCanvasTheme(): CanvasTheme
CanvasDataViz { categorical: [string, string, string]; other: string; negative: string; singleSeriesRest: string; areaAlpha: string; bandAlpha: string; sequential: string[]; diverging: string[] }
CanvasPalette { bg: { base: string; subtle: string; elevated: string }; text: { primary: string; secondary: string; tertiary: string; onColor: string; accent: string; success: string; warning: string; danger: string }; fill: { hover: string; accent: string; accentSubtle: string; successSubtle: string; warningSubtle: string; dangerSubtle: string }; border: { subtle: string; default: string; strong: string; focus: string } }
CanvasTheme extends CanvasPalette { kind: "light" | "dark"; font: { family: string; mono: string }; radius: { sm: 4; md: 8; lg: 12; full: 9999 }; dataviz: CanvasDataViz }

## calendar-week
<WeekView> { week: string; start: number; end: number; events: WeekEvent[]; today?: string; now?: number }
WeekEvent extends DayEvent { date: string }

## image
<Image> { src: string; alt: string; caption?: string; fit?: "contain" | "cover"; width?: number | string; height?: number; ratio?: number | string }

## link-cards
<LinkCards> { links: Link[]; numbered?: boolean }
Link { title: string; site?: string; date?: string; href: string }

## lists
<BulletList> { items: ListItem[]; marker?: ListMarker }
<NumberedList> { items: ListItem[] }
<Steps> { steps: Step[] }
ListItem = string | { text: ReactNode; items?: ListItem[]; bullets?: boolean }
ListMarker = "pro" | "con"
Step { title: ReactNode; detail?: ReactNode }

## live-sources
<SourceStamp> { source: LiveSource<unknown> }
useSource<T extends SourceJson = SourceJson>(id: string): LiveSource<T>
LiveSource<T = SourceJson> { value: T | null; asOf: string; fresh: boolean; error?: string }
SourceJson = string | number | boolean | null | SourceJson[] | { [key: string]: SourceJson }

## maps
<GeoMap> { pins?: GeoPin[]; routes?: GeoRoute[]; region?: GeoRegion; height?: number; caption?: string; zoomable?: boolean } — Interactive vector SVG world/regional map with projected pins, routes, pan/zoom controls, and click-to-inspect details.
GeoTone = "grow" | "save" | "ink" | "danger"
GeoBounds { minLat: number; maxLat: number; minLon: number; maxLon: number }
GeoRegion = "world" | "americas" | "europe" | "apac" | GeoBounds
GeoPin { id?: string; label: string; lat: number; lon: number; detail?: string; tone?: GeoTone; value?: string; size?: number }
GeoRoute { from: [number, number]; to: [number, number]; label?: string; dashed?: boolean; tone?: GeoTone }

## viz
<AreaChart> { points: AreaPoint[]; series?: AreaSeries[]; label?: string; ceiling?: number; floor?: number; unit?: string; format?: (value: number) => string; stacked?: boolean; legend?: boolean } — Single-series or multi-series SVG area chart with interactive hover readout.
<Treemap> { items: TreemapItem[]; format?: (value: number) => string; height?: number } — Interactive proportional SVG treemap tiles with hover/click details.
<FunnelChart> { stages: FunnelStage[]; format?: (value: number) => string } — Conversion funnel stages with interactive step readout and drop-off percentages.
<Gauge> { value: number; min?: number; max?: number; label: string; display?: string; target?: number; tone?: GaugeTone; format?: (value: number) => string } — Radial SVG gauge with optional target marker.
<Sparkline> { values: number[]; labels?: string[]; label?: string; format?: (value: number) => string; tone?: GaugeTone; showArea?: boolean; width?: number; height?: number } — Compact inline trend sparkline with optional area fill and hover value readout.
AreaPoint { label: string; value: number }
AreaSeries { label: string; values: number[] }
TreemapItem { label: string; value: number; display?: string; group?: string; detail?: string }
FunnelStage { label: string; value: number; display?: string; detail?: string }
GaugeTone = "accent" | "grow" | "save" | "danger"

## scene3d
<Scene3D> { bars?: Scene3DBar[]; boxes?: Scene3DBox[]; points?: Scene3DPoint[]; lines?: Scene3DLine[]; axes?: Scene3DAxes | boolean; height?: number; yaw?: number; pitch?: number; zoom?: number; caption?: string } — Interactive 3D canvas viewport with pointer orbit drag, zoom controls, bars, boxes, points, lines, and optional axes.
Scene3DBar { x: number; z: number; value: number; label?: string; width?: number; depth?: number; series?: number }
Scene3DBox { x: number; y: number; z: number; dx: number; dy: number; dz: number; label?: string; series?: number }
Scene3DPoint { x: number; y: number; z: number; label?: string; size?: number; series?: number }
Scene3DLine { from: [number, number, number]; to: [number, number, number]; label?: string; dashed?: boolean; series?: number }
Scene3DAxes { x?: string; y?: string; z?: string; grid?: boolean }
