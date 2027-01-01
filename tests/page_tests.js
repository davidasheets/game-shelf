// Runs inside the real page, in a real browser. test_page.py adds it to the end of the page's script and reports each test.
// The games are in test_page.py: Full has everything, Bare nothing, Tucked is only in a hidden category and gone,
// Lent is shared by a friend and was played on an unknown date.
const pageTests=[];
const test=(name,run)=>pageTests.push([name,run]);
const same=(got,want,what)=>{const [a,b]=[got,want].map(x=>JSON.stringify(x));if(a!==b)throw Error(`${what}: got ${a}, wanted ${b}`)};
const titles=()=>{drawRest();return [...new Set([...$("list").querySelectorAll(".game")].map(b=>byId.get(b.dataset.id).title))].sort()};
const sideBox=k=>$("side").querySelector(`[data-kind="${k}"]`);
const ticks=k=>[...sideBox(k).querySelectorAll(`[data-tick="${k}"]`)].map(input=>({input,label:input.nextElementSibling.textContent,count:input.parentElement.lastElementChild.textContent}));
const leave=()=>document.activeElement?.blur();  // the boxes aren't drawn anew while the cursor is in one
const openBox=k=>{leave();if(!boxOf(k)){S.filters.push(newBox(k));render()}};
const tick=(k,label)=>{
  const found=ticks(k).filter(t=>t.label===label);
  if(found.length!==1)throw Error(`${found.length} choices called "${label}" in ${k}: ${ticks(k).map(t=>t.label)}`);
  found[0].input.click();
};
const pickIn=(select,value)=>{select.value=value;if(select.value!==value)throw Error(`No choice "${value}"`);select.dispatchEvent(new Event("change",{bubbles:true}))};
const ALL=["Bare","Full","Lent","Tucked"],without=(...some)=>ALL.filter(t=>!some.includes(t));

// ---- the "none" choice of every filter with a list
const NONE={dlc:["No DLC",without("Full")],cats:["No category",["Bare","Lent","Tucked"]],genres:["No genre",without("Full")],series:["No series",without("Full")],features:["Not known",without("Full")],tags:["No tags",without("Full")],developer:["Unknown",without("Full")],
  publisher:["Unknown",without("Full")],fav:["Not favorites",without("Full")],own:["Your own",without("Lent")],progress:["No status",without("Full")],drive:["No known drive",without("Full")],status:["Not installed",["Bare","Lent"]]};
for(const [k,[label,want]] of Object.entries(NONE)){
  test(`${KINDS[k].name}: "${label}" shows exactly the games without one`,()=>{
    openBox(k);tick(k,label);
    same(titles(),want,"Ticked");
    same(ticks(k).filter(t=>t.input.checked).map(t=>t.label),[label],"What is ticked");
    tick(k,label);same(titles(),ALL,"Unticked again");
  });
  test(`${KINDS[k].name}: "Is none of ${label}" shows the others`,()=>{
    openBox(k);tick(k,label);pickIn(sideBox(k).querySelector("[data-mode]"),"none");
    same(titles(),without(...want),"Shown");
  });
  test(`${KINDS[k].name}: "${label}" survives a saved view and a refresh`,async()=>{
    openBox(k);tick(k,label);await saveView("Kept");clearBoxes();render();same(titles(),ALL,"Cleared");
    openView("Kept");same(titles(),want,"Opened");
    take(await api("library"));same(titles(),want,"Refreshed");
  });
}
test("No category works while every category is hidden",()=>{
  lib.hidden=Object.keys(lib.categories);take(lib);
  same(ticks("cats").map(t=>t.label),["No category"],"Choices");
  tick("cats","No category");
  same(ticks("cats").map(t=>[t.label,t.input.checked,t.count]),[["No category",true,"4"]],"Choices once ticked");same(titles(),ALL,"Shown");
});
test("No category can be combined with a category",()=>{
  tick("cats","No category");tick("cats","Later (Steam)");same(titles(),ALL,"Any of");
  pickIn(sideBox("cats").querySelector("[data-mode]"),"all");same(titles(),[],"All of");
});

// ---- the "none" choice of every date
for(const [k,want] of Object.entries({lastPlayed:["Bare","Tucked"],added:without("Full"),installedAt:without("Full"),updatedAt:without("Full")}))
  test(`${KINDS[k].name}: "${KINDS[k].none}" shows exactly the games without a date`,()=>{
    openBox(k);pickIn(sideBox(k).querySelector("[data-when]"),"none");same(titles(),want,"Shown");
    pickIn(sideBox(k).querySelector("[data-when]"),"any");same(titles(),ALL,"Any time");
  });

// ---- "Also show games without one" of every number
for(const k of Object.keys(KINDS).filter(k=>KINDS[k].num))
  test(`${KINDS[k].name}: games without one are left out until you ask for them`,()=>{
    openBox(k);boxOf(k).lo="0";render();
    const has=entries.filter(g=>KINDS[k].num(g)!=null).map(g=>g.title).sort();
    same(titles(),has,"From 0");
    const blank=sideBox(k).querySelector("[data-blank]");
    if(KINDS[k].full)return same([blank,has],[null,ALL],"Every game has one");
    if(has.length===ALL.length)throw Error("No game is without one, so this tests nothing");
    blank.click();same(titles(),ALL,"With games without one");
  });
// ---- from and to the wrong way round
const typeEnd=(k,end,text)=>{
  const box=sideBox(k).querySelector(`[data-end="${end}"]`);
  box.focus();if(document.activeElement!==box)throw Error("The cursor isn't in the box");
  box.value=text;box.dispatchEvent(new Event("input",{bubbles:true}));clearTimeout(filterTyping);render();  // without the wait until you stop typing
};
const redBoxes=()=>[...$("side").querySelectorAll(".fbox.backwards")].map(b=>b.dataset.kind);
for(const k of Object.keys(KINDS).filter(k=>KINDS[k].num))
  test(`${KINDS[k].name}: the box is red while "from" is higher than "to"`,()=>{
    openBox("minutes");openBox("year");openBox(k);
    typeEnd(k,"lo","1");same(redBoxes(),[],"Only from");
    typeEnd(k,"hi","0");same(redBoxes(),[k],"1 to 0");
    same([...sideBox(k).querySelectorAll("[data-end]")].map(i=>i.getAttribute("aria-invalid")),["true","true"],"Told to screen readers");
    same(sideBox(k).querySelector("[data-end]").title!=="",true,"Explained");
    same(titles(),ALL,"1 to 0 filters nothing");
    same([used(boxOf(k)),sideBox(k).querySelector("[data-live]").textContent],[false,""],"Not shown as on");
    leave();folded[k]=1;renderSide();same(redBoxes(),[k],"Folded");folded={};renderSide();
    typeEnd(k,"hi","1");same(redBoxes(),[],"1 to 1");
    typeEnd(k,"lo","10");same(redBoxes(),[k],"10 to 1");
    typeEnd(k,"hi","9.5");same(redBoxes(),[k],"10 to 9.5");
    typeEnd(k,"hi","20");same(redBoxes(),[],"10 to 20, compared as numbers");
    same([...sideBox(k).querySelectorAll("[aria-invalid],[data-end][title]")].length,0,"No explanation left");
    same(titles(),entries.filter(g=>{const n=KINDS[k].num(g);return n!=null&&n>=10&&n<=20}).map(g=>g.title).sort(),"10 to 20 filters again");
    typeEnd(k,"hi","2");typeEnd(k,"hi","");same(redBoxes(),[],"No to");
  });
test("The red comes and goes by itself after typing",async()=>{
  openBox("year");
  const type=async(end,text)=>{const box=sideBox("year").querySelector(`[data-end="${end}"]`);box.focus();box.value=text;box.dispatchEvent(new Event("input",{bubbles:true}));await new Promise(r=>setTimeout(r,350))};
  await type("lo","5");await type("hi","1");same(redBoxes(),["year"],"5 to 1");
  await type("hi","12");same(redBoxes(),[],"5 to 12");
});
test("A red box leaves the other filters working, and is still red after opening again",async()=>{
  openBox("genres");tick("genres","RPG");openBox("year");
  typeEnd("year","lo","3000");typeEnd("year","hi","1");
  same(titles(),["Full"],"The other filter");
  leave();await reopen();
  same([redBoxes(),titles()],[["year"],["Full"]],"Opened again");
});
test("The red of a box is seen over the color of a filter in use",()=>{
  openBox("year");typeEnd("year","lo","2");const fine=getComputedStyle(sideBox("year")).borderTopColor;
  typeEnd("year","hi","1");const wrong=getComputedStyle(sideBox("year"));
  same([wrong.borderTopColor===fine,wrong.boxShadow==="none"],[false,false],"Same color, no outline");
});
test("Every filter is covered by one of these tests",()=>
  same(Object.keys(KINDS).filter(k=>!KINDS[k].num&&!KINDS[k].date&&!(k in NONE)),["store"],"Filters without a test"));

// ---- grouping
for(const [by,name] of Object.entries({category:"No category",genre:"No genre",series:"No series",added:"No date",feature:"Features not known",rating:"No age rating",developer:"Unknown developer",publisher:"Unknown publisher",year:"Unknown year",
  reviews:"No reviews",critics:"No critic score",installedAt:"Not installed",installSize:"Size not known",played:"Not played",progress:"No status",score:"No score",drive:"No known drive"}))
  test(`Group by ${by}: "${name}" holds the games without one, and comes last`,()=>{
    lib.favorites=[];take(lib);pickIn($("group"),by);
    const heads=items.filter(x=>"head" in x),held=[];let now;
    for(const x of items)"head" in x?now=x.head:now===name&&held.push(x.title);
    same(heads.at(-1).head,name,"Last group");
    same(held.sort(),by==="played"?["Bare","Tucked"]:without("Full"),"Games in it");
  });
test("A developer called Unknown something isn't taken for an unknown one",()=>{
  lib.favorites=[];lib.games.find(g=>g.title==="Bare").developer="Unknown Worlds";lib.games.find(g=>g.title==="Lent").developer="Zebra";take(lib);
  pickIn($("group"),"developer");
  same(items.filter(x=>"head" in x).map(x=>x.head),["Able","Unknown Worlds","Zebra","Unknown developer"],"Groups");
});

const press=async(button,done)=>{button.click();for(let i=0;i<200&&!done();i++)await new Promise(r=>setTimeout(r,10));if(!done())throw Error("Nothing happened")};

// ---- installing
test("A game that's being installed names its store",()=>{
  const says=(title,x)=>{const game=lib.games.find(g=>g.title===title);coming.clear();coming.set(game.id,{game,until:Infinity,...x});showLeaving();return $("leaveBusy").textContent};
  const bare=lib.games.find(g=>g.title==="Bare"),store=bare.store;
  for(const [key,name] of Object.entries(STORES).filter(([k])=>k!=="custom")){
    bare.store=key;
    same(says("Bare",{begun:true,part:.25,total:4e9}),`${name} Installing Bare… 25%`,`${name}, part known`);
    same(says("Bare",{begun:true,part:null}),`${name} Installing Bare…`,`${name}, part not known`);
    same(says("Bare",{begun:false,part:null}),`Waiting for ${name} to install Bare…Cancelled there? Hide this`,`${name}, not begun`);
  }
  bare.store=store;coming.clear();showLeaving();
});

test("An install that wasn't started here shows up by itself, and is noticed when it's done",async()=>{
  const real=api,bare=lib.games.find(g=>g.title==="Bare"),asked=[];let answer={ids:[],progress:{[bare.id]:[1,4],"gog:unknown":[1,4]},still:[]};
  const until=async what=>{for(let i=0;i<900&&!what();i++)await new Promise(r=>setTimeout(r,10));if(!what())throw Error("Nothing happened")};
  api=async(what,body)=>{if(what==="refresh")return lib;if(what!=="installing")return real(what,body);asked.push(body.ids);return answer};
  try{
    settled.add(bare.id);due=true;
    await until(()=>$("leaveBusy").textContent===`${STORES[bare.store]} Installing Bare… 25%`);
    same([...coming.keys()],[bare.id],"Only games in the list");same(asked[0],[],"Not asked for");
    coming.get(bare.id).until=Date.now()+2500;answer={...answer,still:[bare.id]};
    await until(()=>!coming.size);same($("leaveBusy").textContent,"","A paused one goes away");
    answer={ids:[],progress:{[bare.id]:[2,4]},still:[]};due=true;await until(()=>coming.size);
    answer={ids:[bare.id],progress:{},still:[]};await until(()=>settled.has(bare.id));same($("leaveBusy").textContent,"","Done");
  }finally{api=real;coming.clear();settled.clear();showLeaving()}
});

test("Sizes from 5 GB up are in whole GB",()=>{
  same([null,3e5,75e7,1e9,4.94e9,4.96e9,5e9,5.4e9,5.5e9,87.6e9,999.4e9,999.6e9,1.254e12].map(bytes),["","1 MB","750 MB","1.0 GB","4.9 GB","5 GB","5 GB","5 GB","6 GB","88 GB","999 GB","1.00 TB","1.25 TB"],"Shown");
});

// ---- the Settings window
const choose=async(k,v)=>{const box=$("prefs").querySelector(`[data-setting="${k}"]`);await press({click:()=>{if(SETTINGS[k].tick)return void(box.checked!==(v===SETTINGS[k].tick)?box.click():box.dispatchEvent(new Event("change",{bubbles:true})));box.value=v;box.dispatchEvent(new Event("change",{bubbles:true}))}},()=>lib.settings[k]===v)};
test("Every choice in Settings can be made and is kept",async()=>{
  $("settings").click();
  for(const [k,s] of Object.entries(SETTINGS)){
    const box=$("prefs").querySelector(`[data-setting="${k}"]`);same(s.tick?box.checked:box.value,s.tick?false:s.choices[0][0],`${k} at first`);
    for(const [v] of [...s.choices].reverse()){await choose(k,v);same((await api("library")).settings[k],v,`${k} ${v}`)}
  }
  await choose("messages","10");$("prefs").close();$("settings").click();same($("prefs").querySelector('[data-setting="messages"]').value,"10","Opened again");
  await choose("messages","5");$("prefs").close();
});
test("A setting without a choice works as the first one offered",()=>{
  for(const none of[{},undefined]){
    lib.settings=none;
    same(Object.keys(SETTINGS).map(setting),["5","5","back","show","weekly","start","off"],"Used");
    $("settings").click();same([...$("prefs").querySelectorAll("select")].map(s=>s.value),["5","5","back","weekly","start","US"],"Shown");same($("prefs").querySelector("[type=checkbox]").checked,false,"Not ticked");$("prefs").close();
  }
});
test("Ticking the box for DLC that isn't for sale shows the games without it at once, and stays as it was if it can't be saved",async()=>{
  const real=api,was=[lib.games,lib.settings],full=lib.games.find(g=>g.title==="Full"),mine=[{name:"Mine",id:"7"}],now=ignore=>[{...full,sharedBy:"",dlc:{owned:mine,total:ignore?1:2,unowned:[],unsold:ignore?0:1,unasked:0}}];
  let ignore=false,fail=false;
  api=async(path,body)=>path==="library"?{...lib,games:now(ignore),settings:{unsoldDlc:ignore?"ignore":"show"}}:path==="settings"?fail?Promise.reject(Error("Not saved.")):(ignore=body.value==="ignore",{settings:{unsoldDlc:body.value}}):{ids:[]};
  const seen=()=>{openGame(lib.games[0].id);const all=[...$("detail").querySelectorAll("details.dlc summary")].map(s=>s.textContent);$("detail").close();return all},box=()=>$("prefs").querySelector('[data-setting="unsoldDlc"]');
  try{
    lib.games=now(false);take(lib);same(seen(),["DLC: 1 of 2 owned","Unowned DLC (1)"],"At first");
    $("settings").click();box().click();await patient(()=>lib.games[0].dlc.total===1);$("prefs").close();
    same([seen(),entries[0].dlcs],[["DLC: 1 of 1 owned"],{owned:1,total:1,unowned:0}],"Ticked");
    const g=()=>entries[0],all=()=>[["dlc","dlcOwned","dlcUnowned"].map(k=>FIELDS[k].show(g())),["dlc","dlcOwned","dlcUnowned"].map(k=>FIELDS[k].sort(g())),KINDS.dlc.of(g()),KINDS.dlcOwned.num(g()),KINDS.dlcUnowned.num(g())];
    same(all(),[["1 of 1","1","0"],[1,1,0],["yes"],1,0],"Columns, sorts and filters");
    lib.games[0].dlc=null;take(lib);same(all(),[["","",""],[null,null,null],["no"],null,null],"With nothing left it has no DLC");lib.games=now(true);take(lib);
    $("settings").click();same(box().checked,true,"Still ticked");fail=true;box().click();await patient(()=>$("prefs").textContent.includes("Not saved."));same([box().checked,lib.games[0].dlc.total],[true,1],"Not saved");
    fail=false;box().click();await patient(()=>lib.games[0].dlc.total===2);$("prefs").close();same(seen(),["DLC: 1 of 2 owned","Unowned DLC (1)"],"Back as it was");
  }finally{api=real;$("prefs").close();$("detail").close();[lib.games,lib.settings]=was;take(lib)}
});
test("Saved views in a strange form can still be shown",()=>{
  const odd=[null,5,"x",[],{},[null],{a:null}],keys=Object.keys(clean({}));
  for(const v of odd){
    const views={Odd:v&&typeof v==="object"&&!Array.isArray(v)?v:{}};
    for(const k of keys)views[k]={...S,[k]:v};
    for(const last of[{settings:v,name:v},{settings:{...S,filters:v,sort:v},name:"Odd"},{settings:{...S,filters:[{k:"store",on:v,mode:v,lo:v,hi:v}]},name:"none"}]){
      lib.views=views;lib.lastView=last;take({...lib});
      for(const name of Object.keys(views)){S=allowed(clean(views[name]));viewText(S);render()}
      S=allowed(clean(last.settings));render();
    }
  }
});
test("Messages stay as long as was chosen",()=>{
  const real=setTimeout,times=[];
  try{
    window.setTimeout=(f,t)=>{times.push(t);return 0};
    for(const v of["5","10","stay"]){lib.settings={messages:v};toast("Hello");same([$("toast").hidden,!!$("toast").querySelector("button")],[false,v==="stay"],v)}
  }finally{window.setTimeout=real}
  same(times,[5000,10000],"Times");
  $("toast").querySelector("button").click();same($("toast").hidden,true,"Closed");$("toast").textContent="";
});
test("Clicking what is being installed opens that game, and a click isn't lost while the numbers change",()=>{
  const full=lib.games.find(g=>g.title==="Full"),bare=lib.games.find(g=>g.title==="Bare");
  try{
    coming.clear();leaving.clear();
    coming.set(full.id,{game:full,until:Infinity,begun:true,part:.1,total:1e9});leaving.set(bare.id,{game:bare,until:Infinity,part:.5});showLeaving();
    const [first,second]=$("leaveBusy").children;
    same([$("leaveBusy").children.length,first.tagName,first.dataset.busy,second.dataset.busy],[2,"BUTTON",bare.id,full.id],"Buttons");
    second.focus();coming.get(full.id).part=.2;showLeaving();
    same([$("leaveBusy").children[1]===second,document.activeElement===second,second.textContent.includes("20%")],[true,true,true],"The same button");
    second.querySelector("progress").click();same([$("detail").open,byId.get($("detail").dataset.id).title],[true,"Full"],"Installing");$("detail").close();
    first.click();same(byId.get($("detail").dataset.id).title,"Bare","Uninstalling");$("detail").close();
    $("stripBusy").lastElementChild.click();same(byId.get($("detail").dataset.id).title,"Full","With the left panel folded");$("detail").close();
    leaving.clear();showLeaving();same([$("leaveBusy").children.length,$("leaveBusy").firstChild.dataset.busy],[1,full.id],"One left");
  }finally{coming.clear();leaving.clear();showLeaving();if($("detail").open)$("detail").close()}
});
test("Names of installed and uninstalled games are links that open the game",()=>{
  const g=t=>lib.games.find(g=>g.title===t),links=()=>[...$("toast").querySelectorAll("a")].map(a=>a.textContent),light=c=>{const p=document.createElement("canvas").getContext("2d");p.fillStyle=c;p.fillRect(0,0,1,1);const v=[...p.getImageData(0,0,1,1).data].slice(0,3).map(n=>(n/=255)<=.04045?n/12.92:((n+.055)/1.055)**2.4);return .2126*v[0]+.7152*v[1]+.0722*v[2]};
  const messages=lib.settings;
  try{
    for(const v of ["5","stay"]){
      lib.settings={messages:v};
      toast([...withCommas([g("Full"),{id:"steam:none",title:"<b>Left"},g("Bare")])," are installed."]);
      same([$("toast").firstChild.textContent,links()],["Full, <b>Left, Bare are installed.",["Full","Bare"]],"One that isn't in the library is only a name");
      const a=$("toast").querySelector("a"),[x,y]=[getComputedStyle(a).color,getComputedStyle($("toast")).backgroundColor].map(light),contrast=(Math.max(x,y)+.05)/(Math.min(x,y)+.05);
      if(contrast<4.5||!getComputedStyle(a).textDecorationLine.includes("underline"))throw Error("Hard to read: "+contrast);
      $("toast").querySelectorAll("a")[1].click();
      same([$("detail").open,byId.get($("detail").dataset.id).title,$("toast").hidden,location.hash],[true,"Bare",true,""],"Opened");$("detail").close();
    }
    toast("Just <i>text");same([$("toast").textContent.replace("×",""),links()],["Just <i>text",[]],"Text");
  }finally{lib.settings=messages;$("toast").hidden=true;if($("detail").open)$("detail").close()}
});
test("New installs are looked for as often as was chosen",()=>{
  const now=Date.now;let time=now();Date.now=()=>time;
  const looks=(seconds,busy=0)=>{let n=0;for(let i=0;i<seconds;i++){time+=1000;n+=timeToLook(busy)}return n};
  try{
    for(const [v,s] of[["5",5],["15",15],["60",60]]){
      lib.settings={installs:v};due=true;same(looks(1),1,`${v}, right away`);
      closer=0;same([looks(s-1),looks(1)],[0,1],v);closer=0;
    }
    lib.settings={installs:"refresh"};due=true;same(looks(1),1,"Refreshed");
    same(looks(60),4,"A few closer looks when there may be one");same(looks(9999),0,"Only on refresh");
    same(looks(10,1),5,"A known install is followed whatever was chosen");
  }finally{Date.now=now;closer=0;due=true;lookedAt=0}
});
test("My games are read again as was chosen",async()=>{
  const real=api;let reads=0;api=async(what,body)=>{if(what==="refresh"){reads++;return lib}return real(what,body)};
  const back=async()=>{reads=0;lastRefresh=Date.now()-6e4;dispatchEvent(new Event("focus"));await 0;return reads};
  try{
    for(const [v] of SETTINGS.games.choices){lib.settings={games:v};same(await back(),v==="refresh"?0:1,v)}
    touched=0;same(inUse(),false,"Nobody is busy");
    dispatchEvent(new Event("wheel"));same(inUse(),true,"Scrolling");touched=0;
    $("settings").click();touched=0;same(inUse(),true,"A window is open");$("prefs").close();
    $("gear").open=true;same(inUse(),true,"A menu is open");$("gear").open=false;
  }finally{api=real;touched=0}
});

// ---- the stores' own wishlists
const patient=async(ready,seconds=4)=>{for(let i=0;i<seconds*50&&!ready();i++)await new Promise(r=>setTimeout(r,20))};
test("Store wishlists are brought in, with a warning about games already owned",async()=>{
  const real=askWish,before=wish,sort=wsort,sent=[],seen=()=>[...$("wlist").querySelectorAll(".wname b")].map(b=>b.textContent);
  const w=(id,title,steam,from)=>({id,ids:[],title,steam,thumb:"",want:null,told:false,added:1,checked:0,usual:null,low:null,deals:[],from});
  const games=[w("steam:9","Another","9",["steam"]),w("gog:8","Full","",["gog","steam"]),w("steam:4","Lent","4",["steam"])];
  askWish=async body=>{
    sent.push(body.action+(body.store||"")+(body.again?" again":""));
    if(body.action==="stores")return {accounts:{steam:{known:true,name:"<Me>"},gog:{known:true,name:""}}};
    if(body.store==="gog")throw Error("GOG didn't show your wishlist.");
    return {games,daily:false,due:false,new:["a","b","c"],already:0,leftOut:1,gone:0,full:0};
  };
  try{
    wish={games:[],daily:false,due:false};wsort="title";showPage("wish");
    $("wbring").click();await patient(()=>$("winto").open);const d=$("winto"),said=s=>d.querySelector(`[data-said="${s}"]`).textContent;
    same(d.textContent.includes("Account: <Me>"),true,"Whose");
    d.querySelector("[data-go]").click();await patient(()=>!d.querySelector("[data-go]").disabled);
    same([sent,said("steam"),said("gog")],[["stores","bringsteam","bringgog"],"Added 3 games. 1 left out, removed here earlier. Tick the box below to bring in removed games too.","GOG didn't show your wishlist."],"Said");
    same(d.querySelector("[data-own]").textContent,"You already own one of them: Full (owned on Steam, on your GOG and Steam wishlists).","A shared game isn't owned");
    const box=d.querySelector("[data-again]");same(box.checked,false,"Removed games stay away at first");
    sent.length=0;box.click();d.querySelector("[data-go]").click();await patient(()=>!d.querySelector("[data-go]").disabled);same(sent,["bringsteam again","bringgog again"],"With them");d.close();
    $("wbring").click();await patient(()=>$("winto").open);same(d.querySelector("[data-again]").checked,false,"Off again the next time");d.close();
    same($("wnote").textContent,"You already own a game on your wishlist: Full (owned on Steam, on your GOG and Steam wishlists).×","On the page");
    same(seen(),["Another","Full","Lent"],"By title");
    same($("wlist").querySelectorAll(".wgame")[1].textContent.includes("On your GOG and Steam wishlists"),true,"Where it's from");
    same(ownedLines([[games[0],"Epic"],[{...games[1],from:[]},"GOG"]]).map(t=>t.replace(/<[^>]*>/g,"")),["Another (owned on Epic, on your Steam wishlist)","Full (owned on GOG)"],"One added by hand is on no store's wishlist");
    const says=more=>{wish={...wish,games:[{...games[0],...more}]};drawWish();return $("wlist").querySelector(".wprice").textContent};
    same([says({}),says({checked:5}),says({checked:5,ids:["1"]}),says({gogAt:5}),says({gogAt:5,checked:4,deals:[{store:"GOG",price:3,usual:6,link:"https://www.gog.com/game/x"}]})],["No price yet","Not found at CheapShark","No shop has it now","GOG has no price for it","$3.00"],"Without a price");
    const deal=link=>[{store:"GOG",price:3,usual:6,link}],shark="https://www.cheapshark.com/redirect?dealID=x",gog="https://www.gog.com/game/x";
    const source=more=>{says(more);const s=$("wlist").querySelector("[data-checked]");return s&&[$("wlist").querySelector(".wgame .cfrom").textContent,s.dataset.checked]};
    same([{},{checked:5},{gogAt:7},{gogAt:7,checked:5},{gogAt:7,deals:deal(gog)},{gogAt:7,checked:9,ids:["1"],deals:deal(gog)},{gogAt:7,checked:9,ids:["1"],deals:deal(shark)},{gogAt:7,checked:9,ids:["1"]}].map(source),
      [null,["CheapShark","5"],...Array(4).fill(["GOG","7"]),...Array(2).fill(["CheapShark","9"])],"Where the price is from");
    wish={...wish,games};
    wsort="own";drawWish();same(seen(),["Full","Another","Lent"],"Owned first");
    wish={...wish,games:[...games,w("gog:7","Bare","",["gog"])]};wsort="title";drawWish();$("wnote").querySelector("[data-wown]").click();
    same([wsort,seen()],["own",["Bare","Full","Another","Lent"]],"Shown first");
    const bodies=[],before2=askWish;askWish=async body=>{bodies.push(body);return {}};
    $("wnote").querySelector("[data-wownx]").click();
    same([$("wnote").textContent,bodies],["",[{action:"own-seen",ids:["gog:8","gog:7"]}]],"Closed");
    same($("wlist").textContent.includes("You own this on Steam"),true,"Still said beside the game");
    wish={...wish,games:wish.games.map(g=>g.title==="Full"?{...g,ownSeen:false}:g)};drawWish();
    same($("wnote").textContent.startsWith("You already own a game on your wishlist: Full ("),true,"Added again");
    askWish=async()=>{throw Error("Not saved.")};$("wnote").querySelector("[data-wownx]").click();await patient(()=>$("wnote").textContent);
    same($("toast").textContent.startsWith("Not saved."),true,"Shown again if it couldn't be saved");askWish=before2;
  }finally{askWish=real;wish=before;wsort=sort;$("wsort").value=sort;localStorage.removeItem("shelfWishSort");$("winto").close();showPage("games")}
});

