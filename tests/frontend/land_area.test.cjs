const assert = require("node:assert/strict");
global.window = {};
require("../../frontend/land-area-policy.js");
const p = window.KhetLandArea;
for (const [value,unit,known,area,error] of [
  ["2","ha",null,2,null], ["1.25","acre",null,0.5058575,null],
  ["0.101","ha",null,0.101,null], ["0.062","ha",null,null,"range"],
  ["0","ha",null,null,"range"], ["","ha",null,null,"range"],
  ["-1","ha",null,null,"range"], ["101","ha",null,null,"range"],
  ["2","bigha_pucca","",null,"local"], ["2","bigha_kuccha","",null,"local"],
  ["2","bigha","",null,"local"], ["2","bigha_kuccha","0.32",0.32,null],
  ["2","bigha_pucca","0.062",null,"range"], ["","bigha","0.32",null,"range"]
]) assert.deepEqual(p.normalize(value,unit,known),{area,error}, `${value} ${unit}`);
console.log("14 web policy cases passed");
