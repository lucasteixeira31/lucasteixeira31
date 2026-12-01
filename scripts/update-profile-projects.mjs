import { readFile, writeFile } from "node:fs/promises";
function classify(repos, owner, now, released, privateEnabled) {
  const exclude=new Set([owner.toLowerCase(),"algoritimos-e-estrutura-de-dados-ii","trabalhointerdiciplinar-2026","deskflow-syncfix"]);
  const rows=[], counts={"In progress":0,"Recently active":0,"On hold":0};
  for(const r of repos){
    if(!r||r.owner?.login?.toLowerCase()!==owner.toLowerCase()||typeof r.name!=="string"||!/^[a-zA-Z0-9_.-]+$/.test(r.name)||r.archived||r.disabled||r.fork||typeof r.private!=="boolean"||(!privateEnabled&&r.private))continue;
    const t=new Set(Array.isArray(r.topics)?r.topics:[]);
    if(exclude.has(r.name.toLowerCase())||["academic","academic-project","completed","portfolio-hidden","confidential"].some(x=>t.has(x)))continue;
    let status;
    if(t.has("on-hold"))status="On hold";
    else if(t.has("in-development"))status="In progress";
    else {
      if(released.has(r.name))continue;
      const activity=Math.max(Date.parse(r.created_at)||0,Date.parse(r.pushed_at)||0);
      if(activity<now-90*86400000)continue;
      status="Recently active";
    }
    const name=r.name;
    if(r.private){
      if(t.has("portfolio-public-name")&&t.has("in-development"))rows.push({name,visibility:"Private",status});
      else counts[status]++;
    }else rows.push({name,visibility:"Public",status});
  }
  rows.sort((a,b)=>a.name.localeCompare(b.name,"en"));
  for(const [status,n] of Object.entries(counts))if(n)rows.push({name:`Private projects (${n})`,visibility:"Private",status,aggregate:true});
  return rows;
}