test("Buttons for a store say whether they open the game's page or search",()=>{
  const before=[wish,wopen,lib.settings,give,wsort],page="https://www.gog.com/en/game/air",search="https://www.gog.com/en/games?query=Air",shark="https://www.cheapshark.com/redirect?dealID=x";
  const buttons=more=>{
    wish={games:[{id:"g1",ids:[],title:"Air",steam:"",thumb:"",want:null,told:false,added:1,checked:0,gogAt:0,usual:null,low:null,deals:[],from:[],page:"",...more}],daily:false,due:false};drawWish();
    return [...$("wlist").querySelectorAll(".wacts a")].map(a=>[a.textContent,a.getAttribute("href")])};
  const deal=(store,link)=>({store,price:3,usual:6,link}),steam="https://store.steampowered.com/search/?term=Air",app="https://store.steampowered.com/app/7",epic="https://store.epicgames.com/en-US/browse?q=Air&sortBy=relevancy&sortDir=DESC";
  try{
    lib.settings={};showPage("wish");
    same(buttons({}),[["Search on Steam",steam]],"Added by hand");
    same(buttons({from:["steam"],steam:"7"}),[["Open on Steam",app]],"From Steam: one button is enough");
    same(buttons({from:["gog"],page}),[["Search on Steam",steam],["Open on GOG",page]],"From GOG");
    same(buttons({from:["gog"]}),[["Search on Steam",steam],["Search on GOG",search]],"From GOG, which gave no page");
    same(buttons({from:["gog","steam"],steam:"7",page}),[["Open on Steam",app],["Open on GOG",page]],"From both");
    same(buttons({from:["gog"],page,gogAt:5,deals:[deal("GOG",search)]})[1],["Open on GOG",page],"Its page became known after its price");
    same(buttons({from:["gog"],page,checked:5,deals:[deal("GOG",shark)]})[1],["Open on GOG",shark],"CheapShark's link goes to the page");
    same($("wlist").querySelectorAll(".wacts a")[1].getAttribute("aria-label"),"Open Air on GOG","Read aloud");
    const off=$("wlist").querySelector(".wacts [data-wdrop]");same([off.textContent,off.getAttribute("aria-label"),off.previousElementSibling.tagName,!!off.closest(".wwant")],["Remove","Remove Air from your wishlist","BUTTON",false],"Taking it off is with the game's buttons");
    wopen="g1";buttons({from:["gog"],gogAt:5,deals:[deal("GOG",search),deal("Steam",shark)]});
    same([...$("wlist").querySelectorAll(".wbox a")].map(a=>a.textContent),["Search on GOG","Open deal"],"In the list of stores");wopen="";
    lib.settings={preferredStore:"gog"};same(buttons({from:["steam"],steam:"7",page}),[["Open on GOG",page],["Open on Steam",app]],"Another preferred store");
    lib.settings={preferredStore:"epic"};same(buttons({from:["gog"],page}),[["Search on Epic",epic],["Open on GOG",page]],"Epic");
    showPage("give");const gift=(store,link)=>{give={...give,checked:1,hidden:[],games:[{id:"x",store,title:"Air",steam:"",link,image:"",worth:"",ends:0,starts:0,endDay:""}]};drawGive();return $("glist").querySelector('[data-key="shopx"]').textContent};
    same([gift("epic","https://store.epicgames.com/en-US/p/air"),gift("steam",app)],["Open on Epic","Search on Epic"],"Giveaways");
  }finally{[wish,wopen,lib.settings,give,wsort]=before;showPage("games")}
});
test("Only the games being checked say so",async()=>{
  const real=askWish,before=wish,sort=wsort;let now=[],finish;
  const w=(id,title)=>({id,ids:[id],title,steam:"",thumb:"",want:null,told:false,added:1,checked:0,usual:null,low:null,deals:[],from:[]});
  const games=[w("1","One"),w("2","Two"),w("3","Three")],says=()=>["1","2","3"].map(id=>$("wlist").querySelector(`[data-wcheck="${id}"]`).textContent==="Checking…");
  askWish=body=>body.action==="checking"?Promise.resolve({ids:now}):new Promise(done=>{finish=()=>done({games,daily:false,due:false,left:0})});
  try{
    wish={games,daily:false,due:false};wsort="title";showPage("wish");
    const done=checkWish("all",{action:"check",all:true});
    const turns=()=>getComputedStyle($("wall"),"::before").animationName;
    same([says(),$("wall").textContent,["turn","pulse"].includes(turns())],[[false,false,false],"Checking…",true],"At first");
    now=["2"];await patient(()=>says()[1]);same(says(),[false,true,false],"One");
    now=["1","3"];await patient(()=>says()[0]);same(says(),[true,false,true],"Then the others");
    drawWish();same(says(),[true,false,true],"After a redraw");
    finish();await done;same([says(),$("wall").textContent,turns()],[[false,false,false],"Check all","none"],"Done");
    const asks=askWish;askWish=async b=>{if(b.action==="list")return wish;throw Error("Timed out.")};
    const failed=checkWish("all",{action:"check"});same(turns()!=="none",true,"Moving");await failed;
    same([$("wall").textContent,$("wall").disabled,turns(),$("toast").firstChild.textContent],["Check all",false,"none","Timed out."],"Stops when it fails");askWish=asks;
    const fresh=n=>[...games,...Array.from({length:n},(_,i)=>({...w("steam:"+i,"New "+i),steam:"1"+i,ids:[]}))];
    for(const [n,wanted] of [[25,""],[26,"Checking 25 games to limit rate of requests to CheapShark"]]){
      wish={games:fresh(n),daily:false,due:false,newAtOnce:25};$("toast").textContent="";
      const all=$("wall").onclick();same($("toast").textContent,wanted,n+" new games");await patient(()=>wbusy==="all");await wsaves;await Promise.resolve();finish();await all;
    }
  }finally{finish?.();askWish=real;wish=before;wsort=sort;showPage("games")}
});

test("A wished-for discount marks the games without a price of their own",async()=>{
  const real=askWish,before=wish,sent=[];
  const w=(id,want,price)=>({id,ids:[id],title:id,steam:"",thumb:"",want,told:true,added:1,checked:1,usual:20,low:null,deals:[{store:"Steam",price,usual:20,link:"x"}],from:[]});
  const games=[w("Half",null,10),w("Little",null,15),w("Mine",4,5)],says=()=>games.map(g=>$("wlist").querySelector(`[data-wstatus="${g.id}"]`).textContent);
  askWish=async body=>{if(body.action!=="off")return wish;sent.push(body.percent);if(body.percent>100)throw Error("Type a number from 1 to 100, or leave it empty.");return {...wish,off:body.percent||0}};
  const type=async v=>{$("wpercent").value=v;$("wpercent").dispatchEvent(new Event("change",{bubbles:true}));await new Promise(r=>setTimeout(r,20))};
  try{
    wish={games,daily:false,due:false,off:0};showPage("wish");drawWish();
    same([says(),$("wpercent").value],[["No price set","No price set","$1.00 above"],""],"None");
    await type("50");same([says(),$("wnote").textContent.includes("Half is at least 50% off.")],[["50% off","Waiting for 50% off","$1.00 above"],true],"Half off");
    await type("500");same([$("wpercent").value,$("toast").firstChild.textContent],["50","Type a number from 1 to 100, or leave it empty."],"Too much");
    await type("");same([says()[0],sent],["No price set",[50,500,null]],"Off again");
  }finally{askWish=real;wish=before;showPage("games")}
});

test("The wishlist's columns sort both ways, with games without a price last",()=>{
  const before=wish,sort=wsort,down=wdown;
  const w=(id,title,price,usual,checked)=>({id,ids:["1"],title,steam:"",thumb:"",want:null,told:false,added:+id,checked,usual,low:null,from:[],deals:price==null?[]:[{store:"Shop",price,usual,link:"https://www.cheapshark.com/redirect?dealID=x"}]});
  const seen=()=>[...$("wlist").querySelectorAll(".wname b")].map(b=>b.textContent).join(""),press=k=>{$("wlist").querySelector(`[data-wby="${k}"]`).click();return seen()};
  try{
    wish={games:[w("1","B",10,20,50),w("2","A",5,50,30),w("3","D",null,null,0),w("4","C",8,8,40)],daily:false,due:false};wsort="hit";wdown=false;showPage("wish");
    same(["title","usual","cheap","off","checked"].map(k=>[press(k),press(k)]),[["ABCD","DCBA"],["CBAD","ABCD"],["ACBD","BCAD"],["ABCD","CBAD"],["BCAD","ACBD"]],"Each way");
    same([$("wsort").value,localStorage.shelfWishDown],["checked","0"],"Kept");
    const all=wish.games,shops={A:"Steam",B:"GOG",C:"humble Store"};wish={...wish,games:all.map(g=>({...g,deals:g.deals.map(d=>({...d,store:shops[g.title]}))}))};
    same([press("shop"),press("shop")],["BCAD","ACBD"],"By the shop that's cheapest");same($("wlist").querySelector(".wgame .cshop").textContent,"Steam","Shop");
    const settings=lib.settings,at=(id,store,price)=>({...all.find(g=>g.title===id).deals[0],store,price});
    wish={...wish,games:all.map(g=>g.title==="A"?{...g,deals:[at("A","Humble Store",5),at("A","GOG",9)]}:g.title==="B"?{...g,gogAt:9,ids:[],deals:[{...at("B","GOG",7),link:"https://www.gog.com/game/b"}]}:g)};
    lib.settings={...settings,preferredStore:"gog"};
    same([press("pref"),press("pref")],["BACD","ABCD"],"By the price at the preferred store");
    const cell=c=>[...$("wlist").querySelectorAll(".wgame ."+c)].map(e=>e.textContent);
    same([cell("cpref"),cell("cfrom")],[["$9.00","$7.00","–","–"],["CheapShark","GOG","CheapShark","–"]],"Prices there, and who gave them");
    same([$("wlist").querySelector("[data-wby=pref]").textContent,$("wsort").selectedOptions[0].textContent],["Price at GOG ▼","Price at GOG"],"Named after the store");
    same([press("from"),press("from")],["ACBD","BACD"],"By source");lib.settings=settings;
    wish={...wish,games:all};sortWish("checked",false);
    same([...$("wlist").querySelectorAll(".wcols button")].filter(b=>b.classList.contains("now")).map(b=>[b.textContent,b.getAttribute("aria-label")]),[["Last checked ▲","Last checked, sorted ascending"]],"Marked");
    $("wsort").value="off";$("wsort").onchange({target:$("wsort")});same(seen(),"ABCD","From the menu, the biggest first");
    same([...$("wlist").querySelector(".wgame").querySelectorAll(".cusual,.ccheap b,.coff")].map(e=>e.textContent),["$50.00","$5.00","90%"],"Cells");
    const [b,a,d,c]=wish.games,by=k=>{sortWish(k);return seen()};
    wish={...wish,games:[{...b,want:9,low:[10,1]},{...a,want:1,low:[0,1]},{...d,want:3},{...c,want:null,low:[4,1]}]};
    same([by("near"),by("low")],["BACD","BCAD"],"Closest to the price set, and to the lowest ever");
    wish={...wish,games:[{...d,title:"A none"},{...b,title:"Z priced"},{...a,title:"Y low",low:[4,1]}]};
    same(["low","near"].map(k=>{sortWish(k);return [...$("wlist").querySelectorAll(".wname b")].map(e=>e.textContent)}),[["Y low","Z priced","A none"],["Y low","Z priced","A none"]],"Without any price at the very end");
    wish={...wish,games:[]};drawWish();same(!!$("wlist").querySelector(".wcols"),false,"No headings without games");
  }finally{wish=before;wsort=sort;wdown=down;localStorage.removeItem("shelfWishSort");localStorage.removeItem("shelfWishDown");showPage("games");$("wsort").value=sort}
});

test("Wishlist columns can be turned off, which makes room for the rest",async()=>{
  const was=[wish,wskip],list=$("wlist"),menu=$("wmenu"),box=k=>menu.querySelector(`[value="${k}"]`);
  const shown=()=>[...list.querySelectorAll(".wcols button")].filter(b=>b.offsetParent).map(b=>b.dataset.wby),cells=()=>[...list.querySelectorAll(".wgame .wcell")].filter(c=>c.offsetParent).length;
  try{
    wskip=new Set();localStorage.removeItem("shelfWishSkip");
    wish={games:[{id:"1",ids:["1"],title:"A",steam:"",thumb:"",want:null,told:false,added:1,checked:5,usual:9,low:null,from:[],deals:[]}],daily:false,due:false};showPage("wish");
    menu.open=true;await patient(()=>box("title"));
    same([[...menu.querySelectorAll("input")].map(b=>b.checked),box("title").disabled,box("pref").parentElement.textContent.trim()],[Array(8).fill(true),true,"Price at Steam"],"All at first");
    same([shown().length,cells()],[8,7],"All shown");
    const wide=$("wish"),sideways=()=>wide.scrollWidth>wide.clientWidth;
    const lined=()=>[...list.querySelectorAll(".wcols button")].slice(1).filter(b=>b.offsetParent).every(b=>{
      const c=list.querySelector(".wgame .c"+b.dataset.wby).getBoundingClientRect(),h=b.getBoundingClientRect();return Math.abs(c.left-h.left)<1&&Math.abs(c.width-h.width)<1});
    for(const px of [1500,1100,900,500]){wide.style.width=px+"px";fitWish();same([lined(),sideways()],[true,px<1100],"Headings above their columns at "+px)}
    const from=wide.getBoundingClientRect().left;
    for(const to of [0,60,9999]){wide.scrollLeft=to;same([wide.scrollLeft>=Math.min(to,61),lined(),...[".wtop","#wfind"].map(q=>Math.round(wide.querySelector(q).getBoundingClientRect().left-from)),Math.round(list.querySelector(".wacts").getBoundingClientRect().left-from)],[true,true,20,20,20],"Only the columns move, at "+to)}
    wide.scrollLeft=0;wide.style.width="900px";fitWish();
    for(const k of ["usual","from","checked"])box(k).click();
    same([shown(),cells(),localStorage.shelfWishSkip],[["title","cheap","off","shop","pref"],4,"usual,from,checked"],"Without three");
    same(sideways(),false,"The rest fits now");wide.style.width="740px";fitWish();same(list.classList.contains("nopic"),true,"Without pictures");
    box("from").click();same([shown().includes("from"),localStorage.shelfWishSkip],[true,"usual,checked"],"Back again");
    same([...readSkip()],["usual","checked"],"The next time it opens");
    localStorage.shelfWishSkip="title,off,gone,toString,";same([...readSkip()],["off"],"Only columns that can be turned off");
    localStorage.removeItem("shelfWishSkip");same(readSkip().size,0,"Nothing kept");
  }finally{menu.open=false;$("wish").style.width="";[wish,wskip]=was;localStorage.removeItem("shelfWishSkip");fitWish();showPage("games")}
});
test("One preferred store, marked under Stores and accounts, counts everywhere",async()=>{
  const realApi=window.fetch,was=[lib.settings,S.combine,wish],sent=[];
  const w={id:"1",ids:["1"],title:"A",steam:"5",thumb:"",want:null,told:false,added:1,checked:5,usual:9,low:null,from:[],deals:[{store:"Epic Games Store",price:4,usual:9,link:"https://www.cheapshark.com/redirect?dealID=e"}]};
  window.fetch=async(url,o)=>{
    if(url!=="/api/settings")return realApi(url,o);
    const b=JSON.parse(o.body);sent.push([b.name,b.value]);return new Response(JSON.stringify({settings:{...lib.settings,[b.name]:b.value}}));
  };
  const marks=()=>[...$("shops").querySelectorAll('[data-prefer][aria-pressed="true"]')].map(b=>STORES[b.dataset.prefer]+" "+b.textContent);
  const places=()=>[...$("shops").querySelectorAll("button,p")].map(b=>{const r=b.getBoundingClientRect();return [r.x,r.y,r.width,r.height].map(Math.round).join()}).join(" ");
  try{
    lib.settings={};wish={games:[w],daily:false,due:false};showPage("wish");
    await openShops();same([marks(),$("shops").querySelectorAll("[data-prefer]").length],[["Steam Preferred"],4],"Steam at first");
    const at=places(),b=s=>$("shops").querySelector(`[data-prefer="${s}"]`);b("steam").click();await new Promise(r=>setTimeout(r,50));same(sent,[],"Pressing the one that's marked does nothing");
    $("shops").querySelector('[data-prefer="epic"]').click();await patient(()=>marks()[0]==="Epic Preferred");
    same([sent,marks(),preferred(),shopStore()],[[["preferredStore","epic"]],["Epic Preferred"],"epic","epic"],"Marked");
    same([places()===at,document.activeElement===b("epic"),getComputedStyle(b("epic")).backgroundColor!==getComputedStyle(b("steam")).backgroundColor],[true,true,true],"Nothing moves, and its button is green");
    same([$("wlist").querySelector('[data-key="shop1"]').textContent,$("wlist").querySelector(".wgame .cpref").textContent],["Open on Epic","$4.00"],"On the wishlist");
    wish.games[0].deals=[];drawWish();same($("wlist").querySelector('[data-key="shop1"]').textContent,"Search on Epic","Without a price its page isn't known");wish.games[0].deals=w.deals;
    $("shops").querySelector('[data-prefer="battlenet"]').click();await patient(()=>marks()[0]==="Battle.net Preferred");
    same([shopStore(),$("shops").textContent.includes("Steam is used"),places()===at],["steam",true,true],"Battle.net sells nothing else");
    sent.length=0;const start=[lib.lastView,S,viewName,keptView];lib.settings={};lib.lastView={name:"",settings:{...S,prefer:"gog"}};startView();await patient(()=>preferred()==="gog");
    same(sent,[["preferredStore","gog"]],"Taken over from an earlier version");
    sent.length=0;lib.settings={preferredStore:"epic"};startView();await new Promise(r=>setTimeout(r,50));
    same([sent,preferred()],[[],"epic"],"A store marked here isn't replaced by the old one");[lib.lastView,S,viewName,keptView]=start;
    const gift={id:"x",store:"steam",title:"Zz Gift",steam:"7",link:"https://store.steampowered.com/app/7"},host=()=>new URL(givePage(gift).url).hostname;
    same(["steam","gog","epic","battlenet"].map(s=>{lib.settings={preferredStore:s};return host()}),
      ["store.steampowered.com","www.gog.com","store.epicgames.com","store.steampowered.com"],"On the giveaways");
    lib.settings={preferredStore:"gog"};await openShops();window.fetch=async(url,o)=>url==="/api/settings"?new Response(JSON.stringify({error:"Not saved."}),{status:500}):realApi(url,o);
    $("toast").textContent="";$("shops").querySelector('[data-prefer="epic"]').click();await patient(()=>document.body.textContent.includes("Not saved."));
    same([marks(),preferred()],[["GOG Preferred"],"gog"],"Kept when it can't be saved");
  }finally{window.fetch=realApi;$("shops").close();[lib.settings,S.combine,wish]=was;buildEntries();showPage("games");render(true)}
});

test("New giveaways stand out until the page is opened",async()=>{
  const real=window.fetch,was=[give,gfresh],slim=isSlim(),g=(id,store="epic",more={})=>({id,store,title:"Gift "+id,link:"https://store.epicgames.com/x",image:"",worth:"",steam:"",starts:null,ends:null,endDay:"",...more});
  const state=(games,seen=[])=>({games,hidden:[],seen,daily:false,due:false,checked:1,problems:[]});let next;
  window.fetch=async(url,o)=>url==="/api/giveaways"?new Response(JSON.stringify(JSON.parse(o.body).action==="seen"?state(next.games,next.games.map(g=>g.id)):next)):real(url,o);
  const count=()=>$("gcount").textContent,dot=()=>getComputedStyle($("fold"),"::after").content!=="none";
  try{
    showPage("games");give=state([g("a")],["a"]);showFold(false);drawGive();$("toast").textContent="";
    same([count(),dot(),$("fold").title],["1",false,"Hide the left panel (Ctrl+B)"],"Nothing new");
    next=state([g("a"),g("b"),g("c","steam"),g("d","other"),g("e","epic",{starts:Date.now()/1000+9e4})],["a"]);await checkGive("check");
    same([count(),$("toast").firstChild.textContent],["2 new 3","2 new giveaways to claim: Gift b and Gift c."],"Only those that can be claimed in the main shops now");
    showFold(true);same([dot(),$("fold").title],[true,"Show the left panel. 2 new giveaways (Ctrl+B)"],"Folded");
    $("toast").textContent="";await checkGive("check");same($("toast").textContent,"","Said once");
    showPage("give");await patient(()=>give.seen.length===5);same([count(),dot()],["3",false],"Opened");
    showPage("games");drawGive();same([count(),dot(),$("fold").title],["3",false,"Show the left panel (Ctrl+B)"],"And afterwards");
    next=state([...next.games,...["f","g","h","i"].map(id=>g(id))],next.games.map(g=>g.id));await checkGive("check");
    same($("toast").firstChild.textContent,"4 new giveaways to claim: Gift f, Gift g, Gift h and 1 more.","Many");
  }finally{window.fetch=real;[give,gfresh]=was;showPage("games");showFold(slim);drawGive()}
});

test("Luna's section says when you last looked there, and only there",async()=>{
  const real=window.fetch,was=[give,gfresh],ago=d=>{const t=new Date();t.setHours(12);t.setDate(t.getDate()-d);return t/1000};let sent=[];
  window.fetch=async(url,o)=>{if(url!=="/api/giveaways")return real(url,o);sent.push(JSON.parse(o.body).action);return new Response(JSON.stringify({...give,lunaAt:Date.now()/1000}))};
  const link=()=>$("glist").querySelector('[data-key="luna"]'),said=()=>link().closest("p").nextElementSibling,stay=e=>e.preventDefault();
  addEventListener("click",stay);
  try{
    give={games:[],hidden:[],seen:[],daily:false,due:false,checked:1,problems:[]};showPage("give");
    same(said().textContent,"You haven't looked there from here yet.","Never");
    for(const [days,text,green] of [[0,"today.",0],[1,"yesterday.",0],[6,"6 days ago.",0],[7,"7 days ago, on ",1],[40,"40 days ago, on ",1]]){
      give.lunaAt=ago(days);drawGive();
      same([said().textContent.startsWith("You last looked "+text),said().querySelectorAll(".hit").length,$("gcount").textContent,document.body.classList.contains("news")],[true,green,"",false],days+" days");
    }
    link().click();await patient(()=>said().textContent==="You last looked today.");same(sent,["luna"],"Pressing the button");
  }finally{removeEventListener("click",stay);window.fetch=real;[give,gfresh]=was;showPage("games");drawGive()}
});

test("A giveaway's picture opens the page where it's free",()=>{
  const was=[give,gfresh],g=(id,store,more={})=>({id,store,title:"Gift "+id,link:"https://free.example/"+id,image:"",worth:"",steam:"",starts:null,ends:null,endDay:"",...more});
  try{
    give={games:[g("p1","epic"),g("p2","epic",{starts:Date.now()/1000+9e4}),g("p3","itch.io")],hidden:[],seen:["p1","p3"],lunaAt:0,daily:false,due:false,checked:1,problems:[]};page="give";drawGive();
    same([...$("glist").querySelectorAll("a.wpic")].map(a=>[a.href,a.target,a.rel,a.title,a.dataset.claim]),[
      ["https://free.example/p1","_blank","noopener noreferrer","Open where it's free, on Epic","p1"],["https://free.example/p2","_blank","noopener noreferrer","Open where it's free, on Epic",undefined],
      ["https://free.example/p3","_blank","noopener noreferrer","Open where it's free","p3"]],"Pictures");
  }finally{[give,gfresh]=was;page="games";drawGive()}
});

test("An upcoming giveaway says when it starts, and is new once it has",async()=>{
  const real=window.fetch,was=[give,gfresh],now=Date.now()/1000;
  const g=(id,more={})=>({id,store:"epic",title:"Gift "+id,link:"https://store.epicgames.com/x",image:"",worth:"",steam:"",starts:null,ends:now+9e5,endDay:"",...more});
  const state=(games,seen=[])=>({games,hidden:[],seen,daily:false,due:false,checked:1,problems:[]});let asked=0;
  window.fetch=async(url,o)=>{if(url!=="/api/giveaways")return real(url,o);asked++;return new Response(JSON.stringify({...give,seen:give.games.filter(g=>!soon(g)).map(g=>g.id)}))};
  const acts=()=>[...$("glist").querySelectorAll(".wacts")].map(a=>[a.textContent.includes("Not free yet"),a.querySelectorAll(".btn").length]),count=()=>$("gcount").textContent;
  try{
    const late=d=>{const t=new Date();t.setDate(t.getDate()+d);t.setHours(23,59,59,0);return {starts:t/1000}};
    same([giveStarts(late(0)).startsWith("Not free yet, starts today at "),giveStarts(late(1)).includes("starts tomorrow at"),/today|tomorrow/.test(giveStarts(late(2)))],[true,true,false],"Which day");
    give=state([g("late1",{starts:now+9e4})]);showPage("give");
    same([acts(),asked,count()],[[[true,0]],0,""],"Listed, without buttons or being seen");
    showPage("games");$("toast").textContent="";
    give=state([g("late2",{starts:Date.now()/1000+.4}),g("late3",{title:"Mystery Game 3",starts:Date.now()/1000+.4})]);drawGive();
    same([count(),$("toast").textContent],["",""],"Before it starts");
    await patient(()=>count()==="2 new 2");same($("toast").firstChild.textContent,"New giveaway to claim: Gift late2.","When it starts, without the stand-in");
    $("toast").textContent="";await checkGive("check");same($("toast").textContent,"","Said once");
    give=state([g("late4",{starts:Date.now()/1000+.4})]);showPage("give");same(acts(),[[true,0]],"With the page open");
    await patient(()=>give.seen.length===1);same([acts(),$("toast").textContent,$("glist").textContent.includes("New")],[[[false,3]],"",true],"The buttons come by themselves");
    give=state([g("late5",{ends:Date.now()/1000+.4})],["late5"]);drawGive();same(acts().length,1,"Until it ends");await patient(()=>!acts().length);
  }finally{window.fetch=real;[give,gfresh]=was;showPage("games");drawGive()}
});

