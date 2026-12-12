"use strict";
// Independent, deliberately minimal OpenMapTiles style. No POIs, icon-image,
// building geometry, road shields, contours, or facility names from the basemap.
// Only the application's own facility markers represent healthcare locations.
(() => {
 const attribution='<a href="https://openfreemap.org/" target="_blank" rel="noopener noreferrer">OpenFreeMap</a> · <a href="https://openmaptiles.org/" target="_blank" rel="noopener noreferrer">© OpenMapTiles</a> · <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">© OpenStreetMap contributors</a>';
 const src="omt", layer=(id,type,sourceLayer,paint,extra={})=>({id,type,source:src,"source-layer":sourceLayer,paint,...extra});
 const classes=(...values)=>["in",["get","class"],["literal",values]];
 const roadWidth=["interpolate",["linear"],["zoom"],6,0.3,10,0.8,14,3.8,18,15];
 const localWidth=["interpolate",["linear"],["zoom"],11,0.35,14,1.4,18,7];
 const major=classes("motorway","trunk","primary","secondary","tertiary");
 const small=classes("minor","service","residential","unclassified","living_street");
 const style={
   version:8,name:"Mediscope Simple",
   sources:{omt:{type:"vector",url:"https://tiles.openfreemap.org/planet",attribution}},
   glyphs:"https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf",
   layers:[
     {id:"land",type:"background",paint:{"background-color":"#f2f3ef"}},
     layer("green","fill","landcover",{"fill-color":"#e1eadc","fill-opacity":0.72},{filter:classes("wood","grass")}),
     layer("parks","fill","park",{"fill-color":"#e1eadc","fill-opacity":0.9},{minzoom:10}),
     layer("water","fill","water",{"fill-color":"#c6dfea"}),
     layer("rivers","line","waterway",{"line-color":"#c6dfea","line-width":["interpolate",["linear"],["zoom"],8,0.6,18,4]},{minzoom:9}),
     layer("boundaries","line","boundary",{"line-color":"#c6cbc7","line-width":0.8,"line-dasharray":[3,3]},{filter:["<=",["get","admin_level"],6]}),
     layer("local-road-outline","line","transportation",{"line-color":"#e0e2dd","line-width":["interpolate",["linear"],["zoom"],11,1.15,14,2.2,18,7.8]},{filter:small,minzoom:12,layout:{"line-join":"round","line-cap":"round"}}),
     layer("local-road","line","transportation",{"line-color":"#ffffff","line-width":localWidth},{filter:small,minzoom:12,layout:{"line-join":"round","line-cap":"round"}}),
     layer("main-road-outline","line","transportation",{"line-color":"#d8dad4","line-width":["interpolate",["linear"],["zoom"],6,1.5,10,2,14,5,18,16.2]},{filter:major,layout:{"line-join":"round","line-cap":"round"}}),
     layer("main-road","line","transportation",{"line-color":"#ffffff","line-width":roadWidth},{filter:major,layout:{"line-join":"round","line-cap":"round"}}),
     layer("rail","line","transportation",{"line-color":"#aeb9bb","line-width":["interpolate",["linear"],["zoom"],9,0.6,18,2.2],"line-dasharray":[3,3]},{filter:classes("rail","transit"),minzoom:10}),
     layer("major-place-name","symbol","place",{"text-color":"#657477","text-halo-color":"#f8f9f6","text-halo-width":1.3},{minzoom:7,filter:classes("city","town"),layout:{"text-field":["coalesce",["get","name:ja"],["get","name"],""],"text-font":["Noto Sans Regular"],"text-size":["interpolate",["linear"],["zoom"],7,11,15,15],"text-max-width":9,"text-padding":14}}),
     layer("district-name","symbol","place",{"text-color":"#819092","text-halo-color":"#f8f9f6","text-halo-width":1.1},{minzoom:13,filter:classes("suburb","village","quarter"),layout:{"text-field":["coalesce",["get","name:ja"],["get","name"],""],"text-font":["Noto Sans Regular"],"text-size":11,"text-padding":18,"text-max-width":8}})
   ]
 };
 function create(){
   if(!window.maplibregl||typeof window.L?.maplibreGL!=="function")throw Error("vector map unavailable");
   // Use Leaflet as the interaction/marker layer. MapLibre only renders the basemap.
   const base=L.maplibreGL({style:JSON.parse(JSON.stringify(style)),pane:"tilePane",interactive:false,localIdeographFontFamily:"sans-serif",renderWorldCopies:false,attributionControl:false});
   // Leaflet reads getAttribution() on layeradd/layerremove. The bridge's
   // attribution option alone does not reliably implement that method.
   base.getAttribution=()=>attribution;
   return base;
 }
 window.MediscopeSimpleMap=Object.freeze({style,create,attribution});
})();
