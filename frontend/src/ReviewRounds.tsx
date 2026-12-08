export function ReviewRounds({completed,current,awaiting=false}:{completed:number;current?:number;awaiting?:boolean}) {
  return <ol className="study-rounds" aria-label="복습 진행 단계">{[1,2,3].map(round => {
    const done=round<=completed,active=round===current&&!done;
    return <li key={round} className={done?"is-done":active?"is-current":""} aria-current={active?"step":undefined}>
      <span>{done?"✓ ":""}{round}차<span className="study-sr-only">{done?" 완료":active?awaiting?" 완료 확인 필요":" 복습할 차례":" 예정"}</span></span>
    </li>;
  })}</ol>;
}
