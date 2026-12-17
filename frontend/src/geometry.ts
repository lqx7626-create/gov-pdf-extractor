export type Span={ocr_score?:number|null;id:number;text:string;font:string;size:number;flags:number;bbox:number[];block_no:number;line_no:number}
export type Box=number[]
export type Picked={bbox:Box;span_ids:number[]}
export const clamp=(n:number,max=1)=>Math.max(0,Math.min(n,max))
export function style([a,b,c,d]:Box){
  return {left:a*100+'%',top:b*100+'%',width:(c-a)*100+'%',height:(d-b)*100+'%'}
}
export function hit([a,b,c,d]:Box,[x,y,z,w]:Box){
  const overlap=Math.max(0,Math.min(c,z)-Math.max(a,x))*Math.max(0,Math.min(d,w)-Math.max(b,y))
  return overlap>=0.5*(z-x)*(w-y) ||
    (a<=(x+z)/2 && (x+z)/2<=c && b<=(y+w)/2 && (y+w)/2<=d)
}
export function union(rows:Span[]){
  return rows.reduce(([a,b,c,d],{bbox:[x,y,z,w]})=>
    [Math.min(a,x),Math.min(b,y),Math.max(c,z),Math.max(d,w)],[1,1,0,0])
}
export function preview(rows:Span[]){
  return rows.map((r,i)=> (i && (r.line_no!==rows[i-1].line_no || r.block_no!==rows[i-1].block_no)?'\n':'')+r.text).join('')
}
