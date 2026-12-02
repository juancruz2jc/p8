/*
 * GUÍA DE MANTENIMIENTO — tailwind.config.js
 * ----------------------------------------------------------------------
 * Si agregas un color/fuente aquí, recompila (npm run build:css). Si usas
 * una clase de Tailwind que solo se agrega desde JS, ponla en safelist.
 */
/**
 * Configuración de Tailwind 3.4.17 del portal público (antes estaba en línea
 * en templates/base.html y se compilaba en el navegador con cdn.tailwindcss.com).
 * Compilar con `npm run build:css` → static/css/tailwind.css (versionado:
 * producción no necesita Node). Ver README, sección "Estilos (Tailwind)".
 *
 * El panel (templates/base_admin.html) todavía usa el CDN con su propia
 * configuración; sus colores panel-* están aquí para que pueda migrar a esta
 * misma hoja sin tocar este archivo.
 */
module.exports = {
  content: [
    './templates/**/*.html',
    './static/js/**/*.js',
    // Python que genera HTML con clases (formularios del panel, motor del chatbot).
    './apps/**/*.py',
  ],
  // Clases que solo se agregan desde JavaScript (classList.toggle/add). Ya
  // aparecen literales en las plantillas, pero se fijan aquí para que borrar
  // ese uso no las elimine de la hoja sin aviso.
  safelist: [
    'hidden',       // projects.html: #no-results; chat_widget.html: #chat-panel
    'rotate-180',   // process.html: chevron del acordeón de preguntas frecuentes
  ],
  theme: {
    extend: {
      colors: {
        primary: '#D42200',
        'primary-dark': '#A81800',
        'primary-light': '#FF4422',
        accent: '#F06000',
        'accent-dark': '#C85000',  // AA con texto blanco (ver --color-accent-dark en custom.css)
        'accent-light': '#FF8833',
        silver: '#C8C8C8',
        dark: '#1A1A1A',
        'panel-sidebar': 'var(--color-panel-sidebar)',
        'panel-bg': 'var(--color-panel-bg)',
      },
      fontFamily: {
        /* Apunta a la variable CSS de custom.css: heading y body son la
           misma familia (Manrope); la distinción es solo de peso. */
        heading: ['var(--font-primary)'],
        body: ['var(--font-primary)'],
      },
      fontWeight: {
        // Habilita las clases font-400..font-900 usadas en las plantillas.
        400: '400', 500: '500', 600: '600', 700: '700', 800: '800', 900: '900',
      },
      boxShadow: {
        'brand-sm': '0 4px 14px rgba(212,34,0,0.20)',
        'brand-md': '0 6px 24px rgba(212,34,0,0.35)',
      },
    },
  },
  plugins: [],
};