test("Giveaways that can't be claimed, or that you see arrive, aren't announced",async()=>{
  const real=window.fetch,was=[give,gfresh],mine=lib.games.find(x=>x.store==="steam"&&!x.gone&&!x.sharedBy),now=Date.now()/1000;
  const g=(id,more={})=>({id,store:"epic",title:"Gift "+id,link:"https://store.epicgames.com/x",image:"",worth:"",steam:"",starts:null,ends:null,endDay:"",...more});
  const state=(games,hidden=[],seen=[])=>({games,hidden,seen,daily:false,due:false,checked:1,problems:[]});let next;
  window.fetch=async(url,o)=>url==="/api/giveaways"?new Response(JSON.stringify(JSON.parse(o.body).action==="seen"?{...next,seen:next.games.map(g=>g.id)}:next)):real(url,o);
  try{
    showPage("games");give=state([]);$("toast").textContent="";
    next=state([g("hidden"),g("over",{ends:now-60}),g("owned",{store:"steam",title:mine.title,steam:mine.id.slice(6)})],["hidden"]);await checkGive("daily-check");
    same([$("gcount").textContent,$("toast").textContent,document.body.classList.contains("news")],["","",false],"Hidden, ended and owned");
    next=state([...next.games,g("one",{ends:now+9e4})],["hidden"]);await checkGive("daily-check");
    same([$("gcount").textContent,$("toast").firstChild.textContent],["1 new 1","New giveaway to claim: Gift one."],"Just one, from the daily check");
    showPage("give");await patient(()=>give.seen.length===4);$("toast").textContent="";
    next=state([...next.games,g("two")],["hidden"],give.seen);await checkGive("check");await patient(()=>give.seen.length===5);
    same([$("toast").textContent,$("gcount").textContent,[...$("glist").querySelectorAll(".wname")].filter(n=>n.textContent.includes("New")).map(n=>n.querySelector("b").textContent)],["","2",["Gift two"]],"With the page open");
  }finally{window.fetch=real;[give,gfresh]=was;showPage("games");drawGive()}
});

// ---- a new version of Game-Shelf
const NEWER={current:"1.2.0",version:"1.3.0",newer:true,canInstall:true,page:"https://github.com/davidasheets/game-shelf/releases/tag/v1.3.0"};
const inUpdate=what=>$("update").querySelector(what);
test("A new version is offered once, and can be skipped",async()=>{
  const real=api;let found=NEWER;
  api=async(what,body)=>what==="updates"?found:real(what,body);
  try{
    await lookForUpdate();same([$("update").open,$("uptitle").textContent],[true,"Game-Shelf 1.3.0 is available"],"Offered");
    inUpdate("[data-later]").click();same($("update").open,false,"Later");
    await lookForUpdate();inUpdate("[data-skip]").click();await patient(()=>!$("update").open);
    same((await real("library")).settings.skippedVersion,"1.3.0","Kept");
    await lookForUpdate();same($("update").open,false,"Not asked again");
    await lookForUpdate(true);same($("update").open,true,"Unless it's looked for");$("update").close();
    found={...NEWER,version:"1.3.1"};await lookForUpdate();same($("update").open,true,"A later one is offered");$("update").close();
    found={...NEWER,canInstall:false};await lookForUpdate(true);same([!!inUpdate("[data-now]"),inUpdate("a.btn").href],[false,NEWER.page],"In a browser there's only a link");$("update").close();
    found={...NEWER,canInstall:false,signed:false};await lookForUpdate(true);same([!!inUpdate("[data-now]"),$("update").textContent.includes("has no signature")],[false,true],"Not signed");$("update").close();
    found={...NEWER,newer:false};await lookForUpdate();same($("toast").textContent,"","Nothing is said by itself");
    await lookForUpdate(true);same($("toast").textContent,"You have the latest version, 1.2.0.","But it is when looked for");
  }finally{api=real}
});
test("The notes of a release are shown, and nothing in them can run",()=>{
  for(const [text,wanted] of[
    ["Hi there\r\nyou\r\n\r\n## New\r\n- **One** `x`\r\n* Two\r\n\r\nBye","<p>Hi there you</p><h3>New</h3><ul><li><b>One</b> <code>x</code></li><li>Two</li></ul><p>Bye</p>"],
    ["[Site](https://a.b/c?d=1&e=2) https://a.b/x",'<p><a href="https://a.b/c?d=1&#38;e=2" target="_blank" rel="noopener">Site</a> <a href="https://a.b/x" target="_blank" rel="noopener">https://a.b/x</a></p>'],
    ["<"+"!-- no -->![p](https://a.b/p.png)<img src=x onerror=alert(1)>",""],["",""],
  ])same(releaseNotes(text),wanted,text);
  for(const bad of["<scr"+"ipt>x</scr"+"ipt>","<b onclick=x>y</b>","[a](javascript:alert(1))",'[a](https://a.b/"onmouseover="x)','https://a.b/"onmouseover="x',"`<i>`","**<svg onload=x>**","## <iframe src=x>","<<img src=x>img src=x onerror=x>"]){
    const box=document.createElement("template");box.innerHTML=releaseNotes(bad);
    for(const e of box.content.querySelectorAll("*")){
      same(["P","A","B","CODE","H3","UL","LI"].includes(e.tagName),true,`${bad}: ${e.tagName}`);
      same(e.getAttributeNames().filter(n=>!["href","target","rel"].includes(n)),[],bad);
      if(e.href)same(new URL(e.href).protocol,"https:",bad);
    }
  }
  offerUpdate({...NEWER,notes:"## New\n- One"});same(inUpdate(".news").textContent,"NewOne","Shown");$("update").close();
  offerUpdate(NEWER);same(inUpdate(".news"),null,"Without notes there's only the link");$("update").close();
});
test("An update shows how far it is, and can fail or be canceled",async()=>{
  const real=api,sent=[];let end;
  api=async(what,body)=>{
    if(what!=="updates")return real(what,body);
    sent.push(body.action);
    if(body.action==="progress")return {done:5,total:10};
    if(body.action==="install")return new Promise((ok,no)=>{end={ok,no}});
    if(body.action==="cancel")end.no(Error("The update was canceled."));
    return {};
  };
  const says=()=>inUpdate("[role=status]").textContent;
  try{
    offerUpdate(NEWER);inUpdate("[data-now]").click();await patient(()=>says()==="Downloading… 50%");
    same([inUpdate("[data-now]").hidden,inUpdate("[data-later]").textContent],[true,"Cancel"],"While downloading");
    inUpdate("[data-later]").click();await patient(()=>says()==="The update was canceled.");
    same([$("update").open,inUpdate("[data-now]").hidden,inUpdate("[data-later]").textContent],[true,false,"Later"],"It can be tried again");
    inUpdate("[data-now]").click();await patient(()=>end);end.ok({});await patient(()=>says()==="Restarting…");
    same(inUpdate("[data-later]").hidden,true,"Too late to cancel");
  }finally{api=real;$("update").close()}
});

// ---- your status, score and hidden games
const idOf=title=>entries.find(g=>g.title===title).id;
const heads=()=>items.filter(x=>"head" in x).map(x=>x.head);
test("Status and score can be set and taken away in a game's window",async()=>{
  openGame(idOf("Bare"));
  const box=k=>$("detail").querySelector(`[data-note="${k}"]`),now=()=>{const g=entries.find(g=>g.title==="Bare");return [g.progress,g.score]};
  same([box("progress").value,box("score").value],["",""],"At first");
  await press({click:()=>pickIn(box("progress"),"playing")},()=>now()[0]);await press({click:()=>pickIn(box("score"),"10")},()=>now()[1]);
  same(now(),["playing",10],"Set");
  take(await api("library"));same(now(),["playing",10],"After a refresh");
  openGame(idOf("Bare"));same([box("progress").value,box("score").value],["playing","10"],"In the window");
  await press({click:()=>pickIn(box("progress"),"")},()=>!now()[0]);await press({click:()=>pickIn(box("score"),"")},()=>!now()[1]);
  same("gog:2" in lib.details,false,"Nothing left");
  $("detail").close();
});
test("Statuses are sorted and grouped in their own order, scores from high to low",()=>{
  lib.favorites=[];lib.details={"steam:1":{progress:"done",score:8},"gog:2":{progress:"new",score:10},"steam:4":{progress:"playing",score:9}};take(lib);
  pickIn($("group"),"progress");same(heads(),["Not started","Playing","Finished","No status"],"Status groups");
  pickIn($("group"),"score");same(heads(),["10 out of 10","9 out of 10","8 out of 10","No score"],"Score groups");
  pickIn($("group"),"sort");
  pickIn($("sort"),"progress");same(items.filter(g=>g.id).map(g=>g.title),["Bare","Lent","Full","Tucked"],"Sorted by status");same(heads(),["Not started","Playing","Finished","No status"],"Same as sort, status");
  pickIn($("sort"),"score");same(items.filter(g=>g.id).map(g=>g.title),["Bare","Lent","Full","Tucked"],"Sorted by score");same(heads(),["10 out of 10","9 out of 10","8 out of 10","No score"],"Same as sort, score");
  pickIn($("sort"),"drive");same(heads(),["D:","No known drive"],"Same as sort, drive");
  lib.games.find(g=>g.title==="Full").path="z:\\Full";take(lib);pickIn($("group"),"drive");same(heads(),["Z:","No known drive"],"Games without a drive come last");
});
test("The drive comes from the game's folder",()=>same(["d:\\Games\\X","E:/Y","\\\\nas\\games\\X","",null].map(driveOf),["D:","E:","\\\\nas\\games","",""],"Drives"));
test("A hidden game is left out of the list, the search and every count until you ask for it",async()=>{
  openGame(idOf("Full"));await press($("detail").querySelector('[data-act="hide"]'),()=>!$("detail").open);
  same(titles(),without("Full"),"Listed");same(ticks("status").map(t=>[t.label,t.count]),[["Installed","0"],["Not installed","2"],["In several stores","0"],["Not available","1"],["Hidden","1"]],"Counts");
  same(ticks("cats").find(t=>t.label==="Later (Steam)")?.count,"0","In its category");
  openBox("genres");same(ticks("genres").some(t=>t.label==="RPG"),false,"Its genre");
  S.q=query="full";render();same(titles(),[],"Searched");same($("info").querySelector("[data-hidden]").textContent,"Show 1 hidden","Offered");
  S.q=query="bare";render();same($("info").querySelector("[data-hidden]"),null,"Not offered when it doesn't match");
  S.q=query="";tick("status","Installed");same(titles(),[],"Installed");tick("status","Installed");
  $("info").querySelector("[data-hidden]").click();same(titles(),["Full"],"Shown");same($("info").querySelector("[data-hidden]"),null,"Nothing more to offer");
  same($("list").querySelector(".meta").textContent.includes("Hidden"),true,"Marked");
  pickIn(sideBox("status").querySelector("[data-mode]"),"none");same(titles(),without("Full"),"Is none of Hidden");same($("info").querySelector("[data-hidden]")?.textContent,"Show 1 hidden","Offered again");
  pickIn(sideBox("status").querySelector("[data-mode]"),"any");tick("status","Not installed");same(titles(),["Bare","Full","Lent"],"Hidden or not installed");
  await reopen();same(titles(),["Bare","Full","Lent"],"Opened again");
});
test("Hiding can be undone in the game's window",async()=>{
  lib.details={"steam:1":{hidden:true}};await api("details",{ids:["steam:1"],hidden:true});take(await api("library"));
  tick("status","Hidden");openGame(idOf("Full"));
  const button=()=>$("detail").querySelector('[data-act="hide"]');same(button().textContent,"Stop hiding","Button");
  await press(button(),()=>!lib.details["steam:1"]?.hidden);same([$("detail").open,button().textContent],[true,"Hide this game"],"Still open");
  $("detail").close();clearBoxes();render();same(titles(),ALL,"All back");
  same(ticks("status").some(t=>t.label==="Hidden"),false,"No Hidden choice without hidden games");
});
test("Several games can be hidden, and given a status and a score, at once",async()=>{
  const choose=()=>{if(!selecting)$("select").click();for(const t of ["Bare","Lent"])$("list").querySelector(`.game[data-id="${idOf(t)}"]`).click()};
  const all=k=>["Bare","Lent"].map(t=>entries.find(g=>g.title===t)[k]);
  choose();await press({click:()=>pickIn($("bulk").querySelector('[data-note="progress"]'),"hold")},()=>all("progress")[0]);same([all("progress"),picked.size],[["hold","hold"],0],"Status");
  choose();await press({click:()=>pickIn($("bulk").querySelector('[data-note="score"]'),"7")},()=>all("score")[0]);same(all("score"),[7,7],"Score");
  choose();await press($("bulk").querySelector('[data-b="hide"]'),()=>all("hid")[0]);same([all("hid"),titles()],[[true,true],["Full","Tucked"]],"Hidden");
  same(entries.find(g=>g.title==="Full").progress,"done","Others are left alone");
  tick("status","Hidden");choose();same($("bulk").querySelector('[data-b="hide"]').textContent,"Stop hiding","Button");
  await press($("bulk").querySelector('[data-b="hide"]'),()=>!all("hid")[0]);same(all("hid"),[false,false],"Back");
  await api("details",{ids:["gog:2","steam:4"],progress:"",score:null});
});
test("Every store's copy of a game shares its status, score and hiding",async()=>{
  lib.games.push({...lib.games.find(g=>g.title==="Bare"),id:"epic:9",store:"epic"});lib.details={"epic:9":{progress:"done",score:3,hidden:true}};take(lib);
  same(entries.filter(g=>g.title==="Bare").map(g=>[g.progress,g.score,g.hid]),[["done",3,true],["done",3,true]],"Shown for both");
  const real=api,sent=[];
  try{api=async(path,body)=>{sent.push([path,{...body,ids:body.ids.sort()}]);return lib};await note(["gog:2"],{score:4})}finally{api=real}
  same(sent,[["details",{ids:["epic:9","gog:2"],score:4}]],"Changed for both");
});

