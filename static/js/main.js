/*
 * GUÍA DE MANTENIMIENTO — static/js/main.js
 * ----------------------------------------------------------------------
 * JS general del portal: sombra del navbar al hacer scroll, menú móvil
 * (hamburguesa), animaciones al aparecer y contadores. Si cambias los ids
 * navbar / menu-btn / mobile-menu en templates/components/navbar.html,
 * cámbialos aquí.
 */
/* p8 Construcción — Main JS */

// ─── Navbar scroll shadow ───────────────────────────────────────────
const navbar = document.getElementById('navbar');
if (navbar) {
  window.addEventListener('scroll', () => {
    navbar.classList.toggle('scrolled', window.scrollY > 10);
  }, { passive: true });
}

// ─── Mobile hamburger menu ──────────────────────────────────────────
// Cerrado, el menú lleva aria-hidden e inert: sus enlaces no reciben foco
// con Tab (antes se podía tabular a enlaces invisibles: auditoría
// aria-hidden-focus de Lighthouse). Escape lo cierra y devuelve el foco.
const menuBtn = document.getElementById('menu-btn');
const mobileMenu = document.getElementById('mobile-menu');
const hamburgerLines = menuBtn?.querySelectorAll('.hamburger-line');

function setMobileMenu(open) {
  if (!menuBtn || !mobileMenu) return;
  mobileMenu.style.maxHeight = open ? mobileMenu.scrollHeight + 'px' : '0px';
  mobileMenu.setAttribute('aria-hidden', open ? 'false' : 'true');
  mobileMenu.inert = !open;
  menuBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
  if (hamburgerLines) {
    // Abierto: las tres líneas forman una X.
    hamburgerLines[0].style.transform = open ? 'translateY(8px) rotate(45deg)' : '';
    hamburgerLines[1].style.opacity = open ? '0' : '1';
    hamburgerLines[2].style.transform = open ? 'translateY(-8px) rotate(-45deg)' : '';
  }
}

function isMobileMenuOpen() {
  return menuBtn?.getAttribute('aria-expanded') === 'true';
}

// Global: lo usa el botón "Solicitar Cotización Gratis" del menú (navbar.html).
function closeMobileMenu() {
  setMobileMenu(false);
}

if (menuBtn && mobileMenu) {
  menuBtn.addEventListener('click', () => setMobileMenu(!isMobileMenuOpen()));

  // Close mobile menu on outside click
  document.addEventListener('click', (e) => {
    if (isMobileMenuOpen() && !menuBtn.contains(e.target) && !mobileMenu.contains(e.target)) {
      setMobileMenu(false);
    }
  });

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && isMobileMenuOpen()) {
      setMobileMenu(false);
      menuBtn.focus();
    }
  });
}

// ─── Intersection Observer — fade-up animations ─────────────────────
const fadeElements = document.querySelectorAll('.fade-up');
if (fadeElements.length > 0) {
  const observer = new IntersectionObserver((entries) => {
    entries.forEach(entry => {
      if (entry.isIntersecting) {
        entry.target.classList.add('visible');
        observer.unobserve(entry.target);
      }
    });
  }, { threshold: 0.1, rootMargin: '0px 0px -40px 0px' });

  fadeElements.forEach(el => observer.observe(el));
}

// ─── Smooth scroll for anchor links ─────────────────────────────────
document.querySelectorAll('a[href^="#"]').forEach(anchor => {
  anchor.addEventListener('click', (e) => {
    const target = document.querySelector(anchor.getAttribute('href'));
    if (target) {
      e.preventDefault();
      target.scrollIntoView({ behavior: 'smooth', block: 'start' });
      // Destinos enfocables (p. ej. <main id="contenido" tabindex="-1"> del
      // enlace "Saltar al contenido"): mover también el foco, no solo el scroll.
      if (target.hasAttribute('tabindex')) target.focus({ preventScroll: true });
    }
  });
});
