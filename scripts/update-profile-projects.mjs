import { readFile, writeFile } from "node:fs/promises";
function classify(repos,owner,now,released,privateEnabled){
  const academic=new Set(["algoritimos-e-estrutura-de-dados-ii","trabalhointerdiciplinar-2026"]);
  const out={ACADEMIC:[],PROJECTS:[],COMPLETED:[]};
  const counts={ACADEMIC:{},PROJECTS:{},COMPLETED:{}};
  for(const r of repos){
    if(!r||r.owner?.login?.toLowerCase()!==owner.toLowerCase()||typeof r.name!=="string"||!/^[a-zA-Z0-9_.-]+$/.test(r.name)||r.name.toLowerCase()===owner.toLowerCase()||r.archived||r.disabled||r.fork||typeof r.private!=="boolean"||(!privateEnabled&&r.private))continue;
    const t=new Set(Array.isArray(r.topics)?r.topics:[]);
    if(["portfolio-hidden","confidential"].some(x=>t.has(x)))continue;
    const n=r.name.toLowerCase();
    let category,status;
    if(academic.has(n)||t.has("academic")||t.has("academic-project")){category="ACADEMIC";status="Academic";}
    else if(t.has("completed")){category="COMPLETED";status="Completed";}
    else if(t.has("on-hold")){category="PROJECTS";status="On hold";}
    else if(t.has("in-development")){category="PROJECTS";status="In progress";}
    else if(!r.private&&released.has(r.name)){category="COMPLETED";status="Published";}
    else {
      const activity=Math.max(Date.parse(r.created_at)||0,Date.parse(r.pushed_at)||0);
      if(activity<now-90*86400000)continue;
      category="PROJECTS";status="Recently active";
    }
    if(r.private&&!t.has("portfolio-public-name")){
      counts[category][status]=(counts[category][status]||0)+1;
    }else out[category].push({name:r.name,visibility:r.private?"Private":"Public",status});
  }
  for(const k of Object.keys(out)){
    out[k].sort((a,b)=>a.name.localeCompare(b.name,"en"));
    for(const [status,n] of Object.entries(counts[k]))out[k].push({name:`Private projects (${n})`,visibility:"Private",status});
  }
  return out;
}

function render(rows,owner,privateEnabled,category){
  const labels={"algoritimos-e-estrutura-de-dados-ii":"Algorithms and Data Structures II","trabalhointerdiciplinar-2026":"Interdisciplinary Project II — Back-End","deskflow-syncfix":"Deskflow SyncFix"};
  const name=r=>labels[r.name.toLowerCase()]||r.name.replaceAll("_","\\_");
  const link=r=>r.visibility==="Public"?`[${name(r)}](https://github.com/${owner}/${encodeURIComponent(r.name)})`:name(r);
  if(category==="ACADEMIC")return rows.length?rows.map(r=>"- "+link(r)).join("\n"):"_No academic projects listed._";
  const table=["| Project | Visibility | Status |","| --- | --- | --- |",...rows.map(r=>`| ${link(r)} | ${r.visibility} | ${r.status} |`)];
  if(!rows.length)table.push("| No qualifying projects | — | — |");
  return table.join("\n");
}

function replaceBlock(text,body,category){
  const start=`<!-- BEGIN AUTO ${category} -->`,end=`<!-- END AUTO ${category} -->`;
  const a=text.indexOf(start),b=text.indexOf(end);
  if(a<0||b<a||text.indexOf(start,a+1)!==-1||text.indexOf(end,b+1)!==-1)throw Error("Project markers missing or duplicated");
  return text.slice(0,a)+start+"\n"+body+"\n"+text.slice(b);
}

function renderDiscussions(nodes,owner){
  const rows=new Map();
  const lower=owner.toLowerCase();
  const safeName=/^[A-Za-z0-9_.-]+$/;
  const escapeText=s=>s.replace(/[\u0000-\u001f\u007f-\u009f\u2028\u2029\u202a-\u202e\u2066-\u2069]/g," ").replace(/\s+/g," ").trim().replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/[\\`*_\[\]~]/g,"\\function selfTest(){");
  for(const d of nodes){
    const r=d?.repository,login=r?.owner?.login;
    if(d?.author?.login?.toLowerCase()!==lower||r?.isPrivate!==false||r?.visibility!=="PUBLIC"||typeof login!=="string"||login.toLowerCase()===lower||!safeName.test(login)||typeof r.name!=="string"||!safeName.test(r.name)||!Number.isSafeInteger(d.number)||d.number<1||typeof d.title!=="string"||!d.title.trim()||typeof d.closed!=="boolean"||!Number.isFinite(Date.parse(d.createdAt)))continue;
    const url=`https://github.com/${login}/${r.name}/discussions/${d.number}`;
    if(d.url!==url)continue;
    const status=d.answerChosenAt?"Answered":d.closed?"Closed":"Open";
    rows.set(url,{url,label:`${escapeText(r.name)} — ${escapeText(d.title)} (Discussion #${d.number})`,status,created:Date.parse(d.createdAt)});
  }
  return [...rows.values()].sort((a,b)=>b.created-a.created||a.url.localeCompare(b.url)).map(d=>`- [${d.label}](${d.url}) — ${d.status}.`).join("\n");
}

