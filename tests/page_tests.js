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
const NONE={cats:["No category",["Bare","Lent","Tucked"]],genres:["No genre",without("Full")],developer:["Unknown",without("Full")],
  publisher:["Unknown",without("Full")],fav:["Not favorites",without("Full")],own:["Your own",without("Lent")],status:["Not installed",["Bare","Lent"]]};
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
for(const [by,name] of Object.entries({category:"No category",genre:"No genre",developer:"Unknown developer",publisher:"Unknown publisher",year:"Unknown year",
  reviews:"No reviews",critics:"No critic score",installedAt:"Not installed",installSize:"Size not known",played:"Not played"}))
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
  openBox("genres");tick("genres","RPG");pickIn($("sort"),"year");$("dir").click();S.view="rows";S.columns=["year","size"];S.group="store";render();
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
  same(seen,[["Location",["Store","On this PC","Family share"]],["Date",["Bought date","Install date","Last updated","Last played","Released"]],["Time",["Time played","Steam time","GOG time","Epic time"]],
    ["Categories",["My categories","Favorites","Genre","Steam reviews","Critic score"]],["Creators",["Developer","Publisher"]],["Size",["Install size","Size on disk"]]],"Groups");
});
test("A group without filters left isn't shown, and boxes keep the order of the groups",()=>{
  for(const k of ["size","developer","publisher"]){$("side").querySelector("[data-add]").click();$("side").querySelector(`[data-new="${k}"]`).click()}
  same([...$("side").querySelectorAll(".fbox")].map(b=>b.dataset.kind),["store","status","cats","developer","publisher","size"],"Boxes");
  $("side").querySelector("[data-add]").click();
  same([...$("side").querySelectorAll(".kinds h3")].map(h=>h.textContent),["Location","Date","Time","Categories","Size"],"Groups left");
});

test("View options has every choice once, in the same groups as the filters",()=>{
  const seen=[...document.querySelectorAll("#fields>div")].map(d=>[d.querySelector("h3").textContent,[...d.querySelectorAll("input")].map(b=>b.value)]);
  same(seen.flatMap(x=>x[1]).sort(),[...PICKABLE].sort(),"Choices");
  same(seen,[["Location",["store","installed"]],["Date",["added","installedAt","updatedAt","lastPlayed","year"]],["Time",["minutes"]],
    ["Categories",["cats","genres","reviews","critics"]],["Creators",["developer","publisher"]],["Size",["installSize","size"]]],"Groups");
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
  const groups=[["Location",["store","installed"]],["Date",["added","installedAt","updatedAt","lastPlayed","year"]],["Time",["minutes"]],
    ["Categories",["cats","genres","reviews","critics"]],["Creators",["developer","publisher"]],["Size",["installSize","size"]]];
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
  same(seen.slice(2).map(x=>x[0]),Object.keys(SECTIONS),"Groups");
  const filter={installed:"status",played:"minutes",category:"cats",genre:"genres"};
  for(const [name,all] of seen.slice(2)){
    const kinds=all.map(v=>filter[v]||v);
    same(kinds,SECTIONS[name].filter(k=>kinds.includes(k)),name);
  }
});

