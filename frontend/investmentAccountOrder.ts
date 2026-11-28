type NamedAccount = {id:string;name:string}
export function readInvestmentOrder(value:string|null):string[] {
  try {
    const parsed:unknown=JSON.parse(value??'null')
    return Array.isArray(parsed)?[...new Set(parsed.filter((id):id is string=>typeof id==='string'))]:[]
  } catch {return []}
}
export function orderInvestmentAccounts<T extends NamedAccount>(accounts:T[],saved:string[]):T[] {
  const rank=new Map(saved.map((id,index)=>[id,index]))
  return [...accounts].sort((a,b)=>{
    const ar=rank.get(a.id),br=rank.get(b.id)
    if(ar!==undefined||br!==undefined)return (ar??Infinity)-(br??Infinity)
    return Number(/robinhood/i.test(b.name))-Number(/robinhood/i.test(a.name))||a.name.localeCompare(b.name)||a.id.localeCompare(b.id)
  })
}
export function moveInvestmentAccount(ids:string[],id:string,offset:-1|1) {
  const result=[...ids],index=result.indexOf(id),target=index+offset
  if(index>=0&&target>=0&&target<result.length)[result[index],result[target]]=[result[target],result[index]]
  return result
}
