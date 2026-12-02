// 2026-12-02 - Smart Voca - 암기 카드를 한 장씩 보여 주기 (VOCA-FR-012)
// 파일 위치: server/static/study.js
// 서버와 주고받지 않는다 (fetch 없음). 완료는 study.html 의 폼 POST 가 한다.
// 키보드: Space/Enter 뜻 보기, → 다음, ← 이전
(() => {
  const deck = document.getElementById('study-deck')
  if (!deck) return
  const cards = Array.from(deck.querySelectorAll('.study-card'))
  const nav = document.querySelector('.study-nav')
  const complete = document.getElementById('study-complete')
  let current = 0

  function show(index) {
    current = Math.max(0, Math.min(cards.length - 1, index))
    cards.forEach((card, i) => { card.hidden = i !== current })
    nav.querySelector('[data-move="-1"]').disabled = current === 0
    const last = current === cards.length - 1
    nav.querySelector('[data-move="1"]').hidden = last
    // 마지막 카드까지 와야 완료 버튼을 보여 준다
    complete.hidden = !last
  }

  nav.hidden = false
  nav.addEventListener('click', (event) => {
    const move = Number(event.target.dataset.move || 0)
    if (move) show(current + move)
  })
  document.addEventListener('keydown', (event) => {
    if (event.target.closest('input, textarea, select')) return
    if (event.key === 'ArrowRight') show(current + 1)
    else if (event.key === 'ArrowLeft') show(current - 1)
    else if (event.key === ' ' || event.key === 'Enter') {
      const answer = cards[current].querySelector('details')
      // 버튼·뜻 보기(summary)에 초점이 있으면 브라우저 기본 동작에 맡긴다 (두 번 열고 닫히지 않게)
      if (answer && !['BUTTON', 'SUMMARY'].includes(document.activeElement.tagName)) {
        event.preventDefault()
        answer.open = !answer.open
      }
    }
  })
  show(0)
})()
