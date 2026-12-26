const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const root = path.resolve(__dirname, '../..');
const packs = {};
for (const lang of ['en','hi','mr','pa','bn','gu','kn','ta','te','ml']) {
  packs[lang] = JSON.parse(fs.readFileSync(path.join(root, 'frontend/locales', lang+'.json'), 'utf8'));
}
const enKeys=Object.keys(packs.en).sort();
for (const [lang, pack] of Object.entries(packs)) {
  assert.deepEqual(Object.keys(pack).sort(), enKeys, lang+' locale key parity');
  assert.ok(Object.values(pack).every(value=>typeof value==='string' && value.trim()));
  if (lang !== 'en') {
    const intentional=new Set(['baseDap','baseMop','cardDapTitle','btnWhatsapp']);
    for (const key of enKeys) if (pack[key]===packs.en[key]) assert.ok(intentional.has(key), lang+': untranslated '+key);
  }
}
function element(id, text, attrs={}) {
  return {
    id, textContent:text, isConnected:true, attrs:{...attrs}, hidden:false,
    closest(){return null}, matches(){return false},
    getAttribute(k){return this.attrs[k]||null},
    setAttribute(k,v){this.attrs[k]=v},
  };
}
const label=element('label','Ask KhetMitra');
const auth=element('control','',{placeholder:'Full Name *','aria-label':'Choose Regional Language',title:'Close'});
const title=element('title','');
const mutable=element('private','');
const text={nodeValue:'Quick Guide',isConnected:true,parentElement:label};
const privateText={nodeValue:'Sign In',isConnected:true,parentElement:mutable};
const elements=[label,auth,title,mutable];
let posted=[], delayResolver, delayed=false;
const body={
  querySelectorAll(){return elements},
  prepend(el){elements.push(el)},
};
const document={
  body, documentElement:{dataset:{}},
  getElementById(id){return elements.find(e=>e.id===id)},
  querySelector(){return null},
  createElement(){return element('','')},
  createTreeWalker(){
    let i=0;const nodes=[text,privateText];
    return {currentNode:null,nextNode(){this.currentNode=nodes[i++];return this.currentNode}};
  },
};
const window={};
function response(data){return{ok:true,json:async()=>data}}
const fetch=async (url,opts={})=>{
  if(url.startsWith('/static/locales/')) {
    const lang=url.split('/').at(-1).split('.')[0];
    return response(packs[lang]);
  }
  const data=JSON.parse(opts.body);
  posted.push(data);
  if (delayed) {
    delayed=false;
    return new Promise(resolve=>{delayResolver=()=>resolve(response({provider:'gemini_colloquial',translations:Object.fromEntries(Object.entries(data.texts).map(([k])=>[k,'STALE']))}))});
  }
  return response({provider:'offline_fallback',translations:data.texts});
};
vm.runInNewContext(fs.readFileSync(path.join(root,'frontend/i18n.js'),'utf8'),{window,document,fetch,NodeFilter:{SHOW_TEXT:4},setTimeout,Date,Promise,Map,Set,WeakSet});
const i18n=window.KhetI18n;
(async ()=>{
  // An app-populated field changed after initial capture must not be overwritten,
  // and its new value must never be included in a translation request.
  privateText.nodeValue='SYNTHETIC_PRIVATE_FIELD';
  for (const lang of ['en','hi','mr','pa','bn','gu','kn','ta','te','ml','en','hi']) {
    const revision=i18n.setLocale(lang);
    label.textContent='Ask KhetMitra';
    await i18n.translateElements({label:'Ask KhetMitra'},lang,revision);
    await i18n.localizeStatic(lang,revision,'test_static');
    assert.equal(label.textContent,packs[lang]['ui:Ask KhetMitra']);
    assert.equal(text.nodeValue,packs[lang]['ui:Quick Guide']);
    assert.equal(auth.getAttribute('aria-label'),packs[lang]['ui:Choose Regional Language']);
    assert.equal(auth.getAttribute('placeholder'),packs[lang]['ui:Full Name *']);
    assert.equal(auth.getAttribute('title'),packs[lang]['ui:Close']);
    const guide=await i18n.loadGuide({title:"ui:Quick Guide",steps:[{heading:"tutorialFpoAccess",chips:["tutorialStep","tutorialDone"],icon:"🌱"}]},lang);
    assert.equal(guide.title,packs[lang]["ui:Quick Guide"]);
    assert.equal(guide.steps[0].heading,packs[lang]["tutorialFpoAccess"]);
    assert.equal(guide.steps[0].chips[0],packs[lang]["tutorialStep"]);
    assert.equal(guide.steps[0].icon,"🌱");
    assert.equal(privateText.nodeValue,'SYNTHETIC_PRIVATE_FIELD');
  }
  assert.ok(!JSON.stringify(posted).includes('SYNTHETIC_PRIVATE_FIELD'));
  assert.equal(i18n.normalize('zz'),'en');
  // Deliberately delay an old language response, switch, then resolve it.
  delayed=true;
  const old=i18n.setLocale('mr');
  title.textContent='An untranslated application label';
  const stale=i18n.translateElements({title:'An untranslated application label'},'mr',old);
  for(let j=0;j<30 && !delayResolver;j++) await new Promise(r=>setImmediate(r));
  assert.ok(delayResolver,'old translation request started');
  const newRevision=i18n.setLocale('ta');
  title.textContent='Ask KhetMitra';
  await i18n.translateElements({title:'Ask KhetMitra'},'ta',newRevision);
  delayResolver();
  await stale;
  assert.equal(title.textContent,packs.ta['ui:Ask KhetMitra']);
  assert.equal(i18n.isCurrent('mr',old),false);
  console.log('OK: '+enKeys.length+' keys x 10 locales, 12 locale switches, accessibility labels, private-value preservation, stale response protection');
})().catch(error=>{console.error(error);process.exit(1)});