function render(rows, owner, privateEnabled) {
  const table=["| Project | Visibility | Status |","| --- | --- | --- |"];
  for(const r of rows){
    const name=r.name.replaceAll("_","\\_");
    table.push(`| ${r.visibility==="Public"?`[${name}](https://github.com/${owner}/${encodeURIComponent(r.name)})`:name} | ${r.visibility} | ${r.status} |`);
  }
  if(!rows.length)table.push("| No qualifying projects | — | — |");
  return table.join("\n")+"\n\n<sub>Automatically updated · Recent activity is an estimate, not a confirmed development status."+(!privateEnabled?" Private repositories are not connected.":" Private repositories are aggregated unless explicitly authorized.")+"</sub>";
}

function replaceBlock(text, body) {
  const a=text.indexOf("<!-- BEGIN AUTO PROJECTS -->"),b=text.indexOf("<!-- END AUTO PROJECTS -->");
  if(a<0||b<a||text.indexOf("<!-- BEGIN AUTO PROJECTS -->",a+1)!==-1||text.indexOf("<!-- END AUTO PROJECTS -->",b+1)!==-1)throw Error("Project markers missing or duplicated");
  return text.slice(0,a)+"<!-- BEGIN AUTO PROJECTS -->\n"+body+"\n"+text.slice(b);
}

function selfTest(){
  const owner="example",now=Date.parse("2026-12-01T00:00:00Z");
  const base={owner:{login:owner},private:false,created_at:"2026-11-29",pushed_at:"2026-11-30",topics:[]};
  const fixtures=[{...base,name:"new-public"},{...base,name:"private-sensitive",private:true},{...base,name:"allowed-private",private:true,topics:["in-development","portfolio-public-name"]},{...base,name:"not-authorized",private:true,topics:["portfolio-public-name"]},{...base,name:"held",topics:["on-hold"]},{...base,name:"old",created_at:"2025-01-01",pushed_at:"2025-01-01"},{...base,name:"released"},{...base,name:"completed",topics:["completed"]},{...base,name:"archived",archived:true},{...base,name:"fork",fork:true},{...base,name:"example"},{...base,name:"confidential-name",private:true,topics:["confidential"]},{...base,name:"TrabalhoInterdiciplinar-2026"},{...base,name:"other",owner:{login:"other"}}];
  const rows=classify(fixtures,owner,now,new Set(["released"]),true);
  const md=render(rows,owner,true);
  const check=(v)=>{if(!v)throw Error("Self-test failure")};
  check(rows.length===4);check(md.includes("Private projects (2)"));check(md.includes("allowed-private"));check(!md.includes("private-sensitive")&&!md.includes("not-authorized")&&!md.includes("confidential-name"));check(md.includes("new-public")&&md.includes("On hold"));check(!md.includes("released")&&!md.includes("completed")&&!md.includes("archived"));check(classify(fixtures,owner,now,new Set(["released"]),false).length===2);
  const original="before\n<!-- BEGIN AUTO PROJECTS -->\nold\n<!-- END AUTO PROJECTS -->\nafter";
  const updated=replaceBlock(original,md);check(updated.startsWith("before\n")&&updated.endsWith("\nafter"));check(replaceBlock(updated,md)===updated);
  let rejected=false;try{replaceBlock("missing",md)}catch{rejected=true}check(rejected);
}

selfTest();
if(process.argv.includes("--test")) {
  console.log("Project classification and privacy self-tests passed.");
} else {
  const owner=process.env.PORTFOLIO_OWNER;
  if(!owner||!/^[a-zA-Z0-9-]+$/.test(owner))throw Error("Invalid owner");
  const publicToken=process.env.GITHUB_TOKEN;
  const privateToken=process.env.PORTFOLIO_METADATA_TOKEN;
  const privateEnabled=Boolean(privateToken);
  async function get(path,token) {
    const response=await fetch("https://api.github.com"+path,{headers:{"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28",...(token?{"Authorization":"Bearer "+token}:{})},signal:AbortSignal.timeout(30000)});
    if(!response.ok)throw Error("GitHub metadata request failed: HTTP "+response.status);
    return response.json();
  }
  async function list(path,token){
    const all=[];
    for(let page=1;page<=100;page++){
      const items=await get(path+"&per_page=100&page="+page,token);
      if(!Array.isArray(items))throw Error("Invalid repository response");
      all.push(...items);
      if(items.length<100)return all;
    }
    throw Error("Repository pagination limit reached; refusing partial update");
  }
  const publicRepos=await list("/users/"+owner+"/repos?type=owner&sort=pushed",publicToken);
  const owned=privateEnabled?await list("/user/repos?affiliation=owner&visibility=all&sort=pushed",privateToken):[];
  if(privateEnabled && !owned.some(r=>r.owner?.login?.toLowerCase()===owner.toLowerCase()))throw Error("Metadata token returned no owned repositories; refusing to publish misleading results");
  console.log(privateEnabled?"Authenticated repository metadata query succeeded.":"Public-only repository metadata query succeeded.");
  const repos=[...new Map([...publicRepos,...owned].map(r=>[r.id,r])).values()];
  const released=new Set();
  for(const r of repos){
    if(r.private!==false||r.archived||r.fork||r.owner?.login?.toLowerCase()!==owner.toLowerCase()||!r.name||!/^[a-zA-Z0-9_.-]+$/.test(r.name))continue;
    if((r.topics||[]).includes("in-development"))continue;
    const releases=await get("/repos/"+owner+"/"+encodeURIComponent(r.name)+"/releases?per_page=1",publicToken);
    if(!Array.isArray(releases))throw Error("Invalid release response");
    if(releases.some(x=>!x.draft))released.add(r.name);
  }
  const body=render(classify(repos,owner,Date.now(),released,privateEnabled),owner,privateEnabled);
  const original=await readFile("README.md","utf8");
  const updated=replaceBlock(original,body);
  if(updated!==original)await writeFile("README.md",updated);
  console.log("Project table processed; no private repository metadata logged.");
}
