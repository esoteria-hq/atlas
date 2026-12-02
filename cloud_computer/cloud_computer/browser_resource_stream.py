"""A bounded native fetch reader in an owned isolated world; bytes never become tool text."""

import asyncio
import base64
import contextlib
import json
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from typing import Literal

from cloud_computer.async_cleanup import finish_cleanup
from cloud_computer.browser_errors import NotAllowed
from cloud_computer.browser_resource_lifetime import owned_read
from cloud_computer.visual_world import VisualWorld

_CREATE = """function(url, limit) {
 const documentSource=this.nodeType === 9;
 if (!this.isConnected || (this.nodeType === 9
     ? this !== document || document.URL !== url : this.href !== url))
   throw new Error('Source changed');
 const controller=new AbortController();
 return {
   reader:null, pending:new Uint8Array(), received:0, total:0,
   async open() {
     const response=await fetch(url, {credentials:'same-origin',mode:'same-origin',
       redirect:'error',cache:'no-store',signal:controller.signal});
     if (!response.ok || !response.body) throw new Error('Resource refused');
     if (documentSource && ['text/html','application/xhtml+xml'].includes(
         (response.headers.get('content-type') || '').split(';')[0].trim().toLowerCase()))
       throw new Error('HTML is not a raw file');
     this.total=Number(response.headers.get('content-length') || 0);
     if (!Number.isSafeInteger(this.total) || this.total<0 || this.total>limit)
       throw new Error('Resource exceeds byte limit');
     this.reader=response.body.getReader();return 'ready';
   },
   async read() {
     if (!this.pending.length) {
       const result=await this.reader.read();
       if (result.done) return JSON.stringify({done:true,bytes:'',total:this.total});
       this.pending=result.value;this.received+=this.pending.length;
       if (this.received>limit) throw new Error('Resource exceeds byte limit');
     }
     const part=this.pending.subarray(0,65536);this.pending=this.pending.subarray(part.length);
     let binary='';for (const byte of part) binary+=String.fromCharCode(byte);
     return JSON.stringify({done:false,bytes:btoa(binary),total:this.total});
   },
   async close() {controller.abort();if (this.reader) await this.reader.cancel().catch(()=>{});}
 };
}"""


class ResourceStream:
    def __init__(self, world: VisualWorld, identity: str) -> None:
        self._world, self._identity = world, identity

    async def call(self, method: Literal["open", "read", "close"]) -> str:
        result = await self._world.cdp.cdp_client.send.Runtime.callFunctionOn(
            params={
                "objectId": self._identity,
                "functionDeclaration": "function() { return this." + method + "(); }",
                "returnByValue": True,
                "awaitPromise": True,
            },
            session_id=self._world.cdp.session_id,
        )
        if "exceptionDetails" in result:
            # Fetch errors can contain signed URLs; only this fixed explanation leaves Chrome.
            raise NotAllowed("Resource transfer failed, exceeded its limit or was incomplete.")
        return str(result["result"].get("value", ""))

    async def read(self, validate: Callable[[], None]) -> tuple[bytes, bool, int]:
        record = json.loads(await owned_read(self.call("read"), validate))
        data = base64.b64decode(record["bytes"], validate=True)
        if (
            len(data) > 65536
            or type(record["done"]) is not bool
            or type(record["total"]) is not int
        ):
            raise NotAllowed("Resource transfer could not be verified.")
        return data, record["done"], record["total"]


@asynccontextmanager
async def resource_stream(
    world: VisualWorld,
    backend: int,
    url: str,
    limit: int,
    validate: Callable[[], None],
) -> AsyncGenerator[ResourceStream]:
    """Own an abortable reader before awaiting headers; close it through bounded cancellation.

    Callers verify source/privacy/authority before each retained chunk and enforce total time.
    The surrounding isolated-world group owns every remote handle.
    """
    result = await world.cdp.cdp_client.send.Runtime.callFunctionOn(
        params={
            "objectId": await world.node(backend),
            "functionDeclaration": _CREATE,
            "arguments": [{"value": url}, {"value": limit}],
            "objectGroup": world.group,
        },
        session_id=world.cdp.session_id,
    )
    identity = result["result"].get("objectId")
    if not identity or "exceptionDetails" in result:
        raise NotAllowed("The observed resource is no longer available.")
    stream = ResourceStream(world, identity)
    try:
        await owned_read(stream.call("open"), validate)
        yield stream
    finally:

        async def close() -> None:
            with contextlib.suppress(Exception):
                async with asyncio.timeout(0.5):
                    await stream.call("close")

        await finish_cleanup(close())
