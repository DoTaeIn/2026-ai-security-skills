(() => {
  'use strict';
  const $=id=>document.getElementById(id);
  const zones={crude:'원유 저장·이송',preheat:'예열·탈염',heating:'원유 가열',distillation:'상압증류',product:'유분 저장·이송',control:'제어실'};
  const labels={benign:'정상',bruteforce:'무차별 대입',ddos:'분산 서비스 거부',dos:'서비스 거부',malware:'악성코드',mitm:'중간자',recon:'정찰',web:'웹 계열'};
  const verdict={NORMAL:'정상 통과',CAUTION:'주의 · 모의 임시 격리',ATTACK:'긴급 · 모의 차단'};
  const reasons={B_NORMAL:'B 점수가 0.15 미만이어서 정상으로 통과했습니다.',B_ATTACK:'B 점수가 0.38 이상이어서 즉시 긴급 경보를 냈습니다. M이 같은 행의 유형을 평가했습니다.',M_PROMOTED:'B 경계 구간에서 M이 강한 공격 근거를 찾아 긴급 경보로 올렸습니다.',M_REVIEW:'M의 정상 복귀와 공격 승격 기준 모두에 미달해 관제 검토로 보냈습니다.',M_CLEARED:'B 경계 구간을 M이 다시 보고 정상으로 통과시켰습니다.'};
  const metrics=[['원유 탱크 액위','%',2,64,66],['가열로 출구 온도','°C',1,321,327],['증류탑 압력','bar',3,1.38,1.52],['제품 이송 유량','m³/h',1,91,101]];
  const pins={}, checked=new Set();
  let scene, series, frames=[],t=0,timer=null,area='crude',showTruth=false;
  const synthetic=Boolean(window.DS_SYNTHETIC);
  if(synthetic) $('key').textContent='시연 설정 보기';
  const switchLink=$('sampleSwitch');
  if(synthetic) switchLink.textContent='시험 기록 열기';
  const opts=$('scenario');
  DS_CASES.forEach((s,i)=>opts.add(new Option((i+1)+'. '+s.title,i)));
  for(const [i,[key,label]] of Object.entries(zones).entries()){
    const pin=document.createElement('button');pin.className='pin';pin.title=label;pin.setAttribute('aria-label',label);
    pin.textContent=i+1;pin.onclick=()=>{area=key;paint();};$('pins').append(pin);pins[key]=pin;
  }
  const renderer=createRefinery($('plant'),(targets,w,h)=>{
    for(const [key,target] of Object.entries(targets)){
      const pin=pins[key], [x,y]=target.point;
      pin.style.left=Math.max(15,Math.min(w-15,x))+'px';pin.style.top=Math.max(24,Math.min(h-4,y))+'px';
    }
  },{continuous:true});
  for(const [id,action] of [['rotate','rotate'],['zoomIn','zoomIn'],['zoomOut','zoomOut'],['resetCam','reset']]) $(id).onclick=renderer[action];
  for(const [i,m] of metrics.entries()){
    const box=document.createElement('div');box.className='plot';
    box.innerHTML='<small>'+m[0]+'</small><strong></strong><canvas aria-label="'+m[0]+' 시간 추세"></canvas><span class="axis">'+m[3]+'–'+m[4]+' '+m[1]+' · 기록 경과(초)</span>';
    $('plots').append(box);
  }
  function charts(){
    [...$('plots').children].forEach((el,i)=>{
      const m=metrics[i],values=series[i],c=el.querySelector('canvas');
      el.querySelector('strong').textContent=values[t].toFixed(m[2])+' '+m[1];
      const w=c.clientWidth,h=c.clientHeight;
      if(!w||!h)return;
      const ratio=Math.min(2,devicePixelRatio);c.width=w*ratio;c.height=h*ratio;
      const ctx=c.getContext('2d');ctx.scale(ratio,ratio);
      const x=j=>2+j*(w-4)/scene.duration,y=v=>4+(1-(v-m[3])/(m[4]-m[3]))*(h-8);
      ctx.strokeStyle='#dbe7e5';ctx.lineWidth=1;
      for(const pct of [.2,.5,.8]){ctx.beginPath();ctx.moveTo(0,h*pct);ctx.lineTo(w,h*pct);ctx.stroke();}
      ctx.beginPath();ctx.strokeStyle='#148376';ctx.lineWidth=2.3;
      for(let j=0;j<=t;j++){if(!j)ctx.moveTo(x(j),y(values[j]));else ctx.lineTo(x(j),y(values[j]));}ctx.stroke();
      ctx.fillStyle='#096861';ctx.beginPath();ctx.arc(x(t),y(values[t]),3,0,2*Math.PI);ctx.fill();
    });
  }
  function paint(){
    const past=frames.filter(f=>f.row.t<=t),last=past.at(-1),v=last?.out,logs=past.filter(f=>f.out.verdict!=='NORMAL');
    $('clock').textContent=t+' / '+scene.duration+'초';$('seek').value=t;
    $('zoneInfo').textContent='선택 구역 · '+zones[area];
    for(const [id,p] of Object.entries(pins)){
      p.dataset.selected=id===area;p.className='pin'+(id===scene.zone?(v?.verdict==='ATTACK'?' alarm':v?.verdict==='CAUTION'?' hold':''):'');
    }
    $('interval').textContent=last?'구간 '+(last.row.t-scene.k)+'–'+last.row.t+'초':'첫 '+scene.k+'초 집계 대기';
    $('verdict').dataset.v=v?.verdict||'';$('verdict').textContent=v?verdict[v.verdict]:'통신 구간 수집 중';
    const details=[['관측 위치',zones[scene.zone]],['관측 규격',scene.k+'초'],['이진 모델',v?'B'+scene.k+' · '+v.b.toFixed(3):'대기'],
      ['다중 모델',v?(v.m?'M'+scene.k+' · 정상 점수 '+v.benign.toFixed(3):'호출 생략'):'대기'],
      ['표시 유형',v?.name?labels[v.name]:v?.verdict==='ATTACK'?'유형 불확실':'—'],
      ['참고 후보',v?.candidate?labels[v.candidate]:'—']];
    $('fields').innerHTML=details.map(([k,val])=>'<dt>'+k+'</dt><dd>'+val+'</dd>').join('');
    $('reason').textContent=last?reasons[v.reason]+(synthetic?' 합성 행 ':' 원본 행 ')+last.row.row.toLocaleString()+'.':'완성된 행이 도착하면 길이에 맞는 B 모델을 실행합니다.';
    $('truth').textContent=showTruth?(synthetic?'시연 설정 · ':'시험 정답 · ')+labels[scene.truth]+(last?' / '+(scene.truth==='benign'?(v.verdict==='NORMAL'?'정상 통과':v.verdict==='ATTACK'?'긴급 오경보':'정상 검토'):(v.verdict==='ATTACK'?'공격 탐지':v.verdict==='CAUTION'?'주의로 포착':'통과한 공격')):''):'';
    $('noticeCount').textContent=logs.length+'건 · 미확인 '+logs.filter(f=>!checked.has(f.row.row)).length;
    const feed=$('feed');feed.replaceChildren();
    if(!logs.length){const d=document.createElement('div');d.className='empty';d.textContent='현재 시각까지 도착한 관제 통지가 없습니다.';feed.append(d);}
    for(const f of logs.reverse()){
      const div=document.createElement('div');div.className='notice';
      div.innerHTML='<time>'+f.row.t+'초</time><b>'+verdict[f.out.verdict]+'</b><span>'+zones[scene.zone]+'</span>';
      const button=document.createElement('button');button.disabled=checked.has(f.row.row);button.textContent=button.disabled?'확인됨':'확인';
      button.onclick=()=>{checked.add(f.row.row);paint();};div.append(button);feed.append(div);
    }
    charts();
  }
  function stop(){clearInterval(timer);timer=null;$('play').textContent='재생';}
  function play(){stop();if(t>=scene.duration)t=0;$('play').textContent='일시정지';paint();
    timer=setInterval(()=>{t++;paint();if(t>=scene.duration)stop();},1000/Number($('speed').value));}
  function load(i){switchLink.href='?case='+(Number(i)+1)+(synthetic?'':'&sample=synthetic');stop();scene=DS_CASES[i];area=scene.zone;t=0;checked.clear();
    frames=scene.events.map(row=>({row,out:DS_ENGINE.infer(row)}));series=DS_ENGINE.processSeries(scene);
    $('seek').max=scene.duration;$('caption').textContent=scene.caption+(synthetic?' 통신과 공정 지표 모두 합성 시연값입니다.':' 통신은 시험 행 재생, 물리 지표는 별도로 만든 모의값입니다.');paint();}
  opts.onchange=()=>load(+opts.value);$('play').onclick=()=>timer?stop():play();
  $('seek').oninput=()=>{stop();t=+$('seek').value;paint();};$('restart').onclick=()=>load(+opts.value);
  $('speed').onchange=()=>{if(timer)play();};$('key').onclick=()=>{showTruth=!showTruth;$('key').setAttribute('aria-pressed',showTruth);$('key').textContent=(synthetic?'시연 설정':'시험 정답')+(showTruth?' 숨기기':' 보기');paint();};
  new ResizeObserver(()=>{if(scene)charts();}).observe($('plots'));
  const initial=Math.max(0,Math.min(9,(Number(new URLSearchParams(location.search).get('case'))||1)-1));
  opts.value=initial;load(initial);
})();
