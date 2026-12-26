import asyncio,os,sys
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
async def main():
    par=StdioServerParameters(command=sys.executable,args=["Q:/SO-ARM101_Pro/ai_data/agent_mcp.py"],env={**os.environ,"SO101_COLLECTOR_URL":sys.argv[1]})
    async with stdio_client(par) as (r,w), ClientSession(r,w) as s:
        await s.initialize()
        async def call(n,**a):
            x=await s.call_tool(n,a); c=x.content[0]; err=getattr(x,"is_error",getattr(x,"isError",None))
            print(" ",n,err,c.type,(getattr(c,"text","") or "<%d b64>"%len(c.data)).replace("\n"," ")[:170]); return err
        print([t.name for t in (await s.list_tools()).tools])
        assert not await call("move_joints",joints={"shoulder_pan":0})
        assert not await call("look",camera="wrist"); assert await call("look",camera="nope")
        assert not await call("start_episode",position=3)
        for j in ({"shoulder_pan":40,"gripper":90},{"shoulder_lift":30},{"gripper":10},{"shoulder_pan":-40},{"gripper":80,"shoulder_lift":0}): assert not await call("move_joints",joints=j)
        assert await call("move_joints",joints={"shoulder_pan":500}); assert await call("move_joints",joints={"foo":1})
        assert not await call("stop_episode")
asyncio.run(main())
