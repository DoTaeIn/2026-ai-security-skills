// Portable browser inference on closed windows. Model order and medians come from sklearn.
(() => {
  const attacks=['bruteforce','ddos','dos','malware','mitm','recon','web'];
  function predict(model,x) {
    let i=0;
    while(model.nodes[i].length===4) {
      const [feature,threshold,left,right]=model.nodes[i];
      const value=Math.fround(Number.isFinite(x[feature])?x[feature]:model.medians[feature]);
      i=value<=threshold?left:right;
    }
    return Object.fromEntries(model.classes.map((c,n)=>[c,model.nodes[i][n]]));
  }
  function infer(row, onPrimary) {
    const k=(Date.parse(row.end)-Date.parse(row.start))/1000;
    if(!Number.isInteger(k)||k<1||k>10) throw Error('지원하지 않는 관측 길이');
    const b=predict(DS_TREES['B'+k],row.x).attack;
    const out={k,b,m:false,verdict:'NORMAL',reason:'B_NORMAL',name:'',candidate:''};
    if(b<0.15) return out;
    if(b>=0.38 && onPrimary) onPrimary(row);
    const p=predict(DS_TREES['M'+k],row.x);
    const ranks=[...attacks].sort((a,b)=>p[b]-p[a]);
    const peak=p[ranks[0]],gap=peak-p[ranks[1]];
    Object.assign(out,{m:true,benign:p.benign,peak,gap});
    if(b>=.38) Object.assign(out,{verdict:'ATTACK',reason:'B_ATTACK',name:peak>=.45&&gap>=.15?ranks[0]:''});
    else if(p.benign>=.60 && peak<.65) out.reason='M_CLEARED';
    else if(peak>=.65 && p.benign<.30) Object.assign(out,{verdict:'ATTACK',reason:'M_PROMOTED',name:ranks[0]});
    else Object.assign(out,{verdict:'CAUTION',reason:'M_REVIEW'});
    if(out.verdict!=='NORMAL'&&peak>0) out.candidate=ranks[0];
    return out;
  }
  // Illustrative process trends at one second intervals. All model inputs stay in row.x.
  function processSeries(scene) {
    let level=65,temperature=324,pressure=1.45,rate=96;
    const series=[[level],[temperature],[pressure],[rate]];
    for(let t=1;t<=scene.duration;t++){
      const load=Math.sin(t/8+scene.k*.7), inflow=96+3.4*load;
      rate+=.19*((96+4*Math.sin(t/10+scene.k))-rate);
      level+=(inflow-rate)*.008;
      temperature+=.14*((324+2.5*load+.21*(rate-96))-temperature);
      pressure+=.16*((1.45+.013*(temperature-324)+.018*load)-pressure);
      [level,temperature,pressure,rate].forEach((v,i)=>series[i].push(v));
    }
    return series;
  }
  window.DS_ENGINE={infer,processSeries};
})();