// ---- features, tags and age ratings
test("A game can be found by what it has all of",()=>{
  lib.games.find(g=>g.title==="Bare").features=["Single-player"];take(lib);
  openBox("features");tick("features","Single-player");same(titles(),["Bare","Full"],"One feature");
  tick("features","Achievements");same(titles(),["Bare","Full"],"Any of two");
  pickIn(sideBox("features").querySelector("[data-mode]"),"all");same(titles(),["Full"],"Both");
  clearBoxes();openBox("tags");tick("tags","Dark");same(titles(),["Full"],"Tag");
});
test("Stores: \"Is all of\" finds the games that are in every store ticked",async()=>{
  const was=[lib.games,S.combine],full=lib.games.find(g=>g.title==="Full"),other=["gog","epic"].find(s=>s!==full.store);
  const twin=change=>{lib.games=[...was[0],{...full,id:other+":77",store:other,installed:false,path:null,size:null,...change}];take(lib)};
  const shown=()=>{drawRest();return [...$("list").querySelectorAll(".game")].map(b=>byId.get(b.dataset.id)).map(g=>g.title+" "+g.stores.length).sort()};
  const mode=()=>sideBox("store").querySelector("[data-mode]");
  try{
    S.combine=true;twin({});openBox("store");
    same([...mode().options].map(o=>o.textContent),["Is any of","Is all of","Is none of"],"Choices");
    tick("store",STORES[full.store]);tick("store",STORES[other]);
    if(titles().length<2)throw Error("Only one game is in either store, so this tests nothing");
    pickIn(mode(),"all");same(shown(),["Full 2"],"Shown once");
    await saveView("Both");clearBoxes();render();openView("Both");twin({});same([mode().value,shown()],["all",["Full 2"]],"Saved view");
    S.combine=false;take(lib);same(shown(),["Full 1","Full 1"],"Each copy by itself");
    S.combine=true;twin({installed:true});same(shown(),["Full 1","Full 1"],"Both installed");
    twin({gone:true});same(shown(),[],"One no longer in its store");
  }finally{[lib.games,S.combine]=was;clearBoxes();take(lib)}
});
test("A tag written another way in a saved view still works",()=>{
  S=clean({filters:[{k:"tags",mode:"any",on:["turn-based"]}]});take(lib);
  same([boxOf("tags").on,titles()],[["Turn-Based"],["Full"]],"Tag");
});
const rated=(...list)=>{for(const [title,board,name,age] of list)lib.games.find(g=>g.title===title).ageRating={board,name,age};lib.favorites=[];take(lib)};
test("Ages can be a range, are sorted and grouped by number, and 0 counts as an age",()=>{
  rated(["Bare","USK","All ages",0],["Lent","PEGI","7+",7]);
  openBox("rating");typeEnd("rating","hi","12");same(titles(),["Bare","Lent"],"Up to 12");
  sideBox("rating").querySelector("[data-blank]").click();same(titles(),["Bare","Lent","Tucked"],"With the ones without a rating");
  clearBoxes();render();typeEnd("rating","lo","13");same(titles(),["Full"],"From 13");clearBoxes();
  const want=["All ages","Ages 7 and up","Ages 13 and up","No age rating"];
  pickIn($("group"),"rating");same(heads(),want,"Groups");
  pickIn($("group"),"sort");pickIn($("sort"),"rating");same(heads(),want,"Same as sort");same(items.filter(g=>g.id).map(g=>g.title),["Bare","Lent","Full","Tucked"],"Sorted");
});
test("Copies share an age rating, the same one whichever is shown",()=>{
  lib.games.push({...lib.games.find(g=>g.title==="Full"),id:"gog:9",store:"gog",ageRating:{board:"PEGI",name:"16+",age:16}},{...lib.games.find(g=>g.title==="Full"),id:"epic:9",store:"epic",ageRating:null});take(lib);
  same(entries.filter(g=>g.title==="Full").map(g=>ratingText(g.rating)),["ESRB Teen","ESRB Teen","ESRB Teen"],"Ratings");
});
test("A game's window shows its features, tags and age rating",()=>{
  openGame(idOf("Full"));
  const facts=Object.fromEntries([...$("detail").querySelectorAll("dt")].map(t=>[t.textContent,t.nextElementSibling.textContent]));$("detail").close();
  same([facts.Features,facts.Tags,facts["Age rating"]],["Single-player, Achievements","Turn-Based, Dark","ESRB Teen"],"Facts");
});
// ---- DLC in a game's window
const dlcSeen=(title,dlc)=>{  // what each section says from the top, and the addresses of its links
  Object.assign(lib.games.find(g=>g.title===title),{dlc});take(lib);openGame(entries.find(g=>g.title===title).id);
  const text=box=>[...box.children].flatMap(c=>c.matches("div")?text(c):[c]).map(c=>!c.matches?c:c.matches("details")?[c.firstElementChild.textContent,c.open,...text(c)]:c.matches("ul")?[...c.querySelectorAll("a")].map(a=>a.textContent+a.href):c.matches("summary")?null:c.textContent).filter(Boolean);
  return [...$("detail").children].filter(c=>c.matches(".dlc")).map(c=>[c.firstElementChild.textContent,c.open,...text(c)]);
};
const steamPage=n=>`https://store.steampowered.com/app/${n}`,moreDlc={unowned:[],unsold:0,unasked:0};
test("Unowned DLC opens by itself, under the DLC you own",()=>{
  same(dlcSeen("Full",{...moreDlc,owned:[{name:"Mine",id:"7"}],total:1204,unowned:[{name:"<b>Other",id:"8",page:""}],unsold:2,unasked:1200}),
    [["DLC: 1 of 1,204 owned",false,["Mine ↗"+steamPage(7)],["Unowned DLC (1,203)",false,["<b>Other ↗"+steamPage(8)],"Prices haven't been looked up yet. Update prices","2 more aren't for sale.","1,200 more haven't been looked up yet. Get online information"]]],"Steam");
});
test("Unowned DLC shows its prices with their date, and Update prices gets new ones without closing the list",async()=>{
  const real=api,at=1700000000,x=(name,id,price,priced=at)=>({name,id,page:"",price,priced}),sent=[];
  const says=()=>[...$("detail").querySelectorAll("[data-unowned] li,[data-unowned] small")].map(e=>e.textContent),date=t=>`Prices in US dollars, last updated ${day(t)}. Update prices`;
  dlcSeen("Full",{...moreDlc,owned:[{name:"Mine",id:"7"}],total:4,unowned:[x("Air","8",[4.5,9]),x("Bay","9",[0,0]),x("Sea","10",null,at+9e5)]});
  same(says(),["Air ↗ $9.00 $4.50","Bay ↗ Free","Sea ↗",date(at)],"Before, with the oldest date");
  for(const s of $("detail").querySelectorAll("details"))s.open=true;
  try{
    api=async(path,body)=>{if(path!=="dlc-prices")return {ids:[]};sent.push(body.ids);return {prices:{"steam:8":{price:[3,9],priced:at+9e6},"steam:9":{price:null,priced:at+9e6},"steam:10":{price:[1,1],priced:at+8e6}},problem:"Half of it"}};
    $("detail").querySelector('[data-act="prices"]').click();
    for(let i=0;i<80&&!says()[0].includes("3.00");i++)await new Promise(r=>setTimeout(r,25));
    same([sent,says(),$("toast").textContent],[[["steam:8","steam:9","steam:10"]],["Air ↗ $9.00 $3.00","Bay ↗","Sea ↗ $1.00",date(at+8e6)],"Half of it"],"After");
    same([...$("detail").querySelectorAll("details")].map(s=>s.open),[true,true],"Still open");
    api=async(path)=>{if(path==="dlc-prices")throw Error("No answer");return {ids:[]}};
    const b=$("detail").querySelector('[data-act="prices"]');b.click();
    for(let i=0;i<80&&$("toast").textContent!=="No answer";i++)await new Promise(r=>setTimeout(r,25));
    same([b.disabled,b.textContent,says()[0]],[false,"Update prices","Air ↗ $9.00 $3.00"],"After a problem");
  }finally{api=real;$("detail").close()}
});
test("Without DLC of your own the unowned ones are the only list, and without unowned ones yours is",()=>{
  same(dlcSeen("Bare",{...moreDlc,owned:[],total:3,unowned:[{name:"Moon",id:"8",page:"moon_pack"},{name:"Sun",id:"9",page:""}],unsold:1}),
    [["DLC: 0 of 3 owned",false,["Moon ↗https://www.gog.com/en/game/moon_pack","Sun ↗https://www.gog.com/en/games?query=Sun"],"Prices haven't been looked up yet. Update prices","1 more isn't for sale."]],"None owned");
  same(dlcSeen("Full",{...moreDlc,owned:[{name:"Mine",id:"7"}],total:1}),[["DLC: 1 of 1 owned",false,["Mine ↗"+steamPage(7)]]],"All owned");
  same(dlcSeen("Full",{...moreDlc,owned:[],total:2,unsold:2}),[["DLC: 0 of 2 owned",false,"None of them are for sale."]],"None for sale");
});
test("DLC names that weren't looked up lead to Get online information, and Epic's to a search",async()=>{
  const real=api,none={...moreDlc,owned:[],total:2,unasked:2};
  same(dlcSeen("Tucked",none),[["DLC: 0 of 2 owned",false,"Epic doesn't give their names. Search the Epic store for this game ↗"]],"Epic");
  if(!/^https:\/\/store\.epicgames\.com\/en-US\/browse\?q=Tucked&/.test($("detail").querySelector(".dlc a").href))throw Error($("detail").querySelector(".dlc a").href);
  same(dlcSeen("Full",none),[["DLC: 0 of 2 owned",false,"Their names haven't been looked up yet. Get online information"]],"Steam");
  try{
    api=async()=>nowOnline({about:ABOUT_ONLINE});
    $("detail").querySelector('[data-act="online"]').click();
    for(let i=0;i<80&&!$("lookups").open;i++)await new Promise(r=>setTimeout(r,25));
    same([$("detail").open,$("lookups").open],[false,true],"Windows");
  }finally{api=real;$("lookups").close();online=null}
});
// ---- typing in the search box
test("The list is laid out by itself, so typing in a large library stays quick",()=>{
  same(getComputedStyle($("scroll")).contain,"strict","Kept apart");
  const seen=()=>{const b=$("scroll").getBoundingClientRect();return [b.x,b.y,b.width,b.height,$("scroll").scrollHeight,$("scroll").scrollWidth]};
  for(const view of ["covers","rows"]){
    S.view=view;render();const apart=seen();$("scroll").style.contain="none";const usual=seen();$("scroll").style.contain="";
    same(apart,usual,"Looks the same, "+view);if(!apart[2]||!apart[3])throw Error("No room for the list");
  }
  S.view="covers";render();
});
test("The list is filtered once, after a pause in typing, or right away with Enter",async()=>{
  const q=$("q"),wait=ms=>new Promise(r=>setTimeout(r,ms)),put=text=>{q.value=text;q.dispatchEvent(new Event("input",{bubbles:true}))},real=api;
  try{
    api=async()=>({ids:[]});
    for(const t of ["b","ba","bar"]){put(t);await wait(60)}
    same([S.q,titles()],["",ALL],"While typing");
    for(let i=0;i<80&&S.q!=="bar";i++)await wait(25);
    same([S.q,titles()],["bar",["Bare"]],"After a pause");
    put("full");same(titles(),["Bare"],"Not yet");
    q.dispatchEvent(new KeyboardEvent("keydown",{key:"Enter",bubbles:true}));same([S.q,titles()],["full",["Full"]],"Enter");
    put("bar");$("clear").click();await wait(PAUSE+100);same([S.q,q.value,titles()],["","",ALL],"Cleared before the pause was over");
  }finally{api=real;clearTimeout(typing)}
});
test("Drawing the rest of the list waits while someone types, and goes on by itself",async()=>{
  const was=lib.games,full=was.find(g=>g.title==="Full"),wait=ms=>new Promise(r=>setTimeout(r,ms)),count=()=>$("list").querySelectorAll(".game").length;
  try{
    lib.games=Array.from({length:900},(_,i)=>({...full,id:"steam:9"+i,title:"Many "+i,installed:false,path:null}));take(lib);
    const first=count();if(first>=900)throw Error("Everything was drawn at once, so this tests nothing");
    $("q").value=S.q;$("q").dispatchEvent(new Event("input",{bubbles:true}));
    await wait(120);same(count(),first,"While typing");
    for(let i=0;i<120&&count()<900;i++)await wait(25);
    same(count(),900,"Afterwards");
  }finally{clearTimeout(typing);clearTimeout(filling);lib.games=was;take(lib)}
});
test("A free item goes only with the game it names",()=>{
  const mine=new Map(["Path of Exile","Tomb Raider","World of Tanks","World of Tanks Blitz","The Witcher® 3: Wild Hunt","Warframe","EVERSPACE™ 2","Magic: The Gathering Arena","Idle Champions","Free Realms","Destiny 2"].map(t=>[sameKey(t),t]));
  for(const [title,want] of Object.entries({
    "Path of Exile 2: Mystery Box":null,"Path of Exile II Box":null,"Path of Exile: Box":"Path of Exile","Tomb Raider Legacy of Atlantis: Lara Croft Wetsuit Skin":null,"Tomb Raider - Skin":"Tomb Raider",
    "World of Tanks Blitz - Welcome Bundle":"World of Tanks Blitz","World of Tanks: 600 Gold + Tank":"World of Tanks","World of Tanks Holiday Ops Bonus Code":"World of Tanks","World of Warships: Holiday Pack":null,
    "The Witcher 3: Wild Hunt - Scarlet Crest Armor":"The Witcher® 3: Wild Hunt","Warframe Igaro Syandana":"Warframe","Warframe":"Warframe","Warframes Unite":null,"EVERSPACE 2 Decal DLC":"EVERSPACE™ 2",
    "Magic: The Gathering Arena Sliver Overlord Sleeve":"Magic: The Gathering Arena","Free Destiny 2 Emblem":"Destiny 2","Free Realms: Hat":"Free Realms","Idle Champions 100 Coins":null,"":null,":":null}))
    same(itemGame(title,mine)?.games??null,want,title);
});
test("Free items show for games you own, in a store they work with, with older ones folded away",async()=>{
  const real=api,was=[lib.games,give,gshow,golder],full=lib.games.find(g=>g.title==="Full"),sent=[],ago=n=>new Date(Date.now()-n*864e5).toISOString().slice(0,10);
  const item=(title,more)=>({id:"items:"+title,store:"items",title,link:"https://www.gamerpower.com/x",image:"",worth:"",steam:"",starts:null,ends:null,endDay:"",works:"",added:ago(5),...more});
  const rows=box=>[...box.querySelectorAll("[data-ghide]")].map(b=>b.closest(".wgame").querySelector("b").textContent),part=()=>$("golder")?rows($("golder")):[],all=()=>rows($("glist")),recent=()=>all().filter(t=>!part().includes(t));
  try{
    lib.games=[{...full,id:"steam:1",title:"Quest",sharedBy:"",dlc:{owned:[],total:1,unsold:0,unasked:0,unowned:[{id:"9",name:"Quest: Free Hat",page:"",price:[0,0],priced:1}]}},{...full,id:"gog:2",store:"gog",title:"Realm",sharedBy:"",dlc:null},
      {...full,id:"steam:3",title:"Lent out",sharedBy:"Friend",dlc:null},{...full,id:"steam:4",title:"Lost",sharedBy:"",gone:true,dlc:null}];take(lib);showPage("give");
    give={games:[],items:[],itemsChecked:0,hidden:[],seen:[],daily:false,due:false,checked:1,problems:[]};gshow=golder=false;drawGive();
    same($("glist").textContent.includes("Free items for your gamesNot checked yet."),true,"Before the first look");
    const count=$("gcount").textContent;
    give={...give,itemsChecked:1,items:[item("Quest: <b>Cape",{works:"epic steam",worth:"$2.99"}),item("Quest 2: Cape"),item("Quest: Free Hat"),item("Realm: Steam Cape",{works:"steam"}),item("Realm: Cape",{added:ago(9)}),
      item("Quest: Old",{added:ago(400)}),item("Quest: Old, still on",{added:ago(500),endDay:ago(-3)}),item("Quest: No date",{added:""}),item("Lent out: Cape"),item("Lost: Cape"),item("Other: Cape")]};drawGive();
    same([recent(),part(),$("golder").open,$("golder").firstChild.textContent],[["Quest: <b>Cape","Realm: Cape","Quest: Old, still on"],["Quest: Old","Quest: No date"],false,"Older, may have run out (2)"],"Shown");
    const first=$("glist").querySelector('[data-ghide="items:Quest: <b>Cape"]').closest(".wgame").textContent;
    same(["For Quest, works with Epic and Steam","Usually $2.99","Open on GamerPower","Claim"].map(t=>first.includes(t)),[true,true,true,false],"What it says");
    same($("gcount").textContent,count,"Not counted beside Giveaways");
    api=async(path,body)=>{if(path!=="giveaways")return real(path,body);sent.push(body);return {...give,hidden:body.action==="hide"?[body.id]:[]}};
    $("glist").querySelector('[data-ghide="items:Realm: Cape"]').click();await patient(()=>!recent().includes("Realm: Cape"));
    same([sent,$("glist").querySelector("[data-gshow]").textContent],[[{action:"hide",id:"items:Realm: Cape"}],"Show hidden (1)"],"Hidden");
    $("glist").querySelector("[data-gshow]").click();same(recent().includes("Realm: Cape"),true,"And shown again");
    $("golder").open=true;drawGive();same($("golder").open,true,"Stays open");
  }finally{api=real;[lib.games,give,gshow,golder]=was;take(lib);showPage("games")}
});
test("DLC that is newly always free stands out for a week, or until it's hidden",async()=>{
  const real=api,was=lib.games,full=was.find(g=>g.title==="Full"),now=Date.now()/1000,sent=[];
  const x=(id,name,days,price=[0,0])=>({id,name,page:"",price,priced:now,...days==null?{}:{new:now-days*86400}});
  const text=e=>[...e.querySelectorAll(".wname>*,.wacts>*")].map(c=>c.textContent).join("|"),says=()=>[...$("glist").querySelectorAll(".gdlc .fresh")].map(text);
  const names=box=>[...box.querySelectorAll(".wgame .wname b")].map(b=>b.textContent),always=()=>names($("gfree")),press=id=>$("glist").querySelector(`[data-dlc="steam:${id}"]`).click(),stay=e=>e.preventDefault();
  addEventListener("click",stay);
  try{
    lib.games=[{...full,sharedBy:"",dlc:{owned:[],total:9,unsold:0,unasked:2,unowned:[x("1","Old"),x("2","Fresh",0),x("3","Late",6.5),x("4","Past",7.1),x("5","Sale",1,[0,5])]}}];take(lib);showPage("give");
    same(says(),["Fresh|New|For Full on Steam|Always free. Moves to that list in 7 days.|Claim|Hide","Late|New|For Full on Steam|Always free. Moves to that list in 1 day.|Claim|Hide"],"Pointed out");
    same([always(),$("gfree").open,$("gfree").firstChild.textContent],[["Old","Past"],false,"Always free: 2"],"The rest");
    same($("glist").textContent.includes("2 DLC haven't been looked up yet"),true,"Not looked up");
    api=async(path,body)=>path==="dlc-mark"?(sent.push(body),{}):{ids:[]};
    press(2);await patient(()=>says().length===1);same(always(),["Fresh","Old","Past"],"Seen: like the others now");
    press(2);await patient(()=>always().length===2);press(5);await patient(()=>$("glist").querySelector("[data-dshow]").textContent==="Show hidden DLC (2)");same($("gfree").firstChild.textContent,"Always free: 2 (1 hidden)","Reminder");
    same(names($("glist")),["Late","Old","Past"],"Hidden");
    $("glist").querySelector("[data-dshow]").click();await patient(()=>always().length===3);press(2);await patient(()=>!$("glist").querySelector('[data-dlc="steam:2"]').closest(".off"));
    same(sent,[["2","seen"],["2","hide"],["5","hide"],["2","show"]].map(([n,what])=>({ids:["steam:"+n],what})),"Sent");
    const row=()=>$("glist").querySelector('[data-claimdlc="steam:5"]').closest(".wgame");
    row().querySelector("[data-claimdlc]").click();await patient(()=>row().textContent.includes("Claimed it?"));same([...claiming.keys()],["dlc:steam:5"],"Watched for");
  }finally{removeEventListener("click",stay);claiming.clear();dshow=false;api=real;lib.games=was;take(lib);showPage("games")}
});
test("New free DLC is announced and counted like new giveaways",async()=>{
  const real=api,was=[lib.games,give,dlcDay,online],full=lib.games.find(g=>g.title==="Full"),now=Date.now()/1000,sent=[];
  const x=(id,price,more={})=>({id,name:"Extra "+id,page:"",price,priced:now,...more}),games=(...unowned)=>[{...full,sharedBy:"",dlc:{owned:[],total:9,unsold:0,unasked:0,unowned}}];
  const count=()=>$("gcount").textContent,said=()=>$("toast").firstChild?.textContent||"",tags=()=>[...$("glist").querySelectorAll(".gdlc .wgame")].filter(r=>r.querySelector(".wname>.hit")?.textContent==="New").map(r=>r.querySelector("b").textContent);
  const g={id:"gift",store:"epic",title:"Gift",link:"https://store.epicgames.com/x",image:"",worth:"",steam:"",starts:null,ends:null,endDay:""},fresh={new:now,unseen:true};let next,status,prices;
  api=async(path,body)=>path==="library"?{...lib,games:next}:path==="dlc-daily"?{on:true,due:false}:path==="dlc-mark"?(sent.push(body),{}):path==="dlc-prices"?{prices,problem:""}:path==="online"?status:{ids:[]};
  const daily=async(...unowned)=>{next=games(...unowned);dlcDay={on:true,due:true};$("toast").replaceChildren();await dailyDlc()};
  try{
    give={games:[],hidden:[],seen:[],daily:false,due:false,checked:1,problems:[]};
    lib.games=games(x("1",[5,5]),x("2",[0,0]),x("3",[0,9],{unseen:true}));take(lib);showPage("games");same(count(),"1 new 1","Always free ones don't count, and an earlier one is new still");
    await daily(x("1",[0,5],{unseen:true}),x("2",[0,0]),x("3",[0,9],{unseen:true}));same([said(),count()],["New free DLC to claim: Extra 1.","2 new 2"],"Free for now, without the one from before");
    await daily(x("1",[0,5],{unseen:true}),x("4",[0,0],fresh),x("5",[0,0],fresh),x("6",[0,0],{...fresh,unseen:false,hidden:true}));same([said(),count()],["2 new free DLC to claim: Extra 4 and Extra 5.","3 new 3"],"Always free");
    await daily(...["1","4","5"].map(n=>x(n,[0,0],fresh)));same(said(),"","Said once");
    showPage("give");same([count(),tags()],["3",["Extra 1","Extra 4","Extra 5"]],"Opened");
    same(sent,[{ids:["steam:1","steam:4","steam:5"],what:"opened"}],"Remembered");
    await daily(x("7",[0,5],{unseen:true}),x("4",[0,0],{new:now}));await patient(()=>sent.length===2);same([said(),count(),tags()],["","2",["Extra 7","Extra 4"]],"While the page is open");
    showPage("games");showPage("give");same(tags(),["Extra 4"],"The label on one that's free for now lasts until the page is left");showPage("games");
    prices={"steam:4":{price:[0,0],priced:now,new:now,unseen:false},"steam:7":{price:[5,5],priced:now,new:0,unseen:false}};await updateDlcPrices(["steam:4","steam:7"]);same([said(),count()],["","1"],"No longer free");
    prices={"steam:7":{price:[0,5],priced:now,new:0,unseen:true}};gtold.delete("dlc:steam:7");await updateDlcPrices(["steam:7"]);same([said(),count()],["New free DLC to claim: Extra 7.","1 new 2"],"From Update prices");
    gsaid="";give.games=[g];tellGive([g]);await daily();same(said(),"","Nothing found");
    tellGive([{...g,id:"gift2"}]);next=games(x("8",[0,5],{unseen:true}));dlcDay={on:true,due:true};await dailyDlc();same(said(),"New giveaway to claim: Gift. New free DLC to claim: Extra 8.","Both at once");
    for(const [n,ok,wanted] of [["9",true,"New free DLC to claim: Extra 9."],["10",false,"Steam couldn't be reached."]]){
      $("toast").replaceChildren();gsaid="";next=games(x(n,[0,5],{unseen:true}));online={finished:1};status={now:"",finished:2,waiting:[],results:{dlc:{ok,text:ok?"Names are known.":wanted}}};
      await followOnline();same(said(),wanted,"From a look-up, "+n);
    }
  }finally{api=real;$("toast").hidden=true;gsaid="";dfresh=new Set();[lib.games,give,dlcDay,online]=was;take(lib);showPage("games");drawGive()}
});
test("The name of a free DLC is a link only if that opens its own page",()=>{
  const was=lib.games,full=was.find(g=>g.title==="Full"),x=(id,name,page)=>({id,name,page,price:[0,0],priced:1700000000});
  try{
    lib.games=[{...full,id:"gog:901",store:"gog",title:"Old Road 2",sharedBy:"",dlc:{owned:[],total:9,unsold:0,unasked:0,unowned:[x("1","Hat","old_road_2_hat"),x("2","Map",""),x("3","Tent","old_road_2")]}}];take(lib);showPage("give");
    same([...$("gfree").querySelectorAll(".dgroup .wgame")].map(r=>[r.querySelector("b").textContent,r.querySelector(".dname")?.href,!!r.querySelector(".wacts a")]),
      [["Hat","https://www.gog.com/en/game/old_road_2_hat",true],["Map",undefined,true],["Tent",undefined,true]],"Its own page, only a search, and the game's page");
  }finally{lib.games=was;take(lib);showPage("games")}
});
test("Always free DLC is grouped for games with two or more, and can be hidden all at once",async()=>{
  const real=api,was=lib.games,full=was.find(g=>g.title==="Full"),sent=[],x=(id,name)=>({id,name,page:"",price:[0,0],priced:1700000000});
  const game=(id,title,...all)=>({...full,id:"steam:"+id,title,sharedBy:"",dlc:{owned:[],total:9,unsold:0,unasked:0,unowned:all}});
  const heads=()=>[...$("gfree").querySelectorAll(".dgroup")].map(d=>[...d.querySelectorAll("b,.dgroup>.wrow small,.dgroup>.wrow button")].map(e=>e.textContent)),alone=()=>[...$("gfree").querySelectorAll(".gdlc>.wgame b")].map(b=>b.textContent);
  const every=()=>$("glist").querySelector('[data-dlcall=""]'),all=()=>$("gfree").querySelector("[data-dlcall]"),top=()=>$("gfree").firstChild.textContent;
  try{
    lib.games=[game(901,"Ape",x("1","Hat"),x("2","Map")),game(902,"Bee",x("3","Wing"))];take(lib);showPage("give");
    same([top(),heads(),alone()],["Always free: 3",[["Ape","2 DLC on Steam","Hide all","Hat","Map"]],["Wing"]],"Grouped");
    same([...$("gfree").querySelectorAll(".dgroup .dname")].map(a=>a.href),[1,2].map(n=>"https://store.steampowered.com/app/"+n),"Names in a group are links too");
    api=async(path,body)=>path==="dlc-mark"?(sent.push(body),{}):{ids:[]};
    all().click();await patient(()=>!all());
    same([top(),heads(),alone(),$("glist").querySelector("[data-dshow]").textContent],["Always free: 1 (2 hidden)",[],["Wing"],"Show hidden DLC (2)"],"Hidden");
    $("glist").querySelector('[data-dlc="steam:3"]').click();await patient(()=>top()==="Always free: 0 (3 hidden)");same(alone(),[],"All of them");
    $("glist").querySelector("[data-dshow]").click();await patient(()=>all());
    same([all().textContent,alone(),$("glist").querySelector("[data-dshow]").textContent],["Unhide all",["Wing"],"Leave out hidden DLC"],"Shown again");
    all().click();await patient(()=>all().textContent==="Hide all");same(top(),"Always free: 2 (1 hidden)","Back");
    $("gfree").open=false;same(every().textContent,"Hide all","Beside the heading, also while the list is closed");
    every().click();await patient(()=>every().textContent==="Unhide all");same([top(),$("gfree").open],["Always free: 0 (3 hidden)",false],"Everything, without opening the list");
    every().click();await patient(()=>every().textContent==="Hide all");same(top(),"Always free: 3","And back");
    same(sent,[[["steam:1","steam:2"],"hide"],[["steam:3"],"hide"],[["steam:1","steam:2"],"show"],[["steam:1","steam:2","steam:3"],"hide"],[["steam:1","steam:2","steam:3"],"show"]].map(([ids,what])=>({ids,what})),"Sent");
  }finally{dshow=false;api=real;lib.games=was;take(lib);showPage("games")}
});
test("The daily DLC check has its own checkbox, off by default, and runs only when it's due",async()=>{
  const real=api,was=dlcDay,library=await api("library"),sent=[];let next={on:false,due:false},fail=false;
  api=async(path,body)=>{
    if(path==="library")return library;
    if(path!=="dlc-daily")return {ids:[]};
    sent.push(body.action||"");if(fail)throw Error("Not saved.");
    if(body.action==="turn")next={on:body.on,due:body.on};else if(body.action==="check")next={on:true,due:false};
    return next};
  try{
    dlcDay={on:false,due:false};showPage("give");same($("ddaily").checked,false,"Off");
    await lookDlc();same(sent,[""],"Nothing is asked while it's off");
    $("ddaily").click();await patient(()=>sent.includes("check")&&!dlcBusy);
    same([sent,$("ddaily").checked],[["","turn","check"],true],"Runs at once when turned on");
    await lookDlc();same(sent.slice(3),[""],"Not twice a day");
    next={on:true,due:true};await lookDlc();same(sent.slice(4),["","check"],"The next day");
    fail=true;$("ddaily").click();await patient(()=>$("toast").textContent.includes("Not saved."));same($("ddaily").checked,true,"Stays as it was if it can't be saved");
  }finally{api=real;dlcDay=was;dlcBusy="";take(library);showPage("games")}
});
// ---- how much DLC a game has
test("DLC can be filtered by, sorted by and shown, for the copy with the most owned",()=>{
  const was=[lib.games,S.combine],full=was[0].find(g=>g.title==="Full"),d=(owned,total)=>({...moreDlc,total,owned:Array.from({length:owned},(_,i)=>({name:"Mine "+i,id:""+i}))});
  const copy=(id,title,dlc,more={})=>({...full,id,store:id.split(":")[0],title,installed:false,path:null,sharedBy:"",gone:false,dlc,...more});
  const range=(k,lo,hi)=>{clearBoxes();openBox(k);Object.assign(boxOf(k),{lo,hi});render();return titles()};
  try{
    S.combine=true;
    lib.games=[copy("steam:91","Ape",d(1,30)),copy("gog:91","Ape",d(3,5)),copy("steam:92","Bee",d(0,2)),copy("epic:93","Cat",d(4,4)),copy("steam:94","Dog",null),copy("battlenet:95","Elk",null),
      copy("steam:96","Fox",d(1,3)),copy("gog:96","Fox",d(9,9),{sharedBy:"Sam"})];take(lib);
    const g=t=>entries.find(g=>g.title===t).dlcs;
    same([g("Ape"),g("Fox"),g("Dog")],[{owned:3,total:5,unowned:2},{owned:1,total:3,unowned:2},null],"Which copy counts, and your own before a shared one");
    openBox("dlc");same(ticks("dlc").map(t=>[t.label,t.count]),[["Has DLC","4"],["No DLC","1"],["Not known","1"]],"Choices");
    tick("dlc","Has DLC");same(titles(),["Ape","Bee","Cat","Fox"],"Has DLC");
    same([range("dlcOwned","1",""),range("dlcOwned","0","0"),range("dlcUnowned","1",""),range("dlcUnowned","0","0")],[["Ape","Cat","Fox"],["Bee"],["Ape","Bee","Fox"],["Cat"]],"By number");
    const box=sideBox("dlcUnowned").querySelector("[data-blank]");same(box.parentElement.textContent,"Also those without DLC","Without DLC");
    clearBoxes();render();
    same(["dlc","dlcOwned","dlcUnowned"].map(k=>["Ape","Bee","Dog"].map(t=>{const x=entries.find(g=>g.title===t),v=FIELDS[k].show(x);return v&&FIELDS[k].over(v,x)})),
      [["DLC: 3 of 5 owned","DLC: 0 of 2 owned",""],["3 DLC owned","0 DLC owned",""],["2 DLC not owned","2 DLC not owned",""]],"On covers");
    S.sort="dlcUnowned";S.dir=1;S.group="sort";render();
    same(items.map(x=>x.head||x.title),["None","Cat","1 to 5","Ape","Bee","Fox","No DLC","Dog","Elk"],"Sorted and grouped");
  }finally{[lib.games,S.combine]=was;take(lib)}
});
// ---- game names as links
test("Your own copies are links on the wishlist, among giveaways and in messages",async()=>{
  const real=[askWish,window.fetch],was=[wish,give,gfresh],full=lib.games.find(g=>g.title==="Full"),w=(id,title)=>({id,title,steam:"",ids:[],image:"",added:1,want:null,low:null,deals:[],checked:0,told:false,from:["steam"],gogAt:0});
  const opens=(box,text,label)=>{const a=[...box.querySelectorAll("a.glink")].find(a=>a.textContent===text);if(!a)throw Error(label+": no link in "+box.textContent);a.click();same([$("detail").open,byId.get($("detail").dataset.id)?.title],[true,"Full"],label);$("detail").close()};
  try{
    wish={games:[w("1","Full"),w("2","<b>Nowhere")],daily:false,due:false};showPage("wish");drawWish();
    opens($("wnote"),"Full","Warning");opens($("wlist"),"You own this on "+STORES[full.store],"Row");
    same([$("wnote").querySelectorAll(".glink").length,$("wlist").querySelectorAll(".glink").length],[1,1],"Only what you own");
    const gift=(id,store,title)=>({id,store,title,link:"https://free.example/"+id,image:"",worth:"",steam:"",starts:null,ends:null,endDay:""}),other=["steam","gog","epic"].find(s=>s!==full.store);
    window.fetch=async(url,o)=>url==="/api/giveaways"?new Response(JSON.stringify(give)):real[1](url,o);
    give={games:[gift("a",full.store,"Full"),gift("b",other,"Full")],hidden:[],seen:["a","b"],daily:false,due:false,checked:1,problems:[]};showPage("give");
    opens($("glist"),`Already in your ${STORES[full.store]} library`,"Claimed");opens($("glist"),"You own this on "+STORES[full.store],"Owned elsewhere");
    toast(["Hid ",entries.find(g=>g.title==="Full"),". "+HOW_TO_SHOW]);opens($("toast"),"Full","Message");
  }finally{[askWish,window.fetch]=real;[wish,give,gfresh]=was;$("toast").hidden=true;showPage("games");drawGive()}
});
// ---- free DLC
test("Free DLC for your own games is listed with the giveaways",async()=>{
  const real=api,was=lib.games,full=was.find(g=>g.title==="Full"),at=1700000000,sent=[];
  const x=(id,name,price)=>({id,name,page:"",price,priced:at}),dlc=unowned=>({owned:[],total:9,unsold:0,unasked:0,unowned});
  const copy=(id,title,unowned,more={})=>({...full,id:"steam:"+id,title,sharedBy:"",gone:false,dlc:dlc(unowned),...more});
  const part=()=>{const h=[...$("glist").querySelectorAll("h3")].find(h=>h.textContent==="Free DLC for your games"),out=[];for(let e=h.nextElementSibling;e&&e.tagName!=="H3"&&e.id!=="gother";e=e.nextElementSibling)out.push(e);return out},rows=l=>[...l.querySelectorAll(".wgame")].map(e=>[...e.querySelectorAll(".wname>*,.wacts>*")].map(c=>c.textContent).join("|"));
  try{
    lib.games=[{...full,dlc:undefined}];take(lib);showPage("give");
    same([part()[0].textContent.startsWith("Game-Shelf first needs the names"),!!part()[0].querySelector("[data-glook]")],[true,true],"Nothing looked up");
    lib.games=[copy(901,"Zoo",[x("91","<b>Skin",[0,4.99]),x("92","Map",[0,0]),x("93","Paid",[3,3]),x("94","Unknown",null)]),copy(902,"Ape",[x("95","Hat",[0,2]),x("91","<b>Skin",[0,4.99])]),
      copy(903,"Lent",[x("96","Theirs",[0,5])],{sharedBy:"Sam"}),copy(904,"Left",[x("97","Old",[0,5])],{gone:true})];
    take(lib);
    same(rows(part()[0]),["<b>Skin|For Ape on Steam|Usually $4.99|Claim|Hide","Hat|For Ape on Steam|Usually $2.00|Claim|Hide"],"Free for now");
    same([$("gfree").open,$("gfree").firstChild.textContent,rows($("gfree"))],[false,"Always free: 1",["Map|For Zoo on Steam|Claim|Hide"]],"Always free");
    same([...part()[0].querySelector(".wgame").querySelectorAll(".wname b a,.wacts a")].map(a=>[a.href,a.target,a.rel]),Array(2).fill(["https://store.steampowered.com/app/91","_blank","noopener noreferrer"]),"The name and Claim go to the same page");
    $("gfree").open=true;
    api=async(path,body)=>{if(path!=="dlc-prices")return {ids:[]};sent.push(body.ids);return {prices:{"steam:95":{price:[2,2],priced:at+9e6},"steam:93":{price:[0,3],priced:at+9e6}},problem:""}};
    const b=$("glist").querySelector("[data-gprices]");b.click();same($("glist").querySelector("[data-gprices]").disabled,true,"While updating");
    await patient(()=>!$("glist").querySelector("[data-gprices]").disabled);
    same([sent.map(s=>[...s].sort()),rows(part()[0]),$("gfree").open],[[["steam:91","steam:92","steam:93","steam:94","steam:95"]],["<b>Skin|For Ape on Steam|Usually $4.99|Claim|Hide","Paid|For Zoo on Steam|Usually $3.00|Claim|Hide"],true],"Updated");
  }finally{api=real;lib.games=was;take(lib);showPage("games")}
});
// ---- comparing the DLC of a game's copies
const twoStores=(run,...dlcs)=>{  // Full on Steam, then on GOG and Epic, with this DLC
  const was=[lib.games,S.combine],full=lib.games.find(g=>g.title==="Full");
  const back=()=>{[lib.games,S.combine]=was;if($("compare").open)$("compare").close();$("detail").close();take(lib)};
  const own=(...names)=>names.map(n=>({name:n,id:n.replace(/\W/g,"")})),sold=(...names)=>own(...names).map(x=>({...x,page:""}));
  S.combine=true;
  lib.games=[...was[0].filter(g=>g!==full),...dlcs.map((dlc,i)=>({...full,installed:false,path:null,id:["steam:1","gog:77","epic:77"][i],store:["steam","gog","epic"][i],dlc:dlc&&{...moreDlc,...dlc(own,sold)}}))];take(lib);
  let out;try{out=run(entries.find(g=>g.title==="Full").id)}catch(e){back();throw e}
  return out?.finally?out.finally(back):back();
};
const matched=(...stores)=>matchDlc(stores.map(([store,title,owned,unowned=[]])=>({store,title,dlc:{owned:owned.map(name=>({name,id:name})),unowned:unowned.map(name=>({name,id:name}))}})))
  .map(r=>Object.entries(r.in).map(([s,x])=>`${s}${x.owned?"+":"-"}${x.name}`).join(" = "));
