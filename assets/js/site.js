/* Progressive enhancement: the mobile menu only collapses if this file runs. */
document.documentElement.classList.add('js');

document.addEventListener('DOMContentLoaded', function () {
  var button = document.querySelector('.nav-toggle');
  var nav = document.getElementById('site-nav');
  var menus = document.querySelectorAll('.site-nav details');

  function closeMenus() {
    menus.forEach(function (menu) { menu.open = false; });
  }

  if (button && nav) {
    function setNavOpen(open) {
      nav.classList.toggle('is-open', open);
      button.setAttribute('aria-expanded', open ? 'true' : 'false');
    }

    button.addEventListener('click', function () {
      setNavOpen(!nav.classList.contains('is-open'));
    });
    document.addEventListener('keydown', function (event) {
      if (event.key === 'Escape' && nav.classList.contains('is-open')) {
        setNavOpen(false);
        closeMenus();
        button.focus();
      }
    });
    document.addEventListener('click', function (event) {
      var target = event.target;
      if (target && target.closest && (nav.contains(target) || button.contains(target))) return;
      setNavOpen(false);
      closeMenus(); /* clicking away collapses desktop dropdowns too */
    });
    nav.addEventListener('click', function (event) {
      var target = event.target;
      if (target && target.closest && target.closest('a, button')) setNavOpen(false);
    });
    window.addEventListener('resize', function () {
      if (window.innerWidth > 1020) { setNavOpen(false); closeMenus(); }
    });
  }

  /* Keep the dropdown menus mutually exclusive; without JS they stay independent. */
  menus.forEach(function (menu) {
    menu.addEventListener('toggle', function () {
      if (!menu.open) return;
      menus.forEach(function (other) {
        if (other !== menu) other.open = false;
      });
    });
  });

  document.querySelectorAll('.countdown[data-deadline]').forEach(function (timer) {
    var deadline = Number(timer.getAttribute('data-deadline')) * 1000;
    if (!deadline) return;

    var fields = {};
    ['days', 'hours', 'minutes', 'seconds'].forEach(function (unit) {
      fields[unit] = timer.querySelector('[data-countdown="' + unit + '"]');
    });

    function pad(value) {
      return value < 10 ? '0' + value : String(value);
    }

    function tick() {
      var remaining = Math.max(0, deadline - Date.now());
      var seconds = Math.floor(remaining / 1000);
      var values = {
        days: Math.floor(seconds / 86400),
        hours: Math.floor((seconds % 86400) / 3600),
        minutes: Math.floor((seconds % 3600) / 60),
        seconds: seconds % 60
      };
      Object.keys(fields).forEach(function (unit) {
        if (fields[unit]) fields[unit].textContent = pad(values[unit]);
      });
      if (!remaining) {
        timer.classList.add('is-finished');
        var note = timer.querySelector('.countdown-date');
        if (note) note.textContent = 'Kickoff has started!';
        window.clearInterval(interval);
      }
    }

    var interval = window.setInterval(tick, 1000);
    tick();
  });

  /* Gallery lightbox: clicking a thumbnail opens the full-size photo in a
     native <dialog>. Without JS (or without <dialog> support) the links
     behave as plain links to the image file. */
  var galleryLinks = Array.prototype.slice.call(document.querySelectorAll('a.gallery-item'));
  var supportsDialog = 'showModal' in document.createElement('dialog');
  if (galleryLinks.length && supportsDialog) {
    var lightbox = document.createElement('dialog');
    lightbox.className = 'lightbox';
    lightbox.innerHTML =
      '<img alt="">' +
      '<div class="lightbox-controls">' +
      '<button type="button" class="lightbox-prev" aria-label="Previous photo">\u2039 Prev</button>' +
      '<button type="button" class="lightbox-close" aria-label="Close">Close</button>' +
      '<button type="button" class="lightbox-next" aria-label="Next photo">Next \u203a</button>' +
      '</div>';
    document.body.appendChild(lightbox);
    var lightboxImg = lightbox.querySelector('img');
    var current = 0;

    function showPhoto(index) {
      current = (index + galleryLinks.length) % galleryLinks.length;
      var link = galleryLinks[current];
      var thumb = link.querySelector('img');
      lightboxImg.src = link.getAttribute('href');
      lightboxImg.alt = thumb ? thumb.alt : '';
    }

    galleryLinks.forEach(function (link, index) {
      link.addEventListener('click', function (event) {
        event.preventDefault();
        showPhoto(index);
        lightbox.showModal();
      });
    });
    lightbox.querySelector('.lightbox-prev').addEventListener('click', function () { showPhoto(current - 1); });
    lightbox.querySelector('.lightbox-next').addEventListener('click', function () { showPhoto(current + 1); });
    lightbox.querySelector('.lightbox-close').addEventListener('click', function () { lightbox.close(); });
    lightbox.addEventListener('keydown', function (event) {
      if (event.key === 'ArrowLeft') showPhoto(current - 1);
      if (event.key === 'ArrowRight') showPhoto(current + 1);
    });
    lightbox.addEventListener('click', function (event) {
      if (event.target === lightbox) lightbox.close(); /* backdrop click */
    });
  }
});