// ---- measuring the games after opening
const measuringWith=async(version,sizes,run)=>{  // the server's answers, given when the test says so
  const real=window.fetch;let answer,asked=[];
  const reply=data=>new Response(JSON.stringify(data)),data=await api("library");
  const full=data.games.find(g=>g.title==="Full");full.size=sizes[0];data.sizing=true;data.sizesVersion=1;
  const after={...data,sizing:false,sizesVersion:version,games:data.games.map(g=>g===full?{...g,size:sizes[1]}:g)};
  window.fetch=async(url,o)=>{
    if(url==="/api/folder-sizes"){asked.push("wait");return new Promise(r=>answer=()=>r(reply({done:true,version})))}
    if(url==="/api/library"){asked.push("library");return reply(after)}
    return real(url,o);
  };
  try{take(JSON.parse(JSON.stringify(data)));await run(async()=>{answer();await new Promise(r=>setTimeout(r,20))},asked)}finally{window.fetch=real}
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
  same([...$("prefer").options].map(o=>o.value),Object.keys(SHOPS),"Preferred copy");
  for(const s of ["wstore","gstore"])same([...$(s).options].map(o=>o.value),["steam","gog","epic"],"Shops "+s);
  same([TIMES,TIMES.every(k=>k in KINDS&&SECTIONS.Time.includes(k))],[["steamTime","gogTime","epicTime"],true],"Times per store");
  for(const s of Object.values(ABOUT))if(!s.folderHelp)throw Error(s.name+" doesn't say where its folder is");
});
test("A store that doesn't record time played doesn't say a game wasn't played",()=>{
  const g=(store,lastPlayed,minutes=0)=>({minutes,all:[{store,lastPlayed}]});
  same([g("battlenet",5),g("battlenet",null),g("steam",5),g("battlenet",5,30)].map(playedGroup),["Played, time not known","Not played","Not played","Under 2 hours"],"Groups");
});
test("Battle.net asks before it uninstalls, and says at once that it's starting",async()=>{
  const real=api,sent=[],full=byId.get("steam:1"),copy=full.all[0],was=copy.store;
  let answer;
  copy.store="battlenet";
  try{
    api=(path,body)=>path==="launch"?(sent.push(body.action),new Promise(done=>answer=done)):real(path,body);
    openGame("steam:1");
    $("detail").querySelector('[data-act="uninstall"]').click();await new Promise(r=>setTimeout(r));
    same([sent,$("ask").open],[[],true],"Asked first");
    $("ask").close();await new Promise(r=>setTimeout(r));
    $("detail").querySelector('[data-act="play"]').click();await new Promise(r=>setTimeout(r));
    same([sent,$("toast").textContent],[["play"],"Starting Full through Battle.net. This can take a moment."],"While it waits");
    answer({});
  }finally{api=real;copy.store=was;$("detail").close()}
});
test("Refreshing never brings in the real stores on this PC",async()=>{
  lastRefresh=0;await reload();same(titles(),ALL,"Games");same($("toast").textContent,"","Error");
});

test("About shows the version",async()=>{
  await $("about").onclick();
  const shown=$("version")?.textContent;$("licenses").close();
  same(shown,"Version "+(await api("licenses",{})).version,"Version");
  if(!/^Version \d+\.\d+\.\d+$/.test(shown))throw Error(`Not a version: ${shown}`);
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
  for(const id of ["group","sort","sort2","time","prefer"])for(const {value} of [...$(id).options]){
    pickIn($(id),value);same($(id).value,value,id);same(clean(JSON.parse(JSON.stringify(S))),S,`Settings after ${id} ${value}`);
  }
  for(const value of [...$("wsort").options].map(o=>o.value)){pickIn($("wsort"),value);same($("wsort").value,value,"wsort")}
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
test("Settings and views with values that don't exist are made valid",()=>{
  const S2=clean({group:"nope",sort:"constructor",sort2:"title",dir:7,view:"x",time:null,prefer:"toString",columns:["store","nope"],q:5,filters:[null,{k:"nope"},{k:"toString"},
    {k:"store",on:["steam","constructor",3]},{k:"status",on:["toString"]},{k:"store",on:["gog"]},{k:"year",lo:"abc",hi:-1},{k:"added",when:"toString"},{k:"cats",mode:"maybe",on:"text"}]});
  same([S2.group,S2.sort,S2.sort2,S2.dir,S2.view,S2.time,S2.prefer,S2.columns,S2.q],["","title","",1,"covers","total","steam",["store"],""],"Settings");
  same(S2.filters,[{k:"store",mode:"any",on:["steam"]},{k:"status",mode:"any",on:[]},{k:"year",lo:"",hi:"",blank:false},{k:"added",when:"any"},{k:"cats",mode:"any",on:[]}],"Filters");
});
test("A view with a category that is gone leaves it out and says so",()=>{
  lib.views.Old=clean({filters:[{k:"cats",mode:"any",on:["Deleted",UNFILED]}]});openView("Old");
  same(boxOf("cats").on,[UNFILED],"Ticked");same(titles(),["Bare","Lent","Tucked"],"Shown");
  if(!$("toast").textContent.includes("Deleted"))throw Error("It wasn't said");
});

(async()=>{
  const results={};
  try{
    for(let i=0;!lib.games.length&&i<200;i++)await new Promise(r=>setTimeout(r,25));
    const fresh=JSON.stringify(await api("library"));
    for(const [name,run] of pageTests){
      try{
        S=clean();query="";viewName="";picked.clear();leave();folded={};finding={};whole={};adding=false;$("q").value="";$("toast").textContent="";
        take(JSON.parse(fresh));
        await run();results[name]="";
      }catch(e){results[name]=String(e.stack||e)}
    }
  }catch(e){results[""]=String(e.stack||e)}
  await fetch("/test-results",{method:"POST",headers:{"X-Token":TOKEN},body:JSON.stringify(results)});
})();
