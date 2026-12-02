// 2026-12-02 - Smart Voca - 암기 카드 한 장씩 따라 쓰기 (VOCA-FR-012, ADR-030. 웹 web/src/ui/TodayWordScreen.tsx 와 같은 흐름)
// 파일 위치: server/static/study.js
// 서버와 주고받지 않는다 (fetch 없음). 따라 쓴 상태는 저장하지 않고, 완료는 study.html 의 폼 POST 가 한다.
// 규칙: 빈칸 2개, 첫 칸이 맞아야 둘째 칸이 열린다. 대소문자·앞뒤 공백 무시. 둘 다 맞으면 잠시 뒤 다음 카드.
// 2026-12-02 (ADR-031): 예문 빈칸 모드. 1회차 예문을 맞히면 잠깐 쉬었다가 2회차 예문(.study-round)을 아래에 보여 준다.
//   각 칸의 정답은 input 의 data-answer (예문 모드는 예문 속 모양 그대로, 예: happened).
// JS 가 없으면 이 파일이 아무것도 하지 않아 카드 목록 + 뜻 보기 + 완료 버튼이 그대로 보인다.
(() => {
  const deck = document.getElementById('study-deck')
  if (!deck) return
  const cards = Array.from(deck.querySelectorAll('.study-card'))
  const complete = document.getElementById('study-complete')
  const progress = document.querySelector('.study-progress')
  const NEXT_CARD_DELAY_MS = 700   // 완료 표시를 잠깐 보여 준 뒤 넘어간다 (웹과 같음)
  const NEXT_ROUND_DELAY_MS = 1000 // 예문 1회차를 맞힌 뒤 뜸을 들였다가 2회차 예문을 낸다 (ADR-031)
  let doneCount = 0

  // 서버 채점(normalize_answer)과 같게: 앞뒤 공백 제거, 안쪽 공백 한 칸, 소문자
  const normalize = (text) => text.trim().split(/\s+/).join(' ').toLowerCase()

  // 칸 하나의 상태. 정답 길이에 닿기 전에는 틀렸다고 하지 않는다 (쓰는 도중 빨간색은 방해가 된다)
  function judge(input, answer) {
    const typed = normalize(input)
    if (typed === '') return 'empty'
    if (typed === normalize(answer)) return 'correct'
    return typed.length < normalize(answer).length ? 'typing' : 'wrong'
  }

  function updateProgress() {
    const percent = (doneCount / cards.length) * 100
    progress.querySelector('.study-progress-fill').style.width = `${percent}%`
    progress.querySelector('.study-progress-track').setAttribute('aria-valuenow', String(doneCount))
    progress.querySelector('.study-progress-done').textContent = String(doneCount)
  }

  function show(index) {
    cards.forEach((card, i) => { card.hidden = i !== index })
    cards[index].querySelector('.study-input').focus()
  }

  // 모든 카드를 끝내면 카드를 숨기고 오늘 단어 목록과 완료 버튼을 보여 준다
  function finish() {
    deck.hidden = true
    complete.querySelector('.study-done').hidden = false
    complete.querySelector('.study-complete-text').textContent =
      '완료를 누르면 이 카드들이 암기 기록에 남고 다음 일차로 넘어갑니다.'
    complete.hidden = false
    complete.querySelector('button').focus()
  }

  // 칸 하나에 판정 표시(테두리 색, ✓/✗)를 붙인다
  function mark(input, state) {
    input.classList.remove('state-correct', 'state-wrong')
    if (state === 'correct' || state === 'wrong') input.classList.add(`state-${state}`)
    input.setAttribute('aria-invalid', String(state === 'wrong'))
    input.nextElementSibling.textContent = state === 'correct' ? '✓' : state === 'wrong' ? '✗' : ''
  }

  function setupCard(card, index) {
    const inputs = Array.from(card.querySelectorAll('.study-input'))
    const status = card.querySelector('.study-status')
    const typeBox = card.querySelector('.study-type')
    let current = 0   // 지금 쓰는 칸. 앞 칸이 맞아야 다음 칸으로 간다

    // 따라 쓰기에서는 뜻을 처음부터 보여 준다 (웹과 같음). 뜻 보기 버튼은 숨긴다
    const details = card.querySelector('.study-answer')
    details.open = true
    details.querySelector('summary').hidden = true
    // 예문 모드에서는 빈칸 예문이 아래에 나오므로 위의 완성된 예문은 숨긴다 (정답이 미리 보이지 않게)
    if (typeBox.classList.contains('study-type-example')) {
      details.querySelectorAll('.study-example, .study-example-ko').forEach((each) => { each.hidden = true })
    }
    typeBox.hidden = false

    function finishCard() {
      card.classList.add('is-done')
      status.textContent = index + 1 < cards.length ? '학습 완료! 다음 카드로 넘어갑니다' : '학습 완료!'
      doneCount += 1
      updateProgress()
      setTimeout(() => (index + 1 < cards.length ? show(index + 1) : finish()), NEXT_CARD_DELAY_MS)
    }

    function openNext() {
      const next = inputs[current]
      const round = next.closest('.study-round')
      const reveal = () => {
        if (round) round.hidden = false
        status.textContent = ''
        next.disabled = false
        next.focus()
      }
      if (round && round.hidden) {
        status.textContent = '좋아요! 같은 예문을 한 번 더 써 보세요'
        setTimeout(reveal, NEXT_ROUND_DELAY_MS)
      } else {
        reveal()
      }
    }

    inputs.forEach((input, i) => {
      input.disabled = i > 0
      input.addEventListener('input', () => {
        if (i !== current) return
        const state = judge(input.value, input.dataset.answer)
        mark(input, state)
        if (state !== 'correct') {
          status.textContent = state === 'wrong' ? '철자를 다시 확인해 보세요' : ''
          return
        }
        input.disabled = true
        current += 1
        if (current < inputs.length) openNext()
        else finishCard()
      })
    })
  }

  cards.forEach(setupCard)
  progress.hidden = false
  complete.hidden = true
  updateProgress()
  show(0)
})()