test("DLC is matched between stores however they word it",()=>{
  const pair=(a,b,title="Star Land II",other=title)=>matched(["steam",title,[a]],["gog",other,[],[b]]).length===1;
  for(const [a,b,...more] of [["Star Land II: Moon","Star Land™ II - Moon"],["Star Land II - Moon DLC","Moon"],["Star Land II: Emote Pack","Star Land II - Emotes Pack"],["Star Land II: Moon","Star Land II: Moon Story Pack"],
    ["Expansion - Star Land II: Moon","Star Land II: Moon Expansion Pack"],["Star Land II: Moon","Star Land II: Moon Pack (Legacy)"],["Star Land II Soundtrack","Star Land II - Digital OST"],["Land II : Moon & Sun","Big Star's Land II: Moon and Sun","Big Star's Land II"],["Moon","Star Land 2: Moon","Star Land","Star Land 2"]])
    if(!pair(a,b,...more))throw Error(`Not matched: ${a} / ${b}`);
  for(const [a,b] of [["Star Land II: Season Pass","Star Land II: Season Pass 2"],["Star Land II: Moon","Star Land II: Moon Base"],["Star Land II: Expansion Pack","Star Land II: Content Pack"].map((x,i)=>i?x+" Sun":x+" Moon")])
    if(pair(a,b))throw Error(`Matched: ${a} / ${b}`);
});
test("Two DLC of one store are never taken for one, and what's unclear isn't joined",()=>{
  same(matched(["steam","Full",["Content Pack - Full: Moon"]],["gog","Full",["Expansion - Full: Moon"],["Content Pack - Full: Moon"]],["epic","Full",["Full: Moon Expansion Pack"]]).sort(),
    ["gog+Expansion - Full: Moon = epic+Full: Moon Expansion Pack","steam+Content Pack - Full: Moon = gog-Content Pack - Full: Moon"],"By their kind");
  same(matched(["steam","Full",["Full: Moon Pack","Full: Moon Content"]],["gog","Full",["Full: Moon Story"]]).length,3,"Unclear");
  same(matched(["steam","Full",["Moon","Moon"]],["gog","Full",["Moon"]]).length,3,"Twice in one store");
  same(matched(["steam","Full",["Full"]],["gog","Full",["The"]]).length,2,"Nothing left of the name");
});
const compared=()=>[...$("compare").querySelectorAll("h3,h4,li,tbody tr,p.meta:not([role]),.each small")].slice(1).map(x=>x.innerText.replace(/\s+/g," ").trim());
test("Compare DLC shows what is in both stores, in one, and in none",()=>twoStores(async id=>{
  openGame(id);$("detail").querySelector('[data-act="compare"]').click();await new Promise(r=>setTimeout(r));
  same($("compare").open,true,"Open");
  same(compared(),["Owned in both stores (1)","Full: Moon","Owned in one store only","Steam (1)","Full: Sun ↗ GOG sells it too ↗","GOG sells it too ↗","GOG (1)","Full - <i>Star ↗",
    "Not owned in any store (2)","Full: Mars View ↗ View ↗","Full: Venus Not listed View ↗","2 more on Steam aren't for sale.","1 more on GOG hasn't been looked up yet. Get online information"],"All of it");
  const real=api,sent=[],prices=()=>[...$("compare").querySelectorAll("td:not(:first-child),li small")].map(x=>x.innerText.replace(/\s+/g," ").trim()+(x.querySelector(".hit")?" *":""));
  try{
    api=async(path,body)=>{if(path!=="dlc-prices")return {};sent.push([path,body.ids]);return {prices:Object.fromEntries(Object.entries({"steam:FullMars":[4,8],"gog:FullMars":[5,5],"gog:FullVenus":[0,0],"gog:FullSun":[2.5,2.5]}).map(([i,price])=>[i,{price,priced:17e8}])),problem:""}};
    $("compare").querySelector("[data-prices]").click();
    for(let i=0;i<80&&!$("compare").querySelector(".hit");i++)await new Promise(r=>setTimeout(r,25));
    same(sent.map(([p,ids])=>[p,ids.sort()]),[["dlc-prices",["gog:FullMars","gog:FullSun","gog:FullVenus","steam:FullMars"]]],"Asked, without what you own");
    same(prices(),["GOG sells it too ↗, $2.50","$8.00 $4.00 View ↗ *","$5.00 View ↗","Not listed","Free View ↗"],"Prices");
    same($("compare").querySelector("[role=status]").textContent,`Prices in US dollars, last updated ${day(17e8)}.`,"Date");
    if(!$("detail").textContent.includes(`last updated ${day(17e8)}`))throw Error("The game's window behind it has the old prices");
    api=async(path,body)=>{if(path!=="dlc-prices")return {};throw Error("No answer")};
    $("compare").querySelector("[data-prices]").click();
    for(let i=0;i<80&&$("toast").textContent!=="No answer";i++)await new Promise(r=>setTimeout(r,25));
    same([$("compare").querySelector("[data-prices]").disabled,$("compare").open],[false,true],"After a problem");
  }finally{api=real}
  $("compare").querySelector("[data-close]").click();same([$("compare").open,$("detail").open],[false,true],"Back to the game");
},(own,sold)=>({owned:own("Full: Moon","Full: Sun"),total:5,unowned:sold("Full: Mars"),unsold:2}),(own,sold)=>({owned:own("Full - Moon DLC","Full - <i>Star"),total:6,unowned:sold("Full: Sun","Full: Mars","Full: Venus"),unasked:1})));
test("Prices show in the currency they came in, and only the same currency is compared",()=>twoStores(async id=>{
  const settings=lib.settings,[a,b]=dlcCopies(id),x=(id,name,price)=>({id,name,page:"",price,priced:17e8}),was=[a.dlc,b.dlc],euro=n=>money(n,"EUR");
  const marked=()=>[...$("compare").querySelectorAll("td .hit")].map(e=>e.textContent),dlc=(...unowned)=>({owned:[],total:unowned.length,unowned,unsold:0,unasked:0});
  try{
    same([money(0,"EUR"),usd(4.5),money(4.5,"USD"),money(280,"JPY").includes("."),euro(1.93).includes("1.93")||euro(1.93).includes("1,93")],["Free","$4.50","$4.50",false,true],"Written");
    lib.settings={...settings,country:"IN"};
    a.dlc=dlc(x("1","Hat",[100,509,"INR"]));b.dlc=dlc(x("2","Hat",[1,5]));compareDlc(id);
    same([marked(),$("compare").querySelector("[role=status]").textContent],[[],`Prices for India in INR and USD, last updated ${day(17e8)}.`],"Two currencies");
    if(!$("compare").textContent.includes(money(100,"INR")))throw Error("The price in rupees is missing");
    b.dlc=dlc(x("2","Hat",[90,509,"INR"]));compareDlc(id);same(marked(),[`${money(509,"INR")} ${money(90,"INR")}`],"One currency");
    b.dlc=dlc(x("2","Hat",[0,5]));a.dlc=dlc(x("1","Hat",[0,0]));compareDlc(id);same(marked(),[],"Free in both");
    lib.settings={...settings,country:"DE"};same([inCountry("Germany"),inCountry("United Kingdom"),inCountry("Cayman Islands")],["Germany","the United Kingdom","the Cayman Islands"],"In a sentence");same(pricesIn([x("1","Hat",null),x("2","Bag",[0,0])]),"Prices for Germany","None known");
    const g={worth:"$5.99",link:"https://www.gamerpower.com/x"};same([usualWorth(g),usualWorth({worth:"29,99€",link:"https://store.steampowered.com/app/1/"}),usualWorth({worth:"$5.69",link:"https://store.steampowered.com/app/1/"})],["Usually US$5.99","Usually 29,99€","Usually $5.69"],"Giveaways abroad");
    lib.settings=settings;same([usualWorth(g),pricesIn([])],["Usually $5.99","Prices in US dollars"],"In the US");
  }finally{lib.settings=settings;[a.dlc,b.dlc]=was;$("compare").close()}
},()=>({owned:[],total:0,unowned:[]}),()=>({owned:[],total:0,unowned:[]})));
test("Prices are written as people in Germany, Poland, Brazil, the UK and Canada write them",()=>{
  const settings=lib.settings,Real=Intl.NumberFormat,plain=t=>t.replace(/<[^>]+>/g,"").replace(/[\u00a0\u202f]/g," ");
  // The language of the PC, the country, a price at Steam as the server gives it, and what the page makes of it. The last one is the wishlist, which stays in US dollars.
  for(const [language,code,price,want,heading,dollars] of [["de-DE","DE",[1.93,9.69,"EUR"],"9,69 € 1,93 €","Prices for Germany in EUR","1.234,50 $"],["pl-PL","PL",[8.09,40.49,"PLN"],"40,49 zł 8,09 zł","Prices for Poland in PLN","1234,50 USD"],
    ["pt-BR","BR",[6.79,33.99,"BRL"],"R$ 33,99 R$ 6,79","Prices for Brazil in BRL","US$ 1.234,50"],["en-GB","GB",[1.63,8.19,"GBP"],"£8.19 £1.63","Prices for the United Kingdom in GBP","US$1,234.50"],
    ["en-CA","CA",[2.49,12.49,"CAD"],"$12.49 $2.49","Prices for Canada in CAD","US$1,234.50"],["fr-CA","CA",[2.49,12.49,"CAD"],"12,49 $ 2,49 $","Prices for Canada in CAD","1 234,50 $ US"]]){
    formats.clear();Intl.NumberFormat=function(_,options){return new Real(language,options)};
    try{lib.settings={...settings,country:code};same([plain(dlcCost({price})),pricesIn([{price}]),plain(dlcCost({price:[0,price[1],price[2]]})).endsWith(" Free"),plain(usd(1234.5))],[want,heading,true,dollars],language)}
    finally{Intl.NumberFormat=Real;formats.clear();lib.settings=settings}
  }
});
test("Another country for prices is chosen in Settings, and known DLC prices are looked up again",async()=>{
  const real=api,was=[lib.games,lib.settings,online,lookGive],full=lib.games.find(g=>g.title==="Full"),sent=[],select=()=>$("prefs").querySelector("[data-country]"),says=()=>$("prefs").querySelector("[role=status]").textContent;
  let unowned=[],fail=false;const idle={now:"",waiting:[],results:{},finished:3,message:"",done:0,total:0};
  api=async(path,body)=>{
    if(path==="library")return {...lib,settings:lib.settings};
    if(path==="settings"){if(fail)throw Error("Not now.");sent.push(body);return {settings:{...lib.settings,country:body.value}}}
    if(path==="online"){if(body.start)sent.push(body.start);return idle}
    return real(path,body);
  };
  const pick=async code=>{select().value=code;select().dispatchEvent(new Event("change",{bubbles:true}));await patient(()=>says())};
  try{
    const games=()=>[{...full,sharedBy:"",dlc:{owned:[],total:1,unowned,unsold:0,unasked:unowned.length?0:1}}];
    lib.games=games();take(lib);$("settings").click();
    same([select().value,select().selectedOptions[0].textContent,select().options.length,[...select().options].filter(o=>o.value===o.textContent).map(o=>o.value).join()],["US","United States",249,""],"The list");
    await pick("DE");same([sent,says(),country()],[[{name:"country",value:"DE"}],"Saved.","DE"],"Nothing was looked up before, so nothing is now");
    $("prefs").close();sent.length=0;unowned=[{id:"9",name:"Hat",page:"",price:[1,2,"EUR"],priced:1}];lib.games=games();take(lib);$("settings").click();same(select().value,"DE","Opened again");
    await pick("JP");same($("prefs").querySelector("[data-currency]").textContent,"Currency: Japanese Yen (JPY)","Its currency");same(sent,[{name:"country",value:"JP"},["dlc"]],"Looked up again");
    fail=true;$("prefs").querySelector("[role=status]").textContent="";await pick("FR");same([says(),select().value],["Not now.","JP"],"Not saved");
  }finally{api=real;$("prefs").close();[lib.games,lib.settings,online]=was;take(lib)}
});
test("Someone outside the US is asked once before their prices change",async()=>{
  const real=api,was=[lib.settings,lib.askCountry],sent=[],box=$("ask");
  api=async(path,body)=>path==="settings"?(sent.push(body.value),{settings:{...lib.settings,country:body.value}}):path==="library"?{...lib}:path==="online"?{now:"",waiting:[],results:{},finished:0}:real(path,body);
  try{
    for(const [button,want] of [["Use Germany","DE"],["Keep US prices","US"]]){
      lib.settings={};lib.askCountry="DE";askedCountry=false;sent.length=0;
      const done=askCountry();await patient(()=>box.open);same(box.textContent.includes("Show prices for Germany?"),true,"Question");
      [...box.querySelectorAll("button")].find(b=>b.textContent===button).click();await done;
      same([sent,lib.askCountry],[[want],""],button);await askCountry();same(box.open,false,"Not again");
    }
  }finally{api=real;if(box.open)box.close();[lib.settings,lib.askCountry]=was;take(lib)}
});
test("Compare DLC with three stores, or one without a list",()=>{
  twoStores(id=>{
    compareDlc(id);
    same(compared(),["Owned in more than one store (2)","Moon · Steam, GOG, Epic","Sun · GOG, Epic","Owned in one store only","Steam (0)","None","GOG (0)","None","Epic (0)","None","Not owned in any store (0)","None that we have a name for",
      "Epic has 3 more that you don't own there, but doesn't give their names. Search the Epic store ↗"],"Three");
    same($("compare").querySelector("[data-prices]"),null,"Nothing to price");
  },own=>({owned:own("Moon"),total:1}),own=>({owned:own("Moon","Sun"),total:2}),own=>({owned:own("Moon","Sun"),total:5,unasked:3}));
  twoStores(id=>{compareDlc(id);same(compared().filter(t=>/lists no|^GOG/.test(t)),["GOG (0)","GOG lists no DLC for this game."],"No list")},own=>({owned:own("Moon"),total:1}),null);
});
const installing=(copy,...dlcs)=>run=>twoStores(async id=>{  // Presses Install on that copy, and gives what reached the launcher
  const real=api,sent=[],d=$("compare"),wait=()=>patient(()=>sent.length||d.open&&d.asking);  // until it's installed or asked about
  api=async(path,body)=>{if(path==="launch")sent.push(body.id);return {}};
  try{openGame(id);$("detail").querySelector(`[data-act="install"][data-copy="${copy}"]`).click();await wait();await run(d,sent,wait)}
  finally{if(d.open)d.close();await patient(()=>!d.asking);api=real;for(const i of ["steam:1","gog:77","epic:77"])coming.delete(i);showLeaving()}
},...dlcs);
const some=(...names)=>own=>({owned:own(...names),total:9});
test("Installing the copy with less DLC warns, and can install the other",async()=>{
  const texts=d=>[...d.querySelectorAll(".go button")].map(b=>b.textContent);
  await installing("steam:1",some("Moon"),some("Moon","Sun"))(async(d,sent,wait)=>{
    same([d.open,sent],[true,[]],"Asked first");
    same(d.querySelector("[role=alert]").textContent,"You may have more DLC on GOG (2). The Steam copy has 1.","Warning");
    same(texts(d),["Install from Steam anyway","Install from GOG instead","Cancel"],"Choices");
    if(!compared().includes("GOG (1)"))throw Error("No comparison");
    d.querySelectorAll(".go button")[1].click();await wait();
    same([d.open,sent],[false,["gog:77"]],"The other");
  });
  await installing("steam:1",some("Moon"),some("Moon","Sun"))(async(d,sent,wait)=>{d.querySelector(".go button").click();await wait();same(sent,["steam:1"],"Anyway")});
  await installing("steam:1",some("Moon"),some("Moon","Sun"))(async(d,sent,wait)=>{
    d.querySelector("[data-close]").click();await patient(()=>!d.asking);await new Promise(r=>setTimeout(r,50));same([d.open,sent,$("detail").open],[false,[],true],"Cancelled");
    compareDlc($("detail").dataset.id);same([!!d.querySelector(".go"),d.querySelector("h2").textContent],[false,"DLC of Full"],"Only a comparison afterwards");
  });
});
test("Installing asks nothing when no other copy has more DLC",async()=>{
  for(const [copy,...dlcs] of [["gog:77",some("Moon"),some("Moon","Sun")],["steam:1",some("Moon"),some("Sun")],["steam:1",null,null],["steam:1",some("Moon"),null]])
    await installing(copy,...dlcs)((d,sent)=>same([d.open,sent],[false,[copy]],copy));
  await installing("steam:1",null,some("Moon"))((d,sent)=>same([d.querySelector("[role=alert]").textContent,sent],["You may have more DLC on GOG (1). The Steam copy has none.",[]],"None at all"));
});
test("Installing a game that another store has installed already warns first",async()=>{
  const has=(id,more={})=>{Object.assign(lib.games.find(g=>g.id===id),{installed:true,path:"D:\\Invented\\Full",...more});take(lib)};
  const ask=async(d,wait)=>{openGame("steam:1");copyToInstall("steam:1",byId.get("steam:1").all.concat(copies.get("steam:1")).find(c=>c.id==="steam:1")).then(g=>answer=g);await wait()};
  let answer;
  await installing("steam:1",some("Moon"),some("Moon"))(async(d,sent,wait)=>{
    same([d.open,sent],[false,["steam:1"]],"None installed");sent.length=0;
    has("gog:77");await ask(d,wait);
    same([d.querySelector("h2").textContent,d.querySelector("[role=alert]").textContent.trim(),[...d.querySelectorAll("button")].map(b=>b.textContent)],
      ["Install Full from Steam?","You already have it installed from GOG. It's in D:\\Invented\\Full.",["Install from Steam anyway","Cancel"]],"Asked");
    d.querySelector("[data-close]").click();await patient(()=>answer!==undefined);same(answer,null,"Cancelled");
    answer=undefined;await ask(d,wait);d.querySelector("[data-install]").click();await patient(()=>answer);same(answer.id,"steam:1","Anyway");
  });
  answer=undefined;
  await installing("gog:77",some("Moon"),some("Moon","Sun"))(async(d,sent,wait)=>{
    has("gog:77");await ask(d,wait);
    same([d.querySelector("[role=alert]").textContent.replace(/\s+/g," "),[...d.querySelectorAll(".go button")].map(b=>b.textContent)],
      ["You already have it installed from GOG. It's in D:\\Invented\\Full.You may have more DLC on GOG (2). The Steam copy has 1.",["Install from Steam anyway","Cancel"]],"Both in one window");
    d.close();await patient(()=>answer!==undefined);same(answer,null,"Closed with Esc");
  });
});
test("With three stores, a list chooses which to install from",()=>installing("steam:1",some("Moon"),some("Moon","Sun"),some("Moon","Sun","Mars"))(async(d,sent,wait)=>{
  const list=d.querySelector("[data-from]");
  same(d.querySelector("[role=alert]").textContent,"You may have more DLC on GOG (2) and Epic (3). The Steam copy has 1.","Warning");
  same([[...list.options].map(o=>o.text),list.value],[["Steam (1 DLC)","GOG (2 DLC)","Epic (3 DLC)"],"steam:1"],"List");
  list.value="epic:77";compareDlc(d.dataset.id);same(d.querySelector("[data-from]").value,"epic:77","Kept when prices are updated");
  d.querySelector("[data-install]").click();await wait();same(sent,["epic:77"],"Installed");
}));
test("Compare DLC is only offered for a game with DLC in several stores",()=>{
  const offered=id=>{openGame(id);return !!$("detail").querySelector('[data-act="compare"]')};
  twoStores(id=>same(offered(id),true,"Two"),own=>({owned:own("Moon"),total:1}),null);
  twoStores(id=>same(offered(id),false,"Without DLC"),null,null);
  twoStores(id=>same(offered(id),false,"One store"),own=>({owned:own("Moon"),total:1}));
});
test("A store under Also on switches the window to that store's copy",()=>{
  const was=[lib.games,S.combine,lib.settings],full=lib.games.find(g=>g.title==="Full"),links=()=>[...$("detail").querySelectorAll("dd [data-game]")].map(a=>a.textContent),shown=()=>[$("detail").open,$("detail").dataset.id];
  try{
    S.combine=false;lib.games=[...was[0],{...full,id:"gog:77",store:"gog",sharedBy:""},{...full,id:"epic:77",store:"epic",sharedBy:""}];take(lib);
    openGame(full.id);same(links(),["GOG","Epic"],"From Steam");
    $("detail").querySelector('dd [data-game="gog:77"]').click();same([shown(),links(),document.activeElement.textContent],[[true,"gog:77"],["Steam","Epic"],"Steam"],"To GOG, with the way back ready");
    $("detail").querySelector('dd [data-game="epic:77"]').click();same([shown(),links()],[[true,"epic:77"],["Steam","GOG"]],"To Epic");
    $("detail").querySelector(`dd [data-game="${full.id}"]`).click();same(shown(),[true,full.id],"And back");
  }finally{[lib.games,S.combine,lib.settings]=was;$("detail").close();take(lib)}
});
test("Also on says which copy is a family share, and whose",()=>{
  const was=[lib.games,S.combine],full=lib.games.find(g=>g.title==="Full"),also=()=>{
    openGame(entries.find(g=>g.title==="Full"&&g.store==="steam").id);
    return [...$("detail").querySelectorAll("dt")].find(t=>t.textContent==="Also on")?.nextElementSibling.textContent;
  };
  try{
    S.combine=false;
    lib.games=[...was[0],{...full,id:"gog:77",store:"gog"},{...full,id:"epic:77",store:"epic",sharedBy:"Sam & <i>Co"}];take(lib);
    same(also(),"GOG, Epic (family share from Sam & <i>Co)","Separate");
    S.combine=true;take(lib);same(also(),"GOG, Epic (family share from Sam & <i>Co)","All installed");
  }finally{[lib.games,S.combine]=was;$("detail").close();take(lib)}
});
const ABOUT_ONLINE={saves:{at:1700000000,games:1200,covered:1000},reviews:{at:0,games:9,could:1500,nothing:0},sizes:{at:null,games:9,known:2,could:1,newer:3,nothing:4},
  details:{at:0,rating:3000,features:5,borrowed:6,nothing:0,waiting:7},dlc:{at:0,could:4000,again:5,nothing:1}};
const nowOnline=more=>({now:"",waiting:[],finished:0,results:{},message:"",done:0,total:0,...more});
const cardOf=k=>[...$("lookups").querySelector(`[data-get="${k}"]`).closest("section").querySelectorAll("dd")].map(d=>d.innerText);
test("Get online information says what each look-up sends, downloads and could fill in",async()=>{
  const real=api;let about=ABOUT_ONLINE;
  try{
    let seconds={saves:10,reviews:80,sizes:200,details:0,dlc:0};const total=()=>$("lookups").querySelector(".acts .meta")?.textContent;
    api=async()=>nowOnline({about,seconds});
    await $("online").onclick();
    same([["saves","reviews","sizes","details"].map(k=>cardOf(k)[4]),total()],[["Less than a minute","About a minute","About 3 minutes",undefined],"Usually takes about 5 minutes"],"How long");
    same([...$("lookups").querySelectorAll("section button")].map(b=>[b.dataset.get,b.disabled]),[["saves",false],["reviews",false],["sizes",false],["details",false],["dlc",false]],"Buttons");
    if(cardOf("saves")[2]!==new Date(17e11).toLocaleString(undefined,{dateStyle:"medium",timeStyle:"short"}))throw Error("Date: "+cardOf("saves")[2]);
    same(["reviews","sizes"].map(k=>cardOf(k).slice(2,4)),[["Never","Reviews for up to 1,500 games."],["Date not known","Install sizes for up to 1 game.\nNewer sizes for 3 games.\nGOG has no size for 4 games."]],"Counts");
    same(cardOf("details")[3].split("\n"),["Age ratings for up to 3,000 games.","Features and tags for up to 5 GOG games.","Publisher, release year and tags for up to 6 Epic games.",
      "7 games can't be looked up yet, because no Steam number is known. Get Steam reviews first to find more of them."],"Details");
    same(cardOf("dlc")[3].split("\n"),["Names and prices for up to 4,000 DLC, in the windows of their games.","News about 5 DLC last looked up over a month ago.","1 looked up before isn't for sale."],"DLC");
    about={...ABOUT_ONLINE,saves:{at:0,games:9,covered:0},sizes:{at:5,games:9,known:9,could:0,newer:0,nothing:0}};
    seconds={};$("lookups").close();await $("online").onclick();
    same(total(),undefined,"Nothing to say");
    same([cardOf("sizes")[3],$("lookups").querySelector('[data-get="reviews"]').disabled,$("lookups").querySelector('[data-said="reviews"]').textContent.includes("first")],["Nothing new.",true,true],"Without the list");
  }finally{api=real;$("lookups").close();online=null}
});
test("Get everything asks for all five, shows how far they are and says how each ended",async()=>{
  const real=api,sent=[],text=k=>$("lookups").querySelector(`[data-said="${k}"]`).textContent;
  const later=[nowOnline({now:"reviews",waiting:["sizes"],finished:1,results:{saves:{text:"List here",ok:true}},message:"Getting reviews",done:1,total:4}),nowOnline({finished:3,results:{saves:{text:"List here",ok:true},reviews:{text:"No answer",ok:false}}})];
  try{
    api=async(path,body)=>{
      if(path==="last-view")return {};
      sent.push(path+(body?.start?" start "+body.start:body?.about?" about":""));
      return path==="library"?lib:body.start?nowOnline({now:"saves",waiting:["reviews"],message:"Downloading"}):body.about?{...(sent.length>1?later[0]:nowOnline()),about:ABOUT_ONLINE}:later.length>1&&sent.filter(s=>s==="online").length>1?later.pop():later[0];
    };
    await $("online").onclick();$("lookups").querySelector('[data-get="all"]').click();
    for(let i=0;i<80&&!$("onlineBusy").textContent.includes("25%");i++)await new Promise(r=>setTimeout(r,25));
    same([text("saves"),text("reviews"),text("sizes"),$("onlineBusy").textContent],["List here","Getting reviews… 25%","Waiting for its turn…","Getting reviews… 25%"],"Busy");
    same(["saves","reviews","sizes","all"].map(k=>$("lookups").querySelector(`[data-get="${k}"]`).disabled),[false,true,true,false],"Buttons while busy");
    $("lookups").close();
    for(let i=0;i<80&&followingOnline;i++)await new Promise(r=>setTimeout(r,25));
  }finally{api=real;if($("lookups").open)$("lookups").close();online=null}
  same([sent,$("toast").textContent,$("onlineBusy").textContent],[["online about","online start saves,reviews,sizes,details,dlc","online","library","online about","online","library"],"No answer",""],"Finished");
});

// ---- names in another spelling
test("A saved view finds a name again when its spelling has changed",()=>{
  const full=lib.games.find(g=>g.title==="Full");
  lib.views.Old={filters:[{k:"developer",mode:"any",on:["A BLE","able"]},{k:"publisher",mode:"any",on:["PUBLIC"]},{k:"genres",mode:"any",on:["rpg"]}]};
  openView("Old");
  same(["developer","publisher","genres"].map(k=>boxOf(k).on),[["Able"],["Public"],["RPG"]],"Ticked");same(titles(),["Full"],"Shown");
  same(sameView("Old"),true,"Counts as unchanged");
  full.developer="ABLE";take(lib);
  same(boxOf("developer").on,["ABLE"],"After a refresh with another spelling");same(titles(),["Full"],"Still shown");
});
test("A name nobody has any more stays ticked as it was",()=>{
  S=clean({filters:[{k:"developer",mode:"any",on:["Left The Library"]}]});take(lib);
  same(boxOf("developer").on,["Left The Library"],"Ticked");same(titles(),[],"Shown");
});

