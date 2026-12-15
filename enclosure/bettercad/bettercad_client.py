import json, subprocess, sys, base64, os
BC="/Users/antoinedresch/Documents/Projects/BetterCad"; M="/Users/antoinedresch/Documents/Projects/BetterCad-models"
OUT=os.environ.get("BETTERCAD_OUT","/tmp/bettercad-out"); os.makedirs(OUT,exist_ok=True)
p=subprocess.Popen(["node","--permission",f"--allow-fs-read={BC}",f"--allow-fs-read={M}",f"--allow-fs-write={M}",
  f"--allow-fs-write={BC}/web/dist/samples/mcp",f"{BC}/mcp/dist/bettercad-mcp.mjs"],
  stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=open(OUT+"/stderr.log","w"),text=True,
  env={**os.environ,"BETTERCAD_MODELS":M,"BETTERCAD_URL":"http://127.0.0.1:8000"})
nid=[0]
def rpc(method,params=None,notify=False):
    msg={"jsonrpc":"2.0","method":method}
    if params is not None: msg["params"]=params
    if not notify: nid[0]+=1; msg["id"]=nid[0]
    p.stdin.write(json.dumps(msg)+"\n"); p.stdin.flush()
    if notify: return
    while True:
        line=p.stdout.readline()
        if not line: raise SystemExit("server closed; see "+OUT+"/stderr.log")
        r=json.loads(line)
        if r.get("id")==nid[0]: return r
rpc("initialize",{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"cli","version":"1"}})
rpc("notifications/initialized",notify=True)
calls=json.load(open(sys.argv[1])) if sys.argv[1]!="-" else json.load(sys.stdin)
quiet=len(sys.argv)>2 and sys.argv[2]=="q"
img=0
for c in calls:
    if c[0]=="@list": r=rpc("tools/list",{}); print("\n".join(t["name"]+": "+json.dumps(t["inputSchema"].get("properties",{}))[:int(c[1]) if len(c)>1 else 300] for t in r["result"]["tools"] if len(c)<3 or t["name"] in c[2])); continue
    if c[0]=="@res": r=rpc("resources/read",{"uri":c[1]}); print(r["result"]["contents"][0].get("text","")); continue
    r=rpc("tools/call",{"name":c[0],"arguments":c[1] if len(c)>1 else {}})
    res=r.get("result") or r.get("error")
    err=res.get("isError") if isinstance(res,dict) else True
    if quiet and not err and not (len(c)>2): print("ok",c[0]); continue
    print("=== ",c[0],"ERROR" if err else "")
    for item in (res.get("content",[]) if isinstance(res,dict) else []):
        if item["type"]=="text": print(item["text"][:6000])
        elif item["type"]=="image":
            img+=1; f=f"{OUT}/img{img}.png"; open(f,"wb").write(base64.b64decode(item["data"])); print("[image]",f)
    if "content" not in res: print(json.dumps(res)[:2000])
p.stdin.close(); p.wait(timeout=10)
