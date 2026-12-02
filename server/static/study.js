// 2026-12-02 - Smart Voca - 암기 카드 한 장씩 따라 쓰기 (VOCA-FR-012, ADR-030. 웹 web/src/ui/TodayWordScreen.tsx 와 같은 흐름)
// 파일 위치: server/static/study.js
// 서버와 주고받지 않는다 (fetch 없음). 따라 쓴 상태는 저장하지 않고, 완료는 study.html 의 폼 POST 가 한다.
// 규칙: 빈칸 2개, 첫 칸이 맞아야 둘째 칸이 열린다. 대소문자·앞뒤 공백 무시. 둘 다 맞으면 잠시 뒤 다음 카드.
// JS 가 없으면 이 파일이 아무것도 하지 않아 카드 목록 + 뜻 보기 + 완료 버튼이 그대로 보인다.
(() => {
  const deck = document.getElementById('study-deck')
  if (!deck) return
  const cards = Array.from(deck.querySelectorAll('.study-card'))
  const complete = document.getElementById('study-complete')
  const progress = document.querySelector('.study-progress')
  const NEXT_CARD_DELAY_MS = 700   // 완료 표시를 잠깐 보여 준 뒤 넘어간다 (웹과 같음)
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

  function setupCard(card, index) {
    const answer = card.dataset.word
    const inputs = Array.from(card.querySelectorAll('.study-input'))
    const status = card.querySelector('.study-status')
    let completed = false

    // 따라 쓰기에서는 뜻을 처음부터 보여 준다 (웹과 같음). 뜻 보기 버튼은 숨긴다
    const details = card.querySelector('.study-answer')
    details.open = true
    details.querySelector('summary').hidden = true
    card.querySelector('.study-type').hidden = false

    inputs.forEach((input, i) => {
      input.disabled = i > 0
      input.addEventListener('input', () => {
        if (completed) return
        const states = inputs.map((each) => judge(each.value, answer))
        inputs.forEach((each, j) => {
          each.classList.remove('state-correct', 'state-wrong')
          if (states[j] === 'correct' || states[j] === 'wrong') each.classList.add(`state-${states[j]}`)
          each.setAttribute('aria-invalid', String(states[j] === 'wrong'))
          each.nextElementSibling.textContent = states[j] === 'correct' ? '✓' : states[j] === 'wrong' ? '✗' : ''
          // 앞 칸이 모두 맞아야 이 칸을 쓸 수 있다
          each.disabled = !states.slice(0, j).every((state) => state === 'correct')
        })
        const next = inputs[i + 1]
        if (states[i] === 'correct' && next && next.disabled === false && states[i + 1] !== 'correct') next.focus()
        if (states.every((state) => state === 'correct')) {
          completed = true
          inputs.forEach((each) => { each.disabled = true })
          card.classList.add('is-done')
          status.textContent = index + 1 < cards.length ? '학습 완료! 다음 카드로 넘어갑니다' : '학습 완료!'
          doneCount += 1
          updateProgress()
          setTimeout(() => (index + 1 < cards.length ? show(index + 1) : finish()), NEXT_CARD_DELAY_MS)
        } else {
          status.textContent = states.includes('wrong') ? '철자를 다시 확인해 보세요' : ''
        }
      })
    })
  }

  cards.forEach(setupCard)
  progress.hidden = false
  complete.hidden = true
  updateProgress()
  show(0)
})()