// ---- closing and opening again
const reopen=async()=>{
  await new Promise(r=>setTimeout(r,200));await keepQueue;  // it's saved a moment after the change
  S=clean();viewName="";query="";$("q").value="";starting=true;take(await api("library"));
};
test("It opens with the filters, sorting and columns of last time",async()=>{
  openBox("genres");tick("genres","RPG");pickIn($("sort"),"year");$("dir").click();S.view="rows";S.columns=["year","installSize"];S.group="store";render();
  const before=JSON.stringify(S);await reopen();
  same(JSON.stringify(S),before,"Settings");same(titles(),["Full"],"Shown");same($("sort").value,"year","Sort menu");
});
test("It opens with the saved view of last time, also when that was changed since",async()=>{
  tick("cats","No category");await saveView("Kept");await reopen();
  same([viewName,sameView("Kept")],["Kept",true],"Open view");same(titles(),["Bare","Lent","Tucked"],"Shown");
  pickIn($("sort"),"year");await reopen();
  same([viewName,sameView("Kept"),S.sort],["Kept",false,"year"],"Changed view");
});
test("A leftover search doesn't come back, but the one of a saved view does",async()=>{
  const search=text=>{$("q").value=S.q=text;query=text.toLowerCase();render()};
  search("Full");await reopen();same([S.q,$("q").value,titles()],["","",ALL],"Leftover");
  await new Promise(r=>setTimeout(r,200));await keepQueue;same((await api("library")).lastView.settings.q,"","Saved without it");
  search("Full");await saveView("Only full");await reopen();same([$("q").value,titles()],["Full",["Full"]],"In a view");
  search("Bare");await reopen();same([$("q").value,titles()],["",ALL],"Changed after opening the view");
});
test("It opens normally when the last view is damaged or deleted",async()=>{
  for(const lastView of [{},null,{name:"Gone",settings:{}},{name:5,settings:{filters:"x",sort:"nope"}}]){
    starting=true;take({...await api("library"),lastView});same([viewName,titles()],["",ALL],JSON.stringify(lastView));
  }
});

// ---- the groups of filters
test("Every filter is in exactly one group of Add filter",()=>{
  same([...ORDER].sort(),Object.keys(KINDS).sort(),"Filters in the groups");
  S.filters=[];render();  // so none is left out for being on the left already
  $("side").querySelector("[data-add]").click();
  const seen=[...$("side").querySelectorAll(".kinds>div")].map(d=>[d.querySelector("h3").textContent,[...d.querySelectorAll("button")].map(b=>b.textContent)]);
  same(seen,[["Location",["Store","On this PC","Install drive","Family share"]],["Date",["Bought date","Install date","Last updated","Last played","Released"]],["Time",["Time played","Steam time","GOG time","Epic time"]],
    ["Categories",["My categories","Favorites","My status","Genre","Series","Features","Tags","Age rating","My score","Steam reviews","Critic score"]],["Creators",["Developer","Publisher"]],["Size",["Size"]],["DLC",["DLC","Owned DLC","Unowned DLC"]]],"Groups");
});
test("A group without filters left isn't shown, and boxes keep the order of the groups",()=>{
  for(const k of ["installSize","developer","publisher"]){$("side").querySelector("[data-add]").click();$("side").querySelector(`[data-new="${k}"]`).click()}
  same([...$("side").querySelectorAll(".fbox")].map(b=>b.dataset.kind),["store","status","cats","developer","publisher","installSize"],"Boxes");
  $("side").querySelector("[data-add]").click();
  same([...$("side").querySelectorAll(".kinds h3")].map(h=>h.textContent),["Location","Date","Time","Categories","DLC"],"Groups left");
});

test("View options has every choice once, in the same groups as the filters",()=>{
  const seen=[...document.querySelectorAll("#fields>div")].map(d=>[d.querySelector("h3").textContent,[...d.querySelectorAll("input")].map(b=>b.value)]);
  same(seen.flatMap(x=>x[1]).sort(),[...PICKABLE].sort(),"Choices");
  same(seen,[["Location",["store","installed","drive"]],["Date",["added","installedAt","updatedAt","lastPlayed","year"]],["Time",["minutes"]],
    ["Categories",["cats","progress","genres","series","features","tags","rating","score","reviews","critics"]],["Creators",["developer","publisher"]],["Size",["installSize"]],["DLC",["dlc","dlcOwned","dlcUnowned"]]],"Groups");
});
test("Every choice in View options can be ticked and unticked, for covers and for the list",()=>{
  for(const [view,key] of [["covers","overlay"],["rows","columns"]]){
    S.view=view;S[key]=[];render();
    for(const k of PICKABLE){
      const box=$("fields").querySelector(`[value="${k}"]`);
      box.click();same([S[key],box.checked],[[k],true],`${view}: ${k} ticked`);
      box.click();same([S[key],box.checked],[[],false],`${view}: ${k} unticked`);
    }
  }
});
test("The sort menus have every choice once, in the same groups",()=>{
  const seen=id=>[...$(id).children].map(x=>x.tagName==="OPTGROUP"?[x.label,[...x.children].map(o=>o.value)]:x.value);
  const groups=[["Location",["store","installed","drive"]],["Date",["added","installedAt","updatedAt","lastPlayed","year"]],["Time",["minutes"]],
    ["Categories",["cats","progress","genres","series","features","tags","rating","score","reviews","critics"]],["Creators",["developer","publisher"]],["Size",["installSize"]],["DLC",["dlc","dlcOwned","dlcUnowned"]]];
  same(seen("sort"),["title",...groups],"Sort");same(seen("sort2"),["",...groups],"Then");
  pickIn($("sort"),"minutes");
  same(seen("sort2"),["","title",...groups.filter(g=>g[0]!=="Time")],"Then, without the only choice of a group");
  pickIn($("sort"),"title");pickIn($("time"),"store");
  same(seen("sort").find(x=>x[0]==="Time")[1],["minutes",...TIMES],"Times per store");
  same([...$("sort").options].map(o=>o.value).sort(),Object.keys(FIELDS).sort(),"All choices");
});
test("Total or per store is beside Time played, and changes only that",()=>{
  same($("time").parentElement.getAttribute("aria-label"),"Time","Group");
  S.view="rows";S.columns=["store","minutes"];render();
  for(const value of ["store","total"]){pickIn($("time"),value);same([S.time,S.columns,$("time").value],[value,["store","minutes"],value],value)}
});
test("The Group menu uses the same groups, in the same order",()=>{
  const seen=[...$("group").children].map(x=>x.tagName==="OPTGROUP"?[x.label,[...x.children].map(o=>o.value)]:x.value);
  same(seen.slice(0,2),["","sort"],"Above the groups");
  same(seen.slice(2).map(x=>x[0]),Object.keys(SECTIONS).filter(n=>n!=="DLC"),"Groups");  // DLC is grouped by with "sort"
  const filter={installed:"status",played:"minutes",category:"cats",genre:"genres",feature:"features"};
  for(const [name,all] of seen.slice(2)){
    const kinds=all.map(v=>filter[v]||v);
    same(kinds,SECTIONS[name].filter(k=>kinds.includes(k)),name);
  }
});

// ---- measuring the games after opening
const measuringWith=async(version,sizes,run)=>{  // the server's answers, given when the test says so
  await patient(()=>!measuring,25);  // the page's own, which the server may take 20 seconds to answer
  const real=window.fetch;let answer,asked=[];
  const reply=data=>new Response(JSON.stringify(data)),data=await api("library");
  const full=data.games.find(g=>g.title==="Full");full.size=sizes[0];data.sizing=true;data.sizesVersion=1;
  const after={...data,sizing:false,sizesVersion:version,games:data.games.map(g=>g===full?{...g,size:sizes[1]}:g)};
  window.fetch=async(url,o)=>{
    if(url==="/api/folder-sizes"){asked.push("wait");return new Promise(r=>answer=()=>r(reply({done:true,version})))}
    if(url==="/api/library"){asked.push("library");return reply(after)}
    return real(url,o);
  };
  try{take(JSON.parse(JSON.stringify(data)));await run(async()=>{answer();await new Promise(r=>setTimeout(r,20))},asked)}
  finally{window.fetch=async(url,o)=>url==="/api/library"?reply(after):real(url,o);answer?.();await patient(()=>!measuring);window.fetch=real}  // also after a failure, or the next ones wait forever
};
const measuringSaid=()=>$("info").textContent.includes("still measuring"),fullSize=()=>entries.find(g=>g.title==="Full").size;
test("A new size is shown as soon as it's measured",()=>measuringWith(2,[null,7e9],async(finish,asked)=>{
  same([measuringSaid(),fullSize()],[true,null],"Before");
  take(lib);same(asked,["wait"],"Asked only once at a time");
  await finish();same([measuringSaid(),fullSize(),asked],[false,7e9,["wait","library"]],"After");
}));
test("Nothing is drawn anew when the sizes were still right",()=>measuringWith(1,[5e9,5e9],async(finish,asked)=>{
  drawRest();const first=$("list").querySelector(".game");
  same(measuringSaid(),false,"No notice, because every size is known");
  await finish();same([asked,lib.sizing,$("list").querySelector(".game")===first],[["wait"],false,true],"After");
}));
test("The notice goes away when a size can't be found",()=>measuringWith(1,[null,null],async finish=>{
  same(measuringSaid(),true,"Before");await finish();same(measuringSaid(),false,"After");
}));

test("Every store is offered where it applies",()=>{
  same(Object.values(SHOPS),["Steam","GOG","Epic","Battle.net"],"Stores");
  same(Object.keys(SELLERS),["steam","gog","epic"],"Shops that sell other games");
  same([TIMES,TIMES.every(k=>k in KINDS&&SECTIONS.Time.includes(k))],[["steamTime","gogTime","epicTime"],true],"Times per store");
  for(const s of Object.values(ABOUT))if(!s.folderHelp)throw Error(s.name+" doesn't say where its folder is");
});
test("A store that doesn't record time played doesn't say a game wasn't played",()=>{
  const g=(store,lastPlayed,minutes=0)=>({minutes,all:[{store,lastPlayed}]});
  same([g("battlenet",5),g("battlenet",null),g("steam",5),g("battlenet",5,30)].map(playedGroup),["Played, time not known","Not played","Not played","Under 2 hours"],"Groups");
});
test("Uninstalling goes straight to the store, which asks itself, and Battle.net says at once that it's starting",async()=>{
  const real=api,sent=[],full=byId.get("steam:1"),copy=full.all[0],was=copy.store;
  let answer;
  copy.store="battlenet";
  try{
    api=(path,body)=>path==="launch"?(sent.push(body.action),new Promise(done=>answer=done)):path==="uninstalled"?Promise.resolve({ids:[]}):real(path,body);
    openGame("steam:1");
    $("detail").querySelector('[data-act="uninstall"]').click();await new Promise(r=>setTimeout(r));
    same([sent,$("ask").open],[["uninstall"],false],"Not asked here");
    answer({});await patient(()=>leaving.has(copy.id));leaving.delete(copy.id);showLeaving();sent.length=0;
    $("detail").querySelector('[data-act="play"]').click();await new Promise(r=>setTimeout(r));
    same([sent,$("toast").textContent],[["play"],"Starting Full through Battle.net. This can take a moment."],"While it waits");
    answer({});
  }finally{api=real;copy.store=was;$("detail").close()}
});
test("Refreshing never brings in the real stores on this PC",async()=>{
  lastRefresh=0;await reload();same(titles(),ALL,"Games");same($("toast").textContent,"","Error");
});

test("A click beside a window closes it, but not one on its edge",async()=>{
  for(const id of ["detail","compare","cats","prefs","offers","shops","licenses","lookups"]){
    const d=$(id),was=d.innerHTML;
    try{
      if(!was.trim())d.innerHTML="<p>Something to show</p>";
      d.showModal();const r=d.getBoundingClientRect(),y=r.top+r.height/2;
      const at=(type,x,to=d)=>to.dispatchEvent(new PointerEvent(type,{bubbles:true,cancelable:true,clientX:x,clientY:y}));
      const click=(from,to=from)=>{at("pointerdown",from);at("click",to);return d.open};
      same([click(r.left+1),click(r.right-2),click(r.left+10,r.left-5),click(r.left-5,r.left+10)],[true,true,true,true],id+" stays: on its edges, or let go elsewhere");
      at("pointerdown",r.left+30,d.firstElementChild);at("click",r.left-5);same(d.open,true,id+" stays after selecting text");
      same(click(r.left-5),false,id+" closes");
    }finally{if(d.open)d.close();d.innerHTML=was}
  }
});
test("About shows the version",async()=>{
  await $("about").onclick();
  const shown=$("version")?.textContent;$("licenses").close();
  same(shown,`Version ${(await api("licenses",{})).version} · Running from its code`,"Version");
  const at=new Date(17e11).toLocaleString(undefined,{dateStyle:"medium",timeStyle:"short"});
  same([null,{commit:"abc1234",changed:true,built:17e8},{commit:"abc1234",changed:false,built:0},{commit:"",changed:false,built:0}].map(buildText),
    ["",` · Test build, not a release: commit abc1234 with later changes, built ${at}`," · Test build, not a release: commit abc1234"," · Test build, not a release"],"Kinds of build");
  if(!/^Version \d+\.\d+\.\d+ /.test(shown))throw Error(`Not a version: ${shown}`);
});

// ---- every choice there is
test("Every choice in every filter list can be ticked, stays itself and matches its number",()=>{
  for(const k of Object.keys(KINDS).filter(k=>KINDS[k].of)){
    S=clean();openBox(k);render();
    for(const {label,count} of ticks(k)){
      tick(k,label);
      same(ticks(k).filter(t=>t.input.checked).map(t=>t.label),[label],`Ticked in ${k}`);
      same(String(entries.filter(g=>fits(boxOf(k),g)).length),count.split(" ")[0],`Games for ${label}`);
      tick(k,label);
    }
  }
});
test("Every choice in every menu is accepted, and still chosen afterwards",()=>{
  for(const id of ["group","sort","sort2","time"])for(const {value} of [...$(id).options]){
    pickIn($(id),value);same($(id).value,value,id);same(clean(JSON.parse(JSON.stringify(S))),S,`Settings after ${id} ${value}`);
  }
  for(const value of [...$("wsort").options].map(o=>o.value)){pickIn($("wsort"),value);same($("wsort").value,value,"wsort")}
});
test("Get everything works with the real server",async()=>{  // which has made-up look-ups, see test_page.py
  const said=()=>["saves","reviews","sizes","details","dlc"].map(k=>$("lookups").querySelector(`[data-said="${k}"]`).textContent);
  try{
    await $("online").onclick();
    for(const k of ["saves","reviews","sizes","details","dlc"])if(/undefined|NaN/.test(cardOf(k).join()))throw Error(`${k}: ${cardOf(k)}`);
    same(cardOf("sizes")[2],"Never","GOG sizes");
    const names=about=>Object.keys(about).sort().map(k=>[k,Object.keys(about[k]).sort()]);
    same(names((await api("online",{about:true})).about),names(ABOUT_ONLINE),"What the server counts");
    $("lookups").querySelector('[data-get="all"]').click();
    for(let i=0;i<200&&!(said().every(Boolean)&&!followingOnline&&!$("onlineBusy").textContent);i++)await new Promise(r=>setTimeout(r,25));
    same(said(),["saves: 4 games","reviews: 4 games","sizes: 4 games","details: 4 games","dlc: 4 games"],"Answers");
  }finally{$("lookups").close();online=null}
});
// ---- keeping your place
for(const view of ["covers","rows"])test(`The game at the top stays there when sizes change (${view})`,async()=>{
  const one=lib.games.find(g=>g.title==="Bare"),kept=[localStorage.shelfSize,localStorage.shelfSide,JSON.stringify(sizeNow)];
  try{
    take({...lib,games:Array.from({length:400},(_,i)=>({...one,id:"gog:"+(100+i),title:"Game "+(100+i)}))});
    S.view=view;render();drawRest();
    const box=$("scroll"),top=()=>box.getBoundingClientRect().top+60;
    box.scrollTop=box.scrollHeight/2;
    const s=SIZES[view];
    for(const [what,change] of [["Largest",()=>setSize(s.max)],["Smallest",()=>setSize(s.min)],["Usual",()=>setSize(s.first)],["Wide side",()=>setSide(480)],["Narrow side",()=>setSide(SIDE.min)]]){
      const first=[...$("list").querySelectorAll(".game")].find(b=>b.getBoundingClientRect().bottom>top()),at=()=>first.getBoundingClientRect().top,was=at(),before=box.scrollTop;
      change();
      if(Math.abs(at()-was)>3)throw Error(`${what}: ${first.title} moved by ${at()-was}, scrolled from ${before} to ${box.scrollTop}`);
    }
  }finally{
    for(const [i,k] of ["shelfSize","shelfSide"].entries())if(kept[i]===undefined)delete localStorage[k];else localStorage[k]=kept[i];
    sizeNow=JSON.parse(kept[2]);showSize();showSide();$("scroll").scrollTop=0;
  }
});
// ---- the divider between the left side and the games
const drag=(from,to)=>{
  const bar=$("split"),at=(type,x)=>bar.dispatchEvent(new PointerEvent(type,{bubbles:true,button:0,pointerId:1,clientX:x}));
  at("pointerdown",from);at("pointermove",to);at("lostpointercapture",to);
};
const widths=()=>[sideNow(),Math.round(document.querySelector("main").getBoundingClientRect().left),$("split").getAttribute("aria-valuenow")];
const roomy=run=>async()=>{
  same(innerWidth>=740,true,`Wide enough to test (${innerWidth})`);
  try{setSide(SIDE.first);await run()}finally{delete localStorage.shelfSide;showSide()}
};
test("Dragging the divider changes both sides and is remembered",roomy(()=>{
  same(widths(),[240,240,"240"],"Before");
  drag(243,283);same([widths(),localStorage.shelfSide],[[280,280,"280"],"280"],"Dragged");
  drag(281,282);same(widths(),[280,280,"280"],"Only clicked");
  document.body.style.removeProperty("--side");showSide();same(widths(),[280,280,"280"],"Opened again");
  same([document.body.classList.contains("sizing"),document.activeElement===$("split")],[false,false],"Let go");
  $("split").dispatchEvent(new MouseEvent("dblclick"));same(widths(),[240,240,"240"],"Double-clicked");
}));
test("More than two installs and uninstalls can be rolled up into one",()=>{
  const [a,b,c,e]=lib.games,box=$("leaveBusy"),all=()=>[...box.children].map(x=>x.dataset.busy||x.textContent),until=Infinity,HIDE="Cancelled there? Hide this",ONE="Cancelled there? Hide the one waiting";
  try{
    coming.clear();leaving.clear();rolled=false;
    leaving.set(a.id,{game:a,until,part:0});leaving.set(b.id,{game:b,until,part:.5});showLeaving();
    same(all(),[a.id,HIDE,b.id],"Two stay as they are");
    coming.set(c.id,{game:c,until,begun:true,part:.1,total:1e9});showLeaving();
    same(all(),["Show as one ▴",a.id,HIDE,b.id,c.id],"Three get a button");
    box.firstChild.focus();box.firstChild.click();
    same([all(),box.firstChild.getAttribute("aria-expanded"),document.activeElement===box.firstChild],[["Installing 1 · Uninstalling 1 · Waiting for the store: 1 ▾",ONE],"false",true],"As one");
    same([box.querySelector("progress").value,$("stripBusy").children.length,$("stripBusy").textContent],[30,1,"3 ▾"],"How far, and with the left panel folded");
    coming.set(e.id,{game:e,until,begun:false,part:null});showLeaving();same(all(),["Installing 1 · Uninstalling 1 · Waiting for the store: 2 ▾","Cancelled there? Hide the 2 waiting"],"Stays that way with one more");
    coming.clear();showLeaving();same(all(),[a.id,HIDE,b.id],"Two left are shown by themselves");
    coming.set(c.id,{game:c,until,begun:false,part:null});showLeaving();same(all().length,2,"Remembered");
    box.firstChild.click();same(all(),["Show as one ▴",a.id,HIDE,b.id,c.id,HIDE],"Rolled out");
    box.firstChild.click();box.lastChild.click();same(all(),[b.id],"Hides only those that wait");
    leaving.get(a.id).hidden=coming.get(c.id).hidden=false;rolled=false;showLeaving();
    box.children[1].click();same(byId.get($("detail").dataset.id).all.some(x=>x.id===a.id),true,"Opens its game");
  }finally{coming.clear();leaving.clear();rolled=false;showLeaving();if($("detail").open)$("detail").close()}
});
test("A message that a store is awaited can be hidden, and comes back once the store starts",()=>{
  const g=byId.get("steam:1").all[0],box=$("leaveBusy"),until=Infinity,row=()=>$("detail").querySelector(`[data-leaving="${g.id}"]`);
  try{
    for(const [kind,wait,start] of [[leaving,{part:0},{part:.4}],[coming,{begun:false,part:null},{begun:true,part:.4,total:1e9}]]){
      const x={game:g,until,...wait};
      coming.clear();leaving.clear();kind.set(g.id,x);openGame("steam:1");
      same([box.children.length,box.lastChild.title,row().hidden,$("stripBusy").children.length],[2,"Only hides this message. To cancel, use Steam.",false,1],"Waiting");
      box.lastChild.querySelector("u").click();
      same([box.children.length,row().hidden,$("stripBusy").children.length,kind.has(g.id)],[0,true,0,true],"Hidden, but still watched");
      Object.assign(x,start);showLeaving();
      same([box.children.length,box.textContent.includes("40%"),row().hidden,!!row().querySelector("button")],[1,true,false,false],"Back with its progress, and no way to hide it");
      Object.assign(x,{hidden:false,...wait});showLeaving();row().querySelector("button").click();
      same([box.children.length,row().hidden],[0,true],"Hidden from the game's window");
    }
  }finally{coming.clear();leaving.clear();showLeaving();$("detail").close()}
});
test("The left side folds away, stays that way and shows what matters",roomy(async()=>{
  const seen=e=>e.getClientRects().length>0,key=()=>document.dispatchEvent(new KeyboardEvent("keydown",{key:"b",ctrlKey:true,bubbles:true,cancelable:true}));
  try{
    setSide(300);$("fold").click();
    same([sideNow(),localStorage.shelfFold,$("fold").getAttribute("aria-expanded")],[56,"1","false"],"Folded");
    same([seen($("side")),seen($("pages")),seen($("split")),seen($("fold")),seen($("gear")),seen($("stripFilters"))],[false,false,false,true,true,false],"What's there");
    boxOf("store").on=["steam"];render();same([seen($("stripFilters")),$("stripFilters").textContent],[true,"1filter"],"A filter is on");
    coming.set("steam:1",{game:byId.get("steam:1"),begun:true,part:.285,until:Date.now()+9e5});showLeaving();
    same([$("stripBusy").textContent,$("stripBusy").firstChild.title.replace(" Click to show the game.",""),seen($("stripBusy").firstChild)],["28%","Steam Installing Full… 28%",true],"An install");
    coming.clear();showLeaving();same($("stripBusy").textContent,"","Finished");
    $("gear").open=true;const menu=$("gear").querySelector("div").getBoundingClientRect();
    same([menu.left>=sideNow(),menu.right<=innerWidth,menu.bottom<=innerHeight,menu.width>200],[true,true,true,true],"The settings menu fits");
    showFold(false);showFold(localStorage.shelfFold==="1");same(sideNow(),56,"Opened again");
    $("gear").open=false;showPage("wish");same(seen($("stripFilters")),false,"No filters beside the wishlist");showPage("games");
    $("stripFilters").click();same([sideNow(),localStorage.shelfFold,seen($("side"))],[300,undefined,true],"Back, as wide as before");
    key();same(sideNow(),56,"Ctrl+B");key();same(sideNow(),300,"Ctrl+B again");
    $("settings").click();key();same(sideNow(),300,"Not behind a window");$("prefs").close();
  }finally{coming.clear();showLeaving();setFold(false)}
}));
test("A wider left side puts its buttons and choices beside each other",roomy(()=>{
  const lines=els=>new Set([...els].map(e=>Math.round(e.getBoundingClientRect().top))).size;
  const now=()=>[lines(document.querySelectorAll("#pages .btn")),lines(sideBox("store").querySelectorAll(".opt"))],all=ticks("store").length;
  same(now(),[3,all],"Usual width");
  setSide(480);same(now(),[1,Math.ceil(all/2)],"Wide");
  setSide(SIDE.min);same(now(),[3,all],"Narrowest");
  same(document.querySelector("nav").scrollWidth<=document.querySelector("nav").clientWidth,true,"Nothing sticks out");
}));
test("The divider stops while there is still room on both sides",roomy(()=>{
  drag(240,-500);same(sideNow(),SIDE.min,"Far left");
  const most=Math.min(SIDE.max,innerWidth-460);
  drag(SIDE.min,5000);same([sideNow(),$("split").getAttribute("aria-valuemax")],[most,String(most)],"Far right");
}));
test("The divider can be moved with the keys",roomy(()=>{
  const press=key=>$("split").dispatchEvent(new KeyboardEvent("keydown",{key,bubbles:true,cancelable:true}));
  press("ArrowRight");same(sideNow(),260,"Right");press("ArrowLeft");press("ArrowLeft");same(sideNow(),220,"Left");
  press("Home");same(sideNow(),SIDE.min,"Home");press("End");same(sideNow(),Math.min(SIDE.max,innerWidth-460),"End");
}));
test("A kept width that makes no sense gives the usual one",roomy(()=>{
  for(const bad of ["","x","-5","99999","NaN"]){localStorage.shelfSide=bad;showSide();same(sideNow(),240,bad)}
}));
// ---- Manage filters
const menuHas=k=>{  // where an option can be chosen: Add filter or its box, both sorts, the Group menu, columns and cover text
  adding=true;renderSide();
  const field=k==="status"?"installed":k,has=(id,v)=>[...$(id).options].some(o=>o.value===v),shown=$("fields").querySelector(`[value="${field}"]`);
  const out=[!!$("side").querySelector(`[data-new="${k}"],[data-kind="${k}"]`),has("sort",field),S.sort===field||has("sort2",field),[...$("group").options].some(o=>o.value&&optionOfGroup(o.value)===k),!!shown&&!shown.closest("[hidden]")];
  adding=false;return out;
};
const answer=async(run,button)=>{  // press a button in the question that comes up. Gives its title
  const done=run();await new Promise(r=>setTimeout(r));
  if(!$("ask").open)throw Error("Nothing was asked");
  const title=$("ask").querySelector("h2").textContent;
  $("ask").querySelector(button==="yes"?"[value=ok]":".btn:not(.main)").click();await done;return title;
};
const onAgain=run=>async()=>{try{await run()}finally{if($("offers").open)$("offers").close();if($("ask").open)$("ask").close();await turn(ORDER,true)}};
test("Every option that is turned off is gone from every menu, and back once it's on",onAgain(async()=>{
  S.time="store";render();
  for(const k of ORDER){
    const before=menuHas(k);
    if(!before.some(Boolean)&&k!=="own")throw Error(`${k} isn't in any menu`);
    await turn([k],false);same(menuHas(k),[false,false,false,false,false],`${k} off`);
    await turn([k],true);if(FIRST_BOXES.includes(k))S.filters.push(newBox(k));same(menuHas(k),before,`${k} on`);
  }
}));
test("With everything turned off the menus are empty and nothing breaks",onAgain(async()=>{
  await turn(ORDER,false);
  same([[...$("sort").options].map(o=>o.value),[...$("group").options].map(o=>o.value),sideBox("store"),$("side").querySelector("[data-add]"),[...$("fields").children].every(p=>p.hidden)],[["title"],["","sort"],null,null,true],"Menus");
  same(titles(),ALL,"Shown");$("side").querySelector("[data-reset]").click();same(S.filters,[],"Reset");
}));
test("Turning an option off takes it out of the current view",onAgain(async()=>{
  openBox("genres");tick("genres","RPG");same(titles(),["Full"],"Filtered");
  S=clean({...S,group:"genre",sort:"genres",sort2:"year",dir2:-1,view:"rows",columns:["genres","year"],overlay:["genres"]});render();
  await turn(["genres"],false);
  same([titles(),boxOf("genres"),S.group,S.sort,S.dir,S.sort2,S.columns,S.overlay],[ALL,undefined,"","year",-1,"",["year"],[]],"Afterwards");
  same([...$("heads").children].map(b=>b.dataset.f),["title","year"],"Column heads");
  await turn(["year"],false);same([S.sort,S.dir,S.sort2],["title",1,""],"Back to the title");
}));
test("The times per store can be turned off one by one",onAgain(async()=>{
  S=clean({time:"store",view:"rows",columns:["minutes"],sort:"gogTime"});render();
  await turn(["gogTime"],false);same([shownFields(),S.sort],[TIMES.filter(t=>t!=="gogTime"),"title"],"One off");
  S=clean({time:"store",sort:"steamTime"});await turn(["minutes"],false);pickIn($("time"),"total");same(S.sort,"title","No total to fall back on");
}));
test("A saved view that needs an option asks before it opens",onAgain(async()=>{
  openBox("genres");tick("genres","RPG");S.group="year";await saveView("Mine");
  await turn(["genres","year","tags"],false);same(sameView("Mine"),false,"No longer the same");
  viewName="";$("q").value=S.q="bare";query="bare";render();const before=JSON.stringify(S);
  same(await answer(()=>openView("Mine"),"no"),"Turn “Released” and “Genre” back on?","Asked");
  same([JSON.stringify(S),viewName,[...OFF].sort()],[before,"",["genres","tags","year"]],"Stays as it was");
  await answer(()=>openView("Mine"),"yes");
  same([titles(),S.group,viewName,[...OFF],sameView("Mine")],[["Full"],"year","Mine",["tags"],true],"Opened");
  take(await api("library"));same([...OFF],["tags"],"Remembered");
}));
test("A saved view that doesn't use the option opens without asking",onAgain(async()=>{
  openBox("genres");S.columns=["genres"];S.view="covers";S.sort="year";await saveView("Plain");
  await turn(["genres"],false);S.sort="title";render();
  openView("Plain");same([$("ask").open,S.sort,S.columns,sameView("Plain")],[false,"year",[],true],"Opened");
  for(const [what,s] of Object.entries({sort:{sort:"genres"},sort2:{sort2:"genres"},group:{group:"genre"},columns:{view:"rows",columns:["genres"]},overlay:{overlay:["genres"]},filters:{filters:[{k:"genres",on:["RPG"]}]}}))
    same(lacking(clean({columns:[],filters:[],...s})),["genres"],what);
}));
test("Hidden games can still be reached while “On this PC” is off",onAgain(async()=>{
  await api("details",{ids:[lib.games.find(g=>g.title==="Bare").id],hidden:true});await turn(["status"],false);
  await answer(async()=>{$("info").querySelector("[data-hidden]").click()},"yes");
  for(let i=0;i<40&&!hiddenShown();i++)await new Promise(r=>setTimeout(r,25));
  same([titles(),OFF.has("status")],[["Bare"],false],"Shown");
  take(await api("details",{ids:[lib.games.find(g=>g.title==="Bare").id],hidden:false}));
}));
test("The Manage filters window turns options off and on",onAgain(async()=>{
  $("manageFilters").click();const d=$("offers"),box=k=>d.querySelector(`input[value="${k}"]`),until=async ok=>{for(let i=0;i<80&&!ok();i++)await new Promise(r=>setTimeout(r,25));same(ok(),true,String(ok))};
  same([...d.querySelectorAll("input")].map(b=>b.value),ORDER,"Lists everything");
  S.sort="year";render();box("year").click();await until(()=>OFF.has("year"));await until(()=>d.querySelector("[role=status]").textContent.includes("Released"));
  box("tags").click();await until(()=>OFF.has("tags"));await until(()=>!d.querySelector("[role=status]").textContent);
  box("year").click();await until(()=>!OFF.has("year"));
  d.querySelector("[data-all]").click();await until(()=>!OFF.size);await until(()=>box("tags").checked);
}));
test("A year taken from Steam doesn't tell two copies apart",()=>{
  const old={store:"gog",title:"Twin",year:2004,developer:"Aa",publisher:""},late={title:"Twin",year:2020,developer:"Bb",publisher:""};
  same([clash(old,{...late,store:"steam"}),clash(old,{...late,store:"epic"})].map(Boolean),[true,false]);
});
test("Copies share Steam's reviews, but critic scores and sizes only when shown once",()=>{
  const was=[lib.games,S.combine,lib.settings],full=lib.games.find(g=>g.title==="Full");
  const twin={...full,id:"epic:99",store:"epic",installed:false,path:null,size:null,installSize:null,reviews:null,reviewLevel:null,critics:null};
  const seen=on=>{S.combine=on;buildEntries();return entries.filter(g=>g.title==="Full").map(g=>[g.store,g.reviews,g.critics,g.installSize])};
  try{
    lib.games=[...lib.games,twin];
    same(seen(false).sort(),[["epic",90,null,null],["steam",90,88,5e9]],"Apart");same(seen(true),[["steam",90,88,5e9]],"Once");
    lib.games=[{...full,installed:false,path:null,size:null},{...twin,installed:true,size:7e9}];lib.settings={...lib.settings,preferredStore:"epic"};
    same(seen(true),[["epic",90,88,7e9]],"Once, with Epic's copy first");
  }finally{[lib.games,S.combine,lib.settings]=was;buildEntries()}
});
test("Size is what's on disk once a game is installed, and marked as an estimate before that",()=>{
  const was=lib.games,full=was.find(g=>g.title==="Full"),f=FIELDS.installSize;
  const seen=more=>{lib.games=[{...full,installSize:9e9,...more}];buildEntries();const g=entries[0],v=f.show(g);return [g.installSize,v&&f.over(v,g)]};
  const out={installed:false,path:null,size:null};
  try{same([seen({}),seen(out),seen({...out,installSize:null}),seen({size:null})],[[5e9,bytes(5e9)+" on disk"],[9e9,"~"+bytes(9e9)+" to install"],[null,""],[9e9,"~"+bytes(9e9)+" on disk"]],"Sizes")}
  finally{lib.games=was;buildEntries()}
});
test("Manage filters says which stores have the information, and what is borrowed",()=>{
  for(const [s,{gives,fromSteam=[]}] of Object.entries(ABOUT))same([...gives,...fromSteam].filter(k=>!ORDER.includes(k)||gives.includes(k)&&fromSteam.includes(k)),[],s);
  const said=Object.fromEntries(ORDER.map(k=>[k,sourcesOf(k)]).filter(([,from])=>from));
  same(said,{own:"Steam",added:"Steam, GOG, Epic",year:"Steam, GOG; Epic [from Steam]",minutes:"Steam, GOG, Epic",series:"Steam",features:"Steam, GOG, Epic",tags:"Steam, GOG; Epic [from Steam]",
    rating:"Steam, GOG; Epic and Battle.net [from Steam]",reviews:"Steam; GOG, Epic and Battle.net [from Steam]",critics:"Steam, GOG",
    publisher:"Steam, GOG, Battle.net; Epic [from Steam]",installSize:"Steam, GOG, Epic; Battle.net [only when installed]",dlc:"Steam, GOG, Epic",dlcOwned:"Steam, GOG, Epic",dlcUnowned:"Steam, GOG, Epic"},"Sources");
  drawOffers();
  const shown=k=>$("offers").querySelector(`[value="${k}"]`).nextElementSibling.textContent;
  same(["store","progress","steamTime","year"].map(shown),["Store","My status","Steam time","Released (Steam, GOG; Epic [from Steam])"],"Shown");
});
test("Odd category names work like any other",async()=>{
  const odd=[`<b>"it's" & more`,"constructor","__proto__","toString","  two  spaces","ünï – 日本 🎮"];
  for(const name of odd)take(await api("category",{op:"add",name,ids:[lib.games.find(g=>g.title==="Bare").id]}));
  for(const name of odd){
    tick("cats",name.trim());same(titles(),["Bare"],name);same(oneCat(),name.trim(),"The category shown");tick("cats",name.trim());
  }
  drawManager();
  for(const name of odd)take(await api("category",{op:"delete",name}));
});
test("An import says how many games were hidden and scores were brought in",async()=>{
  const real=api,imported={created:[],added:{Cozy:2},failed:[],notes:[],hidden:1,scores:12},said=async found=>{
    api=async(path,body)=>path==="import"?{...JSON.parse(JSON.stringify(lib)),imported:found}:real(path,body);
    $("cats").querySelector('[data-m="import"]').click();
    for(let i=0;i<80&&!$("cats").querySelector("[role=status]").textContent.match(/^(Cozy|Nothing)/);i++)await new Promise(r=>setTimeout(r,25));
    return $("cats").querySelector("[role=status]").textContent;
  };
  $("manage").onclick();
  try{
    same(await said(imported),"Cozy: 2 added. 1 game hidden. 12 scores from GOG Galaxy.","Something new");
    drawManager();same(await said({...imported,added:{},hidden:0,scores:0}),"Nothing new to import.","Nothing new");
  }finally{api=real;$("cats").close()}
});
test("Settings and views with values that don't exist are made valid",()=>{
  const S2=clean({group:"nope",sort:"constructor",sort2:"title",dir:7,view:"x",time:null,prefer:"gog",columns:["store","nope"],q:5,filters:[null,{k:"nope"},{k:"toString"},
    {k:"store",on:["steam","constructor",3]},{k:"status",on:["toString"]},{k:"store",on:["gog"]},{k:"year",lo:"abc",hi:-1},{k:"added",when:"toString"},{k:"cats",mode:"maybe",on:"text"}]});
  same([S2.group,S2.sort,S2.sort2,S2.dir,S2.view,S2.time,"prefer" in S2,S2.columns,S2.q],["","title","",1,"covers","total",false,["store"],""],"Settings");
  same(S2.filters,[{k:"store",mode:"any",on:["steam"]},{k:"status",mode:"any",on:[]},{k:"year",lo:"",hi:"",blank:false},{k:"added",when:"any"},{k:"cats",mode:"any",on:[]}],"Filters");
});
test("A view with a category that is gone leaves it out and says so",()=>{
  lib.views.Old=clean({filters:[{k:"cats",mode:"any",on:["Deleted",UNFILED]}]});openView("Old");
  same(boxOf("cats").on,[UNFILED],"Ticked");same(titles(),["Bare","Lent","Tucked"],"Shown");
  if(!$("toast").textContent.includes("Deleted"))throw Error("It wasn't said");
});