async function getDiscussions(owner,token){
  if(!token)throw Error("No GitHub Actions token");
  const query=`query PortfolioDiscussions($login: String!, $after: String) {
    user(login: $login) {
      login
      repositoryDiscussions(first: 100, after: $after, orderBy: {field: CREATED_AT, direction: DESC}) {
        pageInfo { hasNextPage endCursor }
        nodes { number title url createdAt closed answerChosenAt author { login } repository { name isPrivate visibility owner { login } } }
      }
    }
  }`;
  const nodes=[],seen=new Set();
  let after=null;
  for(let page=0;page<100;page++){
    const response=await fetch("https://api.github.com/graphql",{method:"POST",headers:{"Authorization":"Bearer "+token,"Accept":"application/vnd.github+json","Content-Type":"application/json"},body:JSON.stringify({query,variables:{login:owner,after}}),signal:AbortSignal.timeout(30000)});
    if(!response.ok)throw Error("Discussion API HTTP "+response.status);
    const body=await response.json();
    const user=body.data?.user,connection=user?.repositoryDiscussions;
    if(body.errors?.length||user?.login?.toLowerCase()!==owner.toLowerCase()||!Array.isArray(connection?.nodes)||typeof connection?.pageInfo?.hasNextPage!=="boolean")throw Error("Discussion API returned incomplete or inaccessible data");
    nodes.push(...connection.nodes);
    if(!connection.pageInfo.hasNextPage)return nodes;
    after=connection.pageInfo.endCursor;
    if(typeof after!=="string"||!after||seen.has(after))throw Error("Invalid discussion pagination");
    seen.add(after);
  }
  throw Error("Discussion pagination limit reached");
}

function discussionSelfTest(){
  const owner="example";
  const d={number:12,title:"Fix [clipboard]",url:"https://github.com/upstream/project/discussions/12",createdAt:"2026-12-01T00:00:00Z",closed:false,answerChosenAt:null,author:{login:owner},repository:{name:"project",isPrivate:false,visibility:"PUBLIC",owner:{login:"upstream"}}};
  const second={...d,number:13,url:"https://github.com/upstream/project/discussions/13",title:"Another fix",createdAt:"2026-12-02T00:00:00Z",closed:true,answerChosenAt:"2026-12-02T01:00:00Z"};
  const rows=renderDiscussions([d,d,second,{...d,title:"PRIVATE",repository:{...d.repository,isPrivate:true,visibility:"PRIVATE"}},{...d,title:"OWN",repository:{...d.repository,owner:{login:owner}}},{...d,title:"WRONG",author:{login:"other"}},{...d,title:"BAD LINK",url:"https://example.com"}],owner);
  if(rows.split("\n").length!==2||!rows.startsWith("- [project — Another fix")||!rows.includes("Answered.")||!rows.includes("Fix \\[clipboard\\]")||!rows.includes("Open.")||/PRIVATE|OWN|WRONG|BAD LINK/.test(rows))throw Error("Discussion privacy/render test failed");
  const closed=renderDiscussions([{...d,closed:true}],owner);
  if(!closed.endsWith("Closed."))throw Error("Discussion status test failed");
  if(renderDiscussions([{...d,repository:{...d.repository,visibility:"INTERNAL"}}],owner)!=="")throw Error("Non-public discussion test failed");
}

