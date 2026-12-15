const stage = document.querySelector('.stage');
const chapters = [...document.querySelectorAll('.story article')];
const controls = [...document.querySelectorAll('.controls a')];
function showChapter() {
  const compact = matchMedia('(max-width:850px)').matches;
  const center = (innerHeight + (compact ? stage.offsetHeight : 0)) / 2;
  let index = chapters.findIndex(section => section.getBoundingClientRect().bottom > center);
  if (index < 0) index = chapters.length - 1;
  if (stage.dataset.step === String(index)) return;
  stage.dataset.step = index;
  controls.forEach((link, i) => {
    if (i === index) link.setAttribute('aria-current', 'step');
    else link.removeAttribute('aria-current');
  });
}
addEventListener('scroll', showChapter, {passive:true});
addEventListener('resize', showChapter);
showChapter();
