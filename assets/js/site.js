/* Progressive enhancement: the mobile menu only collapses if this file runs. */
document.documentElement.classList.add('js');

document.addEventListener('DOMContentLoaded', function () {
  var button = document.querySelector('.nav-toggle');
  var nav = document.getElementById('site-nav');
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
        button.focus();
      }
    });
    document.addEventListener('click', function (event) {
      var target = event.target;
      if (target && target.closest && (nav.contains(target) || button.contains(target))) return;
      setNavOpen(false);
    });
    nav.addEventListener('click', function (event) {
      var target = event.target;
      if (target && target.closest && target.closest('a, button')) setNavOpen(false);
    });
    window.addEventListener('resize', function () {
      if (window.innerWidth > 820) setNavOpen(false);
    });
  }

  /* Keep the dropdown menus mutually exclusive; without JS they stay independent. */
  var menus = document.querySelectorAll('.site-nav details');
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

    tick();
    var interval = window.setInterval(tick, 1000);
  });
});
