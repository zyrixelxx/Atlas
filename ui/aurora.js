// A moving shell of latitude curves, with light concentrated along its silhouette.
Avatar.prototype.drawAurora=function(g,cx,cy,R,L,A,B){
  g.clearRect(0,0,this.w,this.h);
  const time=this.t, phase=this.rot, wave=Math.min(1,L), r=R*(.79+.05*wave);
  const light=this.rgba(A,.85), shade=this.rgba(B,.68);
  g.save();g.translate(cx,cy);
  const glow=g.createRadialGradient(0,0,0,0,0,1.38*r);
  glow.addColorStop(0,this.rgba(B,.04));glow.addColorStop(.56,this.rgba(B,.22));
  glow.addColorStop(.72,this.rgba(A,.12));glow.addColorStop(1,this.rgba(B,0));
  g.fillStyle=glow;g.fillRect(-r*1.4,-r*1.4,r*2.8,r*2.8);
  g.globalCompositeOperation='lighter';
  for(const p of this.parts){
    const a=p.a+time*p.s*.23, rho=r*(p.r+.13+.045*Math.cos(time+p.p));
    g.fillStyle=this.rgba(A,.31+.22*Math.sin(time+p.p));
    g.beginPath();g.arc(Math.cos(a)*rho,Math.sin(a)*rho,p.z*.57,0,Math.PI*2);g.fill();
  }
  const paint=g.createLinearGradient(-r*.55,-r*.8,r*.65,r*.9);
  paint.addColorStop(0,light);paint.addColorStop(.27,shade);paint.addColorStop(.53,light);
  paint.addColorStop(.78,this.rgba(B,.94));paint.addColorStop(1,light);
  g.strokeStyle=paint;
  const count=this.mini?21:64, steps=this.mini?64:152;
  g.rotate(-.45+.2*Math.sin(phase));
  for(let i=0;i<=count;i++){
    const v=i/count, angle=2*Math.PI*v, s=Math.sin(angle+phase), c=Math.cos(angle+phase);
    g.globalAlpha=.14+.20*Math.pow(Math.abs(s),6);
    g.lineWidth=(this.mini ? .46 : .84)+.4*wave;
    g.beginPath();
    for(let j=0;j<steps;j++){
      const a=j/steps*2*Math.PI;
      const d=.85+(.12+.07*wave)*Math.sin(3*a+phase+c*1.6)+.045*Math.cos(5*a-time*.6+angle);
      const x=Math.cos(a)*d;
      const y=Math.sin(a)*d*(.66+.31*s)+.24*Math.sin(2*a+angle+phase)*c;
      g.lineTo(x*r,y*r);
    }
    g.closePath();g.stroke();
  }
  g.restore();
};
