// 2026-12-02 - Smart Voca - Betty 말풍선 바꾸기와 누르면 반응 대사 (Betty 설정서 §8.4)
// 파일 위치: server/static/betty.js
// 다른 화면 스크립트(study.js)는 window.Betty.say(대사, 표정) 로 Betty 에게 말을 시킨다.
// 서버와 주고받지 않는다. JS 가 없으면 서버가 그린 대사와 그림만 보인다.
(() => {
  const root = document.querySelector('.betty')
  if (!root) return
  const bubble = root.querySelector('.betty-bubble')
  const image = root.querySelector('.betty-image')
  const MOODS = ['default', 'happy', 'cheer', 'done']
  const taps = JSON.parse(root.dataset.taps || '[]')
  let lastTap = -1

  function setMood(mood) {
    if (!MOODS.includes(mood)) return
    MOODS.forEach((each) => root.classList.remove(`betty-${each}`))
    root.classList.add(`betty-${mood}`)
    // 지금 주소에서 파일 이름만 바꾼다. 주소를 새로 조립하지 않으므로 학교 서버 하위 경로가 그대로 유지된다 (R-04)
    image.src = image.src.replace(/betty_[a-z]+\.webp/, `betty_${mood}.webp`)
  }

  // 같은 대사를 연달아 시키면(입력할 때마다 오답 등) 말풍선이 다시 튀지 않게 그대로 둔다
  function say(message, mood) {
    if (bubble.textContent === message && (!mood || root.classList.contains(`betty-${mood}`))) return
    if (mood) setMood(mood)
    bubble.textContent = message
    root.classList.remove('is-talking')
    void root.offsetWidth   // 애니메이션을 처음부터 다시 돌리기 위한 리플로
    root.classList.add('is-talking')
  }

  // 누를 때마다 반응 대사 하나. 무작위로 고르되 바로 앞 대사와 같으면 다음 것으로
  const button = root.querySelector('.betty-button')
  if (button && taps.length) {
    button.addEventListener('click', () => {
      let index = Math.floor(Math.random() * taps.length)
      if (taps.length > 1 && index === lastTap) index = (index + 1) % taps.length
      lastTap = index
      say(taps[index].message, taps[index].mood)
    })
  }

  window.Betty = { say }
})()
