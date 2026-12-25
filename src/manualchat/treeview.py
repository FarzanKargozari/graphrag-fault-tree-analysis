"""Draw a fault tree as a small web page: a guided check, one cause at a time, with the steps of the manual."""
import json

PAGE = """<style>
*{box-sizing:border-box} body{margin:0;font:14px/1.5 "Source Sans 3","Source Sans Pro",system-ui,sans-serif;color:#0f172a;background:#fff}
#card{border:1px solid #e2e8f0;border-radius:14px;overflow:hidden}
.top{display:flex;gap:14px;align-items:center;padding:14px 18px}
.sign{flex:none;width:40px;height:40px;border-radius:10px;display:grid;place-items:center;background:#fdecec;color:#c62828} .solved .sign{background:#e5f4ea;color:#1c7c3f}
.top b{display:block;font-size:16px;line-height:1.3} small{color:#64748b;font-size:12.5px;font-weight:400}
.count{margin-left:auto;white-space:nowrap;font-size:12.5px;color:#475569;background:#f1f5f9;border-radius:99px;padding:4px 12px}
.bar{height:3px;background:#eef2f6} .bar i{display:block;height:3px;width:0;background:#0f6b74;transition:width .25s}
.causes{padding:16px 18px 6px;background:#f8fafc}
.cause{position:relative;padding:0 0 12px 44px}
.cause:before{content:"";position:absolute;left:14px;top:14px;bottom:-14px;border-left:2px solid #d5dee6} .cause:last-child:before{display:none}
.no{position:absolute;left:0;top:7px;width:30px;height:30px;border-radius:50%;border:2px solid #cbd5e1;background:#fff;color:#475569;font-weight:600;font-size:13px;display:grid;place-items:center}
.now .no{border-color:#0f6b74;background:#0f6b74;color:#fff} .no.ok{border-color:#94a3b8;background:#94a3b8;color:#fff} .found .no{border-color:#1c7c3f;background:#1c7c3f;color:#fff}
.box{border:1px solid #e2e8f0;border-radius:10px;background:#fff} .now .box{border-color:#8fbfc4;box-shadow:0 2px 10px rgba(15,23,42,.06)} .found .box{border-color:#1c7c3f}
.head{all:unset;box-sizing:border-box;cursor:pointer;width:100%;display:flex;align-items:center;gap:10px;padding:11px 14px;border-radius:10px} button:focus-visible{outline:2px solid #0f6b74;outline-offset:2px}
.head .t{flex:1;font-weight:600} .ruled .t{color:#64748b;font-weight:400} small.p{white-space:nowrap}
.chip{font-size:11.5px;font-weight:600;color:#a14d00;background:#fff0df;border-radius:99px;padding:2px 9px;white-space:nowrap}
.arrow{width:8px;height:8px;border:solid #64748b;border-width:0 2px 2px 0;transform:rotate(45deg);margin:-4px 2px 0;transition:transform .15s} [aria-expanded=true] .arrow{transform:rotate(225deg);margin-top:4px}
.body{border-top:1px solid #eef2f6;padding:6px 14px 12px}
.step{display:flex;gap:10px;padding:6px 0;cursor:pointer} .step span{flex:1} .done span{color:#94a3b8}
input{width:16px;height:16px;margin:2px 0 0;flex:none;accent-color:#0f6b74;cursor:pointer}
.ask{display:flex;gap:8px;flex-wrap:wrap;margin-top:8px} .ask button{font:inherit;font-weight:600;font-size:13px;border-radius:8px;padding:6px 12px;cursor:pointer;border:1px solid #cbd5e1;background:#fff;color:#334155}
.ask .yes{border-color:#1c7c3f;color:#1c7c3f} .ask button:hover{background:#f1f5f9}
#end{padding:12px 18px;border-top:1px solid #e2e8f0;color:#334155}
@media(max-width:560px){.top,.head{flex-wrap:wrap}.head .t{flex-basis:70%}}
@media(prefers-reduced-motion:reduce){*{transition:none!important}}
</style><div id="card"><div class="top"><div class="sign"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3 2.5 20h19L12 3zM12 10v4M12 17v.01"/></svg></div>
<div><b id="title"></b><small id="where"></small></div><span class="count" id="count"></span></div><div class="bar"><i id="bar"></i></div><div class="causes" id="causes"></div><div id="end" role="status" hidden></div></div><script>
const T=__DATA__, make=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!==undefined)e.textContent=x;return e}, at=id=>document.getElementById(id);
at("title").textContent=T.title;at("where").textContent="page "+T.page;
const items=[],state=T.causes.map(()=>"");let open=T.start;
const draw=()=>{const ruled=state.filter(s=>s).length,found=state.indexOf("found");
 items.forEach((x,i)=>{x.item.className="cause"+(state[i]==="found"?" found":state[i]?" ruled":"")+(i===open&&!state[i]?" now":"");x.no.textContent=state[i]?"✓":i+1;x.no.className="no"+(state[i]==="no"?" ok":"");
  x.body.hidden=i!==open;x.head.setAttribute("aria-expanded",i===open)});
 at("count").textContent=ruled+" of "+items.length+" checked";at("bar").style.width=(items.length?100*ruled/items.length:0)+"%";
 at("card").className=found>=0?"solved":"";at("end").hidden=!(found>=0||items.length&&ruled===items.length);
 at("end").textContent=found>=0?"Solved with: "+T.causes[found].title:"All checks of the manual are done and the problem is still there. Ask for service."};
const say=(i,s)=>{state.forEach((x,k)=>{if(s==="found"&&x==="found")state[k]=""});state[i]=s;const next=state.findIndex(x=>!x);open=s==="found"?i:next;draw()};
T.causes.forEach((c,i)=>{const item=make("div","cause"),box=make("div","box"),no=make("div","no"),head=make("button","head"),body=make("div","body");
 head.append(make("span","t",c.title));if(c.near)head.append(make("span","chip","Closest to your question"));head.append(make("small","p","page "+c.page),make("i","arrow"));head.onclick=()=>{open=open===i?-1:i;draw()};
 c.steps.forEach(s=>{const r=make("label","step"),b=make("input");b.type="checkbox";b.onchange=()=>r.classList.toggle("done",b.checked);r.append(b,make("span","",s.title),make("small","p","page "+s.page));body.append(r)});
 const ask=make("div","ask"),n=make("button","","Still not fixed, next"),y=make("button","yes","This fixed it");n.onclick=()=>say(i,"no");y.onclick=()=>say(i,"found");ask.append(n,y);body.append(ask);
 box.append(head,body);item.append(no,box);at("causes").append(item);items.push({item,no,head,body})});draw();
</script>"""


def page(tree, question, library):
    near = [library.closeness(question, " ".join(n.title for n in c.walk())) for c in tree.root.children]
    best = max(range(len(near)), key=lambda i: (near[i], -i), default=0)
    clear = len(near) > 1 and near[best] > 0 and near.count(near[best]) == 1       # one cause is closer to the question than all the others
    causes = [{"title": c.title, "page": c.page, "near": clear and i == best, "steps": [{"title": s.title, "page": s.page} for s in c.children]}
              for i, c in enumerate(tree.root.children)]
    data = json.dumps({"title": tree.title, "page": tree.root.page, "start": best if clear else 0, "causes": causes}, ensure_ascii=False)
    return PAGE.replace("__DATA__", data.replace("</", "<\\/"))
