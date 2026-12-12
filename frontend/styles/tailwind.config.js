/** Tailwind build for the studio page (replaces the Play CDN, which is for development only).
 * Build: npx tailwindcss@3 -c frontend/styles/tailwind.config.js -i frontend/styles/input.css -o frontend/public/vendor/app.css --minify
 * then copy app.css to backend/static/vendor/. */
const path = require('path');

module.exports = {
  // Path relative to this file, so the build works from any working directory.
  content: [path.join(__dirname, '..', '..', 'backend', 'static', 'index.html')],
  theme: {
        extend: {
          fontFamily: {
            sans: ['Plus Jakarta Sans', 'system-ui', 'sans-serif'],
            mono: ['JetBrains Mono', 'monospace'],
          },
          colors: {
            sand: {
              50: '#FAF8F5',
              100: '#F6F3EE',
              200: '#EAE4DC',
              300: '#DDD4C8',
            },
            brand: {
              50: '#F6EFEA',
              100: '#EBDDD3',
              200: '#DBC7B8',
              500: '#A46441',
              600: '#8E5333',
              700: '#754227',
            },
            ink: {
              900: '#1D1A18',
              800: '#2A2522',
              700: '#3D3733',
              500: '#78716C',
              400: '#A8A29E',
            },
          },
        },
      },
};
