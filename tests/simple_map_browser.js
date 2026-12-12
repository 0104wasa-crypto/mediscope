"use strict";
(async()=>{
 const result=document.getElementById("result");
 const assert=(ok,msg)=>{if(!ok)throw Error(msg)};
 const wait=(test,ms=45000)=>new Promise((resolve,reject)=>{const start=Date.now();const tick=()=>{try{if(test())return resolve();if(Date.now()-start>ms)return reject(Error("map load timeout"));setTimeout(tick,200)}catch(e){reject(e)}};tick()});
 try{
  const map=L.map("map",{minZoom:6,maxZoom:18}).setView([35.6812,139.7671],12);
  const layer=MediscopeSimpleMap.create().addTo(map);
  const mark=L.circleMarker([35.6812,139.7671],{radius:9,color:"#078e90"}).addTo(map);
  await wait(()=>{const gl=layer.getMaplibreMap();return gl&&gl.isStyleLoaded()&&gl.areTilesLoaded()&&gl.queryRenderedFeatures({layers:["main-road","water"]}).length>0});
  assert(map.hasLayer(mark)&&map.hasLayer(layer),"layers missing");
  assert(document.querySelector(".leaflet-control-attribution").textContent.includes("OpenStreetMap"),"attribution missing");
  assert(!layer.getMaplibreMap().getStyle().layers.some(x=>["poi","building","transportation_name"].includes(x["source-layer"])),"unwanted layers");
  map.removeLayer(layer);
  assert(!map.hasLayer(layer)&&map.hasLayer(mark),"background OFF removed marker");
  layer.addTo(map);
  await wait(()=>{const gl=layer.getMaplibreMap();return gl&&gl.isStyleLoaded()&&gl.areTilesLoaded()&&gl.queryRenderedFeatures({layers:["main-road","water"]}).length>0});
  assert(map.hasLayer(mark)&&map.hasLayer(layer),"background ON");
  result.textContent="MEDISCOPE_SIMPLE_MAP_BROWSER_PASS";
 }catch(e){result.textContent="MEDISCOPE_SIMPLE_MAP_BROWSER_FAIL "+e.message}
})();