import {positiveUsdPosition, type PositionValues} from './positionMetrics'

type Position = PositionValues & {
  account_id:string; security_id:string; ticker:string|null; name:string; asset:string
}
export type FlowNode = {
  name:string; label:string; asset:string; rows:Position[]; amount:number; y:number; width:number
}
const sum = (rows:Position[])=>rows.reduce((n,p)=>n+p.value_minor!,0)

function node(name:string,rows:Position[],asset='',label=name):FlowNode {
  return {name,label,rows,asset,amount:sum(rows),y:0,width:0}
}

function grouped(rows:Position[],key:(row:Position)=>string) {
  const groups=new Map<string,Position[]>()
  for(const row of rows) {
    const id=key(row)
    const group=groups.get(id)
    if(group) group.push(row)
    else groups.set(id,[row])
  }
  return [...groups.values()].sort((a,b)=>sum(b)-sum(a))
}

// Each stage partitions the same positions. Stack each link at both ends in
// opposite-column order so that ribbons never overlap inside a node.
function join(left:FlowNode[],right:FlowNode[],scale:number) {
  const offsets = new Map([...left,...right].map(n=>[n,n.y-n.width/2]))
  const target = new Map<Position,FlowNode>()
  for(const n of right) for(const row of n.rows) target.set(row,n)
  return left.flatMap(a=>{
    const parts = new Map<FlowNode,Position[]>()
    for(const row of a.rows) {
      const b=target.get(row)!
      const part=parts.get(b)
      if(part) part.push(row)
      else parts.set(b,[row])
    }
    return right.flatMap(b=>{
      const rows=parts.get(b)
      if(!rows) return []
      const amount=sum(rows), width=amount*scale
      const start=offsets.get(a)!,end=offsets.get(b)!
      offsets.set(a,start+width)
      offsets.set(b,end+width)
      return [{a,b,rows,amount,width,start,end}]
    })
  })
}

export function portfolioFlow(accounts:{id:string;name:string}[],positions:Position[],detail:boolean,showAll:boolean) {
  const owners=accounts.map(a=>node(a.name,positions.filter(p=>p.account_id===a.id && positiveUsdPosition(p))))
    .filter(a=>a.amount>0)
  const rows=owners.flatMap(a=>a.rows)
  const total=sum(rows)
  const assets=grouped(rows,p=>p.asset).map(list=>node(list[0].asset,list,list[0].asset))
  let more=false
  const securities=detail?assets.flatMap(asset=>{
    const groups=grouped(asset.rows,p=>p.security_id)
    const limit=!showAll && groups.length>4 ? 3 : groups.length
    const nodes=groups.slice(0,limit).map(list=>{
      const p=list[0]
      return node(p.name,list,asset.name,p.ticker || p.name)
    })
    if(limit<groups.length){
      more=true
      nodes.push(node('Other holdings ('+(groups.length-limit)+')',groups.slice(limit).flat(),asset.name))
    }
    return nodes
  }):[]
  const columns=detail?[owners,assets,securities]:[owners,assets]
  const scale=170/(total||1)
  const slot=(n:FlowNode)=>Math.max(76,n.amount*scale+14)
  const sizes=columns.map(col=>col.reduce((h,n)=>h+slot(n),0))
  const height=Math.max(230,...sizes)
  columns.forEach((col,i)=>{
    let top=(height-sizes[i])/2
    for(const n of col) {
      n.y=top+slot(n)/2
      n.width=n.amount*scale
      top+=slot(n)
    }
  })
  const links=columns.slice(1).map((col,i)=>join(columns[i],col,scale))
  return {owners,assets,securities,links,height,total,more}
}