// ---- what the user changes, and what's said when that can't be saved
const answering=async(what,answer,run)=>{  // answer(what was sent) stands in for the server, or undefined to ask the real one
  const real=window.fetch,sent=[];
  window.fetch=async(url,o)=>{
    if(url!=="/api/"+what)return real(url,o);
    const body=JSON.parse(o.body),said=answer(body);sent.push(body);
    return said===undefined?real(url,o):new Response(JSON.stringify(said),{status:said.error?500:200});
  };
  try{await run(sent)}finally{window.fetch=real}
};
const heartIn=(place,title)=>place.querySelector(`.heart[aria-label="Favorite: ${title}"]`);
const isFav=title=>entries.find(g=>g.title===title).fav;
test("The heart in the list and in a game's window is kept",async()=>{
  render();
  await press({click:()=>heartIn($("list"),"Bare").click()},()=>isFav("Bare"));await favSaves;
  same((await api("library")).favorites.includes("gog:2"),true,"Saved");same(heartIn($("list"),"Bare").getAttribute("aria-pressed"),"true","In the list");
  openGame(idOf("Bare"));heartIn($("detail"),"Bare").click();
  same([isFav("Bare"),heartIn($("detail"),"Bare").getAttribute("aria-pressed"),document.activeElement===heartIn($("detail"),"Bare")],[false,"false",true],"In the window");
  await favSaves;same((await api("library")).favorites.includes("gog:2"),false,"Saved again");$("detail").close();
});
test("A heart that can't be saved goes back and says why",()=>answering("favorite",()=>({error:"favorites.json couldn't be saved."}),async()=>{
  render();toggleFavorite(idOf("Bare"));same(isFav("Bare"),true,"At once");
  await favSaves;same([isFav("Bare"),heartIn($("list"),"Bare").getAttribute("aria-pressed"),$("toast").textContent],[false,"false","favorites.json couldn't be saved."],"Afterwards");
}));
test("Games are grouped by when they were played",()=>{
  same([0,Date.now()/1000,Date.now()/1000-3*86400,new Date(2019,5,1)/1000].map(dateGroup),["No date","Today","Last 7 days","2019"],"Groups");
  lib.favorites=[];take(lib);pickIn($("sort"),"lastPlayed");pickIn($("group"),"sort");same(heads(),["Last 30 days","Never played","No date"],"In the list");
});
test("Group by last played or bought date has the newest first, then the years",()=>{
  const now=Date.now()/1000,year=y=>new Date(y,5,1)/1000;
  lib.favorites=[];S.combine=false;
  const [a,b,c,d,...rest]=lib.games;
  for(const [g,t] of [[a,year(2015)],[b,now],[c,year(2018)],[d,null]]){g.lastPlayed=g.added=t;g.minutes=5}
  for(const g of rest){g.lastPlayed=g.added=null;g.minutes=0}
  take(lib);pickIn($("group"),"added");same(heads(),["Today","2018","2015","No date"],"Bought");
  pickIn($("group"),"lastPlayed");same(heads(),["Today","2018","2015",...(rest.length?["Never played"]:[]),"No date"],"Played");
});
test("The list from last time is there while the stores are read, and drawn anew only if something changed",async()=>{
  const real=window.fetch;let left=2,answer,drawnAnew=0;
  const list=async()=>{const r=await real("/api/library",{headers:{"X-Token":TOKEN}});return r.json()};
  window.fetch=async(url,o)=>{
    if(url==="/api/quick-start")return new Response(JSON.stringify(left-->0?{reading:true,total:4,done:1,store:"gog"}:{reading:false}));
    if(url==="/api/library")return new Response(JSON.stringify(answer));
    return real(url,o)};
  const spy=new MutationObserver(all=>{drawnAnew+=all.some(m=>m.removedNodes.length)}),box=$("reading"),free=()=>patient(()=>!following&&!box.firstChild);
  try{
    const before=await list();answer=JSON.parse(JSON.stringify(before));
    take({...JSON.parse(JSON.stringify(before)),reading:true});same([titles().length>0,box.textContent,getComputedStyle(document.querySelector("#top h1")).display],[true,"Updating store data","none"],"At once");
    await patient(()=>box.lastChild?.max===4);same([box.lastChild.value,box.title.includes("GOG")],[1.5,true],"How far");
    drawRest();spy.observe($("list"),{childList:true});await free();same([drawnAnew,lib.reading,box.childNodes.length],[0,false,0],"Nothing changed");
    left=1;answer.games.find(g=>g.title==="Bare").title="Bear";
    take({...JSON.parse(JSON.stringify(before)),reading:true});await free();same([titles().includes("Bear"),!!lib.reading],[true,false],"Something changed");
    left=1;take({...JSON.parse(JSON.stringify(before)),reading:true});window.fetch=async()=>{throw Error("gone")};await free();same(box.childNodes.length,0,"The bar goes when the server doesn't answer");
  }finally{spy.disconnect();window.fetch=real}
});
test("A store that changed is asked about before anything is taken in",async()=>{
  const real=window.fetch,sent=[],d=$("ask"),free=()=>patient(()=>d.open);
  const r=await real("/api/library",{headers:{"X-Token":TOKEN}}),before=await r.json(),copy=more=>({...JSON.parse(JSON.stringify(before)),...more});
  const held={steam:{why:"account",name:"Other <b>"},gog:{why:"away",name:""}};
  window.fetch=async(url,o)=>{
    if(url!=="/api/store")return real(url,o);
    const body=JSON.parse(o.body);sent.push(body);return new Response(JSON.stringify(copy({held:body.store==="gog"?{}:{gog:held.gog}})))};
  const press=n=>d.querySelectorAll(".acts button")[n].click();
  try{
    take(copy({held}));await free();
    same([d.textContent.includes("signed in to a different account, “Other <b>”"),d.textContent.includes("Nothing new was taken in")],[true,true],"Steam's window");
    press(1);await patient(()=>d.open&&d.textContent.includes("GOG"));same([d.textContent.includes("isn't on this PC anymore"),sent.length],[true,0],"Then GOG's, and nothing was agreed to");
    press(1);await patient(()=>!d.open);same([$("errors").querySelectorAll("[data-held]").length,sent.length],[2,0],"The notices stay");
    take(copy({held}));await new Promise(r=>setTimeout(r,60));same(d.open,false,"Not asked twice");
    $("errors").querySelector("[data-held=steam]").click();await free();press(0);await patient(()=>sent.length===1&&!lib.held.steam);
    same([sent[0],Object.keys(lib.held)],[{store:"steam",action:"agree",why:"account",name:"Other <b>"},["gog"]],"Agreed");
    firstTrouble=true;askedStores.add(heldKey("gog"));take(copy({errors:{epic:"Made-up trouble."}}));await free();
    same([d.textContent.includes("Epic couldn't be read"),d.textContent.includes("Made-up trouble.")],[true,true],"One that can't be read, at the start");
    press(0);await patient(()=>!d.open);take(copy({errors:{epic:"Made-up trouble."}}));await new Promise(r=>setTimeout(r,60));same(d.open,false,"Said once");
  }finally{window.fetch=real;if(d.open)d.close();take(copy({}))}
});
test("Series with only one game can be left out of the choices and the groups",async()=>{
  const give=(title,...series)=>{lib.games.find(g=>g.title===title).series=series};
  const box=()=>sideBox("series").querySelector("[data-lone]"),labels=()=>ticks("series").map(t=>t.label);
  const made=()=>{give("Full","Pair","Single");give("Bare","Pair");give("Lent","Alone");lib.favorites=[];take(lib)};
  made();
  openBox("series");pickIn($("group"),"series");
  same([box().checked,labels(),heads()],[true,["No series","Pair","Alone","Single"],["Alone","Pair","Single","No series"]],"With them");
  const all=titles();box().click();
  same([labels().filter(x=>x!=="No series"),heads().filter(x=>x!=="No series"),titles()],[["Series with one game","Pair"],["Pair","Series with one game"],all],"Without them, and no game is gone");
  pickIn($("group"),"sort");pickIn($("sort"),"series");same(heads().at(-1),"Series with one game","Same as sort");
  pickIn($("group"),"series");
  await saveView("Mine");made();same(sameView("Mine"),true,"In a view");  // the answer has the games as they were
  $("side").querySelector("[data-clear]").click();same([box().checked,sameView("Mine")],[false,true],"Clear all leaves it");
  box().click();same([labels().includes("Single"),sameView("Mine")],[true,false],"Back again");
  tick("series","Single");box().click();same([ticks("series").find(t=>t.label==="Single")?.input.checked,titles()],[true,["Full"]],"One that's ticked stays");
  tick("series","Single");tick("series",LONE);same([titles(),ticks("series").find(t=>t.label===LONE).count],[["Lent"],"1"],"Only their games");
  pickIn(sideBox("series").querySelector("[data-mode]"),"none");same(titles(),all.filter(t=>t!=="Lent"),"All but theirs");
  pickIn(sideBox("series").querySelector("[data-mode]"),"any");same(clean(JSON.parse(JSON.stringify(S))).filters.find(f=>f.k==="series").on,[LONE],"Kept in a view");
  box().click();same([labels().includes(LONE),boxOf("series").on,titles()],[false,[],all],"With the box ticked again there's no such choice");
});
test("No series and the one-game series stay on top of the whole list",()=>{
  const give=(title,...series)=>{lib.games.find(g=>g.title===title).series=series};
  give("Full",...Array.from({length:12},(_,i)=>"ABCDEFGHIJKL"[i]+" saga"));give("Bare",...Array.from({length:12},(_,i)=>"ABCDEFGHIJKL"[i]+" saga"));give("Lent","Alone");take(lib);
  openBox("series");const labels=()=>ticks("series").map(t=>t.label);
  sideBox("series").querySelector("[data-lone]").click();
  const some=labels();same([some.includes(LONE),some.length],[true,8],"The short list");
  const tops=["No series",LONE];same(some.slice(0,2),tops,"On top");
  const order=v=>pickIn(sideBox("series").querySelector("[data-order]"),v),more=()=>sideBox("series").querySelector("[data-whole]").click(),rest=()=>labels().slice(tops.length).map(x=>x[0]).join("");
  more();same([labels().slice(0,tops.length),rest()],[tops,"ABCDEFGHIJKL"],"The whole list");more();
  lib.games.push({...lib.games.find(g=>g.title==="Bare"),id:"gog:99",title:"Extra",series:["L saga"]});take(lib);  // so that one has three
  same([labels().slice(0,2),rest()[0]],[tops,"L"],"The most games first");
  more();same([labels().slice(0,2),rest()],[tops,"LABCDEFGHIJK"],"The whole list, too");
  order("name");same([labels().slice(0,2),rest()],[tops,"ABCDEFGHIJKL"],"By name");
  same([JSON.parse(localStorage.shelfSorted).series,JSON.stringify(S).includes("sorted")],["name",false],"Remembered, but no part of a view");
  more();same(rest(),"ABCDEF","The short list by name");
  more();tick("series","L saga");more();same([labels().slice(0,2),labels()[2]],[tops,"L saga"],"A ticked one that's not in the short list comes after those on top");
  tick("series","L saga");order("");delete localStorage.shelfSorted;
});
test("One game in two stores is still only one game of its series",()=>{
  lib.games.push({...lib.games.find(g=>g.title==="Full"),id:"gog:77",store:"gog",series:[]});take(lib);S.combine=false;
  openBox("series");same([entries.filter(g=>g.series.includes("Saga")).length>1,ticks("series").some(t=>t.label==="Saga")],[true,true],"With it");
  sideBox("series").querySelector("[data-lone]").click();same(ticks("series").some(t=>t.label==="Saga"),false,"Without it");
});
test("A game's copies in other stores show the series Steam gives",()=>{
  const full=lib.games.find(g=>g.title==="Full");
  lib.games.push({...full,id:"gog:77",store:"gog",series:[]});take(lib);S.combine=false;render();
  same(entries.filter(g=>g.title==="Full").map(g=>g.series),entries.filter(g=>g.title==="Full").map(()=>["Saga"]),"Each copy");
});
test("A game that's gone is removed only after asking",()=>answering("forget",body=>({...lib,games:lib.games.filter(g=>!body.ids.includes(g.id))}),async sent=>{
  const button=()=>$("detail").querySelector('[data-act="forget"]');
  openGame(idOf("Tucked"));button().click();await patient(()=>$("ask").open);
  $("ask").querySelector(".btn:not(.main)").click();await new Promise(r=>setTimeout(r));same([sent,entries.some(g=>g.title==="Tucked")],[[],true],"Cancelled");
  button().click();await patient(()=>$("ask").open);$("ask").querySelector("[value=ok]").click();await patient(()=>!$("detail").open);
  same([sent,entries.some(g=>g.title==="Tucked"),$("toast").textContent],[[{ids:["epic:3"]}],false,"Removed Tucked from Game-Shelf."],"Removed");
}));
test("A loader is set, shown and removed",()=>answering("loader-choices",()=>({choices:[{path:"D:\\Invented\\Full\\skse_loader.exe",name:"skse_loader.exe",likely:true},{path:"D:\\Invented\\Full\\full.exe",name:"full.exe",likely:false}]}),async()=>{
  const d=$("loader"),full=()=>lib.games.find(g=>g.title==="Full"),open=async()=>{setLoader(full());await patient(()=>d.open);return d.querySelector("form")};
  let f=await open();same([!!f.drop,[...f.pick.querySelectorAll("optgroup")].map(o=>[o.label,o.textContent])],[false,[["Looks like a loader","skse_loader.exe"],["Other programs","full.exe"]]],"Nothing to remove yet");
  pickIn(f.pick,"D:\\Invented\\Full\\full.exe");same(f.path.value,"D:\\Invented\\Full\\full.exe","Picked");
  f.path.value="notepad.exe";f.requestSubmit();await patient(()=>d.querySelector(".wrong").textContent);same([d.open,d.querySelector(".wrong").textContent.includes("full path")],[true,true],"A mistake is explained");
  f.path.value='"C:\\Windows\\System32\\notepad.exe"';f.args.value="-x";f.requestSubmit();await patient(()=>!d.open);
  same(full().loader,{path:"C:\\Windows\\System32\\notepad.exe",args:"-x"},"Set");
  f=await open();same([f.path.value,f.args.value],["C:\\Windows\\System32\\notepad.exe","-x"],"Shown");
  f.drop.click();await patient(()=>!d.open);same(full().loader??null,null,"Removed");
}));
test("A custom game is added, edited and removed",()=>answering("custom",body=>body.action==="covers"?{covers:[],facts:{},failed:[]}:undefined,async()=>{
  const d=$("own"),mine=t=>entries.find(g=>g.title===t);
  editOwn();let f=d.querySelector("form");
  f.requestSubmit();await patient(()=>d.querySelector(".wrong").textContent);same([d.open,d.querySelector(".wrong").textContent,f.querySelector(".main").disabled],[true,"Give the game a title.",false],"Without a title");
  f.title.value="<b>Mine</b>";f.genres.value="Puzzle, RPG";f.year.value="1999";f.hours.value="1.5";f.added.value="2024-01-02";f.summary.value="Two\nlines";f.requestSubmit();await patient(()=>!d.open);
  const g=mine("<b>Mine</b>");same([g.genres,g.year,g.minutes,$("detail").open,$("detail").querySelector("b")?.textContent==="Mine"],[["Puzzle","RPG"],1999,90,true,false],"Added");
  $("detail").querySelector('[data-act="edit"]').click();f=d.querySelector("form");
  same(["title","genres","year","hours","added","summary"].map(k=>f[k].value),["<b>Mine</b>","Puzzle, RPG","1999","1.5","2024-01-02","Two\nlines"],"Filled in");
  f.title.value="Yours";f.requestSubmit();await patient(()=>!d.open);same([!!mine("<b>Mine</b>"),mine("Yours").id===g.id],[false,true],"Edited");
  $("detail").querySelector('[data-act="unlist"]').click();await patient(()=>$("ask").open);$("ask").querySelector("[value=ok]").click();await patient(()=>!mine("Yours"));
  same((await api("library")).games.some(x=>x.store==="custom"),false,"Removed");
}));
test("Games found in a folder are chosen and added one by one",()=>{
  const inspected=[],row=(title,...programs)=>({title,folder:"D:\\Invented\\"+title,programs:programs.map(p=>`D:\\Invented\\${title}\\${p}`),loose:false});
  const games=[row("<i>One</i>","one.exe","tool.exe"),row("Two","two.exe"),row("Three","three.exe"),{title:"Four",folder:"D:\\Invented",programs:["D:\\Invented\\four.exe"],loose:true}];
  const saved=[];
  return answering("custom",body=>{
    if(body.action==="scan")return body.folder?{folder:"D:\\Invented",games,known:1,all:true}:{error:"Choose the folder that your games are in."};
    if(body.action==="inspect"){inspected.push(body.path);return {program:body.path,folder:"D:\\Wrong",choices:[body.path],title:"Wrong",developer:"Maker"}}
    if(body.action==="covers")return {covers:[],facts:{},failed:[]};
    if(body.action==="save"){saved.push([body.title,body.program,body.folder,body.autoSize,body.developer]);return {...lib,id:"custom:none"}}
  },async()=>{
    const d=$("finder"),own=$("own");$("findOwn").click();const f=d.querySelector("form"),add=d.querySelector("[data-add]"),ticks=()=>[...d.querySelectorAll(".found input")];
    f.folder.value="";f.requestSubmit();await patient(()=>d.querySelector(".wrong").textContent);same([d.querySelector(".wrong").textContent,add.hidden],["Choose the folder that your games are in.",true],"No folder");
    f.folder.value="d:/invented";f.requestSubmit();await patient(()=>ticks().length);
    same([ticks().some(t=>t.checked),add.disabled,[...d.querySelectorAll(".found label")].map(l=>l.textContent),d.querySelectorAll("select").length,f.folder.value],[false,true,["<i>One</i>","Two","Three","Four"],1,"D:\\Invented"],"Nothing is chosen yet");
    same(d.querySelector("[data-says]").textContent,"Found 4 games. Select the ones to add. 1 game that Game-Shelf already has was left out.","What was found");
    d.querySelector("[data-all]").click();same([ticks().every(t=>t.checked),add.textContent],[true,"Add 4 games"],"All");
    pickIn(d.querySelector("select"),"D:\\Invented\\<i>One</i>\\tool.exe");add.click();
    const step=async n=>{await patient(()=>own.open&&own.querySelector("h2").textContent===`Add a custom game (${n} of 4)`&&own.querySelector("form").developer.value);return own.querySelector("form")};
    let g=await step(1);same([d.open,g.title.value,g.program.value,g.folder.value,g.autoSize.checked],[false,"<i>One</i>","D:\\Invented\\<i>One</i>\\tool.exe","D:\\Invented\\<i>One</i>",true],"The first is filled in");
    g.requestSubmit();g=await step(2);g.querySelector("[data-skip]").click();
    g=await step(3);g.title.value="Third";g.requestSubmit();
    g=await step(4);same([g.autoSize.checked,!!g.querySelector("[data-skip]"),g.querySelector("[data-cancel]").textContent],[false,false,"Cancel"],"The last, which shares its folder");
    own.close();await patient(()=>$("toast").textContent.includes("Added"));
    same([saved.map(s=>s[0]),saved[0],$("toast").textContent,$("detail").open],[["<i>One</i>","Third"],["<i>One</i>","D:\\Invented\\<i>One</i>\\tool.exe","D:\\Invented\\<i>One</i>",true,"Maker"],"Added 2 games to Game-Shelf.",false],"What was added");
    same(inspected.length,4,"Each was looked at");
  });
});
test("A custom game's files say which game it is, unless a title was typed",()=>answering("custom",body=>{
  if(body.action==="inspect")return {program:"D:\\Invented\\M\\m.exe",folder:"D:\\Invented\\M",choices:[],title:"m final",developer:"File Dev"};
  if(body.action==="covers")return body.folder?{covers:[{title:"Moon 2",from:"Steam",url:"https://example.com/a.jpg",exact:true}],known:{title:"Moon 2",at:"Steam"},failed:[],
    facts:{developer:"Wiki Dev",year:"2009",summary:"Fun"},sources:{developer:"PCGamingWiki",year:"PCGamingWiki",summary:"Steam"}}:{covers:[],facts:{},sources:{},failed:[],known:null};
},async sent=>{
  const d=$("own"),says=()=>d.querySelector("[data-csay]").textContent,asked=()=>sent.filter(b=>b.action==="covers");
  editOwn();const f=d.querySelector("form");f.program.value="D:\\Invented\\M\\m.exe";f.program.onchange();
  await patient(()=>says().includes("Filled"));
  same([f.title.value,f.developer.value,f.year.value,f.summary.value],["Moon 2","Wiki Dev","2009","Fun"],"Filled in");
  same(says(),"Its files say that it's “Moon 2” on Steam. Filled in the developer, release year and description from PCGamingWiki and Steam. ","What was done");
  same([asked().length,asked()[0].program],[1,"D:\\Invented\\M\\m.exe"],"Asked once, with the files");
  f.title.value="Sun";f.title.onchange();await patient(()=>says().includes("No cover"));
  same([asked()[1],f.title.value],[{action:"covers",title:"Sun"},"Sun"],"A typed title goes by itself");
  d.close();
}));
test("What was typed for a custom game stays when it can't be saved",()=>answering("custom",body=>body.action==="save"?{error:"custom-games.json couldn't be saved."}:{covers:[],facts:{},failed:[]},async()=>{
  const d=$("own");editOwn();const f=d.querySelector("form");f.title.value="Mine";f.requestSubmit();await patient(()=>d.querySelector(".wrong").textContent);
  same([d.open,f.title.value,d.querySelector(".wrong").textContent,f.querySelector(".main").disabled],[true,"Mine","custom-games.json couldn't be saved.",false],"Still there");d.close();
}));
test("The Manage menu opens inside the window and closes when that's resized",async()=>{
  openGame(idOf("Full"));const b=$("detail").querySelector("[popovertarget]"),menu=$(b.getAttribute("popovertarget"));let at={};
  // It closes when the window behind it scrolls, which may be right after it opened. So it's measured in the same moment.
  await patient(()=>{if(!openManage())b.click();at=menu.getBoundingClientRect();return openManage()&&menu.style.visibility==="visible"&&menu.contains(document.activeElement)});
  same([at.width>0,at.left>=0,at.top>=0,at.right<=innerWidth,at.bottom<=innerHeight],[true,true,true,true,true],"Place");
  dispatchEvent(new Event("resize"));await patient(()=>!openManage());$("detail").close();
});

