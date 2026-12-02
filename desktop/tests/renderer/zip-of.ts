// A zip made in a test, as LinkedIn's download is one: each file deflated (or stored), with the
// local headers, central directory and end record a zip reader walks. CRCs are left at zero: the
// window's reader doesn't check them.

/** The zip of `files` (path to text), as a File called `name`. */
export async function zipOf(
  name: string,
  files: Record<string, string>,
  { deflate = true } = {},
): Promise<File> {
  const locals: Uint8Array<ArrayBuffer>[] = [];
  const central: Uint8Array<ArrayBuffer>[] = [];
  let offset = 0;
  for (const [path, text] of Object.entries(files)) {
    const raw = new TextEncoder().encode(text);
    const data = deflate ? await deflated(raw) : raw;
    const pathBytes = new TextEncoder().encode(path);
    const local = header(30, pathBytes, (v) => {
      v.setUint32(0, 0x04034b50, true);
      v.setUint16(8, deflate ? 8 : 0, true);
      v.setUint32(18, data.length, true);
      v.setUint32(22, raw.length, true);
      v.setUint16(26, pathBytes.length, true);
    });
    central.push(
      header(46, pathBytes, (v) => {
        v.setUint32(0, 0x02014b50, true);
        v.setUint16(10, deflate ? 8 : 0, true);
        v.setUint32(20, data.length, true);
        v.setUint32(24, raw.length, true);
        v.setUint16(28, pathBytes.length, true);
        v.setUint32(42, offset, true);
      }),
    );
    locals.push(local, data);
    offset += local.length + data.length;
  }
  const size = central.reduce((n, entry) => n + entry.length, 0);
  const end = new Uint8Array(22);
  const v = new DataView(end.buffer);
  v.setUint32(0, 0x06054b50, true);
  v.setUint16(8, central.length, true);
  v.setUint16(10, central.length, true);
  v.setUint32(12, size, true);
  v.setUint32(16, offset, true);
  return new File([...locals, ...central, end], name, { type: "application/zip" });
}

function header(
  size: number,
  path: Uint8Array,
  fill: (view: DataView) => void,
): Uint8Array<ArrayBuffer> {
  const bytes = new Uint8Array(size + path.length);
  fill(new DataView(bytes.buffer));
  bytes.set(path, size);
  return bytes;
}

async function deflated(raw: Uint8Array<ArrayBuffer>): Promise<Uint8Array<ArrayBuffer>> {
  const stream = new Response(raw).body?.pipeThrough(new CompressionStream("deflate-raw"));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}
