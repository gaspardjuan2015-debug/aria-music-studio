// Hold metadata until a newer stem play arrives, using the real UI handlers.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync('web/app.js','utf8');
const switchFunction=source.match(/function switchTrack\(kind\)\{[^\n]+/)[0];
const exclusiveHandler=source.slice(source.indexOf("document.addEventListener('play'"),source.indexOf('function clearStems()'));
let listener,plays=0;
const ui={setAttribute(){},classList:{toggle(){}}};
const main={tagName:'AUDIO',paused:false,currentTime:2,duration:8,pause(){this.paused=true},play(){plays++;this.paused=false;return Promise.resolve()}};
const stem={tagName:'AUDIO',pause(){}};
const context={audio:main,currentJob:{ab_available:true,semitones:2},jobId:'test',peaks:[],track:'',
  document:{addEventListener(_,fn){listener=fn},querySelectorAll(sel){return sel==='audio'?[main,stem]:[]}},
  $:()=>ui,drawWave(){},updateDownloadButton(){},fmt:String,signed:String,labels:{direct:'A',remixed:'B'},getLabels:()=>({direct:'A',remixed:'B'}),t:k=>k,toast(){}};
vm.createContext(context);vm.runInContext('let playbackChoice=0;'+switchFunction+'\n'+exclusiveHandler,context);
vm.runInContext("switchTrack('direct')",context);
listener({target:stem});main.onloadedmetadata();assert.equal(plays,0);assert.equal(main.paused,true);
main.paused=false;vm.runInContext("switchTrack('remixed')",context);main.onloadedmetadata();assert.equal(plays,1);
console.log('PASS: stale metadata cannot resume main; current A/B choice still resumes');