function selfTest(){
  const owner="example",now=Date.parse("2026-12-01T00:00:00Z");
  const b={owner:{login:owner},private:false,created_at:"2026-11-29",pushed_at:"2026-11-30",topics:[]};
  const fixtures=[{...b,name:"new-public"},{...b,name:"secret-active",private:true},{...b,name:"allowed-private",private:true,topics:["portfolio-public-name"]},{...b,name:"private-completed",private:true,topics:["completed","portfolio-public-name"]},{...b,name:"private-school",private:true,topics:["academic"]},{...b,name:"released"},{...b,name:"active-release",topics:["in-development"]},{...b,name:"done",topics:["completed"]},{...b,name:"held",topics:["on-hold"]},{...b,name:"school",topics:["academic","in-development"]},{...b,name:"TrabalhoInterdiciplinar-2026"},{...b,name:"hidden",private:true,topics:["confidential","in-development","portfolio-public-name"]},{...b,name:"fork",fork:true},{...b,name:"archived",archived:true},{...b,name:"example"},{...b,name:"old",created_at:"2025-01-01",pushed_at:"2025-01-01"}];
  const rows=classify(fixtures,owner,now,new Set(["released","active-release"]),true);
  const check=x=>{if(!x)throw Error("Self-test failure")};
  check(rows.PROJECTS.length===5&&rows.COMPLETED.length===3&&rows.ACADEMIC.length===3);
  check(rows.PROJECTS.find(r=>r.name==="allowed-private").status==="Recently active");
  check(rows.COMPLETED.find(r=>r.name==="private-completed").status==="Completed");
  check(rows.COMPLETED.find(r=>r.name==="released").status==="Published");
  check(rows.PROJECTS.find(r=>r.name==="active-release").status==="In progress");
  check(rows.COMPLETED.find(r=>r.name==="done").status==="Completed");
  const md=Object.keys(rows).map(k=>render(rows[k],owner,true,k)).join("\n");
  check(!["secret-active","private-school","hidden","archived"].some(n=>md.includes(n)));
  check(md.includes("private-completed")&&!md.includes("https://github.com/example/private-completed")&&!md.includes("https://github.com/example/allowed-private"));
  check(md.includes("allowed-private")&&md.includes("Private projects (1)"));
  const revoked=classify(fixtures.map(r=>r.name==="allowed-private"?{...r,topics:[]}:r),owner,now,new Set(["released","active-release"]),true);
  check(!revoked.PROJECTS.some(r=>r.name==="allowed-private")&&revoked.PROJECTS.some(r=>r.name==="Private projects (2)"));
  check(Object.values(classify(fixtures,owner,now,new Set(["released"]),false)).flat().every(r=>r.visibility==="Public"));
  const original="before\n<!-- BEGIN AUTO PROJECTS -->\nold\n<!-- END AUTO PROJECTS -->\nafter";
  const updated=replaceBlock(original,md,"PROJECTS");check(updated.startsWith("before\n")&&updated.endsWith("\nafter")&&replaceBlock(updated,md,"PROJECTS")===updated);
  let rejected=false;try{replaceBlock("missing",md,"PROJECTS")}catch{rejected=true}check(rejected);
}
selfTest();
discussionSelfTest();
if(process.argv.includes("--test")) {
  console.log("Project and discussion classification, rendering and privacy self-tests passed.");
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
  // Read private topics explicitly; fail closed if the metadata request fails.
  let privateTopicsRead=0, privateTopicOptIns=0;
  for(const r of repos){
    if(r.private!==true||r.owner?.login?.toLowerCase()!==owner.toLowerCase()||typeof r.name!=="string"||!/^[a-zA-Z0-9_.-]+$/.test(r.name))continue;
    const details=await get("/repos/"+owner+"/"+encodeURIComponent(r.name)+"/topics",privateToken);
    if(!Array.isArray(details.names)||details.names.some(n=>typeof n!=="string"))throw Error("Invalid private repository topics response");
    r.topics=details.names;
    privateTopicsRead++;
    if(r.topics.includes("portfolio-public-name"))privateTopicOptIns++;
  }
  console.log("Private topics checked: "+privateTopicsRead+"; repositories with opt-in topic: "+privateTopicOptIns+". No names logged.");

  const released=new Set();
  for(const r of repos){
    if(r.private!==false||r.archived||r.fork||r.owner?.login?.toLowerCase()!==owner.toLowerCase()||!r.name||!/^[a-zA-Z0-9_.-]+$/.test(r.name))continue;
    if((r.topics||[]).includes("in-development"))continue;
    const releases=await get("/repos/"+owner+"/"+encodeURIComponent(r.name)+"/releases?per_page=1",publicToken);
    if(!Array.isArray(releases))throw Error("Invalid release response");
    if(releases.some(x=>!x.draft))released.add(r.name);
  }
  const classified=classify(repos,owner,Date.now(),released,privateEnabled);
  const original=await readFile("README.md","utf8");
  let updated=original;
  for(const category of Object.keys(classified))updated=replaceBlock(updated,render(classified[category],owner,privateEnabled,category),category);
  // Use the workflow token only; never query discussions with private metadata credentials.
  try {
    const discussions=await getDiscussions(owner,publicToken);
    const list=renderDiscussions(discussions,owner);
    // A zero-result response can indicate restricted token visibility. Keep known
    // public entries rather than silently replacing them with an empty list.
    if(!list && /<!-- BEGIN AUTO DISCUSSIONS -->[\s\S]*?https:\/\/github\.com\/[\s\S]*?<!-- END AUTO DISCUSSIONS -->/.test(original))throw Error("No visible public discussions; preserving existing section");
    updated=replaceBlock(updated,list||"_No public discussions listed._","DISCUSSIONS");
    console.log("Public discussion list refreshed.");
  } catch(error) {
    console.warn("::warning::Discussion refresh unavailable; existing contribution list preserved. Check GitHub token access.");
  }
  if(updated!==original)await writeFile("README.md",updated);
  const authorizedCount=Object.values(classified).flat().filter(r=>r.visibility==="Private"&&!/^Private projects \(\d+\)$/.test(r.name)).length;
  console.log("Project table processed; authorized private names: "+authorizedCount+". No private repository names logged.");
}
