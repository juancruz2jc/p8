/*
 * GUÍA DE MANTENIMIENTO — static/js/panel_graficos.js
 * ----------------------------------------------------------------------
 * JavaScript simple del panel, sin dependencias (templates/base_admin.html):
 * 1. Tooltip de los gráficos SVG: cualquier elemento con data-tip
 *    (apps/core/graficos_svg.py) muestra su texto al pasar el puntero o al
 *    enfocarlo. El <title> de cada marca queda para lectores de pantalla.
 * 2. Menú lateral colapsable en escritorio: botón [data-colapsar-menu];
 *    el estado se recuerda en localStorage (dentro de try/catch: en modo
 *    privado o con el almacenamiento bloqueado simplemente no se recuerda).
 * 3. Menú de usuario (<details class="pd-usuario">): se cierra con Escape o
 *    al hacer clic fuera.
 */
(function () {
  'use strict';
  var CLAVE_MENU = 'p8.panel.menuColapsado';
  var raiz = document.documentElement;

  // ── 2. Estado del menú (antes de pintar, para no "saltar") ────────────
  try {
    if (window.localStorage && localStorage.getItem(CLAVE_MENU) === '1') {
      raiz.setAttribute('data-menu-colapsado', '1');
    }
  } catch (e) { /* sin almacenamiento: el menú queda abierto */ }

  function guardarMenu(colapsado) {
    try { localStorage.setItem(CLAVE_MENU, colapsado ? '1' : '0'); } catch (e) { /* no se recuerda */ }
  }

  document.addEventListener('DOMContentLoaded', function () {
    // ── 1. Tooltip ──────────────────────────────────────────────────────
    var tip = document.createElement('div');
    tip.className = 'pd-tooltip';
    tip.setAttribute('aria-hidden', 'true');
    document.body.appendChild(tip);

    function mostrar(el, x, y) {
      tip.textContent = el.getAttribute('data-tip');
      tip.classList.add('visible');
      var ancho = tip.offsetWidth, alto = tip.offsetHeight;
      var izq = Math.min(window.innerWidth - ancho - 8, Math.max(8, x - ancho / 2));
      var arriba = y - alto - 12;
      if (arriba < 8) arriba = y + 16;
      tip.style.left = izq + 'px';
      tip.style.top = arriba + 'px';
    }
    function ocultar() { tip.classList.remove('visible'); }

    document.addEventListener('pointermove', function (e) {
      var el = e.target.closest ? e.target.closest('[data-tip]') : null;
      if (el) mostrar(el, e.clientX, e.clientY); else ocultar();
    });
    document.addEventListener('focusin', function (e) {
      var el = e.target.closest ? e.target.closest('[data-tip]') : null;
      if (!el) return;
      var r = el.getBoundingClientRect();
      mostrar(el, r.left + r.width / 2, r.top);
    });
    document.addEventListener('focusout', ocultar);
    window.addEventListener('scroll', ocultar, { passive: true });

    // ── 2. Botón de colapsar el menú ────────────────────────────────────
    document.querySelectorAll('[data-colapsar-menu]').forEach(function (boton) {
      var actualizar = function () {
        var colapsado = raiz.getAttribute('data-menu-colapsado') === '1';
        boton.setAttribute('aria-expanded', colapsado ? 'false' : 'true');
        boton.setAttribute('aria-label', colapsado ? 'Expandir el menú' : 'Colapsar el menú');
      };
      actualizar();
      boton.addEventListener('click', function () {
        var colapsado = raiz.getAttribute('data-menu-colapsado') !== '1';
        if (colapsado) raiz.setAttribute('data-menu-colapsado', '1');
        else raiz.removeAttribute('data-menu-colapsado');
        guardarMenu(colapsado);
        actualizar();
      });
    });

    // ── 3. Menú de usuario ──────────────────────────────────────────────
    var menus = document.querySelectorAll('details.pd-usuario');
    document.addEventListener('click', function (e) {
      menus.forEach(function (d) { if (d.open && !d.contains(e.target)) d.open = false; });
    });
    document.addEventListener('keydown', function (e) {
      if (e.key !== 'Escape') return;
      menus.forEach(function (d) {
        if (d.open) { d.open = false; var s = d.querySelector('summary'); if (s) s.focus(); }
      });
      ocultar();
    });
  });
})();
