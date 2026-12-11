// Presentation-only synthetic inputs. No dataset rows, timestamps, device identifiers or source row keys.
// Examples are chosen by model output to illustrate each workflow. They cannot measure accuracy.
(() => {
  if(window.DS_CASES && new URLSearchParams(location.search).get('sample') !== 'synthetic') return;
  window.DS_SYNTHETIC=true;
  let seed=17291;
  const random=()=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed/4294967296;};
  const scenes=[
    ['반복 검토 연습','benign','crude','주의가 연속 발생하는 구간의 검토량을 확인합니다.'],
    ['분산 서비스 거부 연습','ddos','control','긴급 경보와 추정 유형을 비교합니다.'],
    ['정상 이송 연습','benign','product','통신이 통과하는 동안의 공정 추세를 관찰합니다.'],
    ['정찰 통신 연습','recon','preheat','최초 통지 시점을 확인합니다.'],
    ['서비스 거부 연습','dos','heating','보안 통지와 모의 온도를 함께 읽습니다.'],
    ['중간자 통신 연습','mitm','distillation','이진 점수와 M 재검토를 확인합니다.'],
    ['무차별 대입 연습','bruteforce','control','7초 행이 끝나면 B7을 호출합니다.'],
    ['악성코드 통신 연습','malware','product','창의 시작과 종료를 확인합니다.'],
    ['불필요한 긴급 경보 연습','benign','preheat','정상으로 설정한 사례에서 긴급 통지를 살펴봅니다.'],
    ['웹 계열 통신 연습','web','crude','10초 행을 판정하는 시각을 확인합니다.']
  ];
  const stamp=sec=>new Date(Date.UTC(2000,0,1,0,0,sec)).toISOString();
  function features(k){
    if(random()<.025)return Array(31).fill(0);
    const count=Math.max(1,Math.round(2**(random()*13))),dst=Math.round(count*random());
    const min=40+Math.floor(random()*45),max=min+Math.floor(random()*1450),avg=min+random()*(max-min);
    const stats=(n,lo,hi)=>[n,lo,hi,(hi-lo)*random()*.45];
    const amp=10**(-7+random()*7), packet=stats(avg,min,max);
    const flags=Array.from({length:6},()=>Math.floor(count*random()**6));
    return [count,dst,count-dst,...packet,...flags,...stats(amp,amp*.05,amp*3),
      ...stats(Math.max(20,avg-18),20,Math.max(20,max-18)),...stats(Math.max(0,avg-50),0,Math.max(0,max-50)),
      ...Array.from({length:3},()=>Math.ceil(random()*Math.min(75,count))),...Array.from({length:3},()=>1+Math.floor(random()*5))];
  }
  window.DS_CASES=scenes.map(([title,truth,zone,caption],i)=>{
    const k=i+1,base={start:stamp(0),end:stamp(k)},quiet=[],focus=[];let fallback;
    for(let j=0;j<36000&&(quiet.length<4||focus.length<5);j++){
      const x=features(k),r=DS_ENGINE.infer({...base,x});
      if(r.verdict==='NORMAL'&&quiet.length<4)quiet.push(x);
      let target=truth==='benign'?(i===0?r.verdict==='CAUTION':i===8?r.verdict==='ATTACK':r.reason==='M_CLEARED'):(i===5?r.reason==='M_PROMOTED':r.name===truth);
      if(target&&focus.length<5)focus.push(x);
      if(!fallback&&r.verdict==='ATTACK')fallback=x;
    }
    const duration=Math.max(32,k*5),events=[];
    for(let t=k,j=0;t<=duration;t+=Math.max(1,Math.floor(k/2)),j++){
      const bag=(j%6===0||j%6===5)&&quiet.length?quiet:focus;
      const x=bag.length?bag[j%bag.length]:(fallback||features(k));
      events.push({t,start:stamp(t-k),end:stamp(t),row:'S'+k+'-'+(j+1),x});
    }
    return {title,truth,zone,caption,k,events,duration:events.at(-1).t};
  });
})();