// ---- the quick start
const quickly=async(o,run)=>{  // the server as it is at a first start. o: what differs
  const real=window.fetch,sent=[],was=[online,wish,give,dlcDay,lib.settings],said=o.said||{};let far=0,ticks=0;
  window.fetch=async(url,q)=>{
    const body=q.body?JSON.parse(q.body):{},what=url.replace("/api/","")+(body.action?":"+body.action:""),as=x=>new Response(JSON.stringify(x),{status:x.error?500:200});
    if(what==="quick-start:progress")return as(far++<3?{reading:true,done:far,total:4,store:"gog"}:{reading:false});
    if(what==="quick-start:offer")return as({wishlists:{steam:{known:true,name:"Me"},gog:{known:true,name:"Me"}},seconds:{saves:10,reviews:60,sizes:0,details:300,dlc:0},...o.offer});
    if(what==="library")return as({...JSON.parse(JSON.stringify(lib)),quickStart:true,settings:{},missing:["battlenet"],...o.library});
    if(what==="quick-start:done"){sent.push("done");return as({})}
    if(what==="wishlist:bringing")return as({done:1,total:2});
    if(what==="wishlist:bring"){sent.push(body.store);await new Promise(r=>setTimeout(r,30));return as(said[body.store]||{...wish,new:["a","b"],already:0,leftOut:0,gone:0,full:0})}
    if(what==="settings"){sent.push(`${body.name}=${body.value}`);return as({settings:{...lib.settings,[body.name]:body.value}})}
    if(what==="giveaways:list"||what==="giveaways:daily"){if("on" in body)sent.push("give="+body.on);return as({...give,daily:body.on??true,due:false})}
    if(what==="wishlist:list"||what==="wishlist:daily"){if("on" in body)sent.push("wish="+body.on);return as({...wish,daily:body.on??false,due:false})}
    if(what==="dlc-daily"||what==="dlc-daily:turn"){if("on" in body)sent.push("dlc="+body.on);return as({on:body.on??false,due:false})}
    if(what==="online"){
      if(body.start){sent.push(body.start);ticks=0}
      const steps=["saves","reviews","details"],at=o.stuck?1:Math.min(3,ticks++);
      return as({now:steps[at]||"",message:"Getting "+steps[at],done:1,total:2,finished:at,waiting:[],results:Object.fromEntries(steps.slice(0,at).map(k=>[k,{ok:k!==o.bad,text:k+" said this."}]))});
    }
    return real(url,q);
  };
  const d=$("quick"),text=()=>d.innerText.replace(/\s+/g," "),go=quickStart(20);
  const until=async words=>{await patient(()=>text().includes(words));if(!text().includes(words))throw Error(`"${words}" didn't come: ${text()}`)};
  const yes=()=>d.querySelector("[data-yes]").click(),online1=async()=>{await until("by itself?");yes()},store1=async()=>{await until("Which store do you prefer?");yes();await online1()};
  try{await run({d,text,until,sent,yes,no:()=>d.querySelector("[data-no]").click(),store1,online1,go})}
  finally{if(d.open)d.close();await go;await patient(()=>!followingOnline);window.fetch=real;[online,wish,give,dlcDay,lib.settings]=was;drawGive();drawWish();$("onlineBusy").textContent=""}
};
test("The quick start reads the stores, then does what's asked",()=>quickly({},async({d,text,until,sent,yes,store1,go})=>{
  await until("Reading your GOG games");same([d.querySelector("progress").value>0,!!d.querySelector("button")],[true,false],"Reading");
  await until("Which store do you prefer?");same(["Steam: 2 games","GOG: 1 game","Epic: 0 games","Not found: Battle.net"].filter(t=>!text().includes(t)),[],"What was found");same(sent,[],"Nothing was sent yet");
  await store1();await until("Bring in your Steam and GOG wishlists?");same([text().includes("your Steam account number to Steam"),sent.splice(0)],[true,["preferredStore=steam"]],"Preferred");
  yes();await until("Reading your Steam wishlist");await until("Get more details about your games online?");
  same(["Steam: added 2 games.","GOG: added 2 games.","GitHub:","Steam: player reviews","GOG: install sizes","about 6 minutes"].filter(t=>!text().includes(t)),[],"The second question");
  yes();await until("Getting reviews");same([d.querySelector("progress").value>0,text().includes("left")],[true,true],"How far");
  await until("All set");yes();await go;
  same([sent.slice(0,4),d.open,lib.quickStart],[["steam","gog","done",["saves","reviews","details"]],false,false],"Done");
}));
test("A typed comma is a decimal sign where Windows says so",()=>{
  const was=decimalSign,box=document.createElement("input");box.type="number";box.step="any";document.body.append(box);
  // Edge itself asks this way before it takes what's typed or pasted
  const type=(...parts)=>{box.value="";box.focus();for(const data of parts)if(box.dispatchEvent(new InputEvent("beforeinput",{data,inputType:"insertText",bubbles:true,cancelable:true})))document.execCommand("insertText",false,data);return box.value};
  try{
    decimalSign=",";same([type("1",",","5","0"),type("1.50"),type("1.234,50"),type("7")],["1.50","1.50","1234.50","7"],"Comma");
    decimalSign=".";same(type("1,500"),"1500","Left alone where it groups thousands");
  }finally{decimalSign=was;box.remove()}
});
test("Outside the US the wishlist goes between local prices and US dollars",async()=>{
  const real=askWish,before=[wish,lib.settings,wsort,wopen,wview,wfound],sent=[],row=()=>$("wlist").querySelector(".wgame"),cell=c=>row().querySelector("."+c).textContent.trim();
  const g=more=>({id:"steam:1",ids:[],title:"Air",steam:"1",thumb:"",told:true,added:1,checked:9,gogAt:0,usual:null,low:null,from:[],page:"",want:null,...more}),base={daily:false,due:false,off:0,newAtOnce:300};
  const at=(store,price,usual,currency)=>({store,price,usual,currency,link:"https://store.steampowered.com/app/1"});
  const local1={...base,view:"local",both:true,otherNews:[],games:[g({deals:[at("GOG",1.49,7.99,"EUR"),at("Steam",1.93,9.69,"EUR")],wantIn:""})]};
  const us={...base,view:"us",both:true,otherNews:[],games:[g({ids:["36"],low:[.99,5],deals:[{store:"Humble Store",price:1,usual:9.99,link:"https://www.cheapshark.com/redirect?dealID=x"}]})]};
  askWish=async body=>{sent.push(body);return wview==="us"?us:local1};
  try{
    lib.settings={country:"DE"};wview="local";wish=local1;showPage("wish");drawWish();
    same([$("wview").hidden,$("wus").hidden,cell("ccheap"),cell("cusual"),cell("cshop"),cell("coff"),cell("cpref")],[false,true,money(1.49,"EUR"),money(7.99,"EUR"),"GOG","81%",money(1.93,"EUR")],"Local");
    same([row().querySelector(".wwant label").textContent.trim(),/Germany/.test($("wabout").textContent)],["Tell me at EUR",true],"Its currency");
    const box=row().querySelector("[data-want]");box.value="1.50";box.dispatchEvent(new Event("input",{bubbles:true}));box.dispatchEvent(new Event("change",{bubbles:true}));await wsaves;
    same([sent.pop(),row().querySelector("[data-wstatus]").textContent],[{action:"want",id:"steam:1",want:1.5,currency:"EUR"},"At your price"],"The price is saved with its currency");
    $("wview").querySelector("[data-view=us]").click();await patient(()=>wish.view==="us");
    same([cell("ccheap"),cell("cshop"),$("wus").hidden,/sells to Germany/.test($("wus").textContent),row().querySelector(".wwant label").textContent.trim(),localStorage.shelfWishView],[money(1),"Humble Store",false,true,"Tell me at $","us"],"Dollars");
    same([...$("wview").children].map(b=>b.getAttribute("aria-pressed")),["false","true"],"Which one is shown");
    wish={...us,off:10};drawWish();same(wreached(wish.games[0]),false,"The percentage goes by local prices");
    $("wview").querySelector("[data-view=local]").click();await patient(()=>wish.view==="local");same([cell("ccheap"),localStorage.shelfWishView],[money(1.49,"EUR"),undefined],"Back");
    wish={...local1,both:false};drawWish();same($("wview").hidden,true,"No switch without CheapShark");
    lib.settings={};wish={...us,both:undefined};drawWish();same([$("wview").hidden,$("wus").hidden,$("wabout").innerHTML===WABOUT],[true,true,true],"Nothing of it in the US");
  }finally{askWish=real;[wish,lib.settings,wsort,wopen,wview,wfound]=before;localStorage.removeItem("shelfWishView");showPage("games");drawWish()}
});
test("Wishlist prices in two currencies are never compared",()=>{
  const before=[wish,lib.settings],d=(store,price,usual,currency)=>({store,price,usual,currency,link:"x"}),g={id:"steam:1",ids:[],title:"Air",steam:"1",want:null,wantIn:"",checked:1,deals:[d("GOG",49,98,"TRY"),d("Steam",1.93,9.69,"USD")]};
  try{
    wish={view:"local",games:[],off:0};
    const best=(more,settings)=>{lib.settings={country:"TR",...settings};const w={...g,...more};return [wbest(w)?.store,wantCur(w),wreached(w)]};
    same([best({}),best({},{preferredStore:"gog"}),best({want:50,wantIn:"TRY"}),best({want:5}),best({want:1}),best({want:5,wantIn:"EUR"})],
      [["Steam","USD",false],["GOG","TRY",false],["GOG","TRY",true],["Steam","USD",true],["Steam","USD",false],["Steam","USD",false]],"Which price counts");
    same(wstatus({...g,want:5,wantIn:"EUR"}),`<small>You asked for ${money(5,"EUR")}. Type a price in USD.</small>`,"From another country");
    wish={...wish,off:50};same(best({deals:[d("GOG",49,98,"TRY"),d("Steam",9,9.69,"USD")]}),["GOG","TRY",true],"A discount in any of them");
    wish={...wish,off:0};same([best({deals:[]}),best({deals:[]},{preferredStore:"gog"}),best({deals:[],want:5,wantIn:"TRY"})],[[undefined,"USD",false],[undefined,"TRY",false],[undefined,"TRY",false]],"Before a check");
  }finally{[wish,lib.settings]=before}
});
test("CheapShark's setting is only there outside the US, and its search texts fit",()=>{
  const before=[wish,lib.settings,wfound,wmissed];
  try{
    for(const [c,hidden] of [["US",true],["PL",false]]){lib.settings={country:c};$("settings").click();same($("prefs").querySelector("[data-abroad]").hidden,hidden,c);$("prefs").close()}
    same(/US dollars/.test(SETTINGS.cheapshark.about)&&/Check each deal yourself/.test(SETTINGS.cheapshark.about),true,"What it says");
    wish={view:"local",games:[{id:"steam:5",ids:[],steam:"5",title:"B",deals:[]}]};wfound=[{id:"own:steam:5",ids:[],title:"B",steam:"5",cheapest:2,currency:"PLN"},{id:"own:gog:6",ids:[],title:"C",steam:"",cheapest:null,currency:""}];wmissed="GOG is away.";drawFound();
    same([$("wfound").textContent.includes("On your list"),$("wfound").textContent.includes(money(2,"PLN")),$("wfound").querySelectorAll("[data-wadd]").length,$("wfound").textContent.includes("GOG is away.")],[true,true,1,true],"Found");
    same([wishSends("US").includes("CheapShark"),wishSends("DE").includes("CheapShark")],[true,false],"Who is sent what");
  }finally{[wish,lib.settings,wfound,wmissed]=before;drawFound()}
});
test("The quick start says which country's prices it shows, and in what currency, and takes another one",()=>quickly({library:{settings:{country:"DE"}}},async({d,text,until,sent,yes,go})=>{
  await until("Which store do you prefer?");yes();await until("by itself?");
  const box=d.querySelector("select"),pick=c=>{box.value=c;box.dispatchEvent(new Event("change",{bubbles:true}));return d.querySelector("#qscurrency").textContent};
  same([box.value,box.options.length,d.querySelector("#qscurrency").textContent,text().includes("takes this from Windows")],["DE",249,"Currency: Euro (EUR)",true],"At first");
  sent.length=0;same([pick("TR"),pick("GB"),pick("PL")],["Currency: US Dollar (USD) on Steam, Turkish Lira (TRY) on GOG","Currency: British Pound (GBP)","Currency: Polish Zloty (PLN)"],"Another one");same(sent,[],"Nothing is saved yet");
  d.querySelector("[data-auto=give]").click();yes();await until("wishlists?");same(sent.filter(s=>s!=="done"),["country=PL","give=false"],"Saved, before anything that sends it");d.close();await go;
}));
test("The quick start doesn't mention the country in the US",()=>quickly({},async({d,text,until,sent,yes,go})=>{
  await until("Which store do you prefer?");yes();await until("by itself?");
  same([d.querySelector("select"),/country's prices|Currency/.test(text())],[null,false],"No question");
  yes();await until("wishlists?");same(sent.some(s=>`${s}`.startsWith("country=")),false,"Nothing saved");d.close();await go;
}));
test("The quick start starts with the country of Windows, and Esc keeps what's chosen",()=>quickly({library:{settings:{country:"DE"}}},async({d,until,sent,yes,go})=>{
  await until("Which store do you prefer?");yes();await until("by itself?");
  same([d.querySelector("select").value,d.querySelector("#qscurrency").textContent],["DE","Currency: Euro (EUR)"],"Germany");
  d.querySelector("select").value="CA";d.dispatchEvent(new Event("cancel",{cancelable:true}));await until("wishlists?");same(sent.includes("country=CA"),true,"Kept");d.close();await go;
}));
test("Every country has a name and a currency",()=>{
  for(const c of COUNTRIES)if(countryName(c)===c||!/^Currency: [^()]+ \([A-Z]{3}\)( on Steam, [^()]+ \([A-Z]{3}\) on GOG)?$/.test(currencyText(c)))throw Error(`${c}: ${countryName(c)}, ${currencyText(c)}`);
  same(["DE","PL","BR","GB","CA"].map(currencyText),["Euro (EUR)","Polish Zloty (PLN)","Brazilian Real (BRL)","British Pound (GBP)","Canadian Dollar (CAD)"].map(t=>"Currency: "+t),"The five");
});
test("The quick start sends nothing after Not now",()=>quickly({},async({until,sent,no,store1,go})=>{
  await store1();await until("wishlists?");no();await until("details about your games online?");no();await go;same([...new Set(sent)],["preferredStore=steam","done"],"Sent");
}));
test("Esc in the quick start means Not now, and doesn't work while the stores are read",()=>quickly({},async({d,until,sent,go})=>{
  const esc=()=>d.dispatchEvent(new Event("cancel",{cancelable:true}));
  await until("Reading");same([esc(),d.open],[false,true],"Reading");
  await until("Which store do you prefer?");d.querySelector("[value=gog]").click();esc();await until("by itself?");d.querySelector("[data-auto=give]").click();esc();
  await until("wishlists?");esc();await until("details about your games online?");esc();await go;same([[...new Set(sent)],d.open],[["preferredStore=gog","give=false","done"],false],"What was marked is kept");
}));
test("The quick start asks nothing once it's closed",()=>quickly({},async({d,until,sent,go})=>{
  await until("Reading");d.close();await go;same([[...new Set(sent)],d.open],[["done"],false],"Closed while reading");
}));
test("The quick start says what went wrong and goes on",()=>quickly({bad:"reviews",said:{steam:{error:"Steam gave no wishlist."}}},async({text,until,yes,store1,go})=>{
  await store1();await until("wishlists?");yes();await until("details about your games online?");same([text().includes("Steam: Steam gave no wishlist."),text().includes("GOG: added 2 games.")],[true,true],"Wishlists");
  yes();await until("Some details couldn't be fetched");same([text().includes("reviews said this."),text().includes("saves said this.")],[true,false],"Details");yes();await go;
}));
test("The quick start leaves the details to go on in the background",()=>quickly({stuck:true},async({d,until,no,yes,store1,go})=>{
  await store1();await until("wishlists?");no();await until("details about your games online?");yes();await until("Getting reviews");yes();await go;
  same([d.open,!!online.now],[false,true],"Closed, still busy");
  const fetching=window.fetch;window.fetch=async(url,q)=>url==="/api/online"?new Response(JSON.stringify({...online,now:"",finished:9})):fetching(url,q);
}));
test("The quick start asks only what fits",async()=>{
  await quickly({offer:{wishlists:{steam:{known:false,name:""},gog:{known:true,name:"Me"}}}},async({text,until,no,store1,go})=>{await store1();await until("Bring in your GOG wishlist?");same(text().includes("account number"),false,"Only GOG");no();await until("details about your games online?");no();await go});
  await quickly({library:{games:[],missing:Object.keys(SHOPS)}},async({d,until,yes,sent,online1,go})=>{await until("No launcher was found");same(!!d.querySelector("[data-auto=dlc]"),false,"No DLC without Steam or GOG");await online1();await until("All set");yes();await go;same([...new Set(sent)],["done"],"No launchers, no questions")});
});
test("The only store found is preferred without a question",()=>quickly({library:{missing:["steam","epic","battlenet"]}},async({text,until,sent,go,d})=>{
  await until("by itself?");same([sent,preferred(),text().includes("Which store")],[["preferredStore=gog"],"gog",false],"GOG");d.close();await go;
}));
test("Every switch for what's done online by itself is kept",()=>quickly({},async({d,until,sent,yes,go})=>{
  await until("Which store do you prefer?");yes();await until("by itself?");
  const boxes=[...d.querySelectorAll("[data-auto]")];same(boxes.map(b=>[b.dataset.auto,b.checked]),[["give",true],["saveList",true],["updates",true],["wish",false],["dlc",false]],"At first");
  for(const b of boxes)b.click();yes();await until("wishlists?");
  same(sent,["preferredStore=steam","give=false","saveList=asked","updates=asked","wish=true","dlc=true"],"Sent");d.close();await go;
}));
test("The store with the most games is marked, unless one was chosen before",async()=>{
  const two=[..."ab"].map(n=>({...lib.games[0],id:"gog:"+n,store:"gog",gone:false})),marked=d=>d.querySelector("[name=qsprefer]:checked").value;
  await quickly({library:{games:two}},async({d,until,go})=>{await until("Which store");same(marked(d),"gog","Most");d.close();await go});
  await quickly({library:{games:two,settings:{preferredStore:"epic"}}},async({d,until,go})=>{await until("Which store");same(marked(d),"epic","Chosen");d.close();await go});
});

// ---- going on with online look-ups after Game-Shelf was closed
const offered=async(more,run)=>{
  const real=window.fetch,sent=[],was=online,dialog=()=>$("ask").innerText;
  window.fetch=async(url,q)=>{
    if(url!=="/api/online")return real(url,q);
    const body=JSON.parse(q.body);if(!body.about)sent.push(body);
    return new Response(JSON.stringify({now:"",message:"",done:0,total:0,waiting:[],results:{},finished:0,...(body.about?{about:{},seconds:{sizes:100,dlc:80},unfinished:{sizes:{total:1136,left:436},dlc:{total:0,left:4000}},over:false,...more}:{})}));
  };
  try{const go=offerToGoOn();await patient(()=>$("ask").open,more.unfinished?.1:4);await run({sent,dialog,go});await go;await patient(()=>!followingOnline)}
  finally{if($("ask").open)$("ask").close();window.fetch=real;online=was;$("onlineBusy").textContent=""}
};
test("Online look-ups that were cut short can go on",()=>offered({},async({sent,dialog,go})=>{
  same(["GOG install sizes (700 of 1,136 done) and DLC names and prices.","What it had by then is kept","about 3 minutes"].filter(t=>!dialog().includes(t)),[],"What's said");
  $("ask").querySelector("[value=ok]").click();await go;same(sent[0],{start:["sizes","dlc"]},"Sent");
}));
test("Look-ups that were cut short are forgotten on request",()=>offered({over:true},async({sent,dialog,go})=>{
  same([dialog().includes("It was updated since, so this starts from the beginning."),dialog().includes("is kept")],[true,false],"What's said");
  $("ask").querySelector(".btn:not(.main)").click();await go;same(sent,[{action:"forget"}],"Sent");
}));
test("Nothing is asked when no look-up was cut short",()=>offered({unfinished:{}},async({sent})=>same([$("ask").open,sent],[false,[]],"Nothing")));

(async()=>{
  const results={};
  try{
    for(let i=0;!lib.games.length&&i<200;i++)await new Promise(r=>setTimeout(r,25));
    const fresh=JSON.stringify(await api("library"));
    for(const [name,run] of pageTests){
      try{
        due=false;lookedAt=Infinity;closer=0;  // no looking for installs in the middle of a test
        lastRefresh=Infinity;  // or the page refreshes by itself on a slow PC, and the games here, which no store has, are gone
        S=clean();query="";viewName="";picked.clear();leave();folded={};sorted={};finding={};whole={};adding=false;$("q").value="";$("toast").textContent="";
        take(JSON.parse(fresh));
        await run();results[name]="";
      }catch(e){results[name]=String(e.stack||e)}
    }
  }catch(e){results[""]=String(e.stack||e)}
  await fetch("/test-results",{method:"POST",headers:{"X-Token":TOKEN},body:JSON.stringify(results)});
})();
